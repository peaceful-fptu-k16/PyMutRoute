"""End-to-end pipeline tests on the multi-file mini_calc fixture across 4 ablation modes."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from pymutroute.config import (
    BudgetConfig,
    EqFilterConfig,
    ExecutionConfig,
    ModelEndpointConfig,
    ModelsConfig,
    PyMutRouteConfig,
    RoutingConfig,
    RunnerConfig,
    SlicingConfig,
)
from pymutroute.logging_utils import read_llm_calls
from pymutroute.models.fake import FakeModelClient
from pymutroute.mutation import MutationRunResult
from pymutroute.pipeline import PipelineReport, run_pipeline
from pymutroute.runner import PytestSandboxRunner
from pymutroute.types import Message, Mutant, Tier

MINI_CALC_DIR = Path(__file__).parent / "fixtures" / "sample_projects" / "mini_calc"

_INITIAL_TESTS: dict[str, str] = {
    "add": (
        "```python\n"
        "from mini_calc.ops import add\n\n"
        "def test_add():\n"
        "    assert add(2.0, 3.0) == 5.0\n"
        "    assert add(-1.0, 1.0) == 0.0\n"
        "```"
    ),
    "divide": (
        "```python\n"
        "import pytest\n"
        "from mini_calc.ops import divide\n\n"
        "def test_divide_basic():\n"
        "    assert divide(0.0, 2.0) == 0.0\n"
        "    with pytest.raises(ValueError):\n"
        "        divide(1.0, 0.0)\n"
        "```"
    ),
    "clamp": (
        "```python\n"
        "import pytest\n"
        "from mini_calc.ops import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(-5.0, 0.0, 10.0) == 0.0\n"
        "    assert clamp(15.0, 0.0, 10.0) == 10.0\n"
        "    assert clamp(5.0, 0.0, 10.0) == 5.0\n"
        "    with pytest.raises(ValueError):\n"
        "        clamp(5.0, 10.0, 0.0)\n"
        "```"
    ),
    "mean": (
        "```python\n"
        "import pytest\n"
        "from mini_calc.stats import mean\n\n"
        "def test_mean():\n"
        "    assert mean([2.0, 4.0, 6.0]) == 4.0\n"
        "    with pytest.raises(ValueError):\n"
        "        mean([])\n"
        "```"
    ),
    "weighted_average": (
        "```python\n"
        "import pytest\n"
        "from mini_calc.stats import weighted_average\n\n"
        "def test_weighted_average():\n"
        "    assert weighted_average([10.0, 20.0], [1.0, 3.0]) == 17.5\n"
        "    with pytest.raises(ValueError):\n"
        "        weighted_average([], [])\n"
        "    with pytest.raises(ValueError):\n"
        "        weighted_average([1.0], [-1.0])\n"
        "```"
    ),
    "summarize": (
        "```python\n"
        "from mini_calc.stats import summarize\n\n"
        "def test_summarize():\n"
        "    res = summarize([10.0, 20.0], low=0.0, high=12.0)\n"
        "    assert res == {'mean': 15.0, 'clamped_mean': 12.0}\n"
        "```"
    ),
}

_SLM_WEAK_DIVIDE_KILL = (
    "```python\n"
    "import pytest\n"
    "from mini_calc.ops import divide\n\n"
    "def test_divide_still_weak():\n"
    "    assert divide(0.0, 2.0) == 0.0\n"
    "    assert divide(1.0, 1.0) == 1.0\n"
    "    with pytest.raises(ValueError):\n"
    "        divide(1.0, 0.0)\n"
    "```"
)

_LLM_STRONG_DIVIDE_KILL = (
    "```python\n"
    "import pytest\n"
    "from mini_calc.ops import divide\n\n"
    "def test_divide_kills_mul_mutant():\n"
    "    assert divide(0.0, 2.0) == 0.0\n"
    "    assert divide(6.0, 2.0) == 3.0\n"
    "    with pytest.raises(ValueError):\n"
    "        divide(1.0, 0.0)\n"
    "```"
)


class _MiniCalcMutationEngine:
    """Mock MutationEngine with 1 trivial eq, 1 semantic eq, and 1 killable mutant."""

    def __init__(self, ops_file: Path) -> None:
        self._mutants = [
            Mutant(
                mutant_id="m_trivial_eq",
                file_path=ops_file,
                lineno=7,
                original_line='    """Return the sum of two numbers."""',
                mutated_line='    """XXReturn the sum of two numbers.XX"""',
                operator="StringLiteral",
            ),
            Mutant(
                mutant_id="m_semantic_eq",
                file_path=ops_file,
                lineno=22,
                original_line="    if value < low:",
                mutated_line="    if value <= low:",
                operator="CompareOp",
            ),
            Mutant(
                mutant_id="m_killable",
                file_path=ops_file,
                lineno=15,
                original_line="    return numerator / denominator",
                mutated_line="    return numerator * denominator",
                operator="ArithOp",
            ),
        ]

    def run(
        self,
        project_dir: Path,
        source_pkg: str,
        test_dir: Path,
        *,
        covered_only: bool = True,
        timeout_s: int = 120,
    ) -> MutationRunResult:
        _ = (project_dir, source_pkg, covered_only, timeout_s)
        combined = "\n".join(p.read_text(encoding="utf-8") for p in test_dir.glob("test_*.py"))
        surviving: list[Mutant] = []
        killed = 0
        for mutant in self._mutants:
            if mutant.mutant_id == "m_killable" and "divide(6.0, 2.0)" in combined:
                killed += 1
                continue
            surviving.append(mutant)
        return MutationRunResult(
            total_mutants=len(self._mutants),
            killed_count=killed,
            surviving_mutants=tuple(surviving),
        )


def _detect_symbol_name(user_prompt: str) -> str:
    for name in _INITIAL_TESTS:
        if f"Target symbol: `{name}`" in user_prompt:
            return name
    return "add"


def _slm_responder(messages: Sequence[Message]) -> str:
    system_text = messages[0].content if messages else ""
    user_text = messages[-1].content if messages else ""

    # Stage 2 C2 equivalence classifier prompt
    if "mutation-testing analyst" in system_text:
        if "if value <= low:" in user_text:
            return (
                '{"equivalent": true, "confidence": 0.94, '
                '"reason": "returning low when value == low preserves semantics"}'
            )
        return '{"equivalent": false, "confidence": 0.92, "reason": "observable behavior differs"}'

    # Mutant killing phase: SLM fails to kill m_killable (and cannot kill equivalent mutants)
    if "mutant survived" in user_text:
        if "m_killable" in user_text:
            return _SLM_WEAK_DIVIDE_KILL
        sym = _detect_symbol_name(user_text)
        return _INITIAL_TESTS[sym]

    sym = _detect_symbol_name(user_text)
    return _INITIAL_TESTS[sym]


def _llm_responder(messages: Sequence[Message]) -> str:
    user_text = messages[-1].content if messages else ""
    if "mutant survived" in user_text and "m_killable" in user_text:
        return _LLM_STRONG_DIVIDE_KILL
    sym = _detect_symbol_name(user_text)
    return _INITIAL_TESTS[sym]


def _run_mode(tmp_path: Path, mode_name: str, cfg: PyMutRouteConfig) -> PipelineReport:
    ops_file = (MINI_CALC_DIR / "mini_calc" / "ops.py").resolve()
    slm = FakeModelClient(_slm_responder, model_id="qwen2.5-coder:7b-instruct", tier=Tier.SLM)
    llm = FakeModelClient(_llm_responder, model_id="gpt-4o", tier=Tier.LLM)
    return run_pipeline(
        MINI_CALC_DIR,
        "mini_calc",
        cfg,
        output_dir=tmp_path / mode_name,
        slm_client=slm,
        llm_client=llm,
        runner=PytestSandboxRunner(),
        mutation_engine=_MiniCalcMutationEngine(ops_file),
    )


def _assert_artifacts_valid(report: PipelineReport, expected_symbols: int = 6) -> dict[str, object]:
    assert report.metrics_path.is_file()
    assert report.per_symbol_csv_path.is_file()
    assert report.llm_calls_path.is_file()
    assert report.generated_tests_dir.is_dir()
    assert report.config_path.is_file()

    metrics = json.loads(report.metrics_path.read_text(encoding="utf-8"))
    summary = metrics["summary"]
    llm_usage = metrics["llm_usage"]
    assert summary["symbols_processed"] == expected_symbols
    assert summary["symbols_passed"] == expected_symbols

    # Exact 100% reconciliation between summary (AgentResult sum) and llm_calls.jsonl!
    assert summary["slm_calls"] == llm_usage["slm_calls"]
    assert summary["llm_calls"] == llm_usage["llm_calls"]
    assert summary["total_tokens"] == (
        llm_usage["total_prompt_tokens"] + llm_usage["total_completion_tokens"]
    )
    assert summary["total_cost_usd"] == pytest.approx(llm_usage["total_cost_usd"], abs=1e-9)

    assert "timing" in metrics
    assert isinstance(metrics["timing"], dict)
    assert "wall_total_s" in metrics["timing"]
    assert "slice_s" in metrics["timing"]

    with report.per_symbol_csv_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == expected_symbols
    assert all(row["passed"] == "True" for row in rows)
    assert all("slice_s" in row and "mutmut_total_s" in row for row in rows)

    records = read_llm_calls(report.llm_calls_path)
    assert len(records) == llm_usage["total_calls"]

    generated_files = list(report.generated_tests_dir.glob("test_*.py"))
    assert len(generated_files) == expected_symbols
    return metrics


def test_pipeline_e2e_four_ablation_modes_on_mini_calc(tmp_path: Path) -> None:
    """Verify full, wo_c1, wo_c2, and slm_only end-to-end on mini_calc."""
    base_budget = BudgetConfig(max_cost_usd=5.0, max_rounds=3)

    full_cfg = PyMutRouteConfig(
        slicing=SlicingConfig(enabled=True, max_context_tokens=4096, max_hops=2),
        eq_filter=EqFilterConfig(
            stage1_enabled=True, stage2_enabled=True, confidence_threshold=0.85
        ),
        routing=RoutingConfig(mode="cascaded", max_fail_rounds=2, max_mutant_rounds=1),
        budget=base_budget,
    )
    wo_c1_cfg = PyMutRouteConfig(
        slicing=SlicingConfig(enabled=False, max_context_tokens=4096, max_hops=2),
        eq_filter=EqFilterConfig(
            stage1_enabled=True, stage2_enabled=True, confidence_threshold=0.85
        ),
        routing=RoutingConfig(mode="cascaded", max_fail_rounds=2, max_mutant_rounds=1),
        budget=base_budget,
    )
    wo_c2_cfg = PyMutRouteConfig(
        slicing=SlicingConfig(enabled=True, max_context_tokens=4096, max_hops=2),
        eq_filter=EqFilterConfig(stage1_enabled=False, stage2_enabled=False),
        routing=RoutingConfig(mode="cascaded", max_fail_rounds=2, max_mutant_rounds=1),
        budget=base_budget,
    )
    slm_only_cfg = PyMutRouteConfig(
        slicing=SlicingConfig(enabled=True, max_context_tokens=4096, max_hops=2),
        eq_filter=EqFilterConfig(
            stage1_enabled=True, stage2_enabled=True, confidence_threshold=0.85
        ),
        routing=RoutingConfig(mode="slm_only", max_fail_rounds=2, max_mutant_rounds=1),
        budget=base_budget,
    )

    full = _run_mode(tmp_path, "full", full_cfg)
    wo_c1 = _run_mode(tmp_path, "wo_c1", wo_c1_cfg)
    wo_c2 = _run_mode(tmp_path, "wo_c2", wo_c2_cfg)
    slm_only = _run_mode(tmp_path, "slm_only", slm_only_cfg)

    full_metrics = _assert_artifacts_valid(full)
    wo_c1_metrics = _assert_artifacts_valid(wo_c1)
    _assert_artifacts_valid(wo_c2)
    _assert_artifacts_valid(slm_only)

    # 1. Full mode: filters both trivial (Stage 1) and semantic (Stage 2) equivalent mutants,
    #    escalates only for the 1 stubborn killable mutant, and kills it with LLM.
    assert full.total_mutants == 3
    assert full.filtered_equivalent_mutants == 2
    assert full.killed_mutants == 1
    assert full.surviving_mutants == 0
    assert full.mutation_score_pct == pytest.approx(100.0)
    assert full.total_escalations == 1
    assert full.llm_calls == 1
    assert full_metrics["config"]["slicing"]["enabled"] is True  # type: ignore[index]

    # 2. w/o C1: whole-file slicing disabled flag persisted, pipeline still completes cleanly.
    assert wo_c1_metrics["config"]["slicing"]["enabled"] is False  # type: ignore[index]
    assert wo_c1.filtered_equivalent_mutants == 2
    assert wo_c1.killed_mutants == 1

    # 3. w/o C2: NO equivalent mutants filtered -> both equivalent mutants enter the kill loop,
    #    fail on SLM, and trigger extra C3 stubborn_mutant escalations to LLM!
    assert wo_c2.filtered_equivalent_mutants == 0
    assert wo_c2.killed_mutants == 1
    assert wo_c2.surviving_mutants == 2
    assert wo_c2.total_escalations > full.total_escalations
    assert wo_c2.llm_calls > full.llm_calls

    # 4. slm_only: never calls LLM and never escalates (0 LLM calls, 0 escalations).
    assert slm_only.llm_calls == 0
    assert slm_only.total_escalations == 0
    assert slm_only.filtered_equivalent_mutants == 2
    assert slm_only.killed_mutants == 0
    assert slm_only.surviving_mutants == 1


def test_pipeline_masks_api_key_in_config_and_rejects_docker(tmp_path: Path) -> None:
    """Verify config.yaml & metrics.json mask API keys and use_docker raises NotImplementedError."""
    docker_cfg = PyMutRouteConfig(runner=RunnerConfig(use_docker=True))
    with pytest.raises(NotImplementedError, match="Docker sandbox runner"):
        run_pipeline(
            MINI_CALC_DIR,
            "mini_calc",
            docker_cfg,
            output_dir=tmp_path / "docker_fail",
        )

    class _AllKilledEngine:
        def run(
            self,
            project_dir: Path,
            source_pkg: str,
            test_dir: Path,
            *,
            covered_only: bool = True,
            timeout_s: int = 120,
        ) -> MutationRunResult:
            _ = (project_dir, source_pkg, test_dir, covered_only, timeout_s)
            return MutationRunResult(total_mutants=2, killed_count=2, surviving_mutants=())

    cfg = PyMutRouteConfig(
        models=ModelsConfig(
            slm=ModelEndpointConfig(
                base_url="http://localhost:11434/v1",
                model="qwen2.5-coder:7b-instruct",
                api_key="super-secret-slm-key",
            ),
            llm=ModelEndpointConfig(
                base_url="https://api.openai.com/v1",
                model="gpt-4o",
                api_key="super-secret-llm-key",
            ),
        ),
        budget=BudgetConfig(max_cost_usd=5.0, max_rounds=2),
    )
    slm = FakeModelClient(_slm_responder, model_id="qwen2.5-coder:7b-instruct", tier=Tier.SLM)
    llm = FakeModelClient(_llm_responder, model_id="gpt-4o", tier=Tier.LLM)
    report = run_pipeline(
        MINI_CALC_DIR,
        "mini_calc",
        cfg,
        output_dir=tmp_path / "all_killed",
        slm_client=slm,
        llm_client=llm,
        runner=PytestSandboxRunner(),
        mutation_engine=_AllKilledEngine(),
    )

    assert report.mutation_score_pct == pytest.approx(100.0)
    assert report.killed_mutants == report.total_mutants
    assert report.killed_mutants > 0

    cfg_text = report.config_path.read_text(encoding="utf-8")
    metrics_text = report.metrics_path.read_text(encoding="utf-8")
    assert "super-secret-slm-key" not in cfg_text
    assert "super-secret-llm-key" not in cfg_text
    assert "super-secret-llm-key" not in metrics_text
    assert "***" in cfg_text


def test_pipeline_survives_model_client_error_on_single_symbol(tmp_path: Path) -> None:
    from pymutroute.models import ModelClientError

    def flaky_slm(messages: Sequence[Message]) -> str:
        user_text = messages[-1].content if messages else ""
        if "Target symbol: `divide`" in user_text:
            raise ModelClientError("simulated transient timeout")
        return _slm_responder(messages)

    cfg = PyMutRouteConfig(
        routing=RoutingConfig(mode="slm_only"),
        budget=BudgetConfig(max_cost_usd=5.0, max_rounds=2),
    )
    slm = FakeModelClient(flaky_slm, model_id="qwen2.5-coder:7b-instruct", tier=Tier.SLM)
    llm = FakeModelClient(_llm_responder, model_id="gpt-4o", tier=Tier.LLM)

    class _NoMutantsEngine:
        def run(
            self,
            project_dir: Path,
            source_pkg: str,
            test_dir: Path,
            *,
            covered_only: bool = True,
            timeout_s: int = 120,
        ) -> MutationRunResult:
            _ = (project_dir, source_pkg, test_dir, covered_only, timeout_s)
            return MutationRunResult(total_mutants=0, killed_count=0, surviving_mutants=())

    report = run_pipeline(
        MINI_CALC_DIR,
        "mini_calc",
        cfg,
        output_dir=tmp_path / "flaky_run",
        slm_client=slm,
        llm_client=llm,
        runner=PytestSandboxRunner(),
        mutation_engine=_NoMutantsEngine(),
    )

    assert report.symbols_processed == 6
    assert report.symbols_passed == 5
    failed = [r for r in report.results if not r.passed]
    assert len(failed) == 1
    assert failed[0].symbol.qualname == "divide"
    assert any("model_client_error:" in reason for reason in failed[0].escalation_reasons)
    assert len(list(report.generated_tests_dir.glob("test_*.py"))) == 5


def test_pipeline_parallel_deterministic_order_and_smell_refactor(tmp_path: Path) -> None:
    """Verify max_workers=2 preserves deterministic order and optional smell pass runs cleanly."""
    seq_cfg = PyMutRouteConfig(
        slicing=SlicingConfig(enabled=True, max_context_tokens=4096, max_hops=2),
        eq_filter=EqFilterConfig(
            stage1_enabled=True, stage2_enabled=True, confidence_threshold=0.85
        ),
        routing=RoutingConfig(mode="cascaded", max_fail_rounds=2, max_mutant_rounds=1),
        budget=BudgetConfig(max_cost_usd=5.0, max_rounds=3),
        execution=ExecutionConfig(max_workers=1, enable_cache=True),
    )
    par_cfg = seq_cfg.model_copy(
        update={
            "execution": ExecutionConfig(
                max_workers=2,
                slm_concurrency=1,
                llm_concurrency=2,
                enable_cache=True,
                enable_smell_refactor=False,
            )
        }
    )

    seq_report = _run_mode(tmp_path, "seq_check", seq_cfg)
    par_report = _run_mode(tmp_path, "par_check", par_cfg)

    _assert_artifacts_valid(seq_report)
    _assert_artifacts_valid(par_report)

    assert [r.symbol.qualname for r in par_report.results] == [
        r.symbol.qualname for r in seq_report.results
    ]
    assert par_report.total_mutants == 3
    assert par_report.filtered_equivalent_mutants == 2
    assert par_report.killed_mutants == 1
    assert par_report.surviving_mutants == 0
    assert par_report.symbols_passed == 6

    # Optional post-pass smell refactor runs cleanly without breaking generated suites.
    refactor_cfg = par_cfg.model_copy(
        update={"execution": par_cfg.execution.model_copy(update={"enable_smell_refactor": True})}
    )
    refactor_report = _run_mode(tmp_path, "par_refactor_check", refactor_cfg)
    assert refactor_report.symbols_passed == 6
    assert len(list(refactor_report.generated_tests_dir.glob("test_*.py"))) == 6
    metrics = json.loads(refactor_report.metrics_path.read_text(encoding="utf-8"))
    assert metrics["llm_usage"]["slm_calls"] >= metrics["summary"]["slm_calls"]


def test_pipeline_parallelizes_symbols_within_single_file(tmp_path: Path) -> None:
    """Two symbols in the same file must run concurrently when max_workers=2."""
    import threading

    proj_dir = tmp_path / "single_file_proj"
    pkg_dir = proj_dir / "singlepkg"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "math_ops.py").write_text(
        "def inc(x: int) -> int:\n    return x + 1\n\ndef dec(x: int) -> int:\n    return x - 1\n",
        encoding="utf-8",
    )

    barrier = threading.Barrier(2, timeout=5.0)
    both_entered = False

    def sync_slm(messages: Sequence[Message]) -> str:
        nonlocal both_entered
        user_text = messages[-1].content if messages else ""
        barrier.wait()
        both_entered = True
        if "Target symbol: `inc`" in user_text:
            return (
                "```python\nfrom singlepkg.math_ops import inc\n"
                "def test_i(): assert inc(1) == 2\n```"
            )
        return (
            "```python\nfrom singlepkg.math_ops import dec\ndef test_d(): assert dec(2) == 1\n```"
        )

    class _ZeroMutantsEngine:
        def run(
            self,
            project_dir: Path,
            source_pkg: str,
            test_dir: Path,
            *,
            covered_only: bool = True,
            timeout_s: int = 120,
        ) -> MutationRunResult:
            _ = (project_dir, source_pkg, test_dir, covered_only, timeout_s)
            return MutationRunResult(total_mutants=0, killed_count=0, surviving_mutants=())

    cfg = PyMutRouteConfig(
        routing=RoutingConfig(mode="slm_only"),
        budget=BudgetConfig(max_cost_usd=0.0, max_rounds=1),
        execution=ExecutionConfig(max_workers=2, slm_concurrency=2, llm_concurrency=2),
    )
    report = run_pipeline(
        proj_dir,
        "singlepkg",
        cfg,
        output_dir=tmp_path / "single_par_out",
        slm_client=FakeModelClient(sync_slm, model_id="fake-slm", tier=Tier.SLM),
        llm_client=FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM),
        runner=PytestSandboxRunner(),
        mutation_engine=_ZeroMutantsEngine(),
    )
    assert both_entered is True
    assert report.symbols_passed == 2
