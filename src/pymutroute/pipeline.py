"""End-to-end PyMutRoute pipeline wiring C1 slicer, C2 eq-filter, C3 router, runner, and agent."""

from __future__ import annotations

import csv
import json
import logging
import threading
import time
from collections import defaultdict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from pymutroute.agent.loop import AgentResult, TestGenAgent, _safe_test_filename
from pymutroute.config import PyMutRouteConfig
from pymutroute.logging_utils import LLMCallLogger
from pymutroute.models.base import ModelClient
from pymutroute.models.openai_compat import ModelClientError, OpenAICompatClient
from pymutroute.mutation.base import MutationEngine
from pymutroute.mutation.engine import MutmutEngine
from pymutroute.mutation.stage2_slm import CachedEquivalenceFilter, build_equivalence_filter
from pymutroute.router.policies import build_router
from pymutroute.router.predictive import PredictiveRouterPolicy, precompute_symbol_features
from pymutroute.runner.base import TestRunner
from pymutroute.runner.pytest_runner import PytestSandboxRunner
from pymutroute.slicer.ast_slicer import build_slicer
from pymutroute.types import (
    CodeContext,
    Completion,
    CoverageReport,
    Message,
    Symbol,
    Tier,
    TimingBreakdown,
)

logger = logging.getLogger(__name__)


class _SemaphoreModelClientProxy:
    """Limits concurrent calls to a ModelClient tier during parallel symbol execution."""

    def __init__(self, inner: ModelClient, semaphore: threading.Semaphore) -> None:
        self._inner = inner
        self._semaphore = semaphore

    @property
    def tier(self) -> Tier:
        return self._inner.tier

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        seed: int | None = None,
        task_id: str = "",
    ) -> Completion:
        with self._semaphore:
            return self._inner.complete(
                messages,
                max_tokens=max_tokens,
                temperature=temperature,
                seed=seed,
                task_id=task_id,
            )


class _LoggingModelClientProxy:
    """Thin proxy ensuring injected ModelClients log every completion to ``LLMCallLogger``."""

    def __init__(self, inner: ModelClient, call_logger: LLMCallLogger) -> None:
        self._inner = inner
        self._call_logger = call_logger

    @property
    def tier(self) -> Tier:
        return self._inner.tier

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        seed: int | None = None,
        task_id: str = "",
    ) -> Completion:
        completion = self._inner.complete(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            seed=seed,
            task_id=task_id,
        )
        self._call_logger.log_call(task_id=task_id, messages=messages, completion=completion)
        return completion


@dataclass(frozen=True)
class PipelineReport:
    """Aggregated report returned by ``run_pipeline`` and persisted to ``output_dir``."""

    run_id: str
    output_dir: Path
    project_dir: Path
    source_pkg: str
    results: tuple[AgentResult, ...]
    symbols_processed: int
    symbols_passed: int
    pass_rate: float
    mean_line_coverage_pct: float
    mean_branch_coverage_pct: float
    total_mutants: int
    killed_mutants: int
    filtered_equivalent_mutants: int
    surviving_mutants: int
    mutation_score_pct: float
    slm_calls: int
    llm_calls: int
    slm_resolution_rate: float
    total_escalations: int
    total_cost_usd: float
    total_tokens: int
    elapsed_s: float
    metrics_path: Path
    per_symbol_csv_path: Path
    llm_calls_path: Path
    generated_tests_dir: Path
    config_path: Path
    timing: TimingBreakdown = field(default_factory=TimingBreakdown)


def _wrap_for_logging(client: ModelClient, call_logger: LLMCallLogger) -> ModelClient:
    """Attach JSONL logging proxy unless ``client`` is already bound to ``call_logger``."""
    existing_logger = getattr(client, "_call_logger", None)
    if existing_logger is call_logger:
        return client
    return _LoggingModelClientProxy(client, call_logger)


