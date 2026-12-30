#!/usr/bin/env python3
"""Resumable & checkpointed RQ1 experiment runner for P4.1 (MultiFileTest).

Supports:
- Methods: ``pynguin``, ``coverup``, ``slm_only``, ``llm_only``, ``full``.
- Multiple seeds (e.g., ``42 43 44``) and arbitrary project subsets.
- Per-project and total hard USD budget caps (never echoes or logs API keys).
- Two-level resume:
  1. Combination level: skips ``(method, seed, project)`` if ``eval_metrics.json``
     is already valid.
  2. Symbol level (PyMutRoute): checkpoints each completed symbol to
     ``checkpoint.jsonl`` so mid-project interruptions (e.g., Colab tunnel drop)
     resume cleanly without re-spending API budget.
- Automatic SLM tunnel-drop circuit breaker: aborts cleanly (exit code 3) after
  ``--max-consecutive-slm-errors`` consecutive transport/tunnel errors without
  poisoning the checkpoint.
- 100% uniform isolated evaluation inside ``pymutroute-bench:py311``
  (``--network=none``) via ``experiments/scripts/measure_baseline_quality.py
  --compare-covered-only``.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "third_party" / "ProjectTest" / "dataset" / "Python"
CONFIGS_DIR = REPO_ROOT / "experiments" / "configs"
DEFAULT_IMAGE = "pymutroute-bench:py311"

DEFAULT_PROJECTS: tuple[str, ...] = (
    "slugify",
    "blackjack",
    "fuzzywuzzy",
    "keras_preprocessing",
    "stock2",
    "svm",
)
DEFAULT_RQ1_METHODS: tuple[str, ...] = (
    "pynguin",
    "coverup",
    "slm_only",
    "llm_only",
    "full",
)
VALID_METHODS: tuple[str, ...] = (
    "pynguin",
    "coverup",
    "slm_only",
    "llm_only",
    "pure_llm",
    "full",
    "predictive",
    "v2_full",
    "v2_ablation_no_persistent",
    "v2_ablation_no_batch",
    "v2_ablation_no_early_stop",
    "v2_ablation_no_parallel",
    "v2_predictive_trizone",
    "v2_wo_c1",
    "v2_wo_c2_s1",
    "v2_wo_c2_s2",
)

PILOT_REUSE_SOURCES: dict[str, tuple[str, Path]] = {
    "pynguin": (
        "20261128-0504-pynguin-pilot-projecttest",
        REPO_ROOT / "results" / "20261128-0504-pynguin-pilot-projecttest",
    ),
    "coverup": (
        "20261128-0745-coverup-pilot-projecttest",
        REPO_ROOT / "results" / "20261128-0745-coverup-pilot-projecttest",
    ),
}
PILOT_REUSE_PROJECTS: frozenset[str] = frozenset({"slugify", "blackjack", "fuzzywuzzy"})

SUMMARY_CSV_COLUMNS: list[str] = [
    "project",
    "method",
    "seed",
    "symbols_total",
    "symbols_passed",
    "pass_rate_pct",
    "line_cov_pct",
    "branch_cov_pct",
    "mut_score_all_pct",
    "mut_score_cov_pct",
    "eq_filtered",
    "slm_calls",
    "llm_calls",
    "escalations",
    "cost_usd",
    "elapsed_s",
]

SLM_TUNNEL_ERROR_MARKERS: tuple[str, ...] = (
    "http transport error",
    "connection refused",
    "connection reset",
    "connecterror",
    "readtimeout",
    "remoteprotocolerror",
    "name or service not known",
    "temporary failure in name resolution",
    "http 502",
    "http 503",
    "http 504",
    "http 524",
    "http 530",
    "cloudflare",
    "bad gateway",
    "service unavailable",
    "gateway timeout",
)

# Projects that use legacy bare sibling imports inside their package files.
BARE_IMPORT_PROJECTS: frozenset[str] = frozenset(
    {
        "fuzzywuzzy",
        "stock2",
        "svm",
        "thefuzz",
        "tree",
        "stock",
        "stock3",
        "stock4",
        "uno",
        "mahjong",
        "leducholdem",
        "doudizhu",
        "limitholdem",
        "nolimitholdem",
        "bridge",
        "gin_rummy",
    }
)


class SLMTunnelDownError(RuntimeError):
    """Raised when consecutive SLM transport failures indicate a dropped tunnel."""


class LLMQuotaOrRateLimitError(RuntimeError):
    """Raised when the Tier 2 LLM API hits HTTP 401/402/429 quota or rate limits."""


class TotalBudgetExhaustedError(RuntimeError):
    """Raised when the run-wide hard USD cap is reached."""


def _is_llm_quota_or_rate_limit(exc: Exception) -> bool:
    """Detect Tier 2 LLM quota/auth/rate-limit errors so checkpoints are never poisoned."""
    msg = f"{type(exc).__name__}: {exc}".lower()
    markers = (
        "http 401",
        "http 402",
        "http 429",
        "cost_limit_exceeded",
        "rate_limit_exceeded",
        "insufficient",
    )
    return any(m in msg for m in markers)


def _load_dotenv_safe(env_path: Path) -> None:
    """Load key=value pairs from ``.env`` into ``os.environ`` without logging values."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        if key and key not in os.environ:
            os.environ[key] = val


def _is_valid_eval_metrics(path: Path) -> bool:
    """Return True if ``eval_metrics.json`` exists and has all required CSV keys."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    required = {
        "project",
        "method",
        "seed",
        "pass_rate_pct",
        "line_cov_pct",
        "branch_cov_pct",
        "mut_score_all_pct",
        "mut_score_cov_pct",
        "cost_usd",
    }
    return required.issubset(data.keys())


def _is_valid_gen_metrics(path: Path, method: str) -> bool:
    """Return True if ``gen_metrics.json`` represents a complete, clean generation run."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    if data.get("incomplete") is True:
        return False
    return not (method == "coverup" and str(data.get("status", "")) != "ok")


def _is_slm_tunnel_error(exc: Exception) -> bool:
    """Heuristically detect transport/tunnel errors from the remote SLM endpoint."""
    msg = f"{type(exc).__name__}: {exc}".lower()
    return any(marker in msg for marker in SLM_TUNNEL_ERROR_MARKERS)


def _collect_valid_tests(src_dir: Path, dst_dir: Path) -> tuple[int, int]:
    """Copy syntactically valid ``test_*.py`` files from ``src_dir`` into ``dst_dir``."""
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    valid = 0
    skipped = 0
    if not src_dir.is_dir():
        return 0, 0
    for tf in sorted(src_dir.glob("test_*.py")):
        try:
            text = tf.read_text(encoding="utf-8")
            if not text.strip():
                skipped += 1
                continue
            ast.parse(text, filename=str(tf))
            shutil.copy2(tf, dst_dir / tf.name)
            valid += 1
        except (SyntaxError, UnicodeDecodeError, OSError):
            skipped += 1
    return valid, skipped


def _run_docker_eval(
    *,
    project: str,
    collected_root: Path,
    eval_out: Path,
    image: str,
    max_children: int,
) -> dict[str, Any]:
    """Evaluate collected tests in isolated ``--network=none`` Docker sandbox."""
    eval_out.mkdir(parents=True, exist_ok=True)
    rel_collected = collected_root.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    rel_eval = eval_out.resolve().relative_to(REPO_ROOT.resolve()).as_posix()

    cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "-v",
        f"{REPO_ROOT}:/repo",
        "-w",
        "/repo",
        image,
        "python",
        "/repo/experiments/scripts/measure_baseline_quality.py",
        "--projects",
        project,
        "--dataset-dir",
        "/repo/third_party/ProjectTest/dataset/Python",
        "--tests-root",
        f"/repo/{rel_collected}",
        "--compare-covered-only",
        "--max-children",
        str(max_children),
        "--output-dir",
        f"/repo/{rel_eval}",
    ]
    print(f"[p4.1][eval] Running Docker eval for {project} ({rel_collected})...", flush=True)
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Docker evaluation failed for {project} (rc={proc.returncode})")

    metrics_path = eval_out / "metrics.json"
    if not metrics_path.is_file():
        raise RuntimeError(f"Docker evaluation did not produce {metrics_path}")
    payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    results = payload.get("results", [])
    for item in results:
        if item.get("project") == project:
            return dict(item)
    raise RuntimeError(f"Project {project!r} missing from {metrics_path}")


def _build_eval_record(
    *,
    project: str,
    method: str,
    seed: int,
    gen_meta: dict[str, Any],
    eval_item: dict[str, Any],
) -> dict[str, Any]:
    """Combine generation metadata and isolated Docker eval into one canonical record."""
    pc = eval_item.get("pytest_cov", {})
    m_all = eval_item.get("mutmut_all_lines", {})
    m_cov = eval_item.get("mutmut_covered_only", {})

    record: dict[str, Any] = {
        "project": project,
        "method": method,
        "seed": int(seed),
        "symbols_total": int(gen_meta.get("symbols_total", 0)),
        "symbols_passed": int(gen_meta.get("symbols_passed", 0)),
        "tests_total": int(pc.get("tests_total", 0)),
        "tests_passed": int(pc.get("tests_passed", 0)),
        "tests_failed": int(pc.get("tests_failed", 0)),
        "tests_errors": int(pc.get("tests_errors", 0)),
        "pass_rate_pct": round(float(pc.get("pass_rate_pct", 0.0)), 2),
        "line_cov_pct": round(float(pc.get("line_coverage_pct", 0.0)), 2),
        "branch_cov_pct": round(float(pc.get("branch_coverage_pct", 0.0)), 2),
        "mut_all_total": int(m_all.get("total_mutants", 0)),
        "mut_all_killed": int(m_all.get("killed", 0)),
        "mut_score_all_pct": round(float(m_all.get("mutation_score_pct", 0.0)), 2),
        "mut_cov_total": int(m_cov.get("total_mutants", 0)),
        "mut_cov_killed": int(m_cov.get("killed", 0)),
        "mut_score_cov_pct": round(float(m_cov.get("mutation_score_pct", 0.0)), 2),
        "eq_filtered": int(gen_meta.get("eq_filtered", 0)),
        "slm_calls": int(gen_meta.get("slm_calls", 0)),
        "llm_calls": int(gen_meta.get("llm_calls", 0)),
        "escalations": int(gen_meta.get("escalations", 0)),
        "cost_usd": round(float(gen_meta.get("cost_usd", 0.0)), 6),
        "elapsed_s": round(float(gen_meta.get("elapsed_s", 0.0)), 2),
        "reused_from_run_id": gen_meta.get("reused_from_run_id"),
        "recorded_at_utc": datetime.now(UTC).isoformat(),
    }
    return record


