"""Execution-guided test-generation agent loop (generate -> run -> repair -> coverage -> kill)."""

from __future__ import annotations

import contextlib
import inspect
import logging
import re
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pymutroute.agent.code_extract import extract_python_code, validate_python_syntax
from pymutroute.agent.prompts import (
    build_batch_mutant_kill_prompt,
    build_coverage_prompt,
    build_initial_test_prompt,
    build_repair_prompt,
)
from pymutroute.config import PyMutRouteConfig
from pymutroute.models.base import ModelClient
from pymutroute.models.openai_compat import ModelClientError
from pymutroute.mutation.base import EquivalenceFilter, MutationEngine, MutationRunResult
from pymutroute.mutation.engine import _parse_mutant_target_symbol
from pymutroute.router.base import RoutingDecision, RoutingPolicy
from pymutroute.runner.base import TestRunner
from pymutroute.types import (
    CodeContext,
    Completion,
    CoverageReport,
    ErrorKind,
    Message,
    Mutant,
    RunResult,
    Symbol,
    TaskState,
    Tier,
    TimingBreakdown,
)

logger = logging.getLogger(__name__)

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9_]+")


@dataclass(frozen=True)
class AgentResult:
    """Immutable outcome of running ``TestGenAgent`` on a single target symbol."""

    symbol: Symbol
    best_test_code: str
    passed: bool
    coverage: CoverageReport
    total_mutants: int
    killed_mutants: int
    filtered_equivalent_mutants: int
    surviving_mutants: int
    slm_calls: int
    llm_calls: int
    escalations: int
    escalation_reasons: tuple[str, ...]
    total_cost_usd: float
    total_tokens: int
    elapsed_s: float
    scanned_mutants: int = 0
    capped_mutants: int = 0
    timing: TimingBreakdown = field(default_factory=TimingBreakdown)


def _safe_test_filename(symbol: Symbol) -> str:
    """Build a deterministic, pytest-discoverable filename for ``symbol``."""
    raw = f"{symbol.module}_{symbol.qualname}".replace(".", "_")
    clean = _SAFE_NAME_RE.sub("_", raw).strip("_") or "symbol"
    return f"test_{clean}.py"


def _engine_supports_fetch_diffs(engine: MutationEngine) -> bool:
    """Return True if ``engine.run`` accepts a ``fetch_diffs`` keyword argument."""
    try:
        sig = inspect.signature(engine.run)
    except (TypeError, ValueError):
        return False
    return any(
        param.kind == inspect.Parameter.VAR_KEYWORD or param.name == "fetch_diffs"
        for param in sig.parameters.values()
    )


def _mutant_id_belongs_to_symbol(mutant_id: str, symbol: Symbol) -> bool:
    """Cheaply test from a mutmut 3.x mutant ID whether it may target ``symbol``."""
    parsed = _parse_mutant_target_symbol(mutant_id)
    if parsed is None:
        return True
    class_chain, func_name = parsed
    qualname = ".".join((*class_chain, func_name))
    return qualname == symbol.qualname or qualname.startswith(f"{symbol.qualname}.")


def _mutant_belongs_to_symbol(
    mutant: Mutant,
    symbol: Symbol,
    *,
    known_target_ids: set[str] | frozenset[str] | None = None,
) -> bool:
    """Return True if ``mutant`` targets ``symbol``'s source file and line span."""
    if known_target_ids is not None and mutant.mutant_id in known_target_ids:
        return True
    mutant_posix = mutant.file_path.as_posix()
    symbol_resolved = symbol.file_path.resolve()
    symbol_posix = symbol_resolved.as_posix()
    same_file = (
        mutant.file_path == symbol.file_path
        or mutant.file_path.resolve() == symbol_resolved
        or (not mutant.file_path.is_absolute() and symbol_posix.endswith(f"/{mutant_posix}"))
    )
    if not same_file:
        return False
    if mutant.lineno > 0:
        if symbol.end_lineno >= symbol.lineno > 0:
            return symbol.lineno <= mutant.lineno <= symbol.end_lineno
        return True
    parsed = _parse_mutant_target_symbol(mutant.mutant_id)
    if parsed is not None:
        class_chain, func_name = parsed
        qualname = ".".join((*class_chain, func_name))
        return qualname == symbol.qualname or qualname.startswith(f"{symbol.qualname}.")
    return False