def _sanitized_config_dict(config: PyMutRouteConfig) -> dict[str, Any]:
    """Return a JSON/YAML-safe config dictionary with model API keys masked."""
    raw = config.model_dump(mode="json")
    models_section = raw.get("models")
    if isinstance(models_section, dict):
        for tier_key in ("slm", "llm"):
            tier_cfg = models_section.get(tier_key)
            if isinstance(tier_cfg, dict) and tier_cfg.get("api_key"):
                tier_cfg["api_key"] = "***"
    return raw


def _filter_package_symbols(symbols: list[Symbol], source_pkg: str) -> list[Symbol]:
    """Keep symbols belonging to ``source_pkg``, falling back to all discovered symbols."""
    pkg = source_pkg.strip().strip(".")
    if not pkg:
        return symbols
    matched = [s for s in symbols if s.module == pkg or s.module.startswith(f"{pkg}.")]
    return matched if matched else symbols


def _aggregate_timing(results: Sequence[AgentResult], wall_total_s: float) -> TimingBreakdown:
    return TimingBreakdown(
        slice_s=round(sum(r.timing.slice_s for r in results), 6),
        phase_a_slm_s=round(sum(r.timing.phase_a_slm_s for r in results), 6),
        phase_a_llm_s=round(sum(r.timing.phase_a_llm_s for r in results), 6),
        phase_a_pytest_s=round(sum(r.timing.phase_a_pytest_s for r in results), 6),
        mutmut_init_s=round(sum(r.timing.mutmut_init_s for r in results), 6),
        mutmut_exec_s=round(sum(r.timing.mutmut_exec_s for r in results), 6),
        mutmut_show_s=round(sum(r.timing.mutmut_show_s for r in results), 6),
        c2_filter_s=round(sum(r.timing.c2_filter_s for r in results), 6),
        phase_b_slm_s=round(sum(r.timing.phase_b_slm_s for r in results), 6),
        phase_b_llm_s=round(sum(r.timing.phase_b_llm_s for r in results), 6),
        phase_b_pytest_s=round(sum(r.timing.phase_b_pytest_s for r in results), 6),
        wall_total_s=round(wall_total_s, 6),
    )


def _write_per_symbol_csv(csv_path: Path, results: Sequence[AgentResult]) -> None:
    """Persist per-symbol execution, coverage, mutation, routing, and timing metrics to CSV."""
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
        "slice_s",
        "phase_a_slm_s",
        "phase_a_llm_s",
        "phase_a_pytest_s",
        "mutmut_total_s",
        "c2_filter_s",
        "phase_b_slm_s",
        "phase_b_llm_s",
        "phase_b_pytest_s",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for res in results:
            t = res.timing
            writer.writerow(
                {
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
                    "total_cost_usd": res.total_cost_usd,
                    "total_tokens": res.total_tokens,
                    "elapsed_s": res.elapsed_s,
                    "slice_s": t.slice_s,
                    "phase_a_slm_s": t.phase_a_slm_s,
                    "phase_a_llm_s": t.phase_a_llm_s,
                    "phase_a_pytest_s": t.phase_a_pytest_s,
                    "mutmut_total_s": round(
                        t.mutmut_init_s + t.mutmut_exec_s + t.mutmut_show_s, 6
                    ),
                    "c2_filter_s": t.c2_filter_s,
                    "phase_b_slm_s": t.phase_b_slm_s,
                    "phase_b_llm_s": t.phase_b_llm_s,
                    "phase_b_pytest_s": t.phase_b_pytest_s,
                }
            )