def _try_reuse_pilot(
    *,
    method: str,
    seed: int,
    project: str,
    run_dir: Path,
) -> dict[str, Any] | None:
    """Reuse validated P1.5/P1.6 pilot results for seed 42 on the 3 pilot projects."""
    if seed != 42 or method not in PILOT_REUSE_SOURCES or project not in PILOT_REUSE_PROJECTS:
        return None
    orig_run_id, orig_dir = PILOT_REUSE_SOURCES[method]
    orig_metrics_path = orig_dir / "metrics.json"
    orig_tests_dir = orig_dir / "generated_tests" / project
    if not orig_metrics_path.is_file() or not orig_tests_dir.is_dir():
        return None

    orig_payload = json.loads(orig_metrics_path.read_text(encoding="utf-8"))
    eval_item = next(
        (r for r in orig_payload.get("results", []) if r.get("project") == project),
        None,
    )
    if eval_item is None:
        return None

    run_dir.mkdir(parents=True, exist_ok=True)
    gen_dir = run_dir / "generated_tests"
    if gen_dir.exists():
        shutil.rmtree(gen_dir)
    shutil.copytree(orig_tests_dir, gen_dir)

    collected_proj = run_dir / "collected_tests" / project
    _collect_valid_tests(gen_dir, collected_proj)

    eval_dir = run_dir / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / "metrics.json").write_text(
        json.dumps(
            {
                "projects": [project],
                "compare_covered_only": True,
                "reused_from_run_id": orig_run_id,
                "results": [eval_item],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    gen_meta: dict[str, Any] = {
        "project": project,
        "method": method,
        "seed": seed,
        "symbols_total": 0,
        "symbols_passed": 0,
        "eq_filtered": 0,
        "slm_calls": 0,
        "llm_calls": 0,
        "escalations": 0,
        "cost_usd": 0.0,
        "elapsed_s": 0.0,
        "reused_from_run_id": orig_run_id,
    }
    if method == "coverup":
        usage_per_proj = orig_payload.get("coverup_usage", {}).get("per_project", {})
        p_usage = usage_per_proj.get(project, {})
        gen_meta["llm_calls"] = int(p_usage.get("n_calls", 0))
        gen_meta["cost_usd"] = round(float(p_usage.get("cost_usd", 0.0)), 6)
        gen_meta["elapsed_s"] = round(float(p_usage.get("elapsed_s", 0.0)), 2)
    else:
        pc = eval_item.get("pytest_cov", {})
        gen_meta["elapsed_s"] = round(float(pc.get("elapsed_s", 0.0)), 2)

    (run_dir / "gen_metrics.json").write_text(
        json.dumps(gen_meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    record = _build_eval_record(
        project=project,
        method=method,
        seed=seed,
        gen_meta=gen_meta,
        eval_item=eval_item,
    )
    (run_dir / "eval_metrics.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"[p4.1][reuse] {method}/seed_{seed}/{project} reused from {orig_run_id} "
        f"(MS_all={record['mut_score_all_pct']:.2f}%, cost=${record['cost_usd']:.4f})",
        flush=True,
    )
    return record


def _run_pynguin_project(
    *,
    project: str,
    seed: int,
    run_dir: Path,
    image: str,
    time_limit_s: int,
) -> dict[str, Any]:
    """Generate tests with Pynguin inside ``pymutroute-bench:py311`` (``--network=none``)."""
    gen_dir = run_dir / "generated_tests"
    report_dir = run_dir / "pynguin-report"
    gen_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    rel_gen = gen_dir.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    rel_rep = report_dir.resolve().relative_to(REPO_ROOT.resolve()).as_posix()

    proj_dir = DATASET_DIR / project
    has_init = (proj_dir / "__init__.py").is_file()
    if project in BARE_IMPORT_PROJECTS or project == "slugify" or not has_init:
        project_path = f"/repo/third_party/ProjectTest/dataset/Python/{project}"
        modules = [
            p.relative_to(proj_dir).with_suffix("").as_posix().replace("/", ".")
            for p in sorted(proj_dir.rglob("*.py"))
            if p.name != "__init__.py"
        ]
    else:
        project_path = "/repo/third_party/ProjectTest/dataset/Python"
        modules = [
            f"{project}.{p.relative_to(proj_dir).with_suffix('').as_posix().replace('/', '.')}"
            for p in sorted(proj_dir.rglob("*.py"))
            if p.name != "__init__.py"
        ]

    mod_list = " ".join(modules)
    bash_script = f"""
set -u
DATASET="/repo/third_party/ProjectTest/dataset/Python"
PROJ_DIR="${{DATASET}}/{project}"
OUT_DIR="/repo/{rel_gen}"
REP_DIR="/repo/{rel_rep}"
for mod in {mod_list}; do
    echo "[pynguin] Generating {project} :: ${{mod}} (limit={time_limit_s}s, seed={seed})"
    hard_timeout=$(( {time_limit_s} + 120 ))
    PYTHONPATH="${{DATASET}}:${{PROJ_DIR}}" timeout "${{hard_timeout}}" \
        pynguin \
          --project-path "{project_path}" \
          --output-path "${{OUT_DIR}}" \
          --report-dir "${{REP_DIR}}" \
          --module-name "${{mod}}" \
          --maximum-search-time "{time_limit_s}" \
          --seed "{seed}" \
          -v > "${{OUT_DIR}}/pynguin_${{mod}}.log" 2>&1
    rc=$?
    echo "[pynguin] Done ${{mod}}: rc=${{rc}}"
done
"""
    t0 = time.perf_counter()
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "-e",
        "PYNGUIN_DANGER_AWARE=1",
        "-v",
        f"{REPO_ROOT}:/repo",
        "-w",
        "/repo",
        image,
        "bash",
        "-c",
        bash_script,
    ]
    subprocess.run(cmd, check=False)
    elapsed_s = round(time.perf_counter() - t0, 2)

    gen_meta: dict[str, Any] = {
        "project": project,
        "method": "pynguin",
        "seed": seed,
        "symbols_total": 0,
        "symbols_passed": 0,
        "eq_filtered": 0,
        "slm_calls": 0,
        "llm_calls": 0,
        "escalations": 0,
        "cost_usd": 0.0,
        "elapsed_s": elapsed_s,
        "modules": modules,
    }
    (run_dir / "gen_metrics.json").write_text(
        json.dumps(gen_meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return gen_meta


def _run_coverup_project(
    *,
    project: str,
    seed: int,
    run_dir: Path,
    image: str,
    max_budget_usd: float,
    coverup_concurrency: int = 4,
    coverup_local_python: Path | None = None,
    coverup_temperature: float | None = None,
    coverup_timeout_s: float | None = None,
    coverup_min_interval_s: float = 0.75,
    exclude_errors: bool = False,
) -> dict[str, Any]:
    """Generate tests with CoverUp 0.6.3 in Docker or an isolated local Python venv."""
    api_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("PMR_LLM_API_KEY") or ""
    if not api_key:
        raise RuntimeError("Missing PMR_LLM_API_KEY / ANTHROPIC_API_KEY for CoverUp.")
    api_base = os.environ.get("ANTHROPIC_API_BASE", "https://1gw.gwai.cloud")
    model = os.environ.get("COVERUP_MODEL", "anthropic/deepseek-v4-pro")
    temperature = (
        f"{coverup_temperature:g}"
        if coverup_temperature is not None
        else ("0" if seed == 42 else "0.2")
    )
    host_mode = "local_venv" if coverup_local_python is not None else "docker"

    gen_dir = run_dir / "generated_tests"
    gen_dir.mkdir(parents=True, exist_ok=True)
    rel_gen = ""
    if coverup_local_python is None:
        rel_gen = gen_dir.resolve().relative_to(REPO_ROOT.resolve()).as_posix()

    py_script = """
import asyncio, json, os, shutil, sys, tempfile, time
from pathlib import Path
import litellm, coverup

proj = os.environ["PROJECT"]
model = os.environ["MODEL"]
temperature = os.environ["TEMPERATURE"]
max_budget_usd = float(os.environ["MAX_BUDGET_USD"])
coverup_concurrency = os.environ.get("COVERUP_CONCURRENCY", "4")
coverup_min_interval_s = float(os.environ.get("COVERUP_MIN_INTERVAL_S", "0.75"))
host_mode = os.environ.get("HOST_MODE", "docker")
input_price_per_m = 0.27
output_price_per_m = 1.10

dataset = Path(os.environ.get("DATASET_DIR", "/repo/third_party/ProjectTest/dataset/Python"))
out_dir = (
    Path(os.environ["OUT_DIR"])
    if os.environ.get("OUT_DIR")
    else (Path("/repo") / os.environ["REL_GEN"])
)
out_dir.mkdir(parents=True, exist_ok=True)
out_log_path = out_dir / f"coverup_{proj}.log"
usage_path = out_dir / "coverup_usage.json"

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

tracker = {
    "project": proj,
    "model": model,
    "temperature": float(temperature),
    "coverup_concurrency": int(coverup_concurrency),
    "coverup_min_interval_s": coverup_min_interval_s,
    "host_mode": host_mode,
    "n_calls": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
    "cost_usd": 0.0,
    "elapsed_s": 0.0,
    "test_files_generated": 0,
    "api_errors": 0,
    "rate_limit_hits": 0,
    "rate_limit_wait_s": 0.0,
    "quota_error": "",
    "status": "running",
}
orig_acreate = litellm.acreate
_FATAL_QUOTA_MARKERS = (
    "insufficient_quota",
    "credit balance",
    "billing",
    "http 401",
    "http 402",
    "cost_limit_exceeded",
    "authenticationerror",
    "invalid api key",
)
_RATE_LIMIT_MARKERS = (
    "429",
    "error 1015",
    "rate limit",
    "rate_limit",
    "ratelimiterror",
    "cloudflare",
)
_cooldown_until = 0.0
_last_dispatch = 0.0
_pace_lock = None

async def tracked_acreate(*args, **kwargs):
    global _cooldown_until, _last_dispatch, _pace_lock
    if _pace_lock is None:
        _pace_lock = asyncio.Lock()
    if tracker["cost_usd"] >= max_budget_usd:
        raise RuntimeError(
            f"Hard API budget cap reached (${tracker['cost_usd']:.4f} >= ${max_budget_usd:.4f})."
        )
    resp = None
    for attempt in range(4):
        while True:
            rem = _cooldown_until - time.monotonic()
            if rem <= 0:
                break
            await asyncio.sleep(min(5.0, max(0.2, rem)))
        if coverup_min_interval_s > 0:
            async with _pace_lock:
                gap = coverup_min_interval_s - (time.monotonic() - _last_dispatch)
                if gap > 0:
                    await asyncio.sleep(gap)
                _last_dispatch = time.monotonic()
        try:
            resp = await orig_acreate(*args, **kwargs)
            break
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}".lower()
            if any(m in msg for m in _FATAL_QUOTA_MARKERS):
                tracker["api_errors"] += 1
                tracker["quota_error"] = f"{type(exc).__name__}: {exc}"
                try:
                    usage_path.write_text(json.dumps(tracker, indent=2) + "\\n", encoding="utf-8")
                except OSError:
                    pass
                raise
            if any(m in msg for m in _RATE_LIMIT_MARKERS) and attempt < 3:
                wait_s = 35.0 * (2 ** min(attempt, 2))
                tracker["rate_limit_hits"] += 1
                tracker["rate_limit_wait_s"] = round(tracker["rate_limit_wait_s"] + wait_s, 1)
                _cooldown_until = max(_cooldown_until, time.monotonic() + wait_s)
                try:
                    usage_path.write_text(json.dumps(tracker, indent=2) + "\\n", encoding="utf-8")
                except OSError:
                    pass
                print(
                    f"[coverup] HTTP 429 / Cloudflare cooldown {wait_s:.0f}s "
                    f"on {proj} (attempt {attempt + 1}/4)",
                    flush=True,
                )
                await asyncio.sleep(wait_s)
                continue
            tracker["api_errors"] += 1
            try:
                usage_path.write_text(json.dumps(tracker, indent=2) + "\\n", encoding="utf-8")
            except OSError:
                pass
            raise
    usage = getattr(resp, "usage", None)
    pt = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
    ct = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
    call_cost = pt * (input_price_per_m / 1_000_000.0) + ct * (output_price_per_m / 1_000_000.0)
    tracker["n_calls"] += 1
    tracker["prompt_tokens"] += pt
    tracker["completion_tokens"] += ct
    tracker["total_tokens"] += pt + ct
    tracker["cost_usd"] = round(tracker["cost_usd"] + call_cost, 6)
    try:
        usage_path.write_text(json.dumps(tracker, indent=2) + "\\n", encoding="utf-8")
    except OSError:
        pass
    return resp

litellm.acreate = tracked_acreate

t0 = time.perf_counter()
with tempfile.TemporaryDirectory(prefix=f"pmr_coverup_{proj}_") as tmp:
    work = Path(tmp)
    work_pkg = work / proj
    work_tests = work / "tests"
    tmp_log = work / f"coverup_{proj}.log"
    shutil.copytree(dataset / proj, work_pkg)
    work_tests.mkdir(parents=True, exist_ok=True)
    (work_tests / "conftest.py").write_text(
        "import pathlib, sys\\n"
        "_cwd = pathlib.Path.cwd()\\n"
        "if str(_cwd) not in sys.path:\\n"
        "    sys.path.insert(0, str(_cwd))\\n"
        f"_sub = _cwd / {proj!r}\\n"
        "if _sub.is_dir() and str(_sub) not in sys.path:\\n"
        "    sys.path.append(str(_sub))\\n",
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
            "--max-attempts", "3",
            "--max-concurrency", coverup_concurrency,
            "--no-checkpoint",
            "--log-file", str(tmp_log),
        ]
        coverup.main()
        tracker["status"] = "ok"
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 0
        tracker["status"] = "ok" if code == 0 else f"exit_{code}"
    except Exception as exc:
        tracker["status"] = f"error: {type(exc).__name__}: {exc}"
        print(f"[coverup] ERROR on {proj}: {exc}", flush=True)
    finally:
        os.chdir(old_cwd)
        sys.argv = old_argv
        if tmp_log.is_file():
            try:
                shutil.copy2(tmp_log, out_log_path)
            except OSError:
                pass

    copied = 0
    for tf in sorted(work_tests.glob("test_*.py")):
        shutil.copy2(tf, out_dir / tf.name)
        copied += 1
    tracker["test_files_generated"] = copied

tracker["elapsed_s"] = round(time.perf_counter() - t0, 3)
usage_path.write_text(json.dumps(tracker, indent=2) + "\\n", encoding="utf-8")
print(
    f"[coverup] Done {proj}: status={tracker['status']} files={tracker['test_files_generated']} "
    f"calls={tracker['n_calls']} rl_hits={tracker['rate_limit_hits']} "
    f"api_err={tracker['api_errors']} cost=${tracker['cost_usd']:.4f} "
    f"time={tracker['elapsed_s']}s",
    flush=True,
)
"""
    run_env: dict[str, str] | None = None
    if coverup_local_python is not None:
        cmd = [str(coverup_local_python), "-"]
        run_env = {
            **os.environ,
            "ANTHROPIC_API_KEY": api_key,
            "ANTHROPIC_API_BASE": api_base,
            "PROJECT": project,
            "MODEL": model,
            "TEMPERATURE": temperature,
            "MAX_BUDGET_USD": f"{max_budget_usd:.6f}",
            "DATASET_DIR": str(DATASET_DIR.resolve()),
            "OUT_DIR": str(gen_dir.resolve()),
            "COVERUP_CONCURRENCY": str(coverup_concurrency),
            "COVERUP_MIN_INTERVAL_S": str(coverup_min_interval_s),
            "HOST_MODE": host_mode,
            "PYTHONUNBUFFERED": "1",
        }
    else:
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "-e",
            f"ANTHROPIC_API_KEY={api_key}",
            "-e",
            f"ANTHROPIC_API_BASE={api_base}",
            "-e",
            f"PROJECT={project}",
            "-e",
            f"MODEL={model}",
            "-e",
            f"TEMPERATURE={temperature}",
            "-e",
            f"MAX_BUDGET_USD={max_budget_usd:.6f}",
            "-e",
            f"REL_GEN={rel_gen}",
            "-e",
            f"COVERUP_CONCURRENCY={coverup_concurrency}",
            "-e",
            f"COVERUP_MIN_INTERVAL_S={coverup_min_interval_s}",
            "-e",
            f"HOST_MODE={host_mode}",
            "-v",
            f"{REPO_ROOT}:/repo",
            "-w",
            "/repo",
            image,
            "python",
            "-",
        ]

    t0_wall = time.perf_counter()
    timed_out = False
    try:
        subprocess.run(
            cmd,
            input=py_script,
            text=True,
            timeout=coverup_timeout_s,
            env=run_env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        timed_out = True
        print(
            f"[coverup] TIMEOUT on {project} after {coverup_timeout_s:.0f}s "
            f"(host_mode={host_mode})",
            flush=True,
        )
    wall_elapsed_s = round(time.perf_counter() - t0_wall, 2)

    usage_path = gen_dir / "coverup_usage.json"
    usage = json.loads(usage_path.read_text(encoding="utf-8")) if usage_path.is_file() else {}
    status = "timeout" if timed_out else str(usage.get("status", "unknown"))
    api_errors = int(usage.get("api_errors", 0) or 0)
    rate_limit_hits = int(usage.get("rate_limit_hits", 0) or 0)
    rate_limit_wait_s = round(float(usage.get("rate_limit_wait_s", 0.0) or 0.0), 2)
    quota_err = str(usage.get("quota_error", "") or "")
    fatal_quota_markers = (
        "insufficient_quota",
        "credit balance",
        "billing",
        "http 401",
        "http 402",
        "cost_limit_exceeded",
    )
    if quota_err or any(m in status.lower() for m in fatal_quota_markers):
        raise LLMQuotaOrRateLimitError(
            f"CoverUp LLM quota/auth error on {project}: {quota_err or status}"
        )

    incomplete = bool(timed_out or status != "ok")
    timing_contaminated = bool(api_errors > 0 or rate_limit_hits >= 5)
    elapsed_s = float(usage.get("elapsed_s", 0.0)) or wall_elapsed_s
    gen_meta: dict[str, Any] = {
        "project": project,
        "method": "coverup",
        "seed": seed,
        "symbols_total": 0,
        "symbols_passed": 0,
        "eq_filtered": 0,
        "slm_calls": 0,
        "llm_calls": int(usage.get("n_calls", 0)),
        "escalations": 0,
        "cost_usd": round(float(usage.get("cost_usd", 0.0)), 6),
        "elapsed_s": round(elapsed_s, 2),
        "net_elapsed_s": round(max(0.0, elapsed_s - rate_limit_wait_s), 2),
        "status": status,
        "incomplete": incomplete,
        "api_errors": api_errors,
        "rate_limit_hits": rate_limit_hits,
        "rate_limit_wait_s": rate_limit_wait_s,
        "network_retries": api_errors,
        "timing_contaminated": timing_contaminated,
        "temperature": float(temperature),
        "coverup_concurrency": int(coverup_concurrency),
        "coverup_min_interval_s": coverup_min_interval_s,
        "host_mode": host_mode,
    }
    meta_filename = (
        "gen_metrics_incomplete.json" if (exclude_errors and incomplete) else "gen_metrics.json"
    )
    (run_dir / meta_filename).write_text(
        json.dumps(gen_meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return gen_meta


def _prepare_tmp_project_copy(project: str, tmp_work: Path) -> None:
    """Copy a pristine benchmark project into ``tmp_work`` with bare-import shim if needed."""
    src_dir = DATASET_DIR / project
    dst_dir = tmp_work / project
    shutil.copytree(src_dir, dst_dir)

    if project in BARE_IMPORT_PROJECTS:
        shim = (
            "import pathlib as _pmr_pathlib, sys as _pmr_sys\n"
            "_pmr_pkg_dir = str(_pmr_pathlib.Path(__file__).resolve().parent)\n"
            "if _pmr_pkg_dir not in _pmr_sys.path:\n"
            "    _pmr_sys.path.append(_pmr_pkg_dir)\n"
        )
        init_file = dst_dir / "__init__.py"
        if init_file.is_file():
            existing = init_file.read_text(encoding="utf-8")
            init_file.write_text(f"{shim}\n{existing}", encoding="utf-8")
        else:
            init_file.write_text(shim, encoding="utf-8")
    else:
        (tmp_work / "conftest.py").write_text(
            "import pathlib, sys\n"
            "_cwd = pathlib.Path.cwd()\n"
            "if str(_cwd) not in sys.path:\n"
            "    sys.path.insert(0, str(_cwd))\n"
            f"_sub = _cwd / {project!r}\n"
            "if _sub.is_dir() and str(_sub) not in sys.path:\n"
            "    sys.path.append(str(_sub))\n",
            encoding="utf-8",
        )


_RETRY_NOTE_LOCK = threading.Lock()


def _append_retry_note(output_root: Path, entry: dict[str, Any]) -> None:
    """Thread-safely record an excluded failure to ``failed_runs.jsonl`` and ``retry_notes.md``."""
    output_root.mkdir(parents=True, exist_ok=True)
    ts = str(entry.get("timestamp") or datetime.now(UTC).isoformat())
    record = {"timestamp": ts, **entry}
    jsonl_path = output_root / "failed_runs.jsonl"
    md_path = output_root / "retry_notes.md"
    method = record.get("method", "?")
    seed = record.get("seed", "?")
    project = record.get("project", "?")
    stage = record.get("stage", "error")
    reason = str(record.get("reason", "")).replace("\n", " ").strip()
    failed_syms = record.get("failed_symbols") or []
    sym_part = f" | symbols={failed_syms}" if failed_syms else ""
    bullet = f"- `{ts}` **{method}/seed_{seed}/{project}** (`{stage}`){sym_part}: {reason}\n"
    with _RETRY_NOTE_LOCK:
        with jsonl_path.open("a", encoding="utf-8") as jf:
            jf.write(json.dumps(record, ensure_ascii=False) + "\n")
        if not md_path.exists():
            md_path.write_text("# Retry Notes (Excluded Errors)\n\n", encoding="utf-8")
        with md_path.open("a", encoding="utf-8") as mf:
            mf.write(bullet)


def _run_pymutroute_project(
    *,
    method: str,
    project: str,
    seed: int,
    run_dir: Path,
    max_budget_usd: float,
    max_consecutive_slm_errors: int,
    max_children: int | None = None,
    symbol_jobs: int | None = None,
    slm_concurrency: int | None = None,
    llm_concurrency: int | None = None,
    exclude_errors: bool = False,
    retry_log_root: Path | None = None,
    config_name: str | None = None,
    routing_overrides: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Run PyMutRoute (v1 or v2 configs) with per-symbol checkpointing and v0.2.0 parity."""
    from dataclasses import replace as dc_replace

    from pymutroute.agent.loop import TestGenAgent, _safe_test_filename
    from pymutroute.config import load_config
    from pymutroute.logging_utils import LLMCallLogger
    from pymutroute.models.openai_compat import ModelClientError, OpenAICompatClient
    from pymutroute.mutation.engine import MutmutEngine
    from pymutroute.mutation.stage2_slm import CachedEquivalenceFilter, build_equivalence_filter
    from pymutroute.pipeline import (
        _filter_package_symbols,
        _sanitized_config_dict,
        _SemaphoreModelClientProxy,
    )
    from pymutroute.router.policies import build_router
    from pymutroute.router.predictive import PredictiveRouterPolicy, precompute_symbol_features
    from pymutroute.runner.pytest_runner import PytestSandboxRunner
    from pymutroute.slicer.ast_slicer import build_slicer
    from pymutroute.types import Symbol, Tier

    cfg_stem = config_name or method
    cfg_path = CONFIGS_DIR / f"{cfg_stem}.yaml"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Config not found: {cfg_path}")

    config = load_config(cfg_path)
    effective_budget = 0.0 if config.routing.mode == "slm_only" else max_budget_usd
    effective_max_children = (
        max_children if max_children is not None else config.mutation.max_children
    )
    effective_symbol_jobs = symbol_jobs if symbol_jobs is not None else config.execution.max_workers
    effective_slm_conc = (
        slm_concurrency if slm_concurrency is not None else config.execution.slm_concurrency
    )
    effective_llm_conc = (
        llm_concurrency if llm_concurrency is not None else config.execution.llm_concurrency
    )
    routing_cfg = (
        config.routing.model_copy(update=routing_overrides) if routing_overrides else config.routing
    )
    config = config.model_copy(
        update={
            "models": config.models.model_copy(
                update={
                    "slm": config.models.slm.model_copy(update={"seed": seed}),
                    "llm": config.models.llm.model_copy(update={"seed": seed}),
                }
            ),
            "routing": routing_cfg,
            "budget": config.budget.model_copy(update={"max_cost_usd": effective_budget}),
            "mutation": config.mutation.model_copy(update={"max_children": effective_max_children}),
            "execution": config.execution.model_copy(
                update={
                    "max_workers": effective_symbol_jobs,
                    "slm_concurrency": effective_slm_conc,
                    "llm_concurrency": effective_llm_conc,
                }
            ),
        }
    )

    run_dir.mkdir(parents=True, exist_ok=True)
    gen_dir = run_dir / "generated_tests"
    gen_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = run_dir / "checkpoint.jsonl"
    wall_path = run_dir / ".wall_clock.json"

    sanitized_cfg = _sanitized_config_dict(config)
    (run_dir / "config.yaml").write_text(
        yaml.safe_dump(sanitized_cfg, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    done_records: list[dict[str, Any]] = []
    done_keys: set[str] = set()
    if ckpt_path.is_file():
        for line in ckpt_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                loaded_rec = json.loads(line)
                done_records.append(loaded_rec)
                done_keys.add(f"{loaded_rec['module']}.{loaded_rec['symbol']}")

    if wall_path.is_file():
        try:
            prior_wall_s = float(
                json.loads(wall_path.read_text(encoding="utf-8")).get("wall_elapsed_s", 0.0)
            )
        except (ValueError, OSError, json.JSONDecodeError):
            prior_wall_s = 0.0
    elif done_records:
        prior_wall_s = sum(float(r.get("elapsed_s", 0.0)) for r in done_records) / max(
            1, effective_symbol_jobs
        )
    else:
        prior_wall_s = 0.0

    cumulative_cost = sum(float(r.get("total_cost_usd", 0.0)) for r in done_records)
    call_logger = LLMCallLogger(run_id=run_dir.name, results_dir=run_dir.parent)

    slm_cfg = config.models.slm
    llm_cfg = config.models.llm
    uses_slm = config.routing.mode in {"slm_only", "cascaded", "predictive"}
    consecutive_slm_errors = 0
    newly_processed = 0
    sym_lock = threading.Lock()
    stop_sym_event = threading.Event()
    sym_fatal: list[BaseException] = []
    errored_symbols: list[dict[str, Any]] = []
    run_wall_s = 0.0
    proj_t0 = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix=f"pmr_p41_{method}_{project}_") as tmp_str:
        tmp_work = Path(tmp_str).resolve()
        _prepare_tmp_project_copy(project, tmp_work)

        slicer = build_slicer(tmp_work, config.slicing)
        discovered = slicer.discover_symbols(tmp_work)
        target_symbols = _filter_package_symbols(discovered, project)
        contexts_by_key: dict[str, Any] = {}
        slice_times: dict[str, float] = {}
        for sym in target_symbols:
            sym_key = f"{sym.module}.{sym.qualname}"
            if sym_key in done_keys:
                slice_times[sym_key] = 0.0
                continue
            t_slice = time.perf_counter()
            contexts_by_key[sym_key] = slicer.slice(
                sym, max_tokens=config.slicing.max_context_tokens
            )
            slice_times[sym_key] = round(time.perf_counter() - t_slice, 6)

        print(
            f"[p4.1][{method}] {project} (seed={seed}): "
            f"symbols={len(target_symbols)} resumed={len(done_records)} "
            f"cum_cost=${cumulative_cost:.5f} cap=${effective_budget:.2f} "
            f"sym_jobs={effective_symbol_jobs} slm/llm_conc={effective_slm_conc}/"
            f"{effective_llm_conc} max_children={effective_max_children} "
            f"exclude_errors={exclude_errors}",
            flush=True,
        )

        raw_slm = OpenAICompatClient(
            base_url=slm_cfg.base_url,
            model_id=slm_cfg.model,
            tier=Tier.SLM,
            api_key=slm_cfg.api_key,
            timeout_s=slm_cfg.timeout_s,
            max_retries=slm_cfg.max_retries,
            call_logger=call_logger,
        )
        raw_llm = OpenAICompatClient(
            base_url=llm_cfg.base_url,
            model_id=llm_cfg.model,
            tier=Tier.LLM,
            api_key=llm_cfg.api_key,
            timeout_s=llm_cfg.timeout_s,
            max_retries=llm_cfg.max_retries,
            call_logger=call_logger,
        )
        try:
            eff_slm: Any = (
                _SemaphoreModelClientProxy(
                    raw_slm, threading.Semaphore(config.execution.slm_concurrency)
                )
                if effective_symbol_jobs > 1
                else raw_slm
            )
            eff_llm: Any = (
                _SemaphoreModelClientProxy(
                    raw_llm, threading.Semaphore(config.execution.llm_concurrency)
                )
                if effective_symbol_jobs > 1
                else raw_llm
            )
            router = build_router(config.routing, config.budget)
            if isinstance(router, PredictiveRouterPolicy) and contexts_by_key:
                pending_syms = [
                    s for s in target_symbols if f"{s.module}.{s.qualname}" in contexts_by_key
                ]
                router = dc_replace(
                    router,
                    symbol_features=precompute_symbol_features(pending_syms, contexts_by_key),
                    allow_disk_fallback=False,
                )
            eq_filter = build_equivalence_filter(
                config.eq_filter, slm_client=eff_slm, seed=slm_cfg.seed
            )
            if config.execution.enable_cache:
                eq_filter = CachedEquivalenceFilter(eq_filter)
            runner = PytestSandboxRunner(python_executable=config.runner.python_executable)
            mut_engine = MutmutEngine(
                python_executable=config.runner.python_executable,
                max_children=effective_max_children,
            )
            agent = TestGenAgent(
                slm_client=eff_slm,
                llm_client=eff_llm,
                router=router,
                runner=runner,
                eq_filter=eq_filter,
                config=config,
                mutation_engine=mut_engine,
            )

            def _note_symbol_error(
                symbol: Symbol,
                reason: str,
                *,
                cost_usd: float = 0.0,
                elapsed_s: float = 0.0,
            ) -> None:
                nonlocal cumulative_cost
                ts = datetime.now(UTC).isoformat()
                sym_key = f"{symbol.module}.{symbol.qualname}"
                err_rec: dict[str, Any] = {
                    "timestamp": ts,
                    "method": method,
                    "seed": seed,
                    "project": project,
                    "stage": "symbol",
                    "symbol": sym_key,
                    "reason": reason,
                    "partial_cost_usd": round(cost_usd, 10),
                    "elapsed_s": round(elapsed_s, 4),
                }
                with sym_lock:
                    cumulative_cost += cost_usd
                    errored_symbols.append(err_rec)
                    with (run_dir / "failed_symbols.jsonl").open("a", encoding="utf-8") as ef:
                        ef.write(json.dumps(err_rec, ensure_ascii=False) + "\n")
                if retry_log_root is not None:
                    with _RETRY_NOTE_LOCK:
                        retry_log_root.mkdir(parents=True, exist_ok=True)
                        with (retry_log_root / "failed_runs.jsonl").open(
                            "a", encoding="utf-8"
                        ) as rf:
                            rf.write(json.dumps(err_rec, ensure_ascii=False) + "\n")
                print(
                    f"[p4.1][{method}][EXCLUDED-ERROR] {sym_key}: {reason[:200]}",
                    flush=True,
                )

            def _run_symbol(symbol: Symbol) -> None:
                nonlocal consecutive_slm_errors, cumulative_cost, newly_processed
                if stop_sym_event.is_set():
                    return
                sym_key = f"{symbol.module}.{symbol.qualname}"
                with sym_lock:
                    if sym_key in done_keys:
                        return
                    if effective_budget > 0.0 and cumulative_cost >= effective_budget:
                        print(
                            f"[p4.1][{method}] Project budget cap reached for {project} "
                            f"(${cumulative_cost:.5f} >= ${effective_budget:.5f}); stopping.",
                            flush=True,
                        )
                        stop_sym_event.set()
                        return
                    init_cost = cumulative_cost

                context = contexts_by_key[sym_key]
                slice_dt = slice_times.get(sym_key, 0.0)
                t_sym = time.perf_counter()
                try:
                    res = agent.run(
                        symbol,
                        context,
                        project_dir=tmp_work,
                        source_pkg=project,
                        initial_cost_usd=init_cost,
                    )
                    err_reasons = [
                        r for r in res.escalation_reasons if r.startswith("model_client_error:")
                    ]
                    if exclude_errors and err_reasons:
                        err_text = "; ".join(err_reasons)
                        probe_exc = ModelClientError(err_text)
                        if _is_llm_quota_or_rate_limit(probe_exc):
                            _note_symbol_error(
                                symbol,
                                err_text,
                                cost_usd=res.total_cost_usd,
                                elapsed_s=res.elapsed_s,
                            )
                            err = LLMQuotaOrRateLimitError(
                                f"LLM API quota/rate-limit error on {sym_key}: {err_text}"
                            )
                            with sym_lock:
                                sym_fatal.append(err)
                            stop_sym_event.set()
                            raise err from probe_exc
                        if uses_slm and _is_slm_tunnel_error(probe_exc):
                            _note_symbol_error(
                                symbol,
                                err_text,
                                cost_usd=res.total_cost_usd,
                                elapsed_s=res.elapsed_s,
                            )
                            with sym_lock:
                                consecutive_slm_errors += 1
                                err_cnt = consecutive_slm_errors
                            print(
                                f"[p4.1][{method}] SLM transport error "
                                f"({err_cnt}/{max_consecutive_slm_errors}) on {sym_key}: "
                                f"{err_text}",
                                flush=True,
                            )
                            if err_cnt >= max_consecutive_slm_errors:
                                tun_err = SLMTunnelDownError(
                                    f"SLM tunnel unreachable after {err_cnt} "
                                    f"consecutive errors (last symbol: {sym_key}): {err_text}"
                                )
                                with sym_lock:
                                    sym_fatal.append(tun_err)
                                stop_sym_event.set()
                                raise tun_err from probe_exc
                            return
                        _note_symbol_error(
                            symbol,
                            err_text,
                            cost_usd=res.total_cost_usd,
                            elapsed_s=res.elapsed_s,
                        )
                        return
                    with sym_lock:
                        consecutive_slm_errors = 0
                    if res.best_test_code:
                        (gen_dir / _safe_test_filename(symbol)).write_text(
                            res.best_test_code, encoding="utf-8"
                        )
                    t = res.timing
                    rec: dict[str, Any] = {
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
                        "timing_slice_s": round(slice_dt, 6),
                        "timing_phase_a_slm_s": round(t.phase_a_slm_s, 6),
                        "timing_phase_a_llm_s": round(t.phase_a_llm_s, 6),
                        "timing_phase_a_pytest_s": round(t.phase_a_pytest_s, 6),
                        "timing_mutmut_init_s": round(t.mutmut_init_s, 6),
                        "timing_mutmut_exec_s": round(t.mutmut_exec_s, 6),
                        "timing_mutmut_show_s": round(t.mutmut_show_s, 6),
                        "timing_c2_filter_s": round(t.c2_filter_s, 6),
                        "timing_phase_b_slm_s": round(t.phase_b_slm_s, 6),
                        "timing_phase_b_llm_s": round(t.phase_b_llm_s, 6),
                        "timing_phase_b_pytest_s": round(t.phase_b_pytest_s, 6),
                    }
                except ModelClientError as exc:
                    if _is_llm_quota_or_rate_limit(exc):
                        if exclude_errors:
                            _note_symbol_error(
                                symbol,
                                f"{type(exc).__name__}: {exc}",
                                elapsed_s=time.perf_counter() - t_sym,
                            )
                        err = LLMQuotaOrRateLimitError(
                            f"LLM API quota/rate-limit error on {sym_key}: {exc}"
                        )
                        with sym_lock:
                            sym_fatal.append(err)
                        stop_sym_event.set()
                        raise err from exc
                    if uses_slm and _is_slm_tunnel_error(exc):
                        if exclude_errors:
                            _note_symbol_error(
                                symbol,
                                f"{type(exc).__name__}: {exc}",
                                elapsed_s=time.perf_counter() - t_sym,
                            )
                        with sym_lock:
                            consecutive_slm_errors += 1
                            err_cnt = consecutive_slm_errors
                        print(
                            f"[p4.1][{method}] SLM transport error "
                            f"({err_cnt}/{max_consecutive_slm_errors}) on {sym_key}: {exc}",
                            flush=True,
                        )
                        if err_cnt >= max_consecutive_slm_errors:
                            tun_err = SLMTunnelDownError(
                                f"SLM tunnel unreachable after {err_cnt} "
                                f"consecutive errors (last symbol: {sym_key}): {exc}"
                            )
                            with sym_lock:
                                sym_fatal.append(tun_err)
                            stop_sym_event.set()
                            raise tun_err from exc
                        return
                    sym_elapsed = round(time.perf_counter() - t_sym, 4)
                    if exclude_errors:
                        _note_symbol_error(
                            symbol, f"{type(exc).__name__}: {exc}", elapsed_s=sym_elapsed
                        )
                        return
                    print(f"[p4.1][{method}] ModelClientError on {sym_key}: {exc}", flush=True)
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
                        "timing_slice_s": round(slice_dt, 6),
                        "timing_phase_a_slm_s": 0.0,
                        "timing_phase_a_llm_s": 0.0,
                        "timing_phase_a_pytest_s": 0.0,
                        "timing_mutmut_init_s": 0.0,
                        "timing_mutmut_exec_s": 0.0,
                        "timing_mutmut_show_s": 0.0,
                        "timing_c2_filter_s": 0.0,
                        "timing_phase_b_slm_s": 0.0,
                        "timing_phase_b_llm_s": 0.0,
                        "timing_phase_b_pytest_s": 0.0,
                    }
                except Exception as exc:
                    sym_elapsed = round(time.perf_counter() - t_sym, 4)
                    if exclude_errors:
                        _note_symbol_error(
                            symbol, f"{type(exc).__name__}: {exc}", elapsed_s=sym_elapsed
                        )
                        return
                    print(
                        f"[p4.1][{method}] ERROR on {sym_key}: {type(exc).__name__}: {exc}",
                        flush=True,
                    )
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
                        "timing_slice_s": round(slice_dt, 6),
                        "timing_phase_a_slm_s": 0.0,
                        "timing_phase_a_llm_s": 0.0,
                        "timing_phase_a_pytest_s": 0.0,
                        "timing_mutmut_init_s": 0.0,
                        "timing_mutmut_exec_s": 0.0,
                        "timing_mutmut_show_s": 0.0,
                        "timing_c2_filter_s": 0.0,
                        "timing_phase_b_slm_s": 0.0,
                        "timing_phase_b_llm_s": 0.0,
                        "timing_phase_b_pytest_s": 0.0,
                    }

                with sym_lock:
                    cumulative_cost += float(rec.get("total_cost_usd", 0.0))
                    done_records.append(rec)
                    done_keys.add(sym_key)
                    newly_processed += 1
                    with ckpt_path.open("a", encoding="utf-8") as cf:
                        cf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    cnt_done = len(done_records)
                    cur_cum = cumulative_cost
                print(
                    f"[p4.1][{method}] ({cnt_done}/{len(target_symbols)}) {sym_key}: "
                    f"pass={rec['passed']} eq={rec['filtered_equivalent_mutants']} "
                    f"slm/llm={rec['slm_calls']}/{rec['llm_calls']} esc={rec['escalations']} "
                    f"cost=${rec['total_cost_usd']:.5f} cum=${cur_cum:.5f} "
                    f"({rec['elapsed_s']:.1f}s)",
                    flush=True,
                )

            pending = [
                sym for sym in target_symbols if f"{sym.module}.{sym.qualname}" not in done_keys
            ]
            if effective_symbol_jobs <= 1:
                for symbol in pending:
                    if stop_sym_event.is_set():
                        break
                    _run_symbol(symbol)
            else:
                with ThreadPoolExecutor(max_workers=effective_symbol_jobs) as sym_pool:
                    sym_futs = [sym_pool.submit(_run_symbol, sym) for sym in pending]
                    for fut in as_completed(sym_futs):
                        exc = fut.exception()
                        if exc is not None and not isinstance(
                            exc, (SLMTunnelDownError, LLMQuotaOrRateLimitError)
                        ):
                            stop_sym_event.set()
                            raise exc
                if sym_fatal:
                    raise sym_fatal[0]
        finally:
            run_wall_s = time.perf_counter() - proj_t0
            if newly_processed > 0:
                wall_path.write_text(
                    json.dumps(
                        {
                            "wall_elapsed_s": round(prior_wall_s + run_wall_s, 4),
                            "symbol_jobs": effective_symbol_jobs,
                        },
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
            slm_retry_fn = getattr(raw_slm, "retry_stats", None)
            llm_retry_fn = getattr(raw_llm, "retry_stats", None)
            slm_retry = (
                slm_retry_fn()
                if callable(slm_retry_fn)
                else {"retries": 0, "overhead_s": 0.0, "events": []}
            )
            llm_retry = (
                llm_retry_fn()
                if callable(llm_retry_fn)
                else {"retries": 0, "overhead_s": 0.0, "events": []}
            )
            raw_slm.close()
            raw_llm.close()

    if not call_logger.log_path.exists():
        call_logger.log_path.write_text("", encoding="utf-8")
    usage = call_logger.summarize()

    sym_order = {f"{s.module}.{s.qualname}": i for i, s in enumerate(target_symbols)}
    ordered_records = sorted(
        done_records,
        key=lambda r: sym_order.get(f"{r['module']}.{r['symbol']}", len(sym_order)),
    )

    cpu_sum_elapsed_s = round(sum(float(r["elapsed_s"]) for r in ordered_records), 2)
    if newly_processed == len(ordered_records) and ordered_records:
        elapsed_s = round(run_wall_s, 2)
    elif prior_wall_s > 0.0 or newly_processed > 0:
        elapsed_s = round(prior_wall_s + run_wall_s, 2)
    else:
        elapsed_s = cpu_sum_elapsed_s

    total_retries = int(slm_retry["retries"]) + int(llm_retry["retries"])
    retry_overhead_s = round(float(slm_retry["overhead_s"]) + float(llm_retry["overhead_s"]), 4)
    network_retries = {
        "slm_retries": int(slm_retry["retries"]),
        "llm_retries": int(llm_retry["retries"]),
        "total_retries": total_retries,
        "retry_overhead_s": retry_overhead_s,
    }
    timing_contaminated = total_retries > 0

    if exclude_errors and (errored_symbols or len(ordered_records) < len(target_symbols)):
        return {
            "project": project,
            "method": method,
            "seed": seed,
            "incomplete": True,
            "failed_symbols": errored_symbols,
            "symbols_total": len(target_symbols),
            "symbols_processed": len(ordered_records),
            "cost_usd": round(cumulative_cost, 6),
            "elapsed_s": elapsed_s,
            "symbol_jobs": effective_symbol_jobs,
            "network_retries": network_retries,
            "timing_contaminated": timing_contaminated,
        }

    fieldnames = [
        "symbol",
        "module",
        "file_path",
        "passed",
        "line_coverage_pct",
        "branch_coverage_pct",
        "total_mutants",
        "killed_mutants",
        "filtered_equivalent_mutants",
        "surviving_mutants",
        "slm_calls",
        "llm_calls",
        "escalations",
        "escalation_reasons",
        "total_cost_usd",
        "total_tokens",
        "elapsed_s",
        "timing_slice_s",
        "timing_phase_a_slm_s",
        "timing_phase_a_llm_s",
        "timing_phase_a_pytest_s",
        "timing_mutmut_init_s",
        "timing_mutmut_exec_s",
        "timing_mutmut_show_s",
        "timing_c2_filter_s",
        "timing_phase_b_slm_s",
        "timing_phase_b_llm_s",
        "timing_phase_b_pytest_s",
    ]
    with (run_dir / "per_symbol.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, restval=0.0, lineterminator="\n")
        writer.writeheader()
        writer.writerows(ordered_records)

    symbols_total = len(target_symbols)
    symbols_passed = sum(1 for r in ordered_records if r["passed"])
    eq_filtered = sum(int(r["filtered_equivalent_mutants"]) for r in ordered_records)
    slm_calls = sum(int(r["slm_calls"]) for r in ordered_records)
    llm_calls = sum(int(r["llm_calls"]) for r in ordered_records)
    escalations = sum(int(r["escalations"]) for r in ordered_records)
    total_cost_usd = round(sum(float(r["total_cost_usd"]) for r in ordered_records), 6)

    timing_summary: dict[str, float] = {
        "slice_s": round(sum(float(r.get("timing_slice_s", 0.0)) for r in ordered_records), 6),
        "phase_a_slm_s": round(
            sum(float(r.get("timing_phase_a_slm_s", 0.0)) for r in ordered_records), 6
        ),
        "phase_a_llm_s": round(
            sum(float(r.get("timing_phase_a_llm_s", 0.0)) for r in ordered_records), 6
        ),
        "phase_a_pytest_s": round(
            sum(float(r.get("timing_phase_a_pytest_s", 0.0)) for r in ordered_records), 6
        ),
        "mutmut_init_s": round(
            sum(float(r.get("timing_mutmut_init_s", 0.0)) for r in ordered_records), 6
        ),
        "mutmut_exec_s": round(
            sum(float(r.get("timing_mutmut_exec_s", 0.0)) for r in ordered_records), 6
        ),
        "mutmut_show_s": round(
            sum(float(r.get("timing_mutmut_show_s", 0.0)) for r in ordered_records), 6
        ),
        "c2_filter_s": round(
            sum(float(r.get("timing_c2_filter_s", 0.0)) for r in ordered_records), 6
        ),
        "phase_b_slm_s": round(
            sum(float(r.get("timing_phase_b_slm_s", 0.0)) for r in ordered_records), 6
        ),
        "phase_b_llm_s": round(
            sum(float(r.get("timing_phase_b_llm_s", 0.0)) for r in ordered_records), 6
        ),
        "phase_b_pytest_s": round(
            sum(float(r.get("timing_phase_b_pytest_s", 0.0)) for r in ordered_records), 6
        ),
        "wall_total_s": elapsed_s,
    }

    gen_meta: dict[str, Any] = {
        "project": project,
        "method": method,
        "seed": seed,
        "symbols_total": symbols_total,
        "symbols_processed": len(ordered_records),
        "symbols_passed": symbols_passed,
        "eq_filtered": eq_filtered,
        "slm_calls": slm_calls,
        "llm_calls": llm_calls,
        "escalations": escalations,
        "cost_usd": total_cost_usd,
        "elapsed_s": elapsed_s,
        "cpu_sum_elapsed_s": cpu_sum_elapsed_s,
        "symbol_jobs": effective_symbol_jobs,
        "network_retries": network_retries,
        "timing_contaminated": timing_contaminated,
        "timing": timing_summary,
        "llm_usage": asdict(usage),
    }
    (run_dir / "gen_metrics.json").write_text(
        json.dumps(gen_meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if exclude_errors and timing_contaminated and retry_log_root is not None:
        _append_retry_note(
            retry_log_root,
            {
                "method": method,
                "seed": seed,
                "project": project,
                "stage": "timing_retry_affected",
                "reason": (
                    f"slm_retries={slm_retry['retries']}, "
                    f"llm_retries={llm_retry['retries']}, "
                    f"retry_overhead_s={retry_overhead_s:.2f}s "
                    f"(measured_elapsed_s={elapsed_s:.2f}s)"
                ),
                "partial_cost_usd": total_cost_usd,
            },
        )
    return gen_meta


def _write_summary_csv(
    *,
    output_root: Path,
    summary_csv: Path,
    projects: list[str],
    methods: list[str],
    seeds: list[int],
) -> list[dict[str, Any]]:
    """Aggregate all completed ``eval_metrics.json`` files into ``summary_csv``."""
    rows: list[dict[str, Any]] = []
    for seed in seeds:
        for method in methods:
            for project in projects:
                eval_path = output_root / method / f"seed_{seed}" / project / "eval_metrics.json"
                if not _is_valid_eval_metrics(eval_path):
                    continue
                data = json.loads(eval_path.read_text(encoding="utf-8"))
                row = {col: data.get(col, 0) for col in SUMMARY_CSV_COLUMNS}
                rows.append(row)

    summary_csv.parent.mkdir(parents=True, exist_ok=True)
    with summary_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=SUMMARY_CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return rows


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Resumable RQ1 experiment runner (P4.1).")
    parser.add_argument(
        "--projects",
        nargs="+",
        default=list(DEFAULT_PROJECTS),
        help="MultiFileTest project names to benchmark.",
    )
    parser.add_argument(
        "--methods",
        nargs="+",
        choices=VALID_METHODS,
        default=list(DEFAULT_RQ1_METHODS),
        help="Methods to run.",
    )
    parser.add_argument(
        "--seeds",
        nargs="+",
        type=int,
        default=[42],
        help="Random seeds (e.g., 42 43 44).",
    )
    parser.add_argument(
        "--max-budget-per-project",
        type=float,
        default=0.15,
        help="Hard USD budget cap per paid (method, seed, project) run.",
    )
    parser.add_argument(
        "--total-budget-cap",
        type=float,
        default=2.00,
        help="Hard cumulative USD cap for newly spent API calls in this invocation.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        default=False,
        help="Skip (method, seed, project) combinations that already have valid eval_metrics.json.",
    )
    parser.add_argument(
        "--no-reuse-pilot",
        action="store_true",
        default=False,
        help="Do not reuse P1.5/P1.6 pilot results for pynguin/coverup on seed 42.",
    )
    parser.add_argument(
        "--gen-only",
        action="store_true",
        default=False,
        help="Only run test generation and write gen_metrics.json; skip Docker evaluation.",
    )
    parser.add_argument(
        "--pynguin-time-limit",
        type=int,
        default=30,
        help="Per-module search time limit in seconds for Pynguin.",
    )
    parser.add_argument(
        "--max-children",
        type=int,
        default=None,
        help=(
            "Parallel mutmut workers; defaults to config.mutation.max_children (2 for Docker eval)."
        ),
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=1,
        help="Number of (seed, method, project) combinations to run concurrently.",
    )
    parser.add_argument(
        "--symbol-jobs",
        type=int,
        default=None,
        help="Concurrent symbols per project; defaults to config.execution.max_workers.",
    )
    parser.add_argument(
        "--slm-concurrency",
        type=int,
        default=None,
        help="Max concurrent SLM requests; defaults to config.execution.slm_concurrency.",
    )
    parser.add_argument(
        "--llm-concurrency",
        type=int,
        default=None,
        help="Max concurrent LLM requests; defaults to config.execution.llm_concurrency.",
    )
    parser.add_argument(
        "--exclude-errors",
        action="store_true",
        default=False,
        help=(
            "Do not record errored symbols/projects into results; note them in "
            "retry_notes.md and failed_runs.jsonl for later retry."
        ),
    )
    parser.add_argument(
        "--coverup-concurrency",
        type=int,
        default=4,
        help="CoverUp --max-concurrency setting.",
    )
    parser.add_argument(
        "--coverup-local-python",
        type=Path,
        default=None,
        help=(
            "Optional Python executable in an isolated local venv with coverup==0.6.3 installed "
            "(runs CoverUp natively without Docker, e.g., on Google Colab L4)."
        ),
    )
    parser.add_argument(
        "--coverup-temperature",
        type=float,
        default=None,
        help="Override CoverUp --model-temperature (default: 0 for seed 42, 0.2 otherwise).",
    )
    parser.add_argument(
        "--coverup-timeout",
        type=float,
        default=None,
        help="Optional per-project wall-clock timeout in seconds for CoverUp.",
    )
    parser.add_argument(
        "--coverup-min-interval",
        type=float,
        default=0.75,
        help=(
            "Minimum seconds between CoverUp LLM request dispatches to avoid "
            "gateway HTTP 429 bursts (default: 0.75)."
        ),
    )
    parser.add_argument(
        "--max-consecutive-slm-errors",
        type=int,
        default=3,
        help="Abort cleanly if SLM endpoint fails consecutively this many times.",
    )
    parser.add_argument(
        "--image",
        default=DEFAULT_IMAGE,
        help="Docker image for isolated evaluation and Pynguin/CoverUp baselines.",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=REPO_ROOT / "results" / "p4_1",
        help="Root directory for per-(method, seed, project) artifacts.",
    )
    parser.add_argument(
        "--summary-csv",
        type=Path,
        default=REPO_ROOT / "results" / "summary" / "rq1_batch1.csv",
        help="Output CSV path aggregating completed runs.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Entry point for the resumable P4.1 RQ1 runner."""
    args = parse_args(argv)
    _load_dotenv_safe(REPO_ROOT / ".env")

    output_root: Path = args.output_root.resolve()
    summary_csv: Path = args.summary_csv.resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    spent_this_run = 0.0
    completed_count = 0
    combos = [
        (seed, method, project)
        for seed in args.seeds
        for method in args.methods
        for project in args.projects
    ]
    total_combos = len(combos)
    state_lock = threading.Lock()
    stop_event = threading.Event()
    fatal_exc: list[BaseException] = []

    print(
        f"[p4.1] Starting RQ1 runner: projects={args.projects} methods={args.methods} "
        f"seeds={args.seeds} resume={args.resume} jobs={args.jobs} "
        f"per_proj_cap=${args.max_budget_per_project:.2f} total_cap=${args.total_budget_cap:.2f}",
        flush=True,
    )

    def _run_one(seed: int, method: str, project: str) -> None:
        nonlocal spent_this_run, completed_count
        if stop_event.is_set():
            return

        run_dir = output_root / method / f"seed_{seed}" / project
        eval_metrics_path = run_dir / "eval_metrics.json"

        if args.resume and _is_valid_eval_metrics(eval_metrics_path):
            with state_lock:
                completed_count += 1
                cnt = completed_count
            print(
                f"[p4.1][skip] ({cnt}/{total_combos}) "
                f"{method}/seed_{seed}/{project} already has valid eval_metrics.json",
                flush=True,
            )
            return

        if (
            args.gen_only
            and args.resume
            and _is_valid_gen_metrics(run_dir / "gen_metrics.json", method)
        ):
            with state_lock:
                completed_count += 1
                cnt = completed_count
            print(
                f"[p4.1][skip-gen] ({cnt}/{total_combos}) "
                f"{method}/seed_{seed}/{project} already has valid gen_metrics.json",
                flush=True,
            )
            return

        if not args.no_reuse_pilot:
            reused = _try_reuse_pilot(
                method=method,
                seed=seed,
                project=project,
                run_dir=run_dir,
            )
            if reused is not None:
                with state_lock:
                    completed_count += 1
                    if not args.gen_only:
                        _write_summary_csv(
                            output_root=output_root,
                            summary_csv=summary_csv,
                            projects=args.projects,
                            methods=args.methods,
                            seeds=args.seeds,
                        )
                return

        is_paid = method not in {"pynguin", "slm_only"}
        with state_lock:
            remaining_total = max(0.0, args.total_budget_cap - spent_this_run)
            cur_spent = spent_this_run
        if is_paid and remaining_total <= 0.0:
            err = TotalBudgetExhaustedError(
                f"Total run budget cap reached (${cur_spent:.4f} >= "
                f"${args.total_budget_cap:.4f}) before {method}/seed_{seed}/{project}."
            )
            with state_lock:
                fatal_exc.append(err)
            stop_event.set()
            raise err

        per_proj_cap = min(args.max_budget_per_project, remaining_total) if is_paid else 0.0

        print("=" * 60, flush=True)
        print(
            f"[p4.1][run] {method}/seed_{seed}/{project} "
            f"(cap=${per_proj_cap:.2f}, spent_this_run=${cur_spent:.4f})",
            flush=True,
        )

        gen_metrics_path = run_dir / "gen_metrics.json"
        new_cost = 0.0
        try:
            if args.resume and gen_metrics_path.is_file():
                gen_meta = json.loads(gen_metrics_path.read_text(encoding="utf-8"))
                print(
                    f"[p4.1][resume] Reusing existing gen_metrics.json for "
                    f"{method}/seed_{seed}/{project}; running Docker eval only.",
                    flush=True,
                )
            elif method == "pynguin":
                gen_meta = _run_pynguin_project(
                    project=project,
                    seed=seed,
                    run_dir=run_dir,
                    image=args.image,
                    time_limit_s=args.pynguin_time_limit,
                )
            elif method == "coverup":
                gen_meta = _run_coverup_project(
                    project=project,
                    seed=seed,
                    run_dir=run_dir,
                    image=args.image,
                    max_budget_usd=per_proj_cap,
                    coverup_concurrency=args.coverup_concurrency,
                    coverup_local_python=args.coverup_local_python,
                    coverup_temperature=args.coverup_temperature,
                    coverup_timeout_s=args.coverup_timeout,
                    coverup_min_interval_s=args.coverup_min_interval,
                    exclude_errors=args.exclude_errors,
                )
                new_cost = float(gen_meta.get("cost_usd", 0.0))
            else:
                gen_meta = _run_pymutroute_project(
                    method=method,
                    project=project,
                    seed=seed,
                    run_dir=run_dir,
                    max_budget_usd=per_proj_cap,
                    max_consecutive_slm_errors=args.max_consecutive_slm_errors,
                    max_children=args.max_children,
                    symbol_jobs=args.symbol_jobs,
                    slm_concurrency=args.slm_concurrency,
                    llm_concurrency=args.llm_concurrency,
                    exclude_errors=args.exclude_errors,
                    retry_log_root=output_root,
                )
                new_cost = float(gen_meta.get("cost_usd", 0.0))
        except (SLMTunnelDownError, LLMQuotaOrRateLimitError) as exc:
            with state_lock:
                fatal_exc.append(exc)
            stop_event.set()
            raise

        if args.exclude_errors and gen_meta.get("incomplete"):
            failed_syms = [
                str(item.get("symbol", "?")) for item in gen_meta.get("failed_symbols", [])
            ]
            if method == "coverup":
                reason = (
                    f"coverup status={gen_meta.get('status')} "
                    f"api_errors={gen_meta.get('api_errors', 0)}"
                )
            else:
                reason = (
                    f"processed {gen_meta.get('symbols_processed', 0)}/"
                    f"{gen_meta.get('symbols_total', 0)} symbols cleanly"
                )
            with state_lock:
                spent_this_run += new_cost
            _append_retry_note(
                output_root,
                {
                    "method": method,
                    "seed": seed,
                    "project": project,
                    "stage": "project_incomplete",
                    "failed_symbols": failed_syms,
                    "reason": reason,
                    "partial_cost_usd": round(new_cost, 6),
                },
            )
            print(
                f"[p4.1][noted-incomplete] {method}/seed_{seed}/{project}: "
                f"{reason}; excluded from results (failed={failed_syms})",
                flush=True,
            )
            return

        if args.gen_only:
            with state_lock:
                spent_this_run += new_cost
                completed_count += 1
                cnt = completed_count
            print(
                f"[p4.1][gen-only] ({cnt}/{total_combos}) "
                f"{method}/seed_{seed}/{project}: "
                f"cost=${float(gen_meta.get('cost_usd', 0.0)):.4f}",
                flush=True,
            )
            return

        if args.exclude_errors and gen_meta.get("timing_contaminated"):
            with state_lock:
                spent_this_run += new_cost
            print(
                f"[p4.1][noted-timing-retry] {method}/seed_{seed}/{project}: "
                f"network_retries={gen_meta.get('network_retries')}; excluded from eval/CSV.",
                flush=True,
            )
            return

        collected_root = run_dir / "collected_tests"
        valid_n, skipped_n = _collect_valid_tests(
            run_dir / "generated_tests",
            collected_root / project,
        )
        print(
            f"[p4.1][collect] {method}/seed_{seed}/{project}: "
            f"{valid_n} valid test files (skipped {skipped_n})",
            flush=True,
        )

        if args.exclude_errors and valid_n == 0:
            with state_lock:
                spent_this_run += new_cost
            _append_retry_note(
                output_root,
                {
                    "method": method,
                    "seed": seed,
                    "project": project,
                    "stage": "eval_anomaly",
                    "reason": f"0 valid test files collected (skipped={skipped_n})",
                    "partial_cost_usd": round(new_cost, 6),
                },
            )
            print(
                f"[p4.1][noted-eval-anomaly] {method}/seed_{seed}/{project}: "
                "0 valid test files collected; excluded from results.",
                flush=True,
            )
            return

        try:
            eval_item = _run_docker_eval(
                project=project,
                collected_root=collected_root,
                eval_out=run_dir / "eval",
                image=args.image,
                max_children=args.max_children if args.max_children is not None else 2,
            )
        except Exception as exc:
            if not args.exclude_errors:
                raise
            with state_lock:
                spent_this_run += new_cost
            _append_retry_note(
                output_root,
                {
                    "method": method,
                    "seed": seed,
                    "project": project,
                    "stage": "docker_eval",
                    "reason": f"{type(exc).__name__}: {exc}",
                    "partial_cost_usd": round(new_cost, 6),
                },
            )
            print(
                f"[p4.1][noted-eval-error] {method}/seed_{seed}/{project}: "
                f"{type(exc).__name__}: {exc}; excluded from results.",
                flush=True,
            )
            return

        record = _build_eval_record(
            project=project,
            method=method,
            seed=seed,
            gen_meta=gen_meta,
            eval_item=eval_item,
        )
        not_checked = int(eval_item.get("mutmut_all_lines", {}).get("not_checked", 0) or 0)
        if args.exclude_errors and (
            record["line_cov_pct"] > 50.0 and record["mut_score_all_pct"] == 0.0 and not_checked > 0
        ):
            (run_dir / "eval_failed_note.json").write_text(
                json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            with state_lock:
                spent_this_run += new_cost
            _append_retry_note(
                output_root,
                {
                    "method": method,
                    "seed": seed,
                    "project": project,
                    "stage": "eval_anomaly",
                    "reason": (
                        f"mutmut not_checked={not_checked} with "
                        f"line_cov={record['line_cov_pct']:.2f}% and MS_all=0.0%"
                    ),
                    "partial_cost_usd": round(new_cost, 6),
                },
            )
            print(
                f"[p4.1][noted-eval-anomaly] {method}/seed_{seed}/{project}: "
                f"mutmut not_checked={not_checked}; excluded from results.",
                flush=True,
            )
            return

        eval_metrics_path.write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        with state_lock:
            spent_this_run += new_cost
            completed_count += 1
            cnt = completed_count
            _write_summary_csv(
                output_root=output_root,
                summary_csv=summary_csv,
                projects=args.projects,
                methods=args.methods,
                seeds=args.seeds,
            )
        print(
            f"[p4.1][done] ({cnt}/{total_combos}) "
            f"{method}/seed_{seed}/{project}: "
            f"pass={record['pass_rate_pct']:.2f}% line={record['line_cov_pct']:.2f}% "
            f"branch={record['branch_cov_pct']:.2f}% "
            f"MS_all={record['mut_score_all_pct']:.2f}% "
            f"MS_cov={record['mut_score_cov_pct']:.2f}% "
            f"eq={record['eq_filtered']} cost=${record['cost_usd']:.4f}",
            flush=True,
        )

    try:
        if args.jobs <= 1:
            for seed, method, project in combos:
                _run_one(seed, method, project)
        else:
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                futures = [
                    pool.submit(_run_one, seed, method, project) for seed, method, project in combos
                ]
                for fut in as_completed(futures):
                    exc = fut.exception()
                    if exc is not None and not isinstance(
                        exc,
                        (SLMTunnelDownError, LLMQuotaOrRateLimitError, TotalBudgetExhaustedError),
                    ):
                        stop_event.set()
                        raise exc
            if fatal_exc:
                raise fatal_exc[0]
    except SLMTunnelDownError as exc:
        print(f"[p4.1][SLM-TUNNEL-DOWN] {exc}", file=sys.stderr, flush=True)
        if not args.gen_only:
            _write_summary_csv(
                output_root=output_root,
                summary_csv=summary_csv,
                projects=args.projects,
                methods=args.methods,
                seeds=args.seeds,
            )
        return 3
    except LLMQuotaOrRateLimitError as exc:
        print(f"[p4.1][LLM-QUOTA-LIMIT] {exc}", file=sys.stderr, flush=True)
        if not args.gen_only:
            _write_summary_csv(
                output_root=output_root,
                summary_csv=summary_csv,
                projects=args.projects,
                methods=args.methods,
                seeds=args.seeds,
            )
        return 5
    except TotalBudgetExhaustedError as exc:
        print(f"[p4.1][BUDGET-CAP] {exc}", file=sys.stderr, flush=True)
        if not args.gen_only:
            _write_summary_csv(
                output_root=output_root,
                summary_csv=summary_csv,
                projects=args.projects,
                methods=args.methods,
                seeds=args.seeds,
            )
        return 4

    if args.gen_only:
        print(
            f"[p4.1] Completed gen-only {completed_count}/{total_combos} combinations. "
            f"New API spend: ${spent_this_run:.4f}.",
            flush=True,
        )
        return 0

    rows = _write_summary_csv(
        output_root=output_root,
        summary_csv=summary_csv,
        projects=args.projects,
        methods=args.methods,
        seeds=args.seeds,
    )
    print(
        f"[p4.1] Completed {len(rows)}/{total_combos} combinations. "
        f"New API spend: ${spent_this_run:.4f}. Summary CSV: {summary_csv}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
