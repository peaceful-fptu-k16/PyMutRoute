"""Unit tests for experiments/scripts/run_p4_1.py v0.2.0 parity and wall-clock timing."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest
from experiments.scripts import measure_baseline_quality as mbq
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


def test_extract_failed_nodeids_parses_failed_and_error_lines() -> None:
    output = "\n".join(
        [
            "short test summary info",
            "FAILED tests/a.py::test_x - KeyError: 'Card'",
            "FAILED tests/b.py::TestCls::test_y",
            "ERROR tests/c.py",
            "FAILED tests/a.py::test_x - duplicate",
            "FAILED summary_without_py_or_colons - ignore me",
            "1 failed, 10 passed in 0.2s",
        ]
    )
    assert mbq._extract_failed_nodeids(output) == [
        "tests/a.py::test_x",
        "tests/b.py::TestCls::test_y",
        "tests/c.py",
    ]


@pytest.mark.parametrize(
    "failure_marker",
    ["failed to collect stats. runner returned 1", "Failed to run clean test"],
)
def test_run_mutmut_deselects_trampoline_incompatible_tests_and_retries(
    tmp_path: Path, failure_marker: str
) -> None:
    seen_pyprojects: list[str] = []
    run_calls = 0

    def _fake_subprocess_run(
        cmd: list[str],
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        capture_output: bool = False,
        text: bool = False,
        timeout: int | None = None,
    ) -> CompletedProcess[str]:
        nonlocal run_calls
        _ = (capture_output, text, timeout)
        if cmd[:2] == ["mutmut", "run"]:
            run_calls += 1
            assert cwd is not None
            seen_pyprojects.append((cwd / "pyproject.toml").read_text(encoding="utf-8"))
            (cwd / "mutants").mkdir(exist_ok=True)
            if run_calls == 1:
                return CompletedProcess(
                    cmd,
                    1,
                    stdout=f"FAILED tests/test_foo.py::test_code_obj\n{failure_marker}\n",
                    stderr="",
                )
            return CompletedProcess(cmd, 0, stdout="done\n", stderr="")
        if cmd[:2] == ["mutmut", "results"]:
            if run_calls == 1:
                return CompletedProcess(
                    cmd,
                    0,
                    stdout="foo.m1: not checked\nfoo.m2: not checked\n",
                    stderr="",
                )
            return CompletedProcess(
                cmd,
                0,
                stdout="foo.m1: killed\nfoo.m2: killed\n",
                stderr="",
            )
        assert env is not None
        if "stats" in failure_marker:
            assert env.get("MUTANT_UNDER_TEST") == "stats"
        else:
            assert "MUTANT_UNDER_TEST" not in env
        return CompletedProcess(
            cmd,
            1,
            stdout="FAILED tests/test_foo.py::test_code_obj\n",
            stderr="",
        )

    with patch.object(mbq.subprocess, "run", side_effect=_fake_subprocess_run):
        res = mbq._run_mutmut(
            workdir=tmp_path,
            project="foo",
            env={},
            mutate_only_covered=False,
            test_selection=["tests"],
            max_children=2,
            mutmut_timeout_s=60,
        )

    assert run_calls == 2
    assert "pytest_add_cli_args =" not in seen_pyprojects[0]
    assert (
        'pytest_add_cli_args = ["--deselect=tests/test_foo.py::test_code_obj"]'
        in seen_pyprojects[1]
    )
    assert res["trampoline_deselected_tests"] == ["tests/test_foo.py::test_code_obj"]
    assert res["mutation_score_pct"] == 100.0
    assert res["not_checked"] == 0


def test_collect_passing_nodeids_skips_empty_param_brackets(tmp_path: Path) -> None:
    fake_out = "\n".join(
        [
            "tests/test_a.py::test_ok PASSED [ 33%]",
            "tests/test_a.py::test_empty_param[] PASSED [ 66%]",
            "tests/test_a.py::test_param[abc] PASSED [100%]",
            "tests/test_a.py::test_bad FAILED [100%]",
        ]
    )
    with patch.object(
        mbq.subprocess, "run", return_value=CompletedProcess([], 0, stdout=fake_out, stderr="")
    ):
        passing = mbq._collect_passing_nodeids(tmp_path, "proj", {}, 30)
    assert passing == ["tests/test_a.py::test_ok", "tests/test_a.py::test_param[abc]"]


def test_v2_component_ablation_methods_and_configs() -> None:
    from pymutroute.config import load_config

    expected = {"v2_wo_c1", "v2_wo_c2_s1", "v2_wo_c2_s2"}
    assert expected.issubset(set(p41.VALID_METHODS))

    cfg_dir = Path(__file__).resolve().parents[1] / "experiments" / "configs"
    c1 = load_config(cfg_dir / "v2_wo_c1.yaml")
    assert c1.slicing.enabled is False
    assert c1.eq_filter.stage1_enabled is True
    assert c1.eq_filter.veto_guards_enabled is True
    assert c1.eq_filter.stage2_enabled is True
    assert c1.mutation.batch_size == 3
    assert c1.logging.tag == "v2_wo_c1"

    c2_s1 = load_config(cfg_dir / "v2_wo_c2_s1.yaml")
    assert c2_s1.slicing.enabled is True
    assert c2_s1.eq_filter.stage1_enabled is False
    assert c2_s1.eq_filter.veto_guards_enabled is False
    assert c2_s1.eq_filter.stage2_enabled is True
    assert c2_s1.logging.tag == "v2_wo_c2_s1"

    c2_s2 = load_config(cfg_dir / "v2_wo_c2_s2.yaml")
    assert c2_s2.slicing.enabled is True
    assert c2_s2.eq_filter.stage1_enabled is True
    assert c2_s2.eq_filter.veto_guards_enabled is True
    assert c2_s2.eq_filter.stage2_enabled is False
    assert c2_s2.logging.tag == "v2_wo_c2_s2"


def test_run_p42_quota_and_valid_result_guards(tmp_path: Path) -> None:
    from experiments.scripts import run_p4_2 as p42

    assert p42._is_llm_quota_or_rate_limit(
        RuntimeError('HTTP 429: {"error":{"code":"cost_limit_exceeded"}}')
    )
    assert p42._is_llm_quota_or_rate_limit(RuntimeError("HTTP 402 insufficient_quota"))
    assert not p42._is_llm_quota_or_rate_limit(RuntimeError("SyntaxError in generated test"))

    clean_json = tmp_path / "clean.json"
    clean_json.write_text(
        json.dumps(
            {
                "project": "tqdm",
                "bug_id": 1,
                "method": "full",
                "detected": True,
                "notes": "phase_a_only (py3.8: mutmut 3.8.1 requires Python >=3.10)",
            }
        ),
        encoding="utf-8",
    )
    assert p42._is_valid_result(clean_json) is True

    errored_json = tmp_path / "errored.json"
    errored_json.write_text(
        json.dumps(
            {
                "project": "tqdm",
                "bug_id": 1,
                "method": "full",
                "detected": False,
                "notes": "model_error(tqdm): timeout",
            }
        ),
        encoding="utf-8",
    )
    assert p42._is_valid_result(errored_json) is False
