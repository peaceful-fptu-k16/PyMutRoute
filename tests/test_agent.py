"""Unit tests for the PyMutRoute agent loop, code extraction, and prompt builders."""

from __future__ import annotations

from pathlib import Path

from pymutroute.agent import (
    TestGenAgent,
    build_coverage_prompt,
    build_initial_test_prompt,
    build_mutant_kill_prompt,
    build_repair_prompt,
    extract_python_code,
    validate_python_syntax,
)
from pymutroute.config import BudgetConfig, PyMutRouteConfig, RoutingConfig
from pymutroute.models.fake import FakeModelClient
from pymutroute.mutation import (
    AstEquivalenceFilter,
    MutationRunResult,
    NoOpEquivalenceFilter,
    SlmEquivalenceFilter,
)
from pymutroute.router import CascadedPolicy
from pymutroute.types import (
    CodeContext,
    CoverageReport,
    ErrorKind,
    Mutant,
    RunResult,
    Symbol,
    Tier,
)


def _make_symbol(file_path: Path) -> Symbol:
    return Symbol(
        name="add",
        qualname="add",
        module="demo.ops",
        file_path=file_path,
        lineno=1,
        end_lineno=4,
    )


def _make_context(symbol: Symbol) -> CodeContext:
    return CodeContext(
        target=symbol,
        source='def add(a: int, b: int) -> int:\n    """Add two ints."""\n    return a + b\n',
        imports=("from __future__ import annotations",),
    )


class _ScriptedRunner:
    """Fake TestRunner returning a scripted sequence of RunResults."""

    def __init__(self, results: list[RunResult]) -> None:
        self._results = list(results)
        self.recorded_codes: list[str] = []

    def run(
        self,
        project_dir: Path,
        test_file: Path,
        *,
        source_pkg: str,
        timeout_s: float = 30.0,
    ) -> RunResult:
        _ = (project_dir, source_pkg, timeout_s)
        self.recorded_codes.append(test_file.read_text(encoding="utf-8"))
        if len(self._results) > 1:
            return self._results.pop(0)
        return self._results[0]


class _FakeMutationEngine:
    """Deterministic MutationEngine that marks a mutant killed when test contains a marker."""

    def __init__(
        self,
        mutants: list[Mutant],
        kill_markers: dict[str, str],
        *,
        initial_killed: int = 0,
    ) -> None:
        self._mutants = mutants
        self._kill_markers = kill_markers
        self._initial_killed = initial_killed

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
        combined_tests = "\n".join(
            p.read_text(encoding="utf-8") for p in test_dir.glob("test_*.py")
        )
        surviving: list[Mutant] = []
        killed = self._initial_killed
        for mutant in self._mutants:
            marker = self._kill_markers.get(mutant.mutant_id)
            if marker and marker in combined_tests:
                killed += 1
                continue
            surviving.append(mutant)
        return MutationRunResult(
            total_mutants=killed + len(surviving),
            killed_count=killed,
            surviving_mutants=tuple(surviving),
        )


class TestCodeExtract:
    def test_extracts_single_fenced_python_block(self) -> None:
        resp = "Sure!\n```python\ndef test_ok():\n    assert 1 + 1 == 2\n```\nDone."
        code = extract_python_code(resp)
        assert code == "def test_ok():\n    assert 1 + 1 == 2"
        assert validate_python_syntax(code) == (True, "")

    def test_extracts_and_joins_multiple_python_blocks(self) -> None:
        resp = "```python\nimport pytest\n```\n```py\ndef test_a():\n    assert True\n```"
        code = extract_python_code(resp)
        assert "import pytest" in code
        assert "def test_a():" in code
        assert validate_python_syntax(code)[0] is True

    def test_extracts_raw_code_without_fences(self) -> None:
        resp = "def test_raw():\n    assert True\n"
        assert extract_python_code(resp) == "def test_raw():\n    assert True"

    def test_validate_python_syntax_catches_invalid_and_empty(self) -> None:
        ok_empty, msg_empty = validate_python_syntax("   ")
        assert ok_empty is False
        assert "empty" in msg_empty

        ok_bad, msg_bad = validate_python_syntax("def broken(:\n    pass")
        assert ok_bad is False
        assert "SyntaxError" in msg_bad


class TestPromptBuilders:
    def test_all_four_prompts_include_expected_sections(self, tmp_path: Path) -> None:
        sym = _make_symbol(tmp_path / "ops.py")
        ctx = _make_context(sym)

        init_msgs = build_initial_test_prompt(ctx)
        assert len(init_msgs) == 2
        assert "def add" in init_msgs[1].content

        fail_run = RunResult(
            passed=False,
            exit_code=1,
            error_kind=ErrorKind.ASSERTION,
            error_message="AssertionError: assert 3 == 4",
        )
        repair_msgs = build_repair_prompt(ctx, "def test_x(): assert add(1, 2) == 4", fail_run)
        assert "assertion" in repair_msgs[1].content
        assert "AssertionError" in repair_msgs[1].content

        cov_msgs = build_coverage_prompt(
            ctx,
            "def test_x(): assert add(1, 2) == 3",
            CoverageReport(line_coverage_pct=50.0, missed_lines=(3,), missed_branches=((2, 3),)),
        )
        assert "Missed lines: 3" in cov_msgs[1].content
        assert "2->3" in cov_msgs[1].content

        mutant = Mutant(
            mutant_id="m1",
            file_path=sym.file_path,
            lineno=3,
            original_line="    return a + b",
            mutated_line="    return a - b",
        )
        mut_msgs = build_mutant_kill_prompt(ctx, "def test_x(): assert add(1, 0) == 1", mutant)
        assert "m1" in mut_msgs[1].content
        assert "return a - b" in mut_msgs[1].content


