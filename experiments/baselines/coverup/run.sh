#!/usr/bin/env bash
set -euo pipefail

# CoverUp LLM+Coverage Baseline Runner (P1.6)
# Runs coverup==0.6.3 inside pymutroute-bench:py311 using the same Tier 2 LLM
# (deepseek-v4-pro @ https://1gw.gwai.cloud via Anthropic-compatible LiteLLM),
# with a hard API budget cap, then evaluates generated tests in a strictly
# isolated (--network=none) container via experiments/scripts/measure_baseline_quality.py.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
IMAGE="${PYMUTROUTE_BENCH_IMAGE:-pymutroute-bench:py311}"
RUN_ID="${RUN_ID:-$(date -u +%Y%m%d-%H%M)-coverup-pilot-projecttest}"
PROJECTS="${PROJECTS:-slugify blackjack fuzzywuzzy}"
MODEL="${MODEL:-anthropic/deepseek-v4-pro}"
TEMPERATURE="${TEMPERATURE:-0}"
MAX_ATTEMPTS="${MAX_ATTEMPTS:-3}"
MAX_CONCURRENCY="${MAX_CONCURRENCY:-2}"
MAX_BUDGET_USD="${MAX_BUDGET_USD:-1.50}"
INPUT_PRICE_PER_M="${INPUT_PRICE_PER_M:-0.27}"
OUTPUT_PRICE_PER_M="${OUTPUT_PRICE_PER_M:-1.10}"
MAX_CHILDREN="${MAX_CHILDREN:-2}"
API_BASE="${ANTHROPIC_API_BASE:-https://1gw.gwai.cloud}"

