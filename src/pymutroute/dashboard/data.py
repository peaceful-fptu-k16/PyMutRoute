"""Pure data loading and analytics layer for the PyMutRoute dashboard (P3.3).

This module intentionally avoids importing ``streamlit`` so that all run discovery,
cost analysis, and call-graph visualization logic remains strictly typed and
unit-testable in headless environments.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pymutroute.logging_utils import LLMCallRecord, read_llm_calls
from pymutroute.models.pricing import estimate_cost_usd
from pymutroute.slicer.ast_slicer import CallGraphSlicer, RepoSymbolIndex
from pymutroute.types import Tier


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _escape_mermaid_label(text: str) -> str:
    """Escape double quotes and newlines for safe Mermaid node labels."""
    return text.replace('"', "'").replace("\n", " ")


@dataclass(frozen=True)
class RunSummary:
    """Top-level KPI summary extracted from ``metrics.json``."""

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


@dataclass(frozen=True)
class PerSymbolRow:
    """Typed row parsed from ``per_symbol.csv``."""

    symbol: str
    module: str
    file_path: str
    passed: bool
    line_coverage_pct: float
    branch_coverage_pct: float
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


@dataclass(frozen=True)
class GeneratedTestFile:
    """A single generated test module saved under ``generated_tests/``."""

    name: str
    path: Path
    content: str
    size_bytes: int


@dataclass(frozen=True)
class RunBundle:
    """Complete in-memory representation of a PyMutRoute run directory."""

    run_id: str
    run_dir: Path
    project_dir: str
    source_pkg: str
    routing_mode: str
    slm_model: str
    llm_model: str
    summary: RunSummary
    per_symbol: tuple[PerSymbolRow, ...]
    llm_calls: tuple[LLMCallRecord, ...]
    generated_tests: tuple[GeneratedTestFile, ...]
    raw_metrics: dict[str, Any]
    timing: dict[str, float] | None = None


@dataclass(frozen=True)
class TierCostBreakdown:
    """Aggregated token, cost, and latency statistics for a single model tier."""

    tier: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    avg_latency_s: float


@dataclass(frozen=True)
class CostComparison:
    """Actual cascaded/hybrid cost compared against a hypothetical 100% Pure-LLM run."""

    reference_llm_model: str
    actual_slm_cost_usd: float
    actual_llm_cost_usd: float
    actual_total_cost_usd: float
    estimated_pure_llm_cost_usd: float
    savings_usd: float
    savings_pct: float
    slm_calls: int
    llm_calls: int
    total_calls: int
    slm_prompt_tokens: int
    slm_completion_tokens: int
    llm_prompt_tokens: int
    llm_completion_tokens: int
    tier_breakdown: tuple[TierCostBreakdown, ...]


@dataclass(frozen=True)
class CallGraphEdge:
    """Directed 1-hop static call edge between two internal repository symbols."""

    caller_module: str
    caller_symbol: str
    callee_module: str
    callee_symbol: str
    cross_file: bool


def discover_runs(results_root: Path) -> list[Path]:
    """Discover all run directories containing ``metrics.json`` under ``results_root``.

    Returns resolved directory paths sorted in reverse lexical order (newest timestamped
    run IDs first). Returns an empty list if ``results_root`` does not exist.
    """
    root = Path(results_root)
    if not root.is_dir():
        return []

    found: dict[Path, Path] = {}
    for metrics_file in root.rglob("metrics.json"):
        if metrics_file.is_file():
            run_dir = metrics_file.parent.resolve()
            found[run_dir] = run_dir

    return sorted(found.values(), key=lambda p: (p.name, str(p)), reverse=True)


def _parse_summary(summary_raw: Mapping[str, Any]) -> RunSummary:
    return RunSummary(
        symbols_processed=_as_int(summary_raw.get("symbols_processed", 0)),
        symbols_passed=_as_int(summary_raw.get("symbols_passed", 0)),
        pass_rate=_as_float(summary_raw.get("pass_rate", 0.0)),
        mean_line_coverage_pct=_as_float(summary_raw.get("mean_line_coverage_pct", 0.0)),
        mean_branch_coverage_pct=_as_float(summary_raw.get("mean_branch_coverage_pct", 0.0)),
        total_mutants=_as_int(summary_raw.get("total_mutants", 0)),
        killed_mutants=_as_int(summary_raw.get("killed_mutants", 0)),
        filtered_equivalent_mutants=_as_int(summary_raw.get("filtered_equivalent_mutants", 0)),
        surviving_mutants=_as_int(summary_raw.get("surviving_mutants", 0)),
        mutation_score_pct=_as_float(summary_raw.get("mutation_score_pct", 0.0)),
        slm_calls=_as_int(summary_raw.get("slm_calls", 0)),
        llm_calls=_as_int(summary_raw.get("llm_calls", 0)),
        slm_resolution_rate=_as_float(summary_raw.get("slm_resolution_rate", 0.0)),
        total_escalations=_as_int(summary_raw.get("total_escalations", 0)),
        total_cost_usd=_as_float(summary_raw.get("total_cost_usd", 0.0)),
        total_tokens=_as_int(summary_raw.get("total_tokens", 0)),
        elapsed_s=_as_float(summary_raw.get("elapsed_s", 0.0)),
    )


def _load_per_symbol_csv(csv_path: Path) -> tuple[PerSymbolRow, ...]:
    if not csv_path.is_file():
        return ()

    rows: list[PerSymbolRow] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            reasons_str = str(raw.get("escalation_reasons") or "").strip()
            reasons = tuple(r.strip() for r in reasons_str.split(";") if r.strip())
            rows.append(
                PerSymbolRow(
                    symbol=str(raw.get("symbol", "")),
                    module=str(raw.get("module", "")),
                    file_path=str(raw.get("file_path", "")),
                    passed=_as_bool(raw.get("passed", False)),
                    line_coverage_pct=_as_float(raw.get("line_coverage_pct", 0.0)),
                    branch_coverage_pct=_as_float(raw.get("branch_coverage_pct", 0.0)),
                    total_mutants=_as_int(raw.get("total_mutants", 0)),
                    killed_mutants=_as_int(raw.get("killed_mutants", 0)),
                    filtered_equivalent_mutants=_as_int(
                        raw.get("filtered_equivalent_mutants", 0)
                    ),
                    surviving_mutants=_as_int(raw.get("surviving_mutants", 0)),
                    slm_calls=_as_int(raw.get("slm_calls", 0)),
                    llm_calls=_as_int(raw.get("llm_calls", 0)),
                    escalations=_as_int(raw.get("escalations", 0)),
                    escalation_reasons=reasons,
                    total_cost_usd=_as_float(raw.get("total_cost_usd", 0.0)),
                    total_tokens=_as_int(raw.get("total_tokens", 0)),
                    elapsed_s=_as_float(raw.get("elapsed_s", 0.0)),
                )
            )
    return tuple(rows)


def _load_generated_tests(tests_dir: Path) -> tuple[GeneratedTestFile, ...]:
    if not tests_dir.is_dir():
        return ()

    files: list[GeneratedTestFile] = []
    for path in sorted(tests_dir.glob("*.py"), key=lambda p: p.name):
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        files.append(
            GeneratedTestFile(
                name=path.name,
                path=path.resolve(),
                content=content,
                size_bytes=len(content.encode("utf-8")),
            )
        )
    return tuple(files)


def load_run_bundle(run_dir: Path) -> RunBundle:
    """Load ``metrics.json``, ``per_symbol.csv``, ``llm_calls.jsonl``, and generated tests."""
    resolved = Path(run_dir).resolve()
    metrics_path = resolved / "metrics.json"
    if not metrics_path.is_file():
        raise FileNotFoundError(f"metrics.json not found in {resolved}")

    raw_metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    if not isinstance(raw_metrics, dict):
        raise ValueError(f"Expected a JSON object in {metrics_path}")

    summary_raw = raw_metrics.get("summary")
    summary_map: Mapping[str, Any] = summary_raw if isinstance(summary_raw, Mapping) else {}
    summary = _parse_summary(summary_map)

    config_raw = raw_metrics.get("config")
    config_map: Mapping[str, Any] = config_raw if isinstance(config_raw, Mapping) else {}
    routing_cfg = config_map.get("routing")
    routing_mode = str(
        routing_cfg.get("mode", "unknown") if isinstance(routing_cfg, Mapping) else "unknown"
    )

    models_cfg = config_map.get("models")
    slm_model = ""
    llm_model = ""
    if isinstance(models_cfg, Mapping):
        slm_section = models_cfg.get("slm")
        llm_section = models_cfg.get("llm")
        if isinstance(slm_section, Mapping):
            slm_model = str(slm_section.get("model", ""))
        if isinstance(llm_section, Mapping):
            llm_model = str(llm_section.get("model", ""))

    per_symbol = _load_per_symbol_csv(resolved / "per_symbol.csv")
    llm_calls = tuple(read_llm_calls(resolved / "llm_calls.jsonl"))
    generated_tests = _load_generated_tests(resolved / "generated_tests")

    raw_timing = raw_metrics.get("timing")
    timing_map: dict[str, float] | None = None
    if isinstance(raw_timing, Mapping):
        timing_map = {str(k): _as_float(v, 0.0) for k, v in raw_timing.items()}

    return RunBundle(
        run_id=str(raw_metrics.get("run_id", resolved.name)),
        run_dir=resolved,
        project_dir=str(raw_metrics.get("project_dir", "")),
        source_pkg=str(raw_metrics.get("source_pkg", "")),
        routing_mode=routing_mode,
        slm_model=slm_model,
        llm_model=llm_model,
        summary=summary,
        per_symbol=per_symbol,
        llm_calls=llm_calls,
        generated_tests=generated_tests,
        raw_metrics=raw_metrics,
        timing=timing_map,
    )


def compute_cost_comparison(
    bundle: RunBundle,
    reference_llm_model: str = "gpt-4o",
) -> CostComparison:
    """Compare actual run cost (SLM + LLM) against a hypothetical 100% Pure-LLM run.

    The Pure-LLM counterfactual applies ``estimate_cost_usd`` with ``reference_llm_model``
    to the exact prompt and completion tokens recorded in ``bundle.llm_calls``.
    """
    slm_records = [r for r in bundle.llm_calls if r.tier == Tier.SLM.value]
    llm_records = [r for r in bundle.llm_calls if r.tier == Tier.LLM.value]

    slm_prompt = sum(r.prompt_tokens for r in slm_records)
    slm_completion = sum(r.completion_tokens for r in slm_records)
    llm_prompt = sum(r.prompt_tokens for r in llm_records)
    llm_completion = sum(r.completion_tokens for r in llm_records)

    actual_slm_cost = round(sum(r.cost_usd for r in slm_records), 10)
    actual_llm_cost = round(sum(r.cost_usd for r in llm_records), 10)

    if bundle.llm_calls:
        actual_total_cost = round(sum(r.cost_usd for r in bundle.llm_calls), 10)
    else:
        actual_total_cost = round(bundle.summary.total_cost_usd, 10)

    total_prompt = sum(r.prompt_tokens for r in bundle.llm_calls)
    total_completion = sum(r.completion_tokens for r in bundle.llm_calls)
    estimated_pure_llm = estimate_cost_usd(reference_llm_model, total_prompt, total_completion)

    savings_usd = round(estimated_pure_llm - actual_total_cost, 10)
    savings_pct = (
        round((savings_usd / estimated_pure_llm) * 100.0, 2) if estimated_pure_llm > 0.0 else 0.0
    )

    slm_avg_latency = (
        round(sum(r.latency_s for r in slm_records) / len(slm_records), 4) if slm_records else 0.0
    )
    llm_avg_latency = (
        round(sum(r.latency_s for r in llm_records) / len(llm_records), 4) if llm_records else 0.0
    )

    tier_breakdown = (
        TierCostBreakdown(
            tier=Tier.SLM.value,
            calls=len(slm_records),
            prompt_tokens=slm_prompt,
            completion_tokens=slm_completion,
            total_tokens=slm_prompt + slm_completion,
            cost_usd=actual_slm_cost,
            avg_latency_s=slm_avg_latency,
        ),
        TierCostBreakdown(
            tier=Tier.LLM.value,
            calls=len(llm_records),
            prompt_tokens=llm_prompt,
            completion_tokens=llm_completion,
            total_tokens=llm_prompt + llm_completion,
            cost_usd=actual_llm_cost,
            avg_latency_s=llm_avg_latency,
        ),
    )

    return CostComparison(
        reference_llm_model=reference_llm_model,
        actual_slm_cost_usd=actual_slm_cost,
        actual_llm_cost_usd=actual_llm_cost,
        actual_total_cost_usd=actual_total_cost,
        estimated_pure_llm_cost_usd=estimated_pure_llm,
        savings_usd=savings_usd,
        savings_pct=savings_pct,
        slm_calls=len(slm_records),
        llm_calls=len(llm_records),
        total_calls=len(bundle.llm_calls),
        slm_prompt_tokens=slm_prompt,
        slm_completion_tokens=slm_completion,
        llm_prompt_tokens=llm_prompt,
        llm_completion_tokens=llm_completion,
        tier_breakdown=tier_breakdown,
    )


def extract_call_graph_edges(
    project_dir: Path,
    *,
    max_edges: int = 40,
) -> tuple[list[CallGraphEdge], int]:
    """Extract deterministic 1-hop static call edges using ``RepoSymbolIndex`` & C1 slicer.

    Returns ``(edges[:max_edges], total_edge_count)``.
    """
    if max_edges <= 0:
        raise ValueError(f"max_edges must be > 0, got {max_edges}")

    resolved = Path(project_dir).resolve()
    if not resolved.is_dir():
        return [], 0

    # Index repository symbols with RepoSymbolIndex and resolve 1-hop callees via CallGraphSlicer.
    index = RepoSymbolIndex(resolved)
    symbols = index.discover_symbols(include_tests=False)
    if not symbols:
        return [], 0

    slicer = CallGraphSlicer(resolved, max_hops=1, default_max_tokens=1_000_000)
    edges: list[CallGraphEdge] = []
    seen_pairs: set[tuple[str, str, str, str]] = set()

    for sym in symbols:
        ctx = slicer.slice(sym, max_tokens=1_000_000)
        caller_path = sym.file_path.resolve()
        for callee in ctx.callees:
            pair = (sym.module, sym.qualname, callee.module, callee.qualname)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            edges.append(
                CallGraphEdge(
                    caller_module=sym.module,
                    caller_symbol=sym.qualname,
                    callee_module=callee.module,
                    callee_symbol=callee.qualname,
                    cross_file=callee.file_path.resolve() != caller_path,
                )
            )

    total = len(edges)
    return edges[:max_edges], total


def build_call_graph_mermaid(project_dir: Path, max_edges: int = 40) -> str:
    """Build a Mermaid ``flowchart LR`` diagram of a Python project's call graph."""
    edges, _total = extract_call_graph_edges(project_dir, max_edges=max_edges)
    lines: list[str] = ["flowchart LR"]

    if not edges:
        lines.append('    empty["No internal call edges found"]')
        return "\n".join(lines) + "\n"

    node_ids: dict[str, str] = {}

    def _node_id(full_name: str) -> str:
        existing = node_ids.get(full_name)
        if existing is not None:
            return existing
        new_id = f"n{len(node_ids)}"
        node_ids[full_name] = new_id
        return new_id

    for edge in edges:
        caller_full = f"{edge.caller_module}.{edge.caller_symbol}"
        callee_full = f"{edge.callee_module}.{edge.callee_symbol}"
        _node_id(caller_full)
        _node_id(callee_full)

    for full_name, nid in node_ids.items():
        safe_label = _escape_mermaid_label(full_name)
        lines.append(f'    {nid}["{safe_label}"]')

    for edge in edges:
        caller_id = node_ids[f"{edge.caller_module}.{edge.caller_symbol}"]
        callee_id = node_ids[f"{edge.callee_module}.{edge.callee_symbol}"]
        if edge.cross_file:
            lines.append(f"    {caller_id} -. cross-file .-> {callee_id}")
        else:
            lines.append(f"    {caller_id} --> {callee_id}")

    return "\n".join(lines) + "\n"


__all__ = [
    "CallGraphEdge",
    "CostComparison",
    "GeneratedTestFile",
    "PerSymbolRow",
    "RunBundle",
    "RunSummary",
    "TierCostBreakdown",
    "build_call_graph_mermaid",
    "compute_cost_comparison",
    "discover_runs",
    "extract_call_graph_edges",
    "load_run_bundle",
]
