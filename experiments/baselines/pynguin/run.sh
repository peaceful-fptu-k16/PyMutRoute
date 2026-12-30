#!/usr/bin/env bash
set -euo pipefail

# Pynguin SBST Baseline Runner (P1.5)
# Runs pynguin==0.48.0 inside isolated Docker sandbox (pymutroute-bench:py311)
# with --network=none and PYNGUIN_DANGER_AWARE=1, then evaluates generated tests
# via pytest-cov and mutmut (experiments/scripts/measure_baseline_quality.py).

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
IMAGE="${PYMUTROUTE_BENCH_IMAGE:-pymutroute-bench:py311}"
RUN_ID="${RUN_ID:-$(date -u +%Y%m%d-%H%M)-pynguin-pilot-projecttest}"
TIME_LIMIT="${TIME_LIMIT:-30}"
SEED="${SEED:-42}"
MAX_CHILDREN="${MAX_CHILDREN:-2}"
PROJECTS="${PROJECTS:-slugify blackjack fuzzywuzzy}"

OUT_DIR="${REPO_ROOT}/results/${RUN_ID}"
GEN_DIR="${OUT_DIR}/generated_tests"
LOG_FILE="${OUT_DIR}/stdout.log"

mkdir -p "${GEN_DIR}"

echo "[pynguin-baseline] run_id=${RUN_ID} seed=${SEED} time_limit=${TIME_LIMIT}s projects=(${PROJECTS})" | tee "${LOG_FILE}"

docker run --rm --network=none \
  -e PYNGUIN_DANGER_AWARE=1 \
  -e TIME_LIMIT="${TIME_LIMIT}" \
  -e SEED="${SEED}" \
  -e PROJECTS="${PROJECTS}" \
  -e RUN_ID="${RUN_ID}" \
  -e MAX_CHILDREN="${MAX_CHILDREN}" \
  -v "${REPO_ROOT}:/repo" \
  -w /repo \
  "${IMAGE}" \
  bash -c '
set -u
DATASET="/repo/third_party/ProjectTest/dataset/Python"
OUT_ROOT="/repo/results/${RUN_ID}"
GEN_ROOT="${OUT_ROOT}/generated_tests"

for proj in ${PROJECTS}; do
    echo "========================================"
    echo "[pynguin] Project: ${proj}"
    proj_dir="${DATASET}/${proj}"
    out_dir="${GEN_ROOT}/${proj}"
    mkdir -p "${out_dir}"

    # Determine project-path and module list (respecting ProjectTest import conventions)
    if [ "${proj}" = "slugify" ]; then
        project_path="${proj_dir}"
        modules="slugify special"
    elif [ "${proj}" = "fuzzywuzzy" ]; then
        project_path="${proj_dir}"
        modules="fuzz process string_processing utils StringMatcher"
    elif [ -f "${proj_dir}/__init__.py" ]; then
        project_path="${DATASET}"
        modules="$(cd "${proj_dir}" && find . -maxdepth 2 -name "*.py" ! -name "__init__.py" | sed "s|^\./||; s|\.py$||; s|/|.|g; s|^|${proj}.|" | sort)"
    else
        project_path="${proj_dir}"
        modules="$(cd "${proj_dir}" && find . -maxdepth 2 -name "*.py" ! -name "__init__.py" | sed "s|^\./||; s|\.py$||; s|/|.|g" | sort)"
    fi

    for mod in ${modules}; do
        echo "[pynguin]   Generating tests for module: ${mod} (limit=${TIME_LIMIT}s, seed=${SEED})"
        t0=$(date +%s)
        hard_timeout=$((TIME_LIMIT + 120))
        PYTHONPATH="${DATASET}:${proj_dir}" timeout "${hard_timeout}" \
            pynguin \
              --project-path "${project_path}" \
              --output-path "${out_dir}" \
              --report-dir "${OUT_ROOT}/pynguin-report" \
              --module-name "${mod}" \
              --maximum-search-time "${TIME_LIMIT}" \
              --seed "${SEED}" \
              -v > "${out_dir}/pynguin_${mod}.log" 2>&1
        rc=$?
        t1=$(date +%s)
        echo "[pynguin]   Done ${mod}: rc=${rc}, elapsed=$((t1 - t0))s"
    done
    echo "[pynguin] Generated test files for ${proj}: $(ls -1 "${out_dir}"/test_*.py 2>/dev/null | wc -l)"
done

echo "========================================"
echo "[pynguin] Measuring generated test quality (pytest-cov + mutmut)..."
python /repo/experiments/scripts/measure_baseline_quality.py \
    --projects ${PROJECTS} \
    --dataset-dir "${DATASET}" \
    --tests-root "${GEN_ROOT}" \
    --compare-covered-only \
    --max-children "${MAX_CHILDREN}" \
    --output-dir "${OUT_ROOT}"
' 2>&1 | tee -a "${LOG_FILE}"

echo "[pynguin-baseline] Finished. Results saved in ${OUT_DIR}"
