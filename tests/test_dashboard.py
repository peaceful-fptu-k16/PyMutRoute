"""Unit tests for the PyMutRoute dashboard data & visualization layer (P3.3)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from pymutroute.dashboard.app import _render_mermaid_html
from pymutroute.dashboard.data import (
    build_call_graph_mermaid,
    compute_cost_comparison,
    discover_runs,
    extract_call_graph_edges,
    load_run_bundle,
)
from pymutroute.models.pricing import estimate_cost_usd

MINI_CALC_DIR = Path(__file__).parent / "fixtures" / "sample_projects" / "mini_calc"


def _create_sample_run(run_dir: Path, *, with_calls: bool = True) -> Path:
    """Create a realistic synthetic PyMutRoute run directory for testing."""
    run_dir.mkdir(parents=True, exist_ok=True)

    metrics = {
        "run_id": run_dir.name,
        "project_dir": str(MINI_CALC_DIR.resolve()),
        "source_pkg": "mini_calc",
        "config": {
            "models": {
                "slm": {"model": "qwen2.5-coder:7b-instruct"},
                "llm": {"model": "gpt-4o"},
            },
            "routing": {"mode": "cascaded", "max_fail_rounds": 2},
            "slicing": {"enabled": True, "max_hops": 2},
            "eq_filter": {"stage1_enabled": True, "stage2_enabled": True},
        },
        "summary": {
            "symbols_processed": 2,
            "symbols_passed": 2,
            "pass_rate": 1.0,
            "mean_line_coverage_pct": 95.0,
            "mean_branch_coverage_pct": 88.5,
            "total_mutants": 10,
            "killed_mutants": 8,
            "filtered_equivalent_mutants": 1,
            "surviving_mutants": 1,
            "mutation_score_pct": 88.89,
            "slm_calls": 3,
            "llm_calls": 1,
            "slm_resolution_rate": 0.5,
            "total_escalations": 1,
            "total_cost_usd": 0.0085,
            "total_tokens": 5200,
            "elapsed_s": 4.25,
        },
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    csv_fields = [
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
    ]
    with (run_dir / "per_symbol.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=csv_fields)
        writer.writeheader()
        writer.writerow(
            {
                "symbol": "add",
                "module": "mini_calc.ops",
                "file_path": str(MINI_CALC_DIR / "mini_calc" / "ops.py"),
                "passed": "True",
                "line_coverage_pct": "100.0",
                "branch_coverage_pct": "100.0",
                "total_mutants": "4",
                "killed_mutants": "4",
                "filtered_equivalent_mutants": "0",
                "surviving_mutants": "0",
                "slm_calls": "1",
                "llm_calls": "0",
                "escalations": "0",
                "escalation_reasons": "",
                "total_cost_usd": "0.0",
                "total_tokens": "1000",
                "elapsed_s": "1.1",
            }
        )
        writer.writerow(
            {
                "symbol": "mean",
                "module": "mini_calc.stats",
                "file_path": str(MINI_CALC_DIR / "mini_calc" / "stats.py"),
                "passed": "True",
                "line_coverage_pct": "90.0",
                "branch_coverage_pct": "77.0",
                "total_mutants": "6",
                "killed_mutants": "4",
                "filtered_equivalent_mutants": "1",
                "surviving_mutants": "1",
                "slm_calls": "2",
                "llm_calls": "1",
                "escalations": "1",
                "escalation_reasons": "fail_rounds>=2; surviving_mutants>=1",
                "total_cost_usd": "0.0085",
                "total_tokens": "4200",
                "elapsed_s": "3.15",
            }
        )

    if with_calls:
        calls = [
            {
                "run_id": run_dir.name,
                "task_id": "mini_calc.ops:add",
                "tier": "slm",
                "model": "qwen2.5-coder:7b-instruct",
                "prompt_hash": "aaa111",
                "messages": [{"role": "user", "content": "test add"}],
                "response": "def test_add(): assert True",
                "prompt_tokens": 800,
                "completion_tokens": 200,
                "cost_usd": 0.0,
                "latency_s": 0.4,
                "timestamp": "2026-11-28T06:00:00+00:00",
            },
            {
                "run_id": run_dir.name,
                "task_id": "mini_calc.stats:mean",
                "tier": "slm",
                "model": "qwen2.5-coder:7b-instruct",
                "prompt_hash": "bbb222",
                "messages": [{"role": "user", "content": "test mean"}],
                "response": "def test_mean(): assert False",
                "prompt_tokens": 1200,
                "completion_tokens": 400,
                "cost_usd": 0.0,
                "latency_s": 0.6,
                "timestamp": "2026-11-28T06:00:01+00:00",
            },
            {
                "run_id": run_dir.name,
                "task_id": "mini_calc.stats:mean",
                "tier": "slm",
                "model": "qwen2.5-coder:7b-instruct",
                "prompt_hash": "ccc333",
                "messages": [{"role": "user", "content": "fix mean"}],
                "response": "def test_mean(): assert False",
                "prompt_tokens": 1000,
                "completion_tokens": 300,
                "cost_usd": 0.0,
                "latency_s": 0.5,
                "timestamp": "2026-11-28T06:00:02+00:00",
            },
            {
                "run_id": run_dir.name,
                "task_id": "mini_calc.stats:mean",
                "tier": "llm",
                "model": "gpt-4o",
                "prompt_hash": "ddd444",
                "messages": [{"role": "user", "content": "escalated mean"}],
                "response": "def test_mean(): assert True",
                "prompt_tokens": 1000,
                "completion_tokens": 600,
                "cost_usd": 0.0085,
                "latency_s": 1.2,
                "timestamp": "2026-11-28T06:00:03+00:00",
            },
        ]
        (run_dir / "llm_calls.jsonl").write_text(
            "\n".join(json.dumps(c) for c in calls) + "\n",
            encoding="utf-8",
        )

    tests_dir = run_dir / "generated_tests"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / "test_mini_calc_ops_add.py").write_text(
        "from mini_calc.ops import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    (tests_dir / "test_mini_calc_stats_mean.py").write_text(
        "from mini_calc.stats import mean\n\ndef test_mean():\n    assert mean([2, 4]) == 3.0\n",
        encoding="utf-8",
    )
    return run_dir


def test_discover_runs_finds_and_sorts_runs(tmp_path: Path) -> None:
    """discover_runs locates nested metrics.json dirs in reverse order and skips empty dirs."""
    _create_sample_run(tmp_path / "20261127-1000-old")
    _create_sample_run(tmp_path / "20261128-1200-new")
    (tmp_path / "empty_dir").mkdir()

    runs = discover_runs(tmp_path)
    assert [r.name for r in runs] == ["20261128-1200-new", "20261127-1000-old"]

    # Non-existent root returns empty list cleanly.
    assert discover_runs(tmp_path / "does_not_exist") == []


def test_load_run_bundle_reads_all_artifacts(tmp_path: Path) -> None:
    """load_run_bundle parses metrics.json, per_symbol.csv, llm_calls.jsonl, and tests."""
    run_dir = _create_sample_run(tmp_path / "run_alpha")
    bundle = load_run_bundle(run_dir)

    assert bundle.run_id == "run_alpha"
    assert bundle.source_pkg == "mini_calc"
    assert bundle.routing_mode == "cascaded"
    assert bundle.slm_model == "qwen2.5-coder:7b-instruct"
    assert bundle.llm_model == "gpt-4o"
    assert bundle.summary.symbols_processed == 2
    assert bundle.summary.symbols_passed == 2
    assert bundle.summary.mutation_score_pct == pytest.approx(88.89)
    assert bundle.summary.filtered_equivalent_mutants == 1

    assert len(bundle.per_symbol) == 2
    assert bundle.per_symbol[0].symbol == "add"
    assert bundle.per_symbol[0].passed is True
    assert bundle.per_symbol[1].escalations == 1
    assert bundle.per_symbol[1].escalation_reasons == (
        "fail_rounds>=2",
        "surviving_mutants>=1",
    )

    assert len(bundle.llm_calls) == 4
    assert [t.name for t in bundle.generated_tests] == [
        "test_mini_calc_ops_add.py",
        "test_mini_calc_stats_mean.py",
    ]
    assert "assert add(1, 2) == 3" in bundle.generated_tests[0].content


def test_load_run_bundle_handles_missing_optional_files_and_errors(tmp_path: Path) -> None:
    """load_run_bundle raises on missing/bad metrics.json and tolerates missing optional files."""
    with pytest.raises(FileNotFoundError):
        load_run_bundle(tmp_path / "missing_run")

    bad_dir = tmp_path / "bad_json"
    bad_dir.mkdir()
    (bad_dir / "metrics.json").write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError, match="Expected a JSON object"):
        load_run_bundle(bad_dir)

    minimal_dir = tmp_path / "minimal_run"
    minimal_dir.mkdir()
    (minimal_dir / "metrics.json").write_text(json.dumps({"run_id": "min1"}), encoding="utf-8")
    bundle = load_run_bundle(minimal_dir)
    assert bundle.run_id == "min1"
    assert bundle.per_symbol == ()
    assert bundle.llm_calls == ()
    assert bundle.generated_tests == ()


def test_compute_cost_comparison_calculates_exact_savings(tmp_path: Path) -> None:
    """compute_cost_comparison compares actual SLM+LLM spend against Pure-LLM counterfactual."""
    run_dir = _create_sample_run(tmp_path / "run_cost")
    bundle = load_run_bundle(run_dir)
    cmp = compute_cost_comparison(bundle, reference_llm_model="gpt-4o")

    # Total prompt tokens = 800 + 1200 + 1000 + 1000 = 4000
    # Total completion tokens = 200 + 400 + 300 + 600 = 1500
    expected_pure_llm = estimate_cost_usd("gpt-4o", 4000, 1500)
    assert cmp.actual_slm_cost_usd == pytest.approx(0.0)
    assert cmp.actual_llm_cost_usd == pytest.approx(0.0085)
    assert cmp.actual_total_cost_usd == pytest.approx(0.0085)
    assert cmp.estimated_pure_llm_cost_usd == pytest.approx(expected_pure_llm)
    assert cmp.savings_usd == pytest.approx(expected_pure_llm - 0.0085)
    assert cmp.savings_pct > 50.0
    assert cmp.slm_calls == 3
    assert cmp.llm_calls == 1
    assert cmp.total_calls == 4

    slm_tier, llm_tier = cmp.tier_breakdown
    assert slm_tier.tier == "slm"
    assert slm_tier.calls == 3
    assert slm_tier.total_tokens == 3900
    assert slm_tier.avg_latency_s == pytest.approx(0.5)
    assert llm_tier.tier == "llm"
    assert llm_tier.calls == 1
    assert llm_tier.total_tokens == 1600
    assert llm_tier.avg_latency_s == pytest.approx(1.2)


def test_compute_cost_comparison_without_llm_calls_log(tmp_path: Path) -> None:
    """Falls back to summary total_cost_usd when llm_calls.jsonl is absent."""
    run_dir = _create_sample_run(tmp_path / "run_no_calls", with_calls=False)
    bundle = load_run_bundle(run_dir)
    cmp = compute_cost_comparison(bundle, reference_llm_model="gpt-4o")

    assert cmp.total_calls == 0
    assert cmp.actual_total_cost_usd == pytest.approx(0.0085)
    assert cmp.estimated_pure_llm_cost_usd == pytest.approx(0.0)
    assert cmp.savings_pct == pytest.approx(0.0)


def test_build_call_graph_mermaid_on_mini_calc() -> None:
    """build_call_graph_mermaid renders cross-file edges from mini_calc using RepoSymbolIndex."""
    edges, total = extract_call_graph_edges(MINI_CALC_DIR, max_edges=40)
    assert total >= 1
    assert any(
        e.caller_module == "mini_calc.stats" and e.callee_module == "mini_calc.ops" and e.cross_file
        for e in edges
    )

    mermaid = build_call_graph_mermaid(MINI_CALC_DIR, max_edges=40)
    assert mermaid.startswith("flowchart LR\n")
    assert "mini_calc.stats." in mermaid
    assert "mini_calc.ops." in mermaid
    assert "-. cross-file .->" in mermaid

    # Respects max_edges cap.
    capped_edges, _ = extract_call_graph_edges(MINI_CALC_DIR, max_edges=1)
    assert len(capped_edges) == 1


def test_build_call_graph_mermaid_edge_cases(tmp_path: Path) -> None:
    """Handles empty/missing project dirs and validates max_edges > 0."""
    empty_mermaid = build_call_graph_mermaid(tmp_path / "nonexistent")
    assert empty_mermaid.startswith("flowchart LR\n")
    assert "No internal call edges found" in empty_mermaid

    with pytest.raises(ValueError, match="max_edges must be > 0"):
        extract_call_graph_edges(MINI_CALC_DIR, max_edges=0)


def test_render_mermaid_html_escapes_script_tags() -> None:
    """Mermaid HTML wrapper escapes raw HTML tags safely."""
    rendered = _render_mermaid_html('flowchart LR\n    a["<script>alert(1)</script>"]')
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "mermaid.min.js" in rendered


def test_load_run_bundle_timing_present_and_legacy_none(tmp_path: Path) -> None:
    legacy_dir = _create_sample_run(tmp_path / "legacy_v1")
    legacy_bundle = load_run_bundle(legacy_dir)
    assert legacy_bundle.timing is None

    v2_dir = _create_sample_run(tmp_path / "run_v2")
    metrics_path = v2_dir / "metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    metrics["timing"] = {"wall_total_s": 12.5, "slice_s": 0.4, "mutmut_exec_s": 6.2}
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    v2_bundle = load_run_bundle(v2_dir)
    assert v2_bundle.timing == {"wall_total_s": 12.5, "slice_s": 0.4, "mutmut_exec_s": 6.2}