# Load .env safely without echoing secrets
if [ -f "${REPO_ROOT}/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "${REPO_ROOT}/.env"
    set +a
fi

API_KEY="${ANTHROPIC_API_KEY:-${PMR_LLM_API_KEY:-}}"
if [ -z "${API_KEY}" ]; then
    echo "[coverup-baseline] ERROR: Neither ANTHROPIC_API_KEY nor PMR_LLM_API_KEY is set." >&2
    exit 1
fi

OUT_DIR="${REPO_ROOT}/results/${RUN_ID}"
GEN_DIR="${OUT_DIR}/generated_tests"
LOG_FILE="${OUT_DIR}/stdout.log"

mkdir -p "${GEN_DIR}"

echo "[coverup-baseline] run_id=${RUN_ID} model=${MODEL} temp=${TEMPERATURE} max_attempts=${MAX_ATTEMPTS} max_concurrency=${MAX_CONCURRENCY} max_budget=\$${MAX_BUDGET_USD} projects=(${PROJECTS})" | tee "${LOG_FILE}"

# ---------------------------------------------------------------------------
# Phase 1: Generate tests with CoverUp 0.6.3 (network enabled for LLM API only)
# ---------------------------------------------------------------------------
docker run --rm -i \
  -e ANTHROPIC_API_KEY="${API_KEY}" \
  -e ANTHROPIC_API_BASE="${API_BASE}" \
  -e PROJECTS="${PROJECTS}" \
  -e RUN_ID="${RUN_ID}" \
  -e MODEL="${MODEL}" \
  -e TEMPERATURE="${TEMPERATURE}" \
  -e MAX_ATTEMPTS="${MAX_ATTEMPTS}" \
  -e MAX_CONCURRENCY="${MAX_CONCURRENCY}" \
  -e MAX_BUDGET_USD="${MAX_BUDGET_USD}" \
  -e INPUT_PRICE_PER_M="${INPUT_PRICE_PER_M}" \
  -e OUTPUT_PRICE_PER_M="${OUTPUT_PRICE_PER_M}" \
  -v "${REPO_ROOT}:/repo" \
  -w /repo \
  "${IMAGE}" \
  python - <<'PYEOF' 2>&1 | tee -a "${LOG_FILE}"
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import litellm
import coverup

projects = os.environ["PROJECTS"].split()
run_id = os.environ["RUN_ID"]
model = os.environ["MODEL"]
temperature = os.environ["TEMPERATURE"]
max_attempts = os.environ["MAX_ATTEMPTS"]
max_concurrency = os.environ["MAX_CONCURRENCY"]
max_budget_usd = float(os.environ["MAX_BUDGET_USD"])
input_price_per_m = float(os.environ["INPUT_PRICE_PER_M"])
output_price_per_m = float(os.environ["OUTPUT_PRICE_PER_M"])

dataset = Path("/repo/third_party/ProjectTest/dataset/Python")
out_root = Path("/repo/results") / run_id
gen_root = out_root / "generated_tests"

# Register custom model pricing and function-calling capability in LiteLLM
litellm.register_model({
    model: {
        "max_tokens": 8192,
        "max_input_tokens": 128000,
        "max_output_tokens": 8192,
        "input_cost_per_token": input_price_per_m / 1_000_000.0,
        "output_cost_per_token": output_price_per_m / 1_000_000.0,
        "litellm_provider": "anthropic",
        "mode": "chat",
        "supports_function_calling": True,
    }
})


def _custom_completion_cost(completion_response=None, *args, **kwargs):
    usage = getattr(completion_response, "usage", None) if completion_response is not None else None
    if usage is not None:
        pt = int(getattr(usage, "prompt_tokens", 0) or 0)
        ct = int(getattr(usage, "completion_tokens", 0) or 0)
        return pt * (input_price_per_m / 1_000_000.0) + ct * (output_price_per_m / 1_000_000.0)
    return 0.0


litellm.completion_cost = _custom_completion_cost

# Global cumulative accounting across all projects in this run
global_cost_usd = 0.0
orig_acreate = litellm.acreate

per_project_usage: dict[str, dict] = {}
current_tracker: dict = {}


async def tracked_acreate(*args, **kwargs):
    global global_cost_usd
    if global_cost_usd >= max_budget_usd:
        raise RuntimeError(
            f"Hard API budget cap reached (${global_cost_usd:.4f} >= ${max_budget_usd:.4f}). Aborting."
        )
    resp = await orig_acreate(*args, **kwargs)
    usage = getattr(resp, "usage", None)
    prompt_toks = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
    completion_toks = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
    call_cost = (
        prompt_toks * (input_price_per_m / 1_000_000.0)
        + completion_toks * (output_price_per_m / 1_000_000.0)
    )
    global_cost_usd += call_cost
    current_tracker["n_calls"] += 1
    current_tracker["prompt_tokens"] += prompt_toks
    current_tracker["completion_tokens"] += completion_toks
    current_tracker["total_tokens"] += prompt_toks + completion_toks
    current_tracker["cost_usd"] = round(current_tracker["cost_usd"] + call_cost, 6)
    usage_file = current_tracker.get("_usage_file")
    if usage_file is not None:
        Path(usage_file).write_text(
            json.dumps(
                {k: v for k, v in current_tracker.items() if not k.startswith("_")},
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
    return resp


litellm.acreate = tracked_acreate

for proj in projects:
    print("========================================", flush=True)
    print(f"[coverup] Project: {proj} (cumulative cost so far: ${global_cost_usd:.4f})", flush=True)
    if global_cost_usd >= max_budget_usd:
        print(f"[coverup] Stopping before {proj}: budget cap reached.", flush=True)
        break

    src_dir = dataset / proj
    out_dir = gen_root / proj
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / f"coverup_{proj}.log"
    usage_path = out_dir / "coverup_usage.json"

    current_tracker = {
        "project": proj,
        "model": model,
        "temperature": float(temperature),
        "max_attempts": int(max_attempts),
        "max_concurrency": int(max_concurrency),
        "input_price_per_m": input_price_per_m,
        "output_price_per_m": output_price_per_m,
        "n_calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
        "elapsed_s": 0.0,
        "test_files_generated": 0,
        "status": "running",
        "_usage_file": str(usage_path),
    }

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=f"pmr_coverup_{proj}_") as tmp:
        work = Path(tmp)
        work_pkg = work / proj
        work_tests = work / "tests"
        shutil.copytree(src_dir, work_pkg)
        work_tests.mkdir(parents=True, exist_ok=True)
        # Match measure_baseline_quality.py import setup
        (work_tests / "conftest.py").write_text(
            "import pathlib, sys\n"
            "_cwd = pathlib.Path.cwd()\n"
            "if str(_cwd) not in sys.path:\n"
            "    sys.path.insert(0, str(_cwd))\n"
            f"_sub = _cwd / {proj!r}\n"
            "if _sub.is_dir() and str(_sub) not in sys.path:\n"
            "    sys.path.append(str(_sub))\n",
            encoding="utf-8",
        )

        old_cwd = os.getcwd()
        old_argv = sys.argv[:]
        try:
            os.chdir(work)
            sys.argv = [
                "coverup",
                "--package-dir", str(work_pkg),
                "--tests-dir", str(work_tests),
                "--model", model,
                "--model-temperature", str(temperature),
                "--max-attempts", str(max_attempts),
                "--max-concurrency", str(max_concurrency),
                "--no-checkpoint",
                "--log-file", str(log_path),
            ]
            coverup.main()
            current_tracker["status"] = "ok"
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 0
            current_tracker["status"] = "ok" if code == 0 else f"exit_{code}"
        except Exception as exc:
            current_tracker["status"] = f"error: {type(exc).__name__}: {exc}"
            print(f"[coverup] ERROR on {proj}: {exc}", flush=True)
        finally:
            os.chdir(old_cwd)
            sys.argv = old_argv

        # Copy generated tests out
        copied = 0
        for tf in sorted(work_tests.glob("test_*.py")):
            shutil.copy2(tf, out_dir / tf.name)
            copied += 1
        current_tracker["test_files_generated"] = copied

    current_tracker["elapsed_s"] = round(time.perf_counter() - t0, 3)
    clean_record = {k: v for k, v in current_tracker.items() if not k.startswith("_")}
    usage_path.write_text(json.dumps(clean_record, indent=2) + "\n", encoding="utf-8")
    per_project_usage[proj] = clean_record
    print(
        f"[coverup] Done {proj}: status={clean_record['status']} files={clean_record['test_files_generated']} "
        f"calls={clean_record['n_calls']} tokens={clean_record['total_tokens']} "
        f"cost=${clean_record['cost_usd']:.4f} time={clean_record['elapsed_s']}s",
        flush=True,
    )

summary = {
    "run_id": run_id,
    "model": model,
    "temperature": float(temperature),
    "max_attempts": int(max_attempts),
    "max_concurrency": int(max_concurrency),
    "input_price_per_m": input_price_per_m,
    "output_price_per_m": output_price_per_m,
    "total_calls": sum(v["n_calls"] for v in per_project_usage.values()),
    "total_prompt_tokens": sum(v["prompt_tokens"] for v in per_project_usage.values()),
    "total_completion_tokens": sum(v["completion_tokens"] for v in per_project_usage.values()),
    "total_tokens": sum(v["total_tokens"] for v in per_project_usage.values()),
    "total_cost_usd": round(sum(v["cost_usd"] for v in per_project_usage.values()), 6),
    "total_elapsed_s": round(sum(v["elapsed_s"] for v in per_project_usage.values()), 3),
    "per_project": per_project_usage,
}
(out_root / "coverup_cost_summary.json").write_text(
    json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
)
print(
    f"[coverup] Generation summary: total_calls={summary['total_calls']} "
    f"total_tokens={summary['total_tokens']} total_cost=${summary['total_cost_usd']:.4f} "
    f"total_time={summary['total_elapsed_s']}s",
    flush=True,
)
PYEOF

# ---------------------------------------------------------------------------
# Phase 2: Measure quality in isolated --network=none sandbox (fair vs Pynguin)
# ---------------------------------------------------------------------------
echo "========================================" | tee -a "${LOG_FILE}"
echo "[coverup-baseline] Measuring generated test quality in --network=none sandbox..." | tee -a "${LOG_FILE}"

docker run --rm --network=none \
  -e PROJECTS="${PROJECTS}" \
  -e RUN_ID="${RUN_ID}" \
  -e MAX_CHILDREN="${MAX_CHILDREN}" \
  -v "${REPO_ROOT}:/repo" \
  -w /repo \
  "${IMAGE}" \
  bash -c '
set -euo pipefail
DATASET="/repo/third_party/ProjectTest/dataset/Python"
OUT_ROOT="/repo/results/${RUN_ID}"
GEN_ROOT="${OUT_ROOT}/generated_tests"

python /repo/experiments/scripts/measure_baseline_quality.py \
    --projects ${PROJECTS} \
    --dataset-dir "${DATASET}" \
    --tests-root "${GEN_ROOT}" \
    --compare-covered-only \
    --max-children "${MAX_CHILDREN}" \
    --output-dir "${OUT_ROOT}"

python - <<'PYMERGE'
import json
import os
from pathlib import Path

out_root = Path("/repo/results") / os.environ["RUN_ID"]
metrics_path = out_root / "metrics.json"
cost_path = out_root / "coverup_cost_summary.json"
if metrics_path.exists() and cost_path.exists():
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    cost = json.loads(cost_path.read_text(encoding="utf-8"))
    metrics["coverup_usage"] = cost
    metrics_path.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
PYMERGE
' 2>&1 | tee -a "${LOG_FILE}"

echo "[coverup-baseline] Finished. Results saved in ${OUT_DIR}"
