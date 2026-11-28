#!/usr/bin/env bash
set -euo pipefail

# Head-to-Head Pilot Runner for PyMutRoute (full, slm_only, llm_only)
# Benchmarks PyMutRoute on the 3 MultiFileTest pilot projects (slugify, blackjack, fuzzywuzzy),
# then evaluates the generated test suites inside the isolated (--network=none)
# pymutroute-bench:py311 container via experiments/scripts/measure_baseline_quality.py
# for an apples-to-apples comparison against Pynguin (P1.5) and CoverUp (P1.6).

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"
PYMUTROUTE_BIN="${PYMUTROUTE_BIN:-${REPO_ROOT}/.venv/bin/pymutroute}"
IMAGE="${PYMUTROUTE_BENCH_IMAGE:-pymutroute-bench:py311}"
RUN_ID="${RUN_ID:-20261128-pilot-pymutroute-projecttest}"
PROJECTS="${PROJECTS:-slugify blackjack fuzzywuzzy}"
MODES="${MODES:-slm_only llm_only full}"
MAX_BUDGET_PAID="${MAX_BUDGET_PAID:-0.05}"
MAX_CHILDREN="${MAX_CHILDREN:-2}"
RESUME="${RESUME:-0}"
CHECKPOINT_SLICE_S="${CHECKPOINT_SLICE_S:-0}"
SKIP_EVAL="${SKIP_EVAL:-0}"
DATASET_DIR="${REPO_ROOT}/third_party/ProjectTest/dataset/Python"