def run_pipeline(
    project_dir: Path,
    source_pkg: str,
    config: PyMutRouteConfig,
    *,
    output_dir: Path,
    slm_client: ModelClient | None = None,
    llm_client: ModelClient | None = None,
    runner: TestRunner | None = None,
    mutation_engine: MutationEngine | None = None,
) -> PipelineReport:
    """Run the end-to-end PyMutRoute pipeline over a Python project directory.

    Automatically wires C1 (``build_slicer``), C2 (``build_equivalence_filter``),
    C3 (``build_router``), ``MutmutEngine`` (default when ``mutation_engine`` is ``None``),
    ``LLMCallLogger``, ``TestGenAgent``, and exports:
    - ``<output_dir>/config.yaml`` (with API keys masked)
    - ``<output_dir>/generated_tests/``
    - ``<output_dir>/llm_calls.jsonl``
    - ``<output_dir>/metrics.json``
    - ``<output_dir>/per_symbol.csv``
    """
    if config.runner.use_docker:
        raise NotImplementedError(
            "Docker sandbox runner is not implemented yet; set runner.use_docker=False."
        )

    start_time = time.perf_counter()
    resolved_project = Path(project_dir).resolve()
    resolved_output = Path(output_dir).resolve()
    generated_tests_dir = resolved_output / "generated_tests"
    generated_tests_dir.mkdir(parents=True, exist_ok=True)

    sanitized_cfg = _sanitized_config_dict(config)
    config_path = resolved_output / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(sanitized_cfg, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    run_id = resolved_output.name
    call_logger = LLMCallLogger(run_id=run_id, results_dir=resolved_output.parent)

    owned_clients: list[OpenAICompatClient] = []
    try:
        if slm_client is None:
            slm_cfg = config.models.slm
            created_slm = OpenAICompatClient(
                base_url=slm_cfg.base_url,
                model_id=slm_cfg.model,
                tier=Tier.SLM,
                api_key=slm_cfg.api_key,
                timeout_s=slm_cfg.timeout_s,
                max_retries=slm_cfg.max_retries,
                call_logger=call_logger,
            )
            owned_clients.append(created_slm)
            effective_slm: ModelClient = created_slm
        else:
            effective_slm = _wrap_for_logging(slm_client, call_logger)

        if llm_client is None:
            llm_cfg = config.models.llm
            created_llm = OpenAICompatClient(
                base_url=llm_cfg.base_url,
                model_id=llm_cfg.model,
                tier=Tier.LLM,
                api_key=llm_cfg.api_key,
                timeout_s=llm_cfg.timeout_s,
                max_retries=llm_cfg.max_retries,
                call_logger=call_logger,
            )
            owned_clients.append(created_llm)
            effective_llm: ModelClient = created_llm
        else:
            effective_llm = _wrap_for_logging(llm_client, call_logger)

        if config.execution.max_workers > 1:
            effective_slm = _SemaphoreModelClientProxy(
                effective_slm, threading.Semaphore(config.execution.slm_concurrency)
            )
            effective_llm = _SemaphoreModelClientProxy(
                effective_llm, threading.Semaphore(config.execution.llm_concurrency)
            )

        slicer = build_slicer(resolved_project, config.slicing)
        discovered = slicer.discover_symbols(resolved_project)
        target_symbols = _filter_package_symbols(discovered, source_pkg)

        contexts_by_key: dict[str, CodeContext] = {}
        slice_times: dict[str, float] = {}
        for symbol in target_symbols:
            sym_key = f"{symbol.module}.{symbol.qualname}"
            t_slice = time.perf_counter()
            contexts_by_key[sym_key] = slicer.slice(
                symbol, max_tokens=config.slicing.max_context_tokens
            )
            slice_times[sym_key] = round(time.perf_counter() - t_slice, 6)

        router = build_router(config.routing, config.budget)
        if isinstance(router, PredictiveRouterPolicy) and not router.symbol_features:
            router = replace(
                router,
                symbol_features=precompute_symbol_features(target_symbols, contexts_by_key),
                allow_disk_fallback=False,
            )

        eq_filter = build_equivalence_filter(
            config.eq_filter,
            slm_client=effective_slm,
            seed=config.models.slm.seed,
        )
        if config.execution.enable_cache:
            eq_filter = CachedEquivalenceFilter(eq_filter)

        effective_runner: TestRunner = (
            runner
            if runner is not None
            else PytestSandboxRunner(python_executable=config.runner.python_executable)
        )
        effective_mutation_engine: MutationEngine = (
            mutation_engine
            if mutation_engine is not None
            else MutmutEngine(
                python_executable=config.runner.python_executable,
                max_children=config.mutation.max_children,
            )
        )

        agent = TestGenAgent(
            slm_client=effective_slm,
            llm_client=effective_llm,
            router=router,
            runner=effective_runner,
            eq_filter=eq_filter,
            config=config,
            mutation_engine=effective_mutation_engine,
        )

        cost_lock = threading.Lock()
        cumulative_cost = 0.0
        results_by_idx: dict[int, AgentResult] = {}

        def _process_symbol(idx: int, symbol: Symbol) -> None:
            nonlocal cumulative_cost
            with cost_lock:
                if (
                    config.budget.max_cost_usd > 0.0
                    and cumulative_cost >= config.budget.max_cost_usd
                ):
                    logger.warning(
                        "Global budget cap reached (%.4f >= %.4f USD); stopping before symbol %s",
                        cumulative_cost,
                        config.budget.max_cost_usd,
                        symbol.qualname,
                    )
                    return
                init_cost = cumulative_cost

            sym_key = f"{symbol.module}.{symbol.qualname}"
            context = contexts_by_key[sym_key]
            slice_dt = slice_times[sym_key]
            sym_start = time.perf_counter()
            try:
                agent_result = agent.run(
                    symbol,
                    context,
                    project_dir=resolved_project,
                    source_pkg=source_pkg,
                    initial_cost_usd=init_cost,
                )
                agent_result = replace(
                    agent_result,
                    timing=replace(agent_result.timing, slice_s=slice_dt),
                )
            except ModelClientError as exc:
                logger.warning(
                    "ModelClientError while processing %s.%s: %s; "
                    "recording failed result and continuing",
                    symbol.module,
                    symbol.qualname,
                    exc,
                )
                sym_elapsed = round(time.perf_counter() - sym_start, 6)
                agent_result = AgentResult(
                    symbol=symbol,
                    best_test_code="",
                    passed=False,
                    coverage=CoverageReport(),
                    total_mutants=0,
                    killed_mutants=0,
                    filtered_equivalent_mutants=0,
                    surviving_mutants=0,
                    slm_calls=0,
                    llm_calls=0,
                    escalations=0,
                    escalation_reasons=(f"model_client_error: {exc}",),
                    total_cost_usd=0.0,
                    total_tokens=0,
                    elapsed_s=sym_elapsed,
                    timing=TimingBreakdown(slice_s=slice_dt, wall_total_s=sym_elapsed),
                )

            with cost_lock:
                results_by_idx[idx] = agent_result
                cumulative_cost += agent_result.total_cost_usd

            if agent_result.best_test_code:
                out_file = generated_tests_dir / _safe_test_filename(symbol)
                out_file.write_text(agent_result.best_test_code, encoding="utf-8")

        if config.execution.max_workers <= 1 or len(target_symbols) <= 1:
            for idx, symbol in enumerate(target_symbols):
                _process_symbol(idx, symbol)
                if idx not in results_by_idx:
                    break
        else:
            groups: dict[Path, list[tuple[int, Symbol]]] = defaultdict(list)
            for idx, symbol in enumerate(target_symbols):
                groups[symbol.file_path].append((idx, symbol))

            def _run_file_group(items: list[tuple[int, Symbol]]) -> None:
                for idx, sym in items:
                    _process_symbol(idx, sym)

            with ThreadPoolExecutor(max_workers=config.execution.max_workers) as pool:
                futures = [pool.submit(_run_file_group, items) for items in groups.values()]
                for fut in futures:
                    fut.result()

        results = [results_by_idx[i] for i in sorted(results_by_idx)]

        if config.execution.enable_smell_refactor:
            from pymutroute.smells.refactor import TestSmellRefactorer

            refactorer = TestSmellRefactorer(effective_slm, effective_runner)
            for res in results:
                if res.passed and res.best_test_code:
                    out_file = generated_tests_dir / _safe_test_filename(res.symbol)
                    if out_file.is_file():
                        refactorer.refactor_file(
                            resolved_project,
                            out_file,
                            source_pkg=source_pkg,
                            timeout_s=config.runner.timeout_s,
                        )
    finally:
        for client in owned_clients:
            client.close()

    # Ensure llm_calls.jsonl always exists even if 0 calls were logged.
    if not call_logger.log_path.exists():
        call_logger.log_path.parent.mkdir(parents=True, exist_ok=True)
        call_logger.log_path.write_text("", encoding="utf-8")

    usage = call_logger.summarize()
    symbols_processed = len(results)
    symbols_passed = sum(1 for r in results if r.passed)
    pass_rate = round(symbols_passed / symbols_processed, 4) if symbols_processed > 0 else 0.0
    mean_line_cov = (
        round(sum(r.coverage.line_coverage_pct for r in results) / symbols_processed, 2)
        if symbols_processed > 0
        else 0.0
    )
    mean_branch_cov = (
        round(sum(r.coverage.branch_coverage_pct for r in results) / symbols_processed, 2)
        if symbols_processed > 0
        else 0.0
    )

    total_mutants = sum(r.total_mutants for r in results)
    killed_mutants = sum(r.killed_mutants for r in results)
    filtered_eq = sum(r.filtered_equivalent_mutants for r in results)
    surviving_mutants = sum(r.surviving_mutants for r in results)
    denominator = total_mutants - filtered_eq
    if total_mutants == 0:
        mutation_score_pct = 0.0
    elif denominator <= 0:
        mutation_score_pct = 100.0
    else:
        mutation_score_pct = round(100.0 * killed_mutants / denominator, 2)

    slm_calls = sum(r.slm_calls for r in results)
    llm_calls = sum(r.llm_calls for r in results)
    slm_resolved = sum(1 for r in results if r.passed and r.llm_calls == 0)
    slm_resolution_rate = (
        round(slm_resolved / symbols_processed, 4) if symbols_processed > 0 else 0.0
    )
    total_escalations = sum(r.escalations for r in results)
    total_cost_usd = round(sum(r.total_cost_usd for r in results), 10)
    total_tokens = sum(r.total_tokens for r in results)
    elapsed_s = round(time.perf_counter() - start_time, 6)
    timing = _aggregate_timing(results, elapsed_s)

    per_symbol_csv_path = resolved_output / "per_symbol.csv"
    _write_per_symbol_csv(per_symbol_csv_path, results)

    metrics_path = resolved_output / "metrics.json"
    metrics_payload: dict[str, Any] = {
        "run_id": run_id,
        "project_dir": str(resolved_project),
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
            "mutation_score_pct": mutation_score_pct,
            "slm_calls": slm_calls,
            "llm_calls": llm_calls,
            "slm_resolution_rate": slm_resolution_rate,
            "total_escalations": total_escalations,
            "total_cost_usd": total_cost_usd,
            "total_tokens": total_tokens,
            "elapsed_s": elapsed_s,
        },
        "timing": asdict(timing),
        "llm_usage": asdict(usage),
    }
    metrics_path.write_text(
        json.dumps(metrics_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    return PipelineReport(
        run_id=run_id,
        output_dir=resolved_output,
        project_dir=resolved_project,
        source_pkg=source_pkg,
        results=tuple(results),
        symbols_processed=symbols_processed,
        symbols_passed=symbols_passed,
        pass_rate=pass_rate,
        mean_line_coverage_pct=mean_line_cov,
        mean_branch_coverage_pct=mean_branch_cov,
        total_mutants=total_mutants,
        killed_mutants=killed_mutants,
        filtered_equivalent_mutants=filtered_eq,
        surviving_mutants=surviving_mutants,
        mutation_score_pct=mutation_score_pct,
        slm_calls=slm_calls,
        llm_calls=llm_calls,
        slm_resolution_rate=slm_resolution_rate,
        total_escalations=total_escalations,
        total_cost_usd=total_cost_usd,
        total_tokens=total_tokens,
        elapsed_s=elapsed_s,
        metrics_path=metrics_path,
        per_symbol_csv_path=per_symbol_csv_path,
        llm_calls_path=call_logger.log_path,
        generated_tests_dir=generated_tests_dir,
        config_path=config_path,
        timing=timing,
    )


__all__ = ["PipelineReport", "run_pipeline"]
