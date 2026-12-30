"""Unit tests for the PyMutRoute agent loop, code extraction, and prompt builders."""

from __future__ import annotations

from pathlib import Path

import pytest

from pymutroute.agent import (
    TestGenAgent,
    build_coverage_prompt,
    build_initial_test_prompt,
    build_mutant_kill_prompt,
    build_repair_prompt,
    extract_python_code,
    validate_python_syntax,
)
from pymutroute.config import BudgetConfig, MutationConfig, PyMutRouteConfig, RoutingConfig
from pymutroute.models.fake import FakeModelClient
from pymutroute.mutation import (
    AstEquivalenceFilter,
    MutationRunResult,
    NoOpEquivalenceFilter,
    SlmEquivalenceFilter,
)
from pymutroute.router import CascadedPolicy, SlmOnlyPolicy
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
        self.calls = 0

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
        self.calls += 1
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

    def test_phase_b_caps_mutants_per_symbol_and_c2_scans(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text(
            'def add(a: int, b: int) -> int:\n    """Add two ints."""\n    return a + b\n',
            encoding="utf-8",
        )
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        # 6 surviving mutants: 1 equivalent docstring + 5 actionable.
        # With max_mutants_per_symbol=2, C2 scans m_doc (eq), m_1, m_2 and stops early
        # as soon as 2 actionable mutants are collected (never scanning m_3..m_5).
        mutants = [
            Mutant(
                mutant_id="m_doc",
                file_path=src_file,
                lineno=2,
                original_line='    """Add two ints."""',
                mutated_line='    """XXAdd two ints.XX"""',
            ),
            *[
                Mutant(
                    mutant_id=f"m_{idx}",
                    file_path=src_file,
                    lineno=3,
                    original_line="    return a + b",
                    mutated_line=f"    return a - b + {idx}",
                )
                for idx in range(1, 6)
            ],
        ]
        mut_engine = _FakeMutationEngine(
            mutants=mutants,
            kill_markers={"m_1": "KILL_1", "m_2": "KILL_2"},
            initial_killed=1,
        )
        slm = FakeModelClient(
            [
                "```python\ndef test_base():\n    assert True\n```",
                "```python\ndef test_k1():\n    # KILL_1\n    assert True\n```",
                "```python\ndef test_k2():\n    # KILL_1\n    # KILL_2\n    assert True\n```",
            ],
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
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="slm_only", max_mutant_rounds=1),
            budget=BudgetConfig(max_rounds=3, max_mutants_per_symbol=2),
            mutation=MutationConfig(batch_size=1),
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

        assert res.total_mutants == 7  # 1 initial_killed + 6 target_surviving
        assert res.scanned_mutants == 3  # stopped early once 2 actionable found
        assert res.filtered_equivalent_mutants == 1  # m_doc
        assert res.capped_mutants == 3  # m_3, m_4, m_5 left unscanned
        assert res.killed_mutants == 3  # 1 initial + m_1 + m_2
        assert res.surviving_mutants == 3  # m_3, m_4, m_5 remain non-equivalent surviving
        assert res.slm_calls == 3  # 1 Phase A + 2 Phase B (only m_1 and m_2)
        assert res.llm_calls == 0

    def test_phase_b_skips_collaterally_killed_mutant_and_counts_all_kills(
        self, tmp_path: Path
    ) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        # Killing m1 with KILL_BOTH also kills m2 collaterally; m3 remains surviving.
        mutants = [
            Mutant(
                mutant_id="demo.ops.x_add__mutmut_1",
                file_path=src_file,
                lineno=2,
                original_line="    return a + b",
                mutated_line="    return a - b",
            ),
            Mutant(
                mutant_id="demo.ops.x_add__mutmut_2",
                file_path=src_file,
                lineno=2,
                original_line="    return a + b",
                mutated_line="    return a * b",
            ),
            Mutant(
                mutant_id="demo.ops.x_add__mutmut_3",
                file_path=src_file,
                lineno=2,
                original_line="    return a + b",
                mutated_line="    return a + b + 1",
            ),
        ]
        observed_fetch_diffs: list[bool] = []

        class _FetchDiffsTrackingEngine:
            def run(
                self,
                project_dir: Path,
                source_pkg: str,
                test_dir: Path,
                *,
                covered_only: bool = True,
                timeout_s: int = 120,
                fetch_diffs: bool = True,
            ) -> MutationRunResult:
                _ = (project_dir, source_pkg, covered_only, timeout_s)
                observed_fetch_diffs.append(fetch_diffs)
                combined = "\n".join(
                    p.read_text(encoding="utf-8") for p in test_dir.glob("test_*.py")
                )
                surviving: list[Mutant] = []
                killed = 0
                for m in mutants:
                    if m.mutant_id.endswith(("_1", "_2")) and "KILL_BOTH" in combined:
                        killed += 1
                        continue
                    if not fetch_diffs:
                        surviving.append(
                            Mutant(
                                mutant_id=m.mutant_id,
                                file_path=m.file_path,
                                lineno=0,
                                original_line="",
                                mutated_line="",
                            )
                        )
                    else:
                        surviving.append(m)
                return MutationRunResult(
                    total_mutants=len(mutants),
                    killed_count=killed,
                    surviving_mutants=tuple(surviving),
                )

        # Phase A (1 SLM) -> m1 killed + m2 collaterally killed (1 SLM) -> m2 skipped (0 calls)
        # -> m3 attempt 0 (1 SLM, survives -> escalates) -> m3 attempt 1 (1 LLM, survives).
        slm = FakeModelClient(
            [
                "```python\ndef test_base():\n    assert True\n```",
                "```python\ndef test_kill_both():\n    # KILL_BOTH\n    assert True\n```",
                "```python\ndef test_m3_weak1():\n    # KILL_BOTH\n    assert True\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            ["```python\ndef test_m3_weak2():\n    # KILL_BOTH\n    assert True\n```"],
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
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_mutant_rounds=1),
            budget=BudgetConfig(max_rounds=3, max_mutants_per_symbol=5),
            mutation=MutationConfig(batch_size=1),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_mutant_rounds=1),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
            mutation_engine=_FetchDiffsTrackingEngine(),
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.total_mutants == 3
        assert res.killed_mutants == 2  # both m1 and collateral m2 counted
        assert res.surviving_mutants == 1  # only m3 remains
        assert res.slm_calls == 3  # Phase A + m1 + m3 attempt 0 (m2 skipped)
        assert res.llm_calls == 1  # m3 attempt 1 after escalation
        # Initial run uses fetch_diffs=True; all re-check runs use fetch_diffs=False.
        assert observed_fetch_diffs[0] is True
        assert len(observed_fetch_diffs) == 4
        assert all(flag is False for flag in observed_fetch_diffs[1:])

    def test_phase_a_stagnation_early_stop_in_slm_only(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        dup = "```python\ndef test_same_fail():\n    assert 1 == 2\n```"
        slm = FakeModelClient([dup] * 6, model_id="fake-slm", tier=Tier.SLM)
        llm = FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM)
        runner = _ScriptedRunner(
            [RunResult(passed=False, exit_code=1, error_kind=ErrorKind.ASSERTION)] * 6
        )
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="slm_only"),
            budget=BudgetConfig(max_cost_usd=1.0, max_rounds=6),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_fail_rounds=100),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is False
        assert res.slm_calls == 2
        assert res.llm_calls == 0

    def test_phase_a_stagnation_does_not_block_c3_escalation(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        dup = "```python\ndef test_same_fail():\n    assert 1 == 2\n```"
        slm = FakeModelClient([dup, dup], model_id="fake-slm", tier=Tier.SLM)
        llm = FakeModelClient(
            ["```python\ndef test_llm_fixed():\n    assert 1 + 2 == 3\n```"],
            model_id="gpt-4o",
            tier=Tier.LLM,
        )
        runner = _ScriptedRunner(
            [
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
            routing=RoutingConfig(mode="cascaded", max_fail_rounds=2),
            budget=BudgetConfig(max_cost_usd=1.0, max_rounds=6),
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

    def test_aborted_mutation_run_does_not_credit_false_kills(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        mutant = Mutant(
            mutant_id="m_surv_1",
            file_path=src_file,
            lineno=2,
            original_line="    return a + b",
            mutated_line="    return a - b",
        )

        class _AbortedOnVerifyEngine:
            def __init__(self) -> None:
                self.calls = 0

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
                self.calls += 1
                if self.calls == 1:
                    return MutationRunResult(
                        total_mutants=1, killed_count=0, surviving_mutants=(mutant,)
                    )
                return MutationRunResult(
                    total_mutants=0, killed_count=0, surviving_mutants=(), aborted=True
                )

        slm = FakeModelClient(
            [
                "```python\ndef test_a():\n    assert 1 + 2 == 3\n```",
                "```python\ndef test_b():\n    assert 2 + 2 == 4\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            ["```python\ndef test_c():\n    assert 3 + 2 == 5\n```"],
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
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=PyMutRouteConfig(),
            mutation_engine=_AbortedOnVerifyEngine(),
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.killed_mutants == 0
        assert res.surviving_mutants == 1
        assert res.timing.wall_total_s >= 0.0
        assert res.timing.mutmut_init_s >= 0.0
        assert res.timing.mutmut_exec_s >= 0.0

    def test_model_client_error_in_phase_b_preserves_phase_a_progress(self, tmp_path: Path) -> None:
        from pymutroute.models.openai_compat import ModelClientError

        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        mutant = Mutant(
            mutant_id="m_surv_err",
            file_path=src_file,
            lineno=2,
            original_line="    return a + b",
            mutated_line="    return a - b",
        )
        call_num = 0

        def flaky(_messages: list[object]) -> str:
            nonlocal call_num
            call_num += 1
            if call_num == 1:
                return "```python\ndef test_phase_a():\n    assert 1 + 2 == 3\n```"
            raise ModelClientError("simulated phase B failure")

        slm = FakeModelClient(flaky, model_id="fake-slm", tier=Tier.SLM)  # type: ignore[arg-type]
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
        engine = _FakeMutationEngine([mutant], {})
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=PyMutRouteConfig(),
            mutation_engine=engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is True
        assert "def test_phase_a():" in res.best_test_code
        assert res.slm_calls == 1
        assert any("model_client_error:" in r for r in res.escalation_reasons)
        assert res.timing.phase_a_slm_s >= 0.0

    def test_batch_mutant_killing_and_partial_kill_carryover(self, tmp_path: Path) -> None:
        from pymutroute.agent import build_batch_mutant_kill_prompt, group_mutants_for_batch

        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        m1 = Mutant("m1", src_file, 2, "return a + b", "return a - b", operator="ArithOp")
        m2 = Mutant("m2", src_file, 2, "return a + b", "return a * b", operator="ArithOp")
        m3 = Mutant("m3", src_file, 2, "return a + b", "return 0", operator="Return")

        # batch_size=1 matches v1 single-mutant ordering.
        assert [len(b) for b in group_mutants_for_batch([m3, m1, m2], batch_size=1)] == [1, 1, 1]
        assert [b[0].mutant_id for b in group_mutants_for_batch([m3, m1, m2], batch_size=1)] == [
            "m3",
            "m1",
            "m2",
        ]
        grouped = group_mutants_for_batch([m3, m1, m2], batch_size=2)
        assert [m.mutant_id for m in grouped[0]] == ["m1", "m2"]
        assert [m.mutant_id for m in grouped[1]] == ["m3"]

        prompt = build_batch_mutant_kill_prompt(ctx, "def test_a(): pass", [m1, m2])
        assert "M1: `m1`" in prompt[1].content
        assert "M2: `m2`" in prompt[1].content

        # SLM kills only m1; escalated LLM finishes m2 on the next attempt in the same batch.
        slm = FakeModelClient(
            [
                "```python\ndef test_init():\n    assert 1 == 1\n```",
                "```python\ndef test_kill_m1():\n    assert 'KILL_M1' == 'KILL_M1'\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            [
                "```python\ndef test_kill_both():\n    # KILL_M1 KILL_M2\n    assert True\n```",
            ],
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
        engine = _FakeMutationEngine([m1, m2], {"m1": "KILL_M1", "m2": "KILL_M2"})
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_mutant_rounds=1),
        )
        cfg = cfg.model_copy(update={"mutation": cfg.mutation.model_copy(update={"batch_size": 2})})
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_mutant_rounds=1),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
            mutation_engine=engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.killed_mutants == 2
        assert res.surviving_mutants == 0
        assert res.slm_calls == 2  # 1 init + 1 batch attempt killing m1
        assert res.llm_calls == 1  # escalated to finish m2
        assert res.escalations == 1

    def test_phase_a_coverage_patience_early_stop(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        slm = FakeModelClient(
            [f"```python\ndef test_p{i}():\n    assert {i} == {i}\n```" for i in range(6)],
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
                    coverage=CoverageReport(line_coverage_pct=60.0, branch_coverage_pct=50.0),
                )
            ]
            * 6
        )
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="slm_only"),
            budget=BudgetConfig(
                max_cost_usd=1.0,
                max_rounds=6,
                early_stop_min_cov_delta=1.0,
                early_stop_cov_patience=2,
            ),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_fail_rounds=10),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is True
        assert res.slm_calls == 3  # 1 initial passing + 2 flat-coverage rounds

    def test_phase_a_repeated_error_signature_early_stop(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        slm = FakeModelClient(
            [
                "```python\nimport foo\ndef test_a(): assert True\n```",
                "```python\nimport foo  # retry\ndef test_b(): assert True\n```",
                "```python\ndef test_c(): assert True\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM)
        err = RunResult(
            passed=False,
            exit_code=2,
            error_kind=ErrorKind.IMPORT,
            error_message="ModuleNotFoundError: foo\ndetails differ",
        )
        err2 = RunResult(
            passed=False,
            exit_code=2,
            error_kind=ErrorKind.IMPORT,
            error_message="ModuleNotFoundError: foo\nother traceback line",
        )
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="slm_only"),
            budget=BudgetConfig(max_cost_usd=1.0, max_rounds=6),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_fail_rounds=10),
            runner=_ScriptedRunner([err, err2]),
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.passed is False
        assert res.slm_calls == 2

    def test_phase_b_target_ms_early_stop(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        surv = Mutant("m_last", src_file, 2, "return a + b", "return a - b")
        engine = _FakeMutationEngine([surv], {}, initial_killed=9)  # 9/10 = 90.0%

        slm = FakeModelClient(
            ["```python\ndef test_init():\n    assert 1 + 1 == 2\n```"],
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
        cfg = PyMutRouteConfig(
            budget=BudgetConfig(max_cost_usd=1.0, early_stop_target_ms_pct=90.0),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
            mutation_engine=engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.killed_mutants == 9
        assert res.surviving_mutants == 1
        assert res.slm_calls == 1  # Phase A only; Phase B skipped at 90% MS
        assert res.llm_calls == 0

    def test_phase_b_zero_kill_llm_batch_early_stop(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        m1 = Mutant("m1", src_file, 2, "return a + b", "return a - b")
        m2 = Mutant("m2", src_file, 2, "return a + b", "return a * b")
        engine = _FakeMutationEngine([m1, m2], {})  # nothing kills either mutant

        slm = FakeModelClient(
            [
                "```python\ndef test_init():\n    assert 1 == 1\n```",
                "```python\ndef test_m1_slm():\n    assert 1 == 1\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            ["```python\ndef test_m1_llm():\n    assert 1 == 1\n```"],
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
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_mutant_rounds=1),
            budget=BudgetConfig(max_cost_usd=1.0, early_stop_zero_kill_batches=1),
            mutation=MutationConfig(batch_size=1),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_mutant_rounds=1),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
            mutation_engine=engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.killed_mutants == 0
        assert res.surviving_mutants == 2
        assert res.slm_calls == 2  # Phase A + batch 1 SLM (batch 2 skipped)
        assert res.llm_calls == 1  # batch 1 LLM killed 0 -> stopped early

    def test_c2_early_stop_avoids_calling_filter_past_max_mutants(self, tmp_path: Path) -> None:
        from pymutroute.types import FilterVerdict

        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        mutants = [
            Mutant(f"m_{i}", src_file, 2, "return a + b", f"return a - b + {i}")
            for i in range(1, 7)
        ]

        class _CountingFilter:
            def __init__(self) -> None:
                self.calls = 0

            def is_equivalent(
                self, mutant: Mutant, context: CodeContext | None = None
            ) -> FilterVerdict:
                _ = (mutant, context)
                self.calls += 1
                return FilterVerdict(
                    is_equivalent=False, stage=2, confidence=0.9, reason="killable"
                )

        flt = _CountingFilter()
        slm = FakeModelClient(
            ["```python\ndef test_base():\n    assert True\n```"] * 3,
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="slm_only", max_mutant_rounds=1),
            budget=BudgetConfig(max_rounds=1, max_mutants_per_symbol=2),
            mutation=MutationConfig(batch_size=2),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM),
            router=SlmOnlyPolicy(),
            runner=_ScriptedRunner(
                [
                    RunResult(
                        passed=True,
                        exit_code=0,
                        error_kind=ErrorKind.NONE,
                        coverage=CoverageReport(line_coverage_pct=100.0),
                    )
                ]
            ),
            eq_filter=flt,
            config=cfg,
            mutation_engine=_FakeMutationEngine(mutants, {}),
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert flt.calls == 2
        assert res.scanned_mutants == 2
        assert res.capped_mutants == 4

    def test_phase_b_duplicate_candidate_skips_pytest_and_mutmut(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        m1 = Mutant("m1", src_file, 2, "return a + b", "return a - b")

        base_code = "def test_base():\n    assert 1 + 2 == 3"
        kill_code = "def test_kill():\n    # KILL_M1\n    assert 1 + 2 == 3"
        slm = FakeModelClient(
            [f"```python\n{base_code}\n```", f"```python\n{base_code}\n```"],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient([f"```python\n{kill_code}\n```"], model_id="gpt-4o", tier=Tier.LLM)

        class _CountingRunner:
            def __init__(self) -> None:
                self.calls = 0

            def run(
                self,
                project_dir: Path,
                test_file: Path,
                source_pkg: str,
                timeout_s: float = 30.0,
            ) -> RunResult:
                _ = (project_dir, test_file, source_pkg, timeout_s)
                self.calls += 1
                return RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                )

        runner = _CountingRunner()
        engine = _FakeMutationEngine([m1], {"m1": "KILL_M1"})
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_mutant_rounds=1),
            budget=BudgetConfig(max_cost_usd=1.0),
            mutation=MutationConfig(batch_size=1),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_mutant_rounds=1),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
            mutation_engine=engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.killed_mutants == 1
        assert res.escalations == 1
        assert runner.calls == 2  # Phase A + LLM kill (SLM duplicate skipped!)
        assert engine.calls == 2  # initial scan + LLM verify (SLM duplicate skipped!)

    def test_phase_b_cov_regression_skips_mutmut_verify(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        m1 = Mutant("m1", src_file, 2, "return a + b", "return a - b")

        slm = FakeModelClient(
            [
                "```python\ndef test_base():\n    assert True\n```",
                "```python\ndef test_regressed():\n    assert 2 == 2\n```",
            ],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            ["```python\ndef test_good():\n    # KILL_M1\n    assert True\n```"],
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
                ),
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=50.0),
                ),
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                ),
            ]
        )
        engine = _FakeMutationEngine([m1], {"m1": "KILL_M1"})
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_mutant_rounds=1),
            budget=BudgetConfig(max_cost_usd=1.0),
            mutation=MutationConfig(batch_size=1),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_mutant_rounds=1),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
            mutation_engine=engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.killed_mutants == 1
        assert engine.calls == 2  # initial scan + LLM verify (regressed SLM skipped mutmut!)

    def test_phase_a_symbol_local_cov_delta_and_scoped_prompt(self, tmp_path: Path) -> None:
        from pymutroute.agent.prompts import build_coverage_prompt
        from pymutroute.types import FileCoverage

        src_file = tmp_path / "ops.py"
        src_file.write_text(
            "def add(a: int, b: int) -> int:\n"
            "    if a > 0:\n"
            "        return a + b\n"
            "    return b\n"
            "def other():\n"
            "    return 1\n",
            encoding="utf-8",
        )
        sym = Symbol(
            name="add",
            qualname="add",
            module="demo.ops",
            file_path=src_file,
            lineno=1,
            end_lineno=4,
            kind="function",
        )
        ctx = _make_context(sym)

        cov_r1 = CoverageReport(
            line_coverage_pct=10.0,
            branch_coverage_pct=0.0,
            missed_lines=(4, 6),
            missed_branches=((2, 4), (5, 6)),
            file_reports=(
                FileCoverage(
                    file_path=str(src_file),
                    covered_lines=(1, 2),
                    missed_lines=(3, 4, 6),
                    missed_branches=((2, 4), (5, 6)),
                ),
            ),
        )
        prompt = build_coverage_prompt(ctx, "def test_a(): pass", cov_r1)
        assert "Missed lines: 3, 4" in prompt[1].content
        assert "Missed lines: 3, 4, 6" not in prompt[1].content
        assert "Missed branches: 2->4" in prompt[1].content
        assert "5->6" not in prompt[1].content
        assert "50.0%" in prompt[1].content

        # Package line_coverage_pct barely moves (+0.1%), but symbol-local jumps 50% -> 75% (+25%),
        # which MUST reset Phase A coverage patience!
        cov_r2 = CoverageReport(
            line_coverage_pct=10.1,
            branch_coverage_pct=0.0,
            file_reports=(
                FileCoverage(
                    file_path=str(src_file),
                    covered_lines=(1, 2, 3),
                    missed_lines=(4,),
                ),
            ),
        )
        cov_r3 = CoverageReport(
            line_coverage_pct=10.1,
            branch_coverage_pct=0.0,
            file_reports=(
                FileCoverage(
                    file_path=str(src_file),
                    covered_lines=(1, 2, 3),
                    missed_lines=(4,),
                ),
            ),
        )
        slm = FakeModelClient(
            [f"```python\ndef test_p{i}():\n    assert {i} == {i}\n```" for i in range(4)],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="slm_only"),
            budget=BudgetConfig(
                max_cost_usd=1.0,
                max_rounds=4,
                early_stop_min_cov_delta=5.0,
                early_stop_cov_patience=1,
            ),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM),
            router=CascadedPolicy(max_fail_rounds=10),
            runner=_ScriptedRunner(
                [
                    RunResult(passed=True, exit_code=0, error_kind=ErrorKind.NONE, coverage=c)
                    for c in (cov_r1, cov_r2, cov_r3)
                ]
            ),
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.slm_calls == 3  # r1 (50%) -> r2 (+25%, resets patience) -> r3 (0%, stops!)

    def test_phase_b_tier_carryover_and_single_llm_zero_kill_attempt(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)
        m1 = Mutant("m1", src_file, 2, "return a + b", "return a - b")
        m2 = Mutant("m2", src_file, 2, "return a + b", "return a * b")

        # Phase A fails once on SLM -> escalates to LLM -> passes.
        # Phase B batches 1 and 2 must carry forward LLM tier (skipping redundant SLM probes)
        # and LLM zero-kill passing candidate on batch 2 must NOT retry LLM a second time.
        slm = FakeModelClient(
            ["```python\ndef test_fail():\n    assert 1 == 2\n```"],
            model_id="fake-slm",
            tier=Tier.SLM,
        )
        llm = FakeModelClient(
            [
                "```python\ndef test_base():\n    assert True\n```",
                "```python\ndef test_kill_m1():\n    # KILL_M1\n    assert True\n```",
                "```python\ndef test_weak_m2():\n    # no kill\n    assert True\n```",
            ],
            model_id="gpt-4o",
            tier=Tier.LLM,
        )
        runner = _ScriptedRunner(
            [
                RunResult(passed=False, exit_code=1, error_kind=ErrorKind.ASSERTION),
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                ),
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                ),
                RunResult(
                    passed=True,
                    exit_code=0,
                    error_kind=ErrorKind.NONE,
                    coverage=CoverageReport(line_coverage_pct=100.0),
                ),
            ]
        )
        engine = _FakeMutationEngine([m1, m2], {"m1": "KILL_M1"})
        cfg = PyMutRouteConfig(
            routing=RoutingConfig(mode="cascaded", max_fail_rounds=1, max_mutant_rounds=1),
            budget=BudgetConfig(max_cost_usd=1.0, early_stop_zero_kill_batches=2),
            mutation=MutationConfig(batch_size=1),
        )
        agent = TestGenAgent(
            slm_client=slm,
            llm_client=llm,
            router=CascadedPolicy(max_fail_rounds=1, max_mutant_rounds=1),
            runner=runner,
            eq_filter=NoOpEquivalenceFilter(),
            config=cfg,
            mutation_engine=engine,
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")

        assert res.slm_calls == 1  # Phase A only; skipped in Phase B after Phase A escalated!
        assert res.llm_calls == 3  # Phase A LLM + batch 1 kill + single batch 2 LLM attempt
        assert res.killed_mutants == 1
        assert res.surviving_mutants == 1

    def test_timing_mutmut_show_s_populated_from_engine_result(self, tmp_path: Path) -> None:
        src_file = tmp_path / "ops.py"
        src_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        sym = _make_symbol(src_file)
        ctx = _make_context(sym)

        class _ShowTimedEngine:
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
                return MutationRunResult(
                    total_mutants=1,
                    killed_count=1,
                    surviving_mutants=(),
                    aborted=False,
                    show_s=0.42,
                )

        agent = TestGenAgent(
            slm_client=FakeModelClient(
                ["```python\ndef test_a():\n    assert True\n```"],
                model_id="fake-slm",
                tier=Tier.SLM,
            ),
            llm_client=FakeModelClient([], model_id="gpt-4o", tier=Tier.LLM),
            router=CascadedPolicy(),
            runner=_ScriptedRunner(
                [
                    RunResult(
                        passed=True,
                        exit_code=0,
                        error_kind=ErrorKind.NONE,
                        coverage=CoverageReport(line_coverage_pct=100.0),
                    )
                ]
            ),
            eq_filter=NoOpEquivalenceFilter(),
            config=PyMutRouteConfig(),
            mutation_engine=_ShowTimedEngine(),
        )
        res = agent.run(sym, ctx, project_dir=tmp_path, source_pkg="demo")
        assert res.timing.mutmut_show_s == pytest.approx(0.42)
        assert res.timing.mutmut_init_s == 0.0