# Load .env safely without echoing secrets
if [ -f "${REPO_ROOT}/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "${REPO_ROOT}/.env"
    set +a
fi

if [ ! -x "${PYMUTROUTE_BIN}" ]; then
    echo "[pmr-pilot] ERROR: pymutroute CLI not found at ${PYMUTROUTE_BIN}" >&2
    exit 1
fi

# Ensure pilot project runtime dependencies exist in .venv
"${PYTHON_BIN}" - <<'PYCHECK'
import importlib
missing = []
for mod, pkg in [
    ("text_unidecode", "text-unidecode"),
    ("rlcard", "rlcard"),
    ("rapidfuzz", "rapidfuzz"),
    ("Levenshtein", "python-Levenshtein"),
    ("numpy", "numpy"),
]:
    try:
        importlib.import_module(mod)
    except ImportError:
        missing.append(pkg)
if missing:
    raise SystemExit(f"Missing pilot deps in .venv: {' '.join(missing)}")
PYCHECK

OUT_DIR="${REPO_ROOT}/results/${RUN_ID}"
LOG_FILE="${OUT_DIR}/stdout.log"
mkdir -p "${OUT_DIR}"

echo "[pmr-pilot] run_id=${RUN_ID} modes=(${MODES}) projects=(${PROJECTS}) max_budget_paid=\$${MAX_BUDGET_PAID} resume=${RESUME} slice_s=${CHECKPOINT_SLICE_S}" | tee -a "${LOG_FILE}"

# ---------------------------------------------------------------------------
# Phase 1: Run PyMutRoute across (mode x project) on clean /tmp copies
# ---------------------------------------------------------------------------
any_incomplete=0
for mode in ${MODES}; do
    cfg="${REPO_ROOT}/experiments/configs/${mode}.yaml"
    if [ ! -f "${cfg}" ]; then
        echo "[pmr-pilot] ERROR: Config not found: ${cfg}" >&2
        exit 1
    fi

    if [ "${mode}" = "slm_only" ]; then
        budget="0.0"
    else
        budget="${MAX_BUDGET_PAID}"
    fi

    mode_dir="${OUT_DIR}/${mode}"
    collected_root="${mode_dir}/collected_tests"
    eval_dir="${mode_dir}/eval"
    mkdir -p "${mode_dir}" "${collected_root}" "${eval_dir}"

    for proj in ${PROJECTS}; do
        echo "========================================" | tee -a "${LOG_FILE}"
        echo "[pmr-pilot] mode=${mode} project=${proj} budget=\$${budget}" | tee -a "${LOG_FILE}"

        src_dir="${DATASET_DIR}/${proj}"
        if [ ! -d "${src_dir}" ]; then
            echo "[pmr-pilot] ERROR: Project dir not found: ${src_dir}" >&2
            exit 1
        fi

        proj_out="${mode_dir}/${proj}"
        mkdir -p "${proj_out}"

        if [ "${RESUME}" = "1" ] && [ -f "${proj_out}/metrics.json" ]; then
            echo "[pmr-pilot] RESUME=1: skipping generation for mode=${mode} project=${proj} (metrics.json exists)" | tee -a "${LOG_FILE}"
        else
            tmp_work="$(mktemp -d "/tmp/pmr_pilot_${mode}_${proj}_XXXXXX")"
            cp -a "${src_dir}" "${tmp_work}/${proj}"

            # fuzzywuzzy uses legacy bare imports (import utils, import fuzz, from string_processing ...)
            # Add a minimal sys.path shim ONLY in the /tmp working copy for generation/mutmut;
            # Phase 2 evaluation runs against pristine third_party/ProjectTest/dataset/Python/fuzzywuzzy.
            if [ "${proj}" = "fuzzywuzzy" ]; then
                cat >> "${tmp_work}/${proj}/__init__.py" <<'PYSHIM'

import pathlib as _pmr_pathlib, sys as _pmr_sys
_pmr_pkg_dir = str(_pmr_pathlib.Path(__file__).resolve().parent)
if _pmr_pkg_dir not in _pmr_sys.path:
    _pmr_sys.path.append(_pmr_pkg_dir)
PYSHIM
            fi

            set +e
            if [ "${CHECKPOINT_SLICE_S}" -gt 0 ]; then
                "${PYTHON_BIN}" - "${tmp_work}" "${proj}" "${cfg}" "${proj_out}" "${budget}" "${CHECKPOINT_SLICE_S}" <<'PYCKPT' 2>&1 | tee -a "${LOG_FILE}"
import csv
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
import yaml

from pymutroute.agent.loop import TestGenAgent, _safe_test_filename
from pymutroute.config import load_config
from pymutroute.logging_utils import LLMCallLogger
from pymutroute.models.openai_compat import OpenAICompatClient
from pymutroute.mutation.engine import MutmutEngine
from pymutroute.mutation.stage2_slm import build_equivalence_filter
from pymutroute.pipeline import _filter_package_symbols, _sanitized_config_dict
from pymutroute.router.policies import build_router
from pymutroute.runner.pytest_runner import PytestSandboxRunner
from pymutroute.slicer.ast_slicer import build_slicer
from pymutroute.types import Tier

project_dir = Path(sys.argv[1]).resolve()
source_pkg = sys.argv[2]
cfg_path = Path(sys.argv[3]).resolve()
out_dir = Path(sys.argv[4]).resolve()
budget_usd = float(sys.argv[5])
slice_s = float(sys.argv[6])

config = load_config(cfg_path)
config = config.model_copy(update={"budget": config.budget.model_copy(update={"max_cost_usd": budget_usd})})

out_dir.mkdir(parents=True, exist_ok=True)
gen_dir = out_dir / "generated_tests"
gen_dir.mkdir(parents=True, exist_ok=True)
ckpt_path = out_dir / "checkpoint.jsonl"
config_path = out_dir / "config.yaml"
sanitized_cfg = _sanitized_config_dict(config)
config_path.write_text(yaml.safe_dump(sanitized_cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")

call_logger = LLMCallLogger(run_id=out_dir.name, results_dir=out_dir.parent)

done_records = []
done_keys = set()
if ckpt_path.is_file():
    for line in ckpt_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            done_records.append(rec)
            done_keys.add(f"{rec['module']}.{rec['symbol']}")

cumulative_cost = sum(float(r.get("total_cost_usd", 0.0)) for r in done_records)

slm_cfg = config.models.slm
llm_cfg = config.models.llm
slm_client = OpenAICompatClient(
    base_url=slm_cfg.base_url,
    model_id=slm_cfg.model,
    tier=Tier.SLM,
    api_key=slm_cfg.api_key,
    timeout_s=slm_cfg.timeout_s,
    max_retries=slm_cfg.max_retries,
    call_logger=call_logger,
)
llm_client = OpenAICompatClient(
    base_url=llm_cfg.base_url,
    model_id=llm_cfg.model,
    tier=Tier.LLM,
    api_key=llm_cfg.api_key,
    timeout_s=llm_cfg.timeout_s,
    max_retries=llm_cfg.max_retries,
    call_logger=call_logger,
)

slicer = build_slicer(project_dir, config.slicing)
router = build_router(config.routing, config.budget)
eq_filter = build_equivalence_filter(config.eq_filter, slm_client=slm_client, seed=slm_cfg.seed)
runner = PytestSandboxRunner(python_executable=config.runner.python_executable)
mut_engine = MutmutEngine(python_executable=config.runner.python_executable)
agent = TestGenAgent(
    slm_client=slm_client,
    llm_client=llm_client,
    router=router,
    runner=runner,
    eq_filter=eq_filter,
    config=config,
    mutation_engine=mut_engine,
)

discovered = slicer.discover_symbols(project_dir)
target_symbols = _filter_package_symbols(discovered, source_pkg)
print(f"[ckpt] {source_pkg}: total_symbols={len(target_symbols)} already_done={len(done_records)} cum_cost=${cumulative_cost:.5f}", flush=True)

t_slice_start = time.perf_counter()
stopped_by_slice = False

try:
    for idx, symbol in enumerate(target_symbols):
        sym_key = f"{symbol.module}.{symbol.qualname}"
        if sym_key in done_keys:
            continue
        if config.budget.max_cost_usd > 0.0 and cumulative_cost >= config.budget.max_cost_usd:
            print(f"[ckpt] Budget cap reached (${cumulative_cost:.5f} >= ${config.budget.max_cost_usd:.5f}); stopping before {sym_key}", flush=True)
            break
        if slice_s > 0 and (time.perf_counter() - t_slice_start) >= slice_s:
            print(f"[ckpt] Slice limit {slice_s:.0f}s reached at symbol {idx}/{len(target_symbols)} ({sym_key}); checkpointing.", flush=True)
            stopped_by_slice = True
            break

        context = slicer.slice(symbol, max_tokens=config.slicing.max_context_tokens)
        t_sym = time.perf_counter()
        try:
            res = agent.run(
                symbol,
                context,
                project_dir=project_dir,
                source_pkg=source_pkg,
                initial_cost_usd=cumulative_cost,
            )
            cumulative_cost += res.total_cost_usd
            if res.best_test_code:
                (gen_dir / _safe_test_filename(symbol)).write_text(res.best_test_code, encoding="utf-8")

            rec = {
                "symbol": res.symbol.qualname,
                "module": res.symbol.module,
                "file_path": str(res.symbol.file_path),
                "passed": res.passed,
                "line_coverage_pct": res.coverage.line_coverage_pct,
                "branch_coverage_pct": res.coverage.branch_coverage_pct,
                "total_mutants": res.total_mutants,
                "killed_mutants": res.killed_mutants,
                "filtered_equivalent_mutants": res.filtered_equivalent_mutants,
                "surviving_mutants": res.surviving_mutants,
                "slm_calls": res.slm_calls,
                "llm_calls": res.llm_calls,
                "escalations": res.escalations,
                "escalation_reasons": "; ".join(res.escalation_reasons),
                "total_cost_usd": round(res.total_cost_usd, 10),
                "total_tokens": res.total_tokens,
                "elapsed_s": round(res.elapsed_s, 4),
            }
        except Exception as exc:
            sym_elapsed = round(time.perf_counter() - t_sym, 4)
            print(f"[ckpt] ERROR on {sym_key}: {type(exc).__name__}: {exc}", flush=True)
            rec = {
                "symbol": symbol.qualname,
                "module": symbol.module,
                "file_path": str(symbol.file_path),
                "passed": False,
                "line_coverage_pct": 0.0,
                "branch_coverage_pct": 0.0,
                "total_mutants": 0,
                "killed_mutants": 0,
                "filtered_equivalent_mutants": 0,
                "surviving_mutants": 0,
                "slm_calls": 0,
                "llm_calls": 0,
                "escalations": 0,
                "escalation_reasons": f"error: {type(exc).__name__}: {exc}",
                "total_cost_usd": 0.0,
                "total_tokens": 0,
                "elapsed_s": sym_elapsed,
            }
        done_records.append(rec)
        done_keys.add(sym_key)
        with ckpt_path.open("a", encoding="utf-8") as cf:
            cf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(
            f"[ckpt] ({len(done_records)}/{len(target_symbols)}) {sym_key}: pass={rec['passed']} "
            f"slm/llm={rec['slm_calls']}/{rec['llm_calls']} esc={rec['escalations']} "
            f"cost=${rec['total_cost_usd']:.5f} cum=${cumulative_cost:.5f} ({rec['elapsed_s']:.1f}s)",
            flush=True,
        )
finally:
    slm_client.close()
    llm_client.close()

if stopped_by_slice:
    sys.exit(42)

if not call_logger.log_path.exists():
    call_logger.log_path.write_text("", encoding="utf-8")
usage = call_logger.summarize()

fieldnames = [
    "symbol", "module", "file_path", "passed", "line_coverage_pct", "branch_coverage_pct",
    "total_mutants", "killed_mutants", "filtered_equivalent_mutants", "surviving_mutants",
    "slm_calls", "llm_calls", "escalations", "escalation_reasons",
    "total_cost_usd", "total_tokens", "elapsed_s",
]
with (out_dir / "per_symbol.csv").open("w", encoding="utf-8", newline="") as fh:
    writer = csv.DictWriter(fh, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(done_records)

symbols_processed = len(done_records)
symbols_passed = sum(1 for r in done_records if r["passed"])
pass_rate = round(symbols_passed / symbols_processed, 4) if symbols_processed > 0 else 0.0
mean_line_cov = round(sum(r["line_coverage_pct"] for r in done_records) / symbols_processed, 2) if symbols_processed > 0 else 0.0
mean_branch_cov = round(sum(r["branch_coverage_pct"] for r in done_records) / symbols_processed, 2) if symbols_processed > 0 else 0.0
total_mutants = sum(r["total_mutants"] for r in done_records)
killed_mutants = sum(r["killed_mutants"] for r in done_records)
filtered_eq = sum(r["filtered_equivalent_mutants"] for r in done_records)
surviving_mutants = sum(r["surviving_mutants"] for r in done_records)
denom = total_mutants - filtered_eq
mut_score = 0.0 if total_mutants == 0 else (100.0 if denom <= 0 else round(100.0 * killed_mutants / denom, 2))
slm_calls = sum(r["slm_calls"] for r in done_records)
llm_calls = sum(r["llm_calls"] for r in done_records)
slm_resolved = sum(1 for r in done_records if r["passed"] and r["llm_calls"] == 0)
slm_res_rate = round(slm_resolved / symbols_processed, 4) if symbols_processed > 0 else 0.0
total_escalations = sum(r["escalations"] for r in done_records)
total_cost_usd = round(sum(r["total_cost_usd"] for r in done_records), 10)
total_tokens = sum(r["total_tokens"] for r in done_records)
elapsed_s = round(sum(r["elapsed_s"] for r in done_records), 6)

metrics_payload = {
    "run_id": source_pkg,
    "project_dir": str(project_dir),
    "source_pkg": source_pkg,
    "config": {
        "models": sanitized_cfg["models"],
        "slicing": sanitized_cfg["slicing"],
        "eq_filter": sanitized_cfg["eq_filter"],
        "routing": sanitized_cfg["routing"],
        "budget": sanitized_cfg["budget"],
    },
    "summary": {
        "symbols_processed": symbols_processed,
        "symbols_passed": symbols_passed,
        "pass_rate": pass_rate,
        "mean_line_coverage_pct": mean_line_cov,
        "mean_branch_coverage_pct": mean_branch_cov,
        "total_mutants": total_mutants,
        "killed_mutants": killed_mutants,
        "filtered_equivalent_mutants": filtered_eq,
        "surviving_mutants": surviving_mutants,
        "mutation_score_pct": mut_score,
        "slm_calls": slm_calls,
        "llm_calls": llm_calls,
        "slm_resolution_rate": slm_res_rate,
        "total_escalations": total_escalations,
        "total_cost_usd": total_cost_usd,
        "total_tokens": total_tokens,
        "elapsed_s": elapsed_s,
    },
    "llm_usage": asdict(usage),
}
(out_dir / "metrics.json").write_text(json.dumps(metrics_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"[ckpt] FINISHED {source_pkg}: passed={symbols_passed}/{symbols_processed} cost=${total_cost_usd:.5f} time={elapsed_s:.1f}s", flush=True)
PYCKPT
                rc=${PIPESTATUS[0]}
            else
                "${PYMUTROUTE_BIN}" run "${tmp_work}" \
                    --pkg "${proj}" \
                    --config "${cfg}" \
                    --output "${proj_out}" \
                    --max-budget "${budget}" 2>&1 | tee -a "${LOG_FILE}"
                rc=${PIPESTATUS[0]}
            fi
            set -e

            rm -rf "${tmp_work}"

            if [ "${rc}" -eq 42 ]; then
                echo "[pmr-pilot] Slice checkpoint saved for mode=${mode} project=${proj}; re-run with RESUME=1 to continue." | tee -a "${LOG_FILE}"
                any_incomplete=1
                continue
            elif [ "${rc}" -ne 0 ]; then
                echo "[pmr-pilot] WARNING: pymutroute exited with code ${rc} for mode=${mode} project=${proj}" | tee -a "${LOG_FILE}"
            fi
        fi

        # Collect syntactically valid test_*.py files for isolated Phase 2 evaluation
        proj_collected="${collected_root}/${proj}"
        rm -rf "${proj_collected}"
        mkdir -p "${proj_collected}"
        "${PYTHON_BIN}" - "${proj_out}/generated_tests" "${proj_collected}" <<'PYCOLLECT'
import ast
import shutil
import sys
from pathlib import Path

src_dir = Path(sys.argv[1])
dst_dir = Path(sys.argv[2])
valid = 0
skipped = 0
if src_dir.is_dir():
    for tf in sorted(src_dir.glob("test_*.py")):
        try:
            text = tf.read_text(encoding="utf-8")
            if not text.strip():
                skipped += 1
                continue
            ast.parse(text, filename=str(tf))
            shutil.copy2(tf, dst_dir / tf.name)
            valid += 1
        except SyntaxError:
            skipped += 1
print(f"[pmr-pilot] Collected {valid} valid test files (skipped {skipped}) -> {dst_dir}")
PYCOLLECT
    done

    # -----------------------------------------------------------------------
    # Phase 2: Measure generated tests in isolated --network=none sandbox
    # -----------------------------------------------------------------------
    if [ "${SKIP_EVAL}" = "1" ] || [ "${any_incomplete}" = "1" ]; then
        echo "[pmr-pilot] Skipping Phase 2 eval for mode=${mode} (skip_eval=${SKIP_EVAL}, incomplete=${any_incomplete})" | tee -a "${LOG_FILE}"
        continue
    fi

    if [ "${RESUME}" = "1" ] && [ -f "${eval_dir}/metrics.json" ] && [ "${mode}" != "slm_only" ]; then
        echo "[pmr-pilot] RESUME=1: reusing existing eval/metrics.json for mode=${mode}" | tee -a "${LOG_FILE}"
        continue
    fi

    echo "========================================" | tee -a "${LOG_FILE}"
    echo "[pmr-pilot] Measuring mode=${mode} in --network=none sandbox (${IMAGE})..." | tee -a "${LOG_FILE}"

    docker run --rm --network=none \
      -e PROJECTS="${PROJECTS}" \
      -e RUN_ID="${RUN_ID}" \
      -e MODE="${mode}" \
      -e MAX_CHILDREN="${MAX_CHILDREN}" \
      -v "${REPO_ROOT}:/repo" \
      -w /repo \
      "${IMAGE}" \
      bash -c '
set -euo pipefail
DATASET="/repo/third_party/ProjectTest/dataset/Python"
MODE_ROOT="/repo/results/${RUN_ID}/${MODE}"
COLLECTED="${MODE_ROOT}/collected_tests"
EVAL_OUT="${MODE_ROOT}/eval"

python /repo/experiments/scripts/measure_baseline_quality.py \
    --projects ${PROJECTS} \
    --dataset-dir "${DATASET}" \
    --tests-root "${COLLECTED}" \
    --compare-covered-only \
    --max-children "${MAX_CHILDREN}" \
    --output-dir "${EVAL_OUT}"
' 2>&1 | tee -a "${LOG_FILE}"
done

if [ "${any_incomplete}" = "1" ]; then
    echo "[pmr-pilot] Partial slice completed; re-run with RESUME=1 to finish remaining symbols." | tee -a "${LOG_FILE}"
    exit 42
fi

if [ "${SKIP_EVAL}" = "1" ]; then
    echo "[pmr-pilot] Generation finished (SKIP_EVAL=1)." | tee -a "${LOG_FILE}"
    exit 0
fi

# ---------------------------------------------------------------------------
# Phase 3: Aggregate all modes into metrics.json, per_project.csv, run_card.md
# ---------------------------------------------------------------------------
echo "========================================" | tee -a "${LOG_FILE}"
echo "[pmr-pilot] Aggregating results into ${OUT_DIR}..." | tee -a "${LOG_FILE}"

"${PYTHON_BIN}" - "${OUT_DIR}" "${RUN_ID}" "${MODES}" "${PROJECTS}" "${REPO_ROOT}" <<'PYAGG'
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

out_dir = Path(sys.argv[1])
run_id = sys.argv[2]
modes = sys.argv[3].split()
projects = sys.argv[4].split()
repo_root = Path(sys.argv[5])

rows = []
by_mode = {}

for mode in modes:
    eval_path = out_dir / mode / "eval" / "metrics.json"
    eval_by_proj = {}
    if eval_path.is_file():
        eval_data = json.loads(eval_path.read_text(encoding="utf-8"))
        for item in eval_data.get("results", []):
            eval_by_proj[item["project"]] = item

    mode_projects = {}
    for proj in projects:
        pmr_path = out_dir / mode / proj / "metrics.json"
        pmr = json.loads(pmr_path.read_text(encoding="utf-8")) if pmr_path.is_file() else {}
        summary = pmr.get("summary", {})
        ev = eval_by_proj.get(proj, {})
        pc = ev.get("pytest_cov", {})
        m_all = ev.get("mutmut_all_lines", {})
        m_cov = ev.get("mutmut_covered_only", {})

        rec = {
            "mode": mode,
            "project": proj,
            "symbols_processed": int(summary.get("symbols_processed", 0)),
            "symbols_passed": int(summary.get("symbols_passed", 0)),
            "symbol_pass_rate_pct": round(float(summary.get("pass_rate", 0.0)) * 100.0, 2),
            "test_files_collected": len(ev.get("test_files", [])),
            "tests_total": int(pc.get("tests_total", 0)),
            "tests_passed": int(pc.get("tests_passed", 0)),
            "tests_failed": int(pc.get("tests_failed", 0)),
            "tests_errors": int(pc.get("tests_errors", 0)),
            "pass_rate_pct": float(pc.get("pass_rate_pct", 0.0)),
            "line_coverage_pct": float(pc.get("line_coverage_pct", 0.0)),
            "branch_coverage_pct": float(pc.get("branch_coverage_pct", 0.0)),
            "mut_all_total": int(m_all.get("total_mutants", 0)),
            "mut_all_killed": int(m_all.get("killed", 0)),
            "mut_all_survived": int(m_all.get("survived", 0)),
            "mut_all_score_pct": float(m_all.get("mutation_score_pct", 0.0)),
            "mut_cov_total": int(m_cov.get("total_mutants", 0)),
            "mut_cov_killed": int(m_cov.get("killed", 0)),
            "mut_cov_survived": int(m_cov.get("survived", 0)),
            "mut_cov_score_pct": float(m_cov.get("mutation_score_pct", 0.0)),
            "eq_filtered": int(summary.get("filtered_equivalent_mutants", 0)),
            "slm_calls": int(summary.get("slm_calls", 0)),
            "llm_calls": int(summary.get("llm_calls", 0)),
            "escalations": int(summary.get("total_escalations", 0)),
            "slm_resolution_rate_pct": round(float(summary.get("slm_resolution_rate", 0.0)) * 100.0, 2),
            "total_tokens": int(summary.get("total_tokens", 0)),
            "cost_usd": round(float(summary.get("total_cost_usd", 0.0)), 6),
            "elapsed_s": round(float(summary.get("elapsed_s", 0.0)), 2),
        }
        rows.append(rec)
        mode_projects[proj] = rec

    n = max(1, len(projects))
    by_mode[mode] = {
        "per_project": mode_projects,
        "totals": {
            "symbols_processed": sum(r["symbols_processed"] for r in mode_projects.values()),
            "symbols_passed": sum(r["symbols_passed"] for r in mode_projects.values()),
            "tests_total": sum(r["tests_total"] for r in mode_projects.values()),
            "tests_passed": sum(r["tests_passed"] for r in mode_projects.values()),
            "mean_pass_rate_pct": round(sum(r["pass_rate_pct"] for r in mode_projects.values()) / n, 2),
            "mean_line_coverage_pct": round(sum(r["line_coverage_pct"] for r in mode_projects.values()) / n, 2),
            "mean_branch_coverage_pct": round(sum(r["branch_coverage_pct"] for r in mode_projects.values()) / n, 2),
            "mean_mut_all_score_pct": round(sum(r["mut_all_score_pct"] for r in mode_projects.values()) / n, 2),
            "mean_mut_cov_score_pct": round(sum(r["mut_cov_score_pct"] for r in mode_projects.values()) / n, 2),
            "eq_filtered": sum(r["eq_filtered"] for r in mode_projects.values()),
            "slm_calls": sum(r["slm_calls"] for r in mode_projects.values()),
            "llm_calls": sum(r["llm_calls"] for r in mode_projects.values()),
            "escalations": sum(r["escalations"] for r in mode_projects.values()),
            "total_tokens": sum(r["total_tokens"] for r in mode_projects.values()),
            "total_cost_usd": round(sum(r["cost_usd"] for r in mode_projects.values()), 6),
            "total_elapsed_s": round(sum(r["elapsed_s"] for r in mode_projects.values()), 2),
        },
    }

payload = {
    "run_id": run_id,
    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    "projects": projects,
    "modes": modes,
    "total_cost_usd": round(sum(m["totals"]["total_cost_usd"] for m in by_mode.values()), 6),
    "by_mode": by_mode,
    "rows": rows,
}
(out_dir / "metrics.json").write_text(
    json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
)

if rows:
    with (out_dir / "per_project.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

# Build concise run_card.md
lines = [
    f"# Run Card — `{run_id}`",
    "",
    f"- **Generated (UTC):** {payload['generated_at_utc']}",
    f"- **Projects:** {', '.join(projects)}",
    f"- **Modes:** {', '.join(modes)}",
    f"- **Total API Cost (all modes):** `${payload['total_cost_usd']:.4f}`",
    "- **Evaluation Sandbox:** `pymutroute-bench:py311` (`--network=none`) via `experiments/scripts/measure_baseline_quality.py --compare-covered-only`",
    "",
    "## Per-Mode Summary (Macro Mean over 3 Pilot Projects)",
    "",
    "| Mode | Pass Rate (%) | Line Cov (%) | Branch Cov (%) | MS All (%) | MS Cov (%) | Eq Filtered | SLM/LLM Calls | Escalations | Tokens | Cost (USD) | Time (s) |",
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
]
for mode in modes:
    t = by_mode[mode]["totals"]
    lines.append(
        f"| `{mode}` | {t['mean_pass_rate_pct']:.2f} | {t['mean_line_coverage_pct']:.2f} | "
        f"{t['mean_branch_coverage_pct']:.2f} | {t['mean_mut_all_score_pct']:.2f} | "
        f"{t['mean_mut_cov_score_pct']:.2f} | {t['eq_filtered']} | "
        f"{t['slm_calls']}/{t['llm_calls']} | {t['escalations']} | "
        f"{t['total_tokens']:,} | ${t['total_cost_usd']:.4f} | {t['total_elapsed_s']:.1f} |"
    )

lines += [
    "",
    "## Per-Project Breakdown",
    "",
    "| Mode | Project | Tests (Pass/Tot) | Pass Rate (%) | Line Cov (%) | Branch Cov (%) | MS All (%) | MS Cov (%) | Eq Filt | SLM/LLM | Esc | Cost (USD) | Time (s) |",
    "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
]
for r in rows:
    lines.append(
        f"| `{r['mode']}` | `{r['project']}` | {r['tests_passed']}/{r['tests_total']} | "
        f"{r['pass_rate_pct']:.2f} | {r['line_coverage_pct']:.2f} | {r['branch_coverage_pct']:.2f} | "
        f"{r['mut_all_score_pct']:.2f} | {r['mut_cov_score_pct']:.2f} | {r['eq_filtered']} | "
        f"{r['slm_calls']}/{r['llm_calls']} | {r['escalations']} | ${r['cost_usd']:.4f} | {r['elapsed_s']:.1f} |"
    )

(out_dir / "run_card.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"[pmr-pilot] Aggregated metrics saved to {out_dir}/metrics.json, per_project.csv, run_card.md")
print(f"[pmr-pilot] Total API Cost across all modes: ${payload['total_cost_usd']:.4f}")
PYAGG

echo "[pmr-pilot] Done."
