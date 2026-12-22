"""Unit tests for experiments/scripts/run_p4_1.py v0.2.0 parity and wall-clock timing."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from unittest.mock import patch

from experiments.scripts import run_p4_1 as p41

from pymutroute.agent.loop import AgentResult
from pymutroute.mutation.stage2_slm import CachedEquivalenceFilter
from pymutroute.types import CoverageReport, Symbol, TimingBreakdown


def test_p41_valid_methods_and_cli_defaults() -> None:
    expected_v2 = {
        "pure_llm",
        "predictive",
        "v2_full",
        "v2_ablation_no_persistent",
        "v2_ablation_no_batch",
        "v2_ablation_no_early_stop",
        "v2_ablation_no_parallel",
        "v2_predictive_trizone",
    }
    assert expected_v2.issubset(set(p41.VALID_METHODS))
    parsed = p41.parse_args(["--methods", "v2_full", "pure_llm"])
    assert parsed.methods == ["v2_full", "pure_llm"]
    assert parsed.max_children is None
    assert parsed.symbol_jobs is None
    default_parsed = p41.parse_args([])
    assert default_parsed.methods == list(p41.DEFAULT_RQ1_METHODS)


def test_p41_run_pymutroute_project_v2_wall_clock_cache_and_timing(tmp_path: Path) -> None:
    dataset_root = tmp_path / "dataset"
    proj_dir = dataset_root / "tiny"
    proj_dir.mkdir(parents=True)
    (proj_dir / "__init__.py").write_text("", encoding="utf-8")
    (proj_dir / "ops.py").write_text(
        "def f1(x: int) -> int:\n    return x + 1\n\ndef f2(x: int) -> int:\n    return x + 2\n",
        encoding="utf-8",
    )

    seen_eq_types: list[type[object]] = []

    class _FakeAgent:
        def __init__(self, **kwargs: object) -> None:
            seen_eq_types.append(type(kwargs["eq_filter"]))

        def run(
            self,
            symbol: Symbol,
            context: object,
            *,
            project_dir: Path,
            source_pkg: str,
            initial_cost_usd: float = 0.0,
        ) -> AgentResult:
            _ = (context, project_dir, source_pkg, initial_cost_usd)
            time.sleep(0.15)
            return AgentResult(
                symbol=symbol,
                best_test_code="def test_ok(): assert True\n",
                passed=True,
                coverage=CoverageReport(line_coverage_pct=100.0, branch_coverage_pct=100.0),
                total_mutants=2,
                killed_mutants=2,
                filtered_equivalent_mutants=0,
                surviving_mutants=0,
                slm_calls=1,
                llm_calls=0,
                escalations=0,
                escalation_reasons=(),
                total_cost_usd=0.0,
                total_tokens=10,
                elapsed_s=0.15,
                timing=TimingBreakdown(
                    phase_a_slm_s=0.05,
                    mutmut_init_s=0.06,
                    mutmut_show_s=0.02,
                    c2_filter_s=0.02,
                    wall_total_s=0.15,
                ),
            )

    run_dir = tmp_path / "out" / "v2_full" / "seed_42" / "tiny"
    with (
        patch.object(p41, "DATASET_DIR", dataset_root),
        patch("pymutroute.agent.loop.TestGenAgent", _FakeAgent),
    ):
        meta = p41._run_pymutroute_project(
            method="v2_full",
            project="tiny",
            seed=42,
            run_dir=run_dir,
            max_budget_usd=0.25,
            max_consecutive_slm_errors=3,
        )

    assert seen_eq_types == [CachedEquivalenceFilter]
    assert meta["symbol_jobs"] == 2
    assert meta["symbols_processed"] == 2
    assert meta["symbols_passed"] == 2
    assert meta["cpu_sum_elapsed_s"] >= 0.28
    assert meta["elapsed_s"] < meta["cpu_sum_elapsed_s"]
    assert meta["timing"]["mutmut_show_s"] == 0.04
    assert meta["timing"]["wall_total_s"] == meta["elapsed_s"]

    saved_meta = json.loads((run_dir / "gen_metrics.json").read_text(encoding="utf-8"))
    assert saved_meta["timing"]["c2_filter_s"] == 0.04

    csv_bytes = (run_dir / "per_symbol.csv").read_bytes()
    assert b"\r\n" not in csv_bytes
    with (run_dir / "per_symbol.csv").open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert "timing_mutmut_show_s" in rows[0]
    assert "timing_slice_s" in rows[0]


def test_p41_exclude_errors_and_concurrency_flags(tmp_path: Path) -> None:
    parsed = p41.parse_args(
        [
            "--methods",
            "v2_full",
            "--slm-concurrency",
            "6",
            "--llm-concurrency",
            "8",
            "--exclude-errors",
        ]
    )
    assert parsed.slm_concurrency == 6
    assert parsed.llm_concurrency == 8
    assert parsed.exclude_errors is True

    dataset_root = tmp_path / "dataset"
    proj_dir = dataset_root / "tiny"
    proj_dir.mkdir(parents=True)
    (proj_dir / "__init__.py").write_text("", encoding="utf-8")
    (proj_dir / "ops.py").write_text(
        "def good(x: int) -> int:\n    return x + 1\n\ndef bad(x: int) -> int:\n    return x + 2\n",
        encoding="utf-8",
    )

    class _MixedAgent:
        def __init__(self, **kwargs: object) -> None:
            _ = kwargs

        def run(
            self,
            symbol: Symbol,
            context: object,
            *,
            project_dir: Path,
            source_pkg: str,
            initial_cost_usd: float = 0.0,
        ) -> AgentResult:
            _ = (context, project_dir, source_pkg, initial_cost_usd)
            if symbol.name == "bad":
                return AgentResult(
                    symbol=symbol,
                    best_test_code="def test_partial(): assert True\n",
                    passed=True,
                    coverage=CoverageReport(line_coverage_pct=50.0),
                    total_mutants=1,
                    killed_mutants=0,
                    filtered_equivalent_mutants=0,
                    surviving_mutants=1,
                    slm_calls=1,
                    llm_calls=0,
                    escalations=0,
                    escalation_reasons=("model_client_error: HTTP 502 upstream blip",),
                    total_cost_usd=0.001,
                    total_tokens=20,
                    elapsed_s=0.1,
                )
            return AgentResult(
                symbol=symbol,
                best_test_code="def test_good(): assert True\n",
                passed=True,
                coverage=CoverageReport(line_coverage_pct=100.0),
                total_mutants=1,
                killed_mutants=1,
                filtered_equivalent_mutants=0,
                surviving_mutants=0,
                slm_calls=1,
                llm_calls=0,
                escalations=0,
                escalation_reasons=(),
                total_cost_usd=0.002,
                total_tokens=30,
                elapsed_s=0.1,
            )

    retry_root = tmp_path / "out"
    run_dir = retry_root / "v2_full" / "seed_42" / "tiny"
    with (
        patch.object(p41, "DATASET_DIR", dataset_root),
        patch("pymutroute.agent.loop.TestGenAgent", _MixedAgent),
    ):
        meta = p41._run_pymutroute_project(
            method="v2_full",
            project="tiny",
            seed=42,
            run_dir=run_dir,
            max_budget_usd=1.0,
            max_consecutive_slm_errors=3,
            symbol_jobs=2,
            slm_concurrency=6,
            llm_concurrency=6,
            exclude_errors=True,
            retry_log_root=retry_root,
        )

    assert meta["incomplete"] is True
    assert meta["symbols_processed"] == 1
    assert meta["symbols_total"] == 2
    assert not (run_dir / "gen_metrics.json").exists()
    assert not (run_dir / "per_symbol.csv").exists()

    ckpt_lines = (run_dir / "checkpoint.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(ckpt_lines) == 1
    assert json.loads(ckpt_lines[0])["symbol"] == "good"

    gen_files = [p.name for p in (run_dir / "generated_tests").glob("test_*.py")]
    assert len(gen_files) == 1
    assert "good" in gen_files[0]

    failed_lines = (run_dir / "failed_symbols.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(failed_lines) == 1
    assert "bad" in json.loads(failed_lines[0])["symbol"]

    global_failed = (retry_root / "failed_runs.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(global_failed) == 1

    # Also confirm _append_retry_note creates retry_notes.md cleanly.
    p41._append_retry_note(
        retry_root,
        {
            "method": "v2_full",
            "seed": 42,
            "project": "tiny",
            "stage": "project_incomplete",
            "failed_symbols": ["tiny.ops.bad"],
            "reason": "processed 1/2 symbols cleanly",
        },
    )
    notes_md = (retry_root / "retry_notes.md").read_text(encoding="utf-8")
    assert "# Retry Notes (Excluded Errors)" in notes_md
    assert "tiny.ops.bad" in notes_md


def test_p41_flags_timing_contaminated_on_transient_retries(tmp_path: Path) -> None:
    dataset_root = tmp_path / "dataset"
    proj_dir = dataset_root / "tiny"
    proj_dir.mkdir(parents=True)
    (proj_dir / "__init__.py").write_text("", encoding="utf-8")
    (proj_dir / "ops.py").write_text(
        "def inc(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )

    class _RetryingFakeAgent:
        def __init__(self, **kwargs: object) -> None:
            llm_client = kwargs["llm_client"]
            raw_llm = getattr(llm_client, "_inner", llm_client)
            raw_llm._record_retry("HTTP transport error: read timeout", 3.5)  # type: ignore[attr-defined]

        def run(
            self,
            symbol: Symbol,
            context: object,
            *,
            project_dir: Path,
            source_pkg: str,
            initial_cost_usd: float = 0.0,
        ) -> AgentResult:
            _ = (context, project_dir, source_pkg, initial_cost_usd)
            return AgentResult(
                symbol=symbol,
                best_test_code="def test_inc(): assert True\n",
                passed=True,
                coverage=CoverageReport(line_coverage_pct=100.0),
                total_mutants=1,
                killed_mutants=1,
                filtered_equivalent_mutants=0,
                surviving_mutants=0,
                slm_calls=1,
                llm_calls=1,
                escalations=1,
                escalation_reasons=(),
                total_cost_usd=0.001,
                total_tokens=15,
                elapsed_s=4.0,
            )

    retry_root = tmp_path / "out"
    run_dir = retry_root / "v2_full" / "seed_42" / "tiny"
    with (
        patch.object(p41, "DATASET_DIR", dataset_root),
        patch("pymutroute.agent.loop.TestGenAgent", _RetryingFakeAgent),
    ):
        meta = p41._run_pymutroute_project(
            method="v2_full",
            project="tiny",
            seed=42,
            run_dir=run_dir,
            max_budget_usd=1.0,
            max_consecutive_slm_errors=3,
            exclude_errors=True,
            retry_log_root=retry_root,
        )

    assert meta["timing_contaminated"] is True
    assert meta["network_retries"]["llm_retries"] == 1
    assert meta["network_retries"]["retry_overhead_s"] == 3.5
    notes_md = (retry_root / "retry_notes.md").read_text(encoding="utf-8")
    assert "timing_retry_affected" in notes_md
    assert "llm_retries=1" in notes_md