class TestGenAgentLoop:
    def test_happy_path_slm_solves_in_one_round(self, tmp_path: Path) -> None:
        sym = _make_symbol(tmp_path / "ops.py")
        ctx = _make_context(sym)
        slm = FakeModelClient(
            ["```python\ndef test_add():\n    assert 1 + 2 == 3\n```"],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM)
        runner = _ScriptedRunner(
            [
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                )
            ]
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=PyMutRouteConfig(),
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is True
        assert res.slm_calls == 1
        assert res.llm_calls == 0
        assert res.escalations == 0
        assert res.coverage.line_coverage_pct == 100.0
        assert "def test_add():" in res.best_test_code

    def test_consecutive_failures_trigger_c3_escalation_to_llm(self, tmp_path: Path) -> None:
        sym = _make_symbol(tmp_path / "ops.py")
        ctx = _make_context(sym)
        # Round 0: syntax error (ast.parse); Round 1: assertion fail -> k=2 escalates.
        slm = FakeModelClient(
            [
                "```python\ndef broken(:\n    pass\n```",
                "```python\ndef test_bad():\n    assert 1 == 2\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            ["```python\ndef test_fixed():\n    assert 1 + 2 == 3\n```"],
            model_id="gpt-4o",
            tier=Tier.LLM,
        )
        runner = _ScriptedRunner(
            [
                RunResult(
                    passed=False,
                    exit_code=1,
                    error_kind=ErrorKind.ASSERTION,
                    error_message="AssertionError: assert 1 == 2",
                ),
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                ),
            ]
        )
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_fail_rounds=2),
            budget=BudgetConfig(max_rounds=4),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_fail_rounds=2),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is True
        assert res.slm_calls == 2
        assert res.llm_calls == 1
        assert res.escalations == 1
        assert any("fail_rounds_exceeded" in r for r in res.escalation_reasons)
        assert "def test_fixed():" in res.best_test_code

    def test_mutation_phase_filters_equivalent_and_escalates_stubborn_mutant(
        self, tmp_path: Path
    ) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text(
            'def add(a: int, b: int) -> int:\n    """Add two ints."""\n    return a + b\n',
            encoding="utf-8",
        )
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        # Round 0: SLM passes. Kill attempt 0: SLM fails -> escalates to LLM -> LLM kills.
        slm = FakeModelClient(
            [
                "```python\ndef test_add_zero():\n    assert True\n```",
                "```python\ndef test_add_still_weak():\n    assert True\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            ["```python\ndef test_add_strong():\n    # KILL_M2\n    assert 2 + 3 == 5\n```"],
            model_id="gpt-4o",
            tier=Tier.LLM,
        )
        runner = _ScriptedRunner(
            [
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                )
            ]
        )
        mutants = [
            Mutant(
                mutant_id="m_doc",
                file_path=src_file,
                lineno=2,
                original_line='    """Add two ints."""',
                mutated_line='    """XXAdd two ints.XX"""',
            ),
            Mutant(
                mutant_id="m_sub",
                file_path=src_file,
                lineno=3,
                original_line="    return a + b",
                mutated_line="    return a - b",
            ),
        ]
        mut_engine = _FakeMutationEngine(mutants, kill_markers={"m_sub": "KILL_M2"})

        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_mutant_rounds=1),
            budget=BudgetConfig(max_rounds=3),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_mutant_rounds=1),
            runner=runner,
            eq_filter=AstEquivalenceFilter(),
            config=cfg,
            mutation_engine=mut_engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is True
        assert res.total_mutants == 2
        assert res.filtered_equivalent_mutants == 1
        assert res.killed_mutants == 1
        assert res.surviving_mutants == 0
        assert res.escalations == 1
        assert any("stubborn_mutant" in r for r in res.escalation_reasons)
        assert res.total_cost_usd > 0.0
        assert res.total_tokens > 0

    def test_phase_a_kills_all_mutants_records_full_killed_count(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        slm = FakeModelClient(
            ["```python\ndef test_add():\n    assert 1 + 2 == 3\n```"],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM)
        runner = _ScriptedRunner(
            [
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                )
            ]
        )
        mut_engine = _FakeMutationEngine(mutants=[], kill_markers={}, initial_killed=4)
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=PyMutRouteConfig(),
            mutation_engine=mut_engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.total_mutants == 4
        assert res.killed_mutants == 4
        assert res.surviving_mutants == 0
        assert res.slm_calls == 1
        assert res.llm_calls == 0

    def test_hard_stop_budget_and_stage2_usage_accounting(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        # Hard-stop when initial_cost_usd already meets max_cost_usd -> 0 model calls.
        slm_budget = FakeModelClient(
            ["```python\ndef test_add():\n    assert True\n```"],
            model_id="gpt-4o-mini",
            tier=Tier.SLM,
        )
        llm_budget = FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM)
        runner = _ScriptedRunner(
            [
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                )
            ]
        )
        cfg_budget = PyMutRouteConfig(budget=BudgetConfig(max_cost_usd=0.05, max_rounds=3))
        agent_budget = TestGenAgent(
            slm_client=slm_budget,
            llm_client=llm_budget,
            router=CascadedPolicy(max_budget_usd=0.05),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg_budget,
        )
        stopped = agent_budget.run(
            sym, ctx, project_dir=tmp_path, source_pkg="demo", initial_cost_usd=0.05
        )
        assert stopped.slm_calls == 0
        assert stopped.llm_calls == 0
        assert stopped.passed is False

        # Stage 2 SLM call usage must be added to AgentResult.slm_calls / total_tokens / cost.
        slm_stage2 = FakeModelClient(
            [
                "```python\ndef test_add():\n    assert True\n```",
                '{"equivalent": true, "confidence": 0.95, "reason": "equiv"}',
            ],
            model_id="gpt-4o-mini",
            tier=Tier.SLM,
        )
        mut_engine = _FakeMutationEngine(
            mutants=[
                Mutant(
                    mutant_id="m_eq",
                    file_path=src_file,
                    lineno=2,
                    original_line="    return a + b",
                    mutated_line="    return b + a",
                )
            ],
            kill_markers={},
        )
        agent_s2 = TestGenAgent(
            slm_client=slm_stage2,
            llm_client=llm_budget,
            router=CascadedPolicy(),
            runner=runner,
            eq_filter=SlmEquivalenceFilter(slm_stage2, confidence_threshold=0.85),
            config=PyMutRouteConfig(),
            mutation_engine=mut_engine,
        )
        res_s2 = agent_s2.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")
        assert res_s2.filtered_equivalent_mutants == 1
        assert res_s2.slm_calls == 2  # 1 test gen + 1 Stage 2 eq filter
        assert res_s2.total_cost_usd > 0.0
        assert res_s2.total_tokens > 0

    def test_retry_rounds_unpin_seed_and_raise_temperature(self, tmp_path: Path) -> None:
        from collections.abc import Sequence

        from pymutroute.types import Completion, Message

        sym = _make_symbol(tmp_path / "ops.py")
        ctx = _make_context(sym)
        inner_slm = FakeModelClient(
            [
                "```python\ndef test_r0():\n    assert False\n```",
                "```python\ndef test_r1():\n    assert False\n```",
                "```python\ndef test_r2():\n    assert False\n```",
                "```python\ndef test_r3():\n    assert True\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        recorded_params: list[tuple[float, int | None]] = []

        class _RecordingClient:
            @property
            def tier(self) -> Tier:
                return inner_slm.tier

            @property
            def model_id(self) -> str:
                return inner_slm.model_id

            def complete(
                self,
                messages: Sequence[Message],
                *,
                max_tokens: int = 2048,
                temperature: float = 0.2,
                seed: int | None = None,
                task_id: str = "",
            ) -> Completion:
                recorded_params.append((temperature, seed))
                return inner_slm.complete(
                    messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    seed=seed,
                    task_id=task_id,
                )

        llm = FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM)
        runner = _ScriptedRunner(
            [
                RunResult(passed=False, exit_code=1, error_kind=ErrorKind.ASSERTION),
                RunResult(passed=False, exit_code=1, error_kind=ErrorKind.ASSERTION),
                RunResult(passed=False, exit_code=1, error_kind=ErrorKind.ASSERTION),
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                ),
            ]
        )
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="slm_only"),
            budget=BudgetConfig(max_cost_usd=1.0, max_rounds=4),
        )
        agent = TestGenAgent(
            slm_client=_RecordingClient(),
            llm_client=llm,
            router=CascadedPolicy(max_fail_rounds=10),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is True
        assert len(recorded_params) == 4
        # Round 0: base temperature=0.2, seed=42
        assert recorded_params[0] == (0.2, 42)
        # Round 1 (consecutive_failures=1): temp=0.35, seed=None
        assert abs(recorded_params[1][0] - 0.35) < 1e-9
        assert recorded_params[1][1] is None
        # Round 2 (consecutive_failures=2): temp=0.50, seed=None
        assert abs(recorded_params[2][0] - 0.50) < 1e-9
        assert recorded_params[2][1] is None
        # Round 3 (consecutive_failures=3): temp=0.60 (capped), seed=None
        assert abs(recorded_params[3][0] - 0.60) < 1e-9
        assert recorded_params[3][1] is None