def _symbol_line_coverage_pct(symbol: Symbol, coverage: CoverageReport) -> float:
    """Return symbol-local line coverage when per-file data is available, else package total."""
    target_resolved = symbol.file_path.resolve()
    target_posix = target_resolved.as_posix()

    for file_cov in coverage.file_reports:
        cov_posix = Path(file_cov.file_path).as_posix()
        if (
            cov_posix == target_posix
            or target_posix.endswith(f"/{cov_posix}")
            or cov_posix.endswith(f"/{symbol.file_path.name}")
        ):
            if symbol.end_lineno >= symbol.lineno > 0:
                covered = [
                    ln for ln in file_cov.covered_lines if symbol.lineno <= ln <= symbol.end_lineno
                ]
                missed = [
                    ln for ln in file_cov.missed_lines if symbol.lineno <= ln <= symbol.end_lineno
                ]
            else:
                covered = list(file_cov.covered_lines)
                missed = list(file_cov.missed_lines)
            total = len(covered) + len(missed)
            if total > 0:
                return round(100.0 * len(covered) / total, 2)
    return coverage.line_coverage_pct


def _coverage_rank(symbol: Symbol, coverage: CoverageReport) -> tuple[float, float, float]:
    """Ranking key to select the best passing test suite."""
    return (
        _symbol_line_coverage_pct(symbol, coverage),
        coverage.line_coverage_pct,
        coverage.branch_coverage_pct,
    )


def _covered_lines_for_symbol(symbol: Symbol, coverage: CoverageReport) -> set[int] | None:
    """Extract covered line numbers for ``symbol``'s source file if per-file data exists."""
    target_resolved = symbol.file_path.resolve()
    target_posix = target_resolved.as_posix()
    for file_cov in coverage.file_reports:
        cov_posix = Path(file_cov.file_path).as_posix()
        if (
            cov_posix == target_posix
            or target_posix.endswith(f"/{cov_posix}")
            or cov_posix.endswith(f"/{symbol.file_path.name}")
        ):
            return set(file_cov.covered_lines)
    return None


def group_mutants_for_batch(
    mutants: Sequence[Mutant],
    batch_size: int = 3,
) -> list[tuple[Mutant, ...]]:
    """Group surviving mutants deterministically by proximity and operator for batch killing.

    ``batch_size <= 1`` emits one-element batches preserving exact v1 single-mutant ordering.
    """
    if not mutants:
        return []
    if batch_size <= 1:
        return [(m,) for m in mutants]
    ordered = sorted(
        mutants,
        key=lambda m: (m.file_path.as_posix(), m.operator, m.lineno, m.mutant_id),
    )
    return [tuple(ordered[i : i + batch_size]) for i in range(0, len(ordered), batch_size)]


class TestGenAgent:
    """Execution-guided unit test generation agent integrating C1, C2, and C3."""

    __test__ = False

    def __init__(
        self,
        *,
        slm_client: ModelClient,
        llm_client: ModelClient,
        router: RoutingPolicy,
        runner: TestRunner,
        eq_filter: EquivalenceFilter,
        config: PyMutRouteConfig,
        mutation_engine: MutationEngine | None = None,
        target_coverage_pct: float = 90.0,
    ) -> None:
        self._slm_client = slm_client
        self._llm_client = llm_client
        self._router = router
        self._runner = runner
        self._eq_filter = eq_filter
        self._config = config
        self._mutation_engine = mutation_engine
        self._target_coverage_pct = target_coverage_pct

    def _budget_exhausted(self, spent_usd: float) -> bool:
        """Return True when a positive ``max_cost_usd`` budget cap has been reached."""
        cap = self._config.budget.max_cost_usd
        return cap > 0.0 and spent_usd >= cap

    def _invoke_model(
        self,
        messages: list[Message],
        state: TaskState,
        task_id: str,
    ) -> tuple[Completion, RoutingDecision]:
        """Select tier via C3 router and invoke the corresponding ModelClient."""
        decision = self._router.decide(state)
        if decision.tier == Tier.LLM:
            client = self._llm_client
            endpoint_cfg = self._config.models.llm
        else:
            client = self._slm_client
            endpoint_cfg = self._config.models.slm

        if state.consecutive_failures > 0:
            temperature = min(0.6, endpoint_cfg.temperature + 0.15 * state.consecutive_failures)
            seed: int | None = None
        else:
            temperature = endpoint_cfg.temperature
            seed = endpoint_cfg.seed

        completion = client.complete(
            messages,
            max_tokens=endpoint_cfg.max_tokens,
            temperature=temperature,
            seed=seed,
            task_id=task_id,
        )
        return completion, decision

    def _run_candidate(
        self,
        code: str,
        *,
        tmp_dir: Path,
        test_filename: str,
        project_dir: Path,
        source_pkg: str,
    ) -> RunResult:
        """Fast-check syntax with ``ast.parse`` before invoking the sandbox runner."""
        is_valid, syntax_err = validate_python_syntax(code)
        if not is_valid:
            return RunResult(
                passed=False,
                exit_code=2,
                error_kind=ErrorKind.SYNTAX,
                error_message=syntax_err,
            )

        test_file = tmp_dir / test_filename
        test_file.write_text(code, encoding="utf-8")
        return self._runner.run(
            project_dir,
            test_file,
            source_pkg=source_pkg,
            timeout_s=self._config.runner.timeout_s,
        )

    def _run_mutation_engine(
        self,
        project_dir: Path,
        source_pkg: str,
        mut_dir: Path,
        *,
        covered_only: bool = True,
        fetch_diffs: bool = True,
        target_file: Path | None = None,
        mutant_id_filter: Callable[[str], bool] | None = None,
        max_diffs: int | None = None,
        only_mutant_ids: Sequence[str] | None = None,
    ) -> MutationRunResult:
        """Invoke the configured mutation engine, passing optional flags when supported."""
        assert self._mutation_engine is not None
        kwargs: dict[str, Any] = {"covered_only": covered_only}
        try:
            param_names = set(inspect.signature(self._mutation_engine.run).parameters)
        except (TypeError, ValueError):
            param_names = set()
        if not fetch_diffs and "fetch_diffs" in param_names:
            kwargs["fetch_diffs"] = False
        if target_file is not None and "target_file" in param_names:
            kwargs["target_file"] = target_file
        if mutant_id_filter is not None and "mutant_id_filter" in param_names:
            kwargs["mutant_id_filter"] = mutant_id_filter
        if max_diffs is not None and "max_diffs" in param_names:
            kwargs["max_diffs"] = max_diffs
        if only_mutant_ids is not None and "only_mutant_ids" in param_names:
            kwargs["only_mutant_ids"] = only_mutant_ids
        engine_any: Any = self._mutation_engine
        result: MutationRunResult = engine_any.run(project_dir, source_pkg, mut_dir, **kwargs)
        return result

    def run(
        self,
        symbol: Symbol,
        context: CodeContext,
        *,
        project_dir: Path,
        source_pkg: str,
        task_id: str | None = None,
        initial_cost_usd: float = 0.0,
    ) -> AgentResult:
        """Execute the full generate -> repair -> coverage -> mutant-kill loop for ``symbol``."""
        start_time = time.perf_counter()
        resolved_task_id = task_id or f"{symbol.module}.{symbol.qualname}"
        test_filename = _safe_test_filename(symbol)

        slm_calls = 0
        llm_calls = 0
        escalations = 0
        escalation_reasons: list[str] = []
        total_cost_usd = 0.0
        total_tokens = 0

        best_test_code = ""
        best_coverage = CoverageReport()
        passed = False

        prev_tier: Tier = Tier.SLM
        in_escalated_phase = False

        state = TaskState(
            task_id=resolved_task_id,
            target=symbol,
            round_index=0,
            consecutive_failures=0,
            surviving_mutant_rounds=0,
            cross_file_complexity=context.cross_file_complexity,
            current_tier=Tier.SLM,
            total_cost_usd=initial_cost_usd,
        )

        def _record_call(completion: Completion, decision: RoutingDecision) -> None:
            nonlocal slm_calls, llm_calls, escalations, total_cost_usd, total_tokens
            nonlocal prev_tier, in_escalated_phase
            if decision.tier == Tier.LLM:
                llm_calls += 1
            else:
                slm_calls += 1
            if decision.escalated and (
                not in_escalated_phase or (prev_tier == Tier.SLM and decision.tier == Tier.LLM)
            ):
                escalations += 1
                escalation_reasons.append(f"{decision.trigger}: {decision.reason}")
            prev_tier = decision.tier
            in_escalated_phase = decision.escalated
            total_cost_usd += completion.cost_usd
            total_tokens += completion.prompt_tokens + completion.completion_tokens

        total_mutants = 0
        killed_mutants = 0
        filtered_equivalent_mutants = 0
        surviving_mutants = 0
        scanned_mutants = 0
        capped_mutants = 0

        phase_a_slm_s = 0.0
        phase_a_llm_s = 0.0
        phase_a_pytest_s = 0.0
        mutmut_init_s = 0.0
        mutmut_exec_s = 0.0
        mutmut_show_s = 0.0
        c2_filter_s = 0.0
        phase_b_slm_s = 0.0
        phase_b_llm_s = 0.0
        phase_b_pytest_s = 0.0

        try:
            with tempfile.TemporaryDirectory(prefix="pmr_agent_") as tmp_dir_str:
                tmp_dir = Path(tmp_dir_str)
                last_code = ""
                last_run: RunResult | None = None
                prev_failed_code: str | None = None
                prev_failed_tier: Tier | None = None
                prev_error_sig: tuple[ErrorKind, str] | None = None
                no_cov_gain_rounds = 0
                min_cov_delta = self._config.budget.early_stop_min_cov_delta
                cov_patience = self._config.budget.early_stop_cov_patience

                # -----------------------------------------------------------------
                # Phase A: Initial generation -> Repair -> Coverage improvement
                # -----------------------------------------------------------------
                for round_idx in range(self._config.budget.max_rounds):
                    if self._budget_exhausted(initial_cost_usd + total_cost_usd):
                        logger.warning(
                            "Hard budget cap reached (%.4f >= %.4f USD) during Phase A for %s",
                            initial_cost_usd + total_cost_usd,
                            self._config.budget.max_cost_usd,
                            resolved_task_id,
                        )
                        break

                    if round_idx == 0:
                        messages = build_initial_test_prompt(context)
                    elif last_run is not None and not last_run.passed:
                        messages = build_repair_prompt(context, last_code, last_run)
                    else:
                        messages = build_coverage_prompt(context, best_test_code, best_coverage)

                    t_call = time.perf_counter()
                    completion, decision = self._invoke_model(messages, state, resolved_task_id)
                    call_dt = time.perf_counter() - t_call
                    if decision.tier == Tier.LLM:
                        phase_a_llm_s += call_dt
                    else:
                        phase_a_slm_s += call_dt
                    _record_call(completion, decision)

                    candidate_code = extract_python_code(completion.text)
                    t_run = time.perf_counter()
                    run_result = self._run_candidate(
                        candidate_code,
                        tmp_dir=tmp_dir,
                        test_filename=test_filename,
                        project_dir=project_dir,
                        source_pkg=source_pkg,
                    )
                    phase_a_pytest_s += time.perf_counter() - t_run
                    last_code = candidate_code
                    last_run = run_result

                    if run_result.passed:
                        prev_failed_code = None
                        prev_failed_tier = None
                        prev_error_sig = None
                        was_passed = passed
                        prev_sym_cov = _symbol_line_coverage_pct(symbol, best_coverage)
                        prev_branch_cov = best_coverage.branch_coverage_pct
                        if not passed or _coverage_rank(symbol, run_result.coverage) >= (
                            _coverage_rank(symbol, best_coverage)
                        ):
                            best_test_code = candidate_code
                            best_coverage = run_result.coverage
                        passed = True
                        if was_passed:
                            line_gain = _symbol_line_coverage_pct(symbol, best_coverage) - (
                                prev_sym_cov
                            )
                            branch_gain = best_coverage.branch_coverage_pct - prev_branch_cov
                            if line_gain < min_cov_delta and branch_gain < min_cov_delta:
                                no_cov_gain_rounds += 1
                            else:
                                no_cov_gain_rounds = 0
                        state = replace(
                            state,
                            round_index=round_idx + 1,
                            consecutive_failures=0,
                            current_tier=decision.tier,
                            total_cost_usd=initial_cost_usd + total_cost_usd,
                            line_coverage_pct=best_coverage.line_coverage_pct,
                            branch_coverage_pct=best_coverage.branch_coverage_pct,
                            last_error_kind=ErrorKind.NONE,
                            escalated=state.escalated or decision.escalated,
                            escalation_reason=(
                                decision.reason if decision.escalated else state.escalation_reason
                            ),
                        )
                        if (
                            _symbol_line_coverage_pct(symbol, best_coverage)
                            >= self._target_coverage_pct
                        ):
                            break
                        if no_cov_gain_rounds >= cov_patience:
                            logger.info(
                                "Phase A adaptive early-stop for %s at round %d "
                                "(%d passing rounds below %.2f%% cov delta)",
                                resolved_task_id,
                                round_idx + 1,
                                no_cov_gain_rounds,
                                min_cov_delta,
                            )
                            break
                    else:
                        no_cov_gain_rounds = 0
                        state = replace(
                            state,
                            round_index=round_idx + 1,
                            consecutive_failures=state.consecutive_failures + 1,
                            current_tier=decision.tier,
                            total_cost_usd=initial_cost_usd + total_cost_usd,
                            last_error_kind=run_result.error_kind,
                            escalated=state.escalated or decision.escalated,
                            escalation_reason=(
                                decision.reason if decision.escalated else state.escalation_reason
                            ),
                        )
                        normalized_code = candidate_code.strip()
                        first_err = (
                            run_result.error_message.strip().splitlines()[0]
                            if run_result.error_message.strip()
                            else ""
                        )
                        err_sig = (run_result.error_kind, first_err)
                        is_stagnant = (
                            prev_failed_code is not None
                            and prev_failed_tier == decision.tier
                            and (
                                normalized_code == prev_failed_code
                                or (bool(first_err) and err_sig == prev_error_sig)
                            )
                        )
                        prev_failed_code = normalized_code
                        prev_failed_tier = decision.tier
                        prev_error_sig = err_sig
                        if is_stagnant and self._router.decide(state).tier == decision.tier:
                            logger.info(
                                "Phase A stagnation early-stop for %s at round %d "
                                "(stagnant failing candidate on %s)",
                                resolved_task_id,
                                round_idx + 1,
                                decision.tier.value,
                            )
                            break

                # -----------------------------------------------------------------
                # Phase B: Mutation testing + C2 equivalence filter + Mutant killing
                # -----------------------------------------------------------------
                if self._mutation_engine is not None and passed and best_test_code:
                    mut_dir = tmp_dir / "mut_tests"
                    mut_dir.mkdir(parents=True, exist_ok=True)
                    mut_test_file = mut_dir / test_filename
                    mut_test_file.write_text(best_test_code, encoding="utf-8")

                    max_mutants = self._config.budget.max_mutants_per_symbol
                    scan_limit = max_mutants * 2 if max_mutants > 0 else None
                    open_session_fn = (
                        getattr(self._mutation_engine, "open_session", None)
                        if self._config.mutation.persistent_session
                        else None
                    )
                    with contextlib.ExitStack() as stack:
                        session: Any = None
                        if callable(open_session_fn):
                            session = stack.enter_context(
                                open_session_fn(
                                    project_dir,
                                    source_pkg,
                                    target_file=symbol.file_path,
                                    incremental=self._config.mutation.incremental,
                                )
                            )

                        t_mut = time.perf_counter()
                        if session is not None:
                            mut_run = session.run_scan(
                                mut_dir,
                                covered_only=True,
                                fetch_diffs=True,
                                mutant_id_filter=lambda mid: _mutant_id_belongs_to_symbol(
                                    mid, symbol
                                ),
                                max_diffs=scan_limit,
                            )
                        else:
                            mut_run = self._run_mutation_engine(
                                project_dir,
                                source_pkg,
                                mut_dir,
                                covered_only=True,
                                fetch_diffs=True,
                                target_file=symbol.file_path,
                                mutant_id_filter=lambda mid: _mutant_id_belongs_to_symbol(
                                    mid, symbol
                                ),
                                max_diffs=scan_limit,
                            )
                        scan_dt = time.perf_counter() - t_mut
                        mutmut_show_s += mut_run.show_s
                        mutmut_init_s += max(0.0, scan_dt - mut_run.show_s)
                        target_surviving = [
                            m
                            for m in mut_run.surviving_mutants
                            if _mutant_belongs_to_symbol(m, symbol)
                        ]
                        initial_killed = mut_run.killed_count
                        total_mutants = initial_killed + len(target_surviving)
                        killed_mutants = initial_killed

                        mutants_to_scan = (
                            target_surviving[:scan_limit]
                            if scan_limit is not None
                            else target_surviving
                        )

                        actionable_all: list[Mutant] = []
                        filtered_equivalent_ids: set[str] = set()
                        actually_scanned = 0
                        t_c2 = time.perf_counter()
                        for mutant in mutants_to_scan:
                            if self._budget_exhausted(initial_cost_usd + total_cost_usd):
                                logger.warning(
                                    "Hard budget cap reached (%.4f >= %.4f USD) "
                                    "during C2 filter for %s",
                                    initial_cost_usd + total_cost_usd,
                                    self._config.budget.max_cost_usd,
                                    resolved_task_id,
                                )
                                break
                            verdict = self._eq_filter.is_equivalent(mutant, context)
                            actually_scanned += 1
                            if verdict.slm_calls > 0:
                                slm_calls += verdict.slm_calls
                                total_tokens += verdict.prompt_tokens + verdict.completion_tokens
                                total_cost_usd += verdict.cost_usd
                                state = replace(
                                    state, total_cost_usd=initial_cost_usd + total_cost_usd
                                )
                            if verdict.is_equivalent:
                                filtered_equivalent_mutants += 1
                                filtered_equivalent_ids.add(mutant.mutant_id)
                            else:
                                actionable_all.append(mutant)
                                if max_mutants > 0 and len(actionable_all) >= max_mutants:
                                    break
                        c2_filter_s += time.perf_counter() - t_c2

                        scanned_mutants = actually_scanned
                        if max_mutants > 0:
                            actionable_mutants = actionable_all[:max_mutants]
                        else:
                            actionable_mutants = actionable_all
                        capped_mutants = (len(target_surviving) - scanned_mutants) + (
                            len(actionable_all) - len(actionable_mutants)
                        )

                        current_surviving_ids: set[str] = {m.mutant_id for m in target_surviving}
                        max_kill_attempts = max(2, self._config.routing.max_mutant_rounds + 1)
                        batches = group_mutants_for_batch(
                            actionable_mutants,
                            batch_size=self._config.mutation.batch_size,
                        )
                        target_ms_pct = self._config.budget.early_stop_target_ms_pct
                        zero_kill_limit = self._config.budget.early_stop_zero_kill_batches
                        consecutive_zero_kill_llm_batches = 0
                        phase_a_escalated = state.escalated
                        prev_batch_slm_failed = False

                        for batch in batches:
                            denom_now = total_mutants - filtered_equivalent_mutants
                            if (
                                total_mutants > 0
                                and denom_now > 0
                                and (100.0 * killed_mutants / denom_now) >= target_ms_pct
                            ):
                                logger.info(
                                    "Phase B early-stop for %s: MS %.1f%% >= target %.1f%%",
                                    resolved_task_id,
                                    100.0 * killed_mutants / denom_now,
                                    target_ms_pct,
                                )
                                break
                            if consecutive_zero_kill_llm_batches >= zero_kill_limit:
                                logger.info(
                                    "Phase B early-stop for %s: %d zero-kill LLM batch(es)",
                                    resolved_task_id,
                                    consecutive_zero_kill_llm_batches,
                                )
                                break
                            pending_batch = [
                                m for m in batch if m.mutant_id in current_surviving_ids
                            ]
                            if not pending_batch:
                                continue
                            skip_slm_probe = (
                                self._config.routing.mode in {"cascaded", "predictive"}
                                and self._config.routing.max_mutant_rounds > 0
                                and (phase_a_escalated or prev_batch_slm_failed)
                            )
                            initial_surv_rounds = (
                                self._config.routing.max_mutant_rounds if skip_slm_probe else 0
                            )
                            state = replace(
                                state,
                                surviving_mutant_rounds=initial_surv_rounds,
                                consecutive_failures=0,
                            )
                            seen_batch_candidates: set[str] = {best_test_code.strip()}
                            batch_slm_failed = False
                            last_failed_code: str | None = None
                            last_failed_run: RunResult | None = None
                            batch_killed_any = False
                            batch_used_llm = False

                            for _attempt in range(max_kill_attempts):
                                pending_batch = [
                                    m for m in pending_batch if m.mutant_id in current_surviving_ids
                                ]
                                if not pending_batch:
                                    break
                                if self._budget_exhausted(initial_cost_usd + total_cost_usd):
                                    logger.warning(
                                        "Hard budget cap reached (%.4f >= %.4f USD) "
                                        "during Phase B for %s",
                                        initial_cost_usd + total_cost_usd,
                                        self._config.budget.max_cost_usd,
                                        resolved_task_id,
                                    )
                                    break

                                if last_failed_run is not None and last_failed_code is not None:
                                    messages = build_repair_prompt(
                                        context, last_failed_code, last_failed_run
                                    )
                                    target_desc = ", ".join(
                                        f"`{m.mutant_id}` "
                                        f"(`{m.original_line.strip()}` -> "
                                        f"`{m.mutated_line.strip()}`)"
                                        for m in pending_batch
                                    )
                                    label = "mutant" if len(pending_batch) == 1 else "mutants"
                                    messages.append(
                                        Message(
                                            role="user",
                                            content=(
                                                f"Also ensure the fixed test kills {label} "
                                                f"{target_desc}."
                                            ),
                                        )
                                    )
                                else:
                                    messages = build_batch_mutant_kill_prompt(
                                        context, best_test_code, pending_batch
                                    )

                                task_tag = (
                                    f"{resolved_task_id}:mutant:{pending_batch[0].mutant_id}"
                                    if len(pending_batch) == 1
                                    else f"{resolved_task_id}:batch:{len(pending_batch)}"
                                )
                                t_call = time.perf_counter()
                                completion, decision = self._invoke_model(
                                    messages,
                                    state,
                                    task_tag,
                                )
                                call_dt = time.perf_counter() - t_call
                                if decision.tier == Tier.LLM:
                                    phase_b_llm_s += call_dt
                                    batch_used_llm = True
                                else:
                                    phase_b_slm_s += call_dt
                                _record_call(completion, decision)

                                candidate_code = extract_python_code(completion.text)
                                normalized_candidate = candidate_code.strip()
                                if normalized_candidate in seen_batch_candidates:
                                    if decision.tier == Tier.SLM:
                                        batch_slm_failed = True
                                    state = replace(
                                        state,
                                        round_index=state.round_index + 1,
                                        surviving_mutant_rounds=state.surviving_mutant_rounds + 1,
                                        consecutive_failures=0,
                                        current_tier=decision.tier,
                                        total_cost_usd=initial_cost_usd + total_cost_usd,
                                        last_error_kind=ErrorKind.NONE,
                                        escalated=state.escalated or decision.escalated,
                                        escalation_reason=(
                                            decision.reason
                                            if decision.escalated
                                            else state.escalation_reason
                                        ),
                                    )
                                    if decision.tier == Tier.LLM:
                                        break
                                    continue
                                seen_batch_candidates.add(normalized_candidate)

                                t_run = time.perf_counter()
                                run_result = self._run_candidate(
                                    candidate_code,
                                    tmp_dir=tmp_dir,
                                    test_filename=test_filename,
                                    project_dir=project_dir,
                                    source_pkg=source_pkg,
                                )
                                phase_b_pytest_s += time.perf_counter() - t_run

                                if run_result.passed:
                                    last_failed_code = None
                                    last_failed_run = None
                                    no_cov_regression = _coverage_rank(
                                        symbol, run_result.coverage
                                    ) >= _coverage_rank(symbol, best_coverage)
                                    if not no_cov_regression:
                                        if decision.tier == Tier.SLM:
                                            batch_slm_failed = True
                                        state = replace(
                                            state,
                                            round_index=state.round_index + 1,
                                            surviving_mutant_rounds=(
                                                state.surviving_mutant_rounds + 1
                                            ),
                                            consecutive_failures=0,
                                            current_tier=decision.tier,
                                            total_cost_usd=initial_cost_usd + total_cost_usd,
                                            last_error_kind=ErrorKind.NONE,
                                            escalated=state.escalated or decision.escalated,
                                            escalation_reason=(
                                                decision.reason
                                                if decision.escalated
                                                else state.escalation_reason
                                            ),
                                        )
                                        if decision.tier == Tier.LLM:
                                            break
                                        continue

                                    mut_test_file.write_text(candidate_code, encoding="utf-8")
                                    t_exec = time.perf_counter()
                                    if session is not None:
                                        remaining_run = session.verify_mutants(
                                            candidate_code,
                                            test_filename,
                                            tuple(sorted(current_surviving_ids)),
                                            covered_lines=_covered_lines_for_symbol(
                                                symbol, run_result.coverage
                                            ),
                                        )
                                    else:
                                        remaining_run = self._run_mutation_engine(
                                            project_dir,
                                            source_pkg,
                                            mut_dir,
                                            covered_only=True,
                                            fetch_diffs=False,
                                            target_file=symbol.file_path,
                                            only_mutant_ids=tuple(sorted(current_surviving_ids)),
                                        )
                                    mutmut_exec_s += time.perf_counter() - t_exec
                                    remaining_target_ids = {
                                        m.mutant_id
                                        for m in remaining_run.surviving_mutants
                                        if _mutant_belongs_to_symbol(
                                            m, symbol, known_target_ids=current_surviving_ids
                                        )
                                    }
                                    killed_now = len(current_surviving_ids) - len(
                                        remaining_target_ids
                                    )
                                    if not remaining_run.aborted and killed_now > 0:
                                        batch_killed_any = True
                                        if decision.tier == Tier.SLM:
                                            batch_slm_failed = False
                                        killed_mutants += killed_now
                                        current_surviving_ids = remaining_target_ids
                                        best_test_code = candidate_code
                                        best_coverage = run_result.coverage
                                        seen_batch_candidates = {best_test_code.strip()}
                                        still_pending = [
                                            m
                                            for m in pending_batch
                                            if m.mutant_id in current_surviving_ids
                                        ]
                                        state = replace(
                                            state,
                                            round_index=state.round_index + 1,
                                            surviving_mutant_rounds=(
                                                0
                                                if not still_pending
                                                else state.surviving_mutant_rounds + 1
                                            ),
                                            consecutive_failures=0,
                                            current_tier=decision.tier,
                                            total_cost_usd=initial_cost_usd + total_cost_usd,
                                            line_coverage_pct=best_coverage.line_coverage_pct,
                                            branch_coverage_pct=best_coverage.branch_coverage_pct,
                                            last_error_kind=ErrorKind.NONE,
                                            escalated=state.escalated or decision.escalated,
                                            escalation_reason=(
                                                decision.reason
                                                if decision.escalated
                                                else state.escalation_reason
                                            ),
                                        )
                                        pending_batch = still_pending
                                        if not pending_batch:
                                            break
                                        continue
                                    # Restore best_test_code if no kill or aborted.
                                    mut_test_file.write_text(best_test_code, encoding="utf-8")
                                    if decision.tier == Tier.SLM:
                                        batch_slm_failed = True
                                    state = replace(
                                        state,
                                        round_index=state.round_index + 1,
                                        surviving_mutant_rounds=state.surviving_mutant_rounds + 1,
                                        consecutive_failures=0,
                                        current_tier=decision.tier,
                                        total_cost_usd=initial_cost_usd + total_cost_usd,
                                        last_error_kind=ErrorKind.NONE,
                                        escalated=state.escalated or decision.escalated,
                                        escalation_reason=(
                                            decision.reason
                                            if decision.escalated
                                            else state.escalation_reason
                                        ),
                                    )
                                    if decision.tier == Tier.LLM:
                                        break
                                else:
                                    if decision.tier == Tier.SLM:
                                        batch_slm_failed = True
                                    last_failed_code = candidate_code
                                    last_failed_run = run_result
                                    state = replace(
                                        state,
                                        round_index=state.round_index + 1,
                                        surviving_mutant_rounds=state.surviving_mutant_rounds + 1,
                                        consecutive_failures=state.consecutive_failures + 1,
                                        current_tier=decision.tier,
                                        total_cost_usd=initial_cost_usd + total_cost_usd,
                                        last_error_kind=run_result.error_kind,
                                        escalated=state.escalated or decision.escalated,
                                        escalation_reason=(
                                            decision.reason
                                            if decision.escalated
                                            else state.escalation_reason
                                        ),
                                    )

                            if batch_slm_failed and not (batch_killed_any and not batch_used_llm):
                                prev_batch_slm_failed = True
                            if batch_killed_any:
                                consecutive_zero_kill_llm_batches = 0
                            elif batch_used_llm:
                                consecutive_zero_kill_llm_batches += 1

                        surviving_mutants = len(current_surviving_ids - filtered_equivalent_ids)
        except ModelClientError as exc:
            logger.warning(
                "ModelClientError during %s (%s); preserving accumulated progress "
                "(passed=%s, slm=%d, llm=%d, cost=%.4f)",
                resolved_task_id,
                exc,
                passed,
                slm_calls,
                llm_calls,
                total_cost_usd,
            )
            escalation_reasons.append(f"model_client_error: {exc}")

        elapsed_s = round(time.perf_counter() - start_time, 6)
        timing = TimingBreakdown(
            phase_a_slm_s=round(phase_a_slm_s, 6),
            phase_a_llm_s=round(phase_a_llm_s, 6),
            phase_a_pytest_s=round(phase_a_pytest_s, 6),
            mutmut_init_s=round(mutmut_init_s, 6),
            mutmut_exec_s=round(mutmut_exec_s, 6),
            mutmut_show_s=round(mutmut_show_s, 6),
            c2_filter_s=round(c2_filter_s, 6),
            phase_b_slm_s=round(phase_b_slm_s, 6),
            phase_b_llm_s=round(phase_b_llm_s, 6),
            phase_b_pytest_s=round(phase_b_pytest_s, 6),
            wall_total_s=elapsed_s,
        )
        return AgentResult(
            symbol=symbol,
            best_test_code=best_test_code,
            passed=passed,
            coverage=best_coverage,
            total_mutants=total_mutants,
            killed_mutants=killed_mutants,
            filtered_equivalent_mutants=filtered_equivalent_mutants,
            surviving_mutants=surviving_mutants,
            slm_calls=slm_calls,
            llm_calls=llm_calls,
            escalations=escalations,
            escalation_reasons=tuple(escalation_reasons),
            total_cost_usd=round(total_cost_usd, 10),
            total_tokens=total_tokens,
            elapsed_s=elapsed_s,
            scanned_mutants=scanned_mutants,
            capped_mutants=capped_mutants,
            timing=timing,
        )


__all__ = ["AgentResult", "TestGenAgent"]
