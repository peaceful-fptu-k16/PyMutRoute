"""Command-line interface for PyMutRoute (P3.1)."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from pymutroute.cli.report_html import render_html_report
from pymutroute.config import PyMutRouteConfig, load_config
from pymutroute.models.pricing import estimate_cost_usd
from pymutroute.pipeline import PipelineReport, run_pipeline
from pymutroute.slicer.ast_slicer import RepoSymbolIndex, build_slicer

app = typer.Typer(
    name="pymutroute",
    help=(
        "Cost-aware multi-file Python unit test generation via call-graph slicing (C1), "
        "equivalent mutant filtering (C2), and cascaded SLM-LLM routing (C3)."
    ),
    no_args_is_help=True,
)

PR_COMMENT_MARKER = "<!-- pymutroute-pr-report -->"
_PROMPT_OVERHEAD_TOKENS = 250
_DEFAULT_COMPLETION_TOKENS_CAP = 600


class RoutingMode(StrEnum):
    """CLI choices for routing mode."""

    cascaded = "cascaded"
    slm_only = "slm_only"
    llm_only = "llm_only"
    predictive = "predictive"


class ReportFormat(StrEnum):
    """CLI choices for report output format."""

    text = "text"
    json = "json"
    html = "html"
    markdown = "markdown"


@dataclass(frozen=True)
class CostScenario:
    """Estimated token and USD budget for a single routing strategy."""

    name: str
    models_label: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float


@dataclass(frozen=True)
class CostEstimate:
    """Project-wide cost estimate computed prior to running the agent."""

    project_dir: Path
    module_count: int
    symbol_count: int
    avg_rounds: int
    escalation_rate: float
    mean_context_tokens: float
    scenarios: tuple[CostScenario, ...]
    budget_cap_usd: float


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


def _default_config_yaml_text() -> str:
    """Return template YAML content from ``configs/default.yaml`` or schema defaults."""
    candidate = Path(__file__).resolve().parents[3] / "configs" / "default.yaml"
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")

    header = (
        "# Default PyMutRoute configuration\n"
        "# Sensitive values (API keys) and endpoints can be overridden via PMR_* env vars.\n\n"
    )
    default_dump = PyMutRouteConfig().model_dump(mode="json")
    return header + yaml.safe_dump(default_dump, sort_keys=False, allow_unicode=True)


def _load_run_artifacts(run_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load ``metrics.json`` and optional ``per_symbol.csv`` from ``run_dir``."""
    metrics_path = run_dir / "metrics.json"
    if not metrics_path.is_file():
        raise FileNotFoundError(f"metrics.json not found in {run_dir}")

    metrics_raw = json.loads(metrics_path.read_text(encoding="utf-8"))
    if not isinstance(metrics_raw, dict):
        raise ValueError(f"Expected JSON object in {metrics_path}")

    per_symbol_rows: list[dict[str, Any]] = []
    csv_path = run_dir / "per_symbol.csv"
    if csv_path.is_file():
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            per_symbol_rows = [dict(row) for row in reader]

    return metrics_raw, per_symbol_rows


def _build_run_summary_table(report: PipelineReport) -> Table:
    """Build a Rich summary table for ``pymutroute run`` output."""
    table = Table(title=f"PyMutRoute Run Summary — {report.run_id}", show_header=True)
    table.add_column("Metric", style="bold cyan")
    table.add_column("Value", justify="right")

    table.add_row("Project", str(report.project_dir))
    table.add_row("Source Package", report.source_pkg)
    table.add_row("Output Directory", str(report.output_dir))
    table.add_row(
        "Symbols Passed",
        f"{report.symbols_passed}/{report.symbols_processed} ({report.pass_rate * 100:.1f}%)",
    )
    table.add_row("Mean Line Coverage", f"{report.mean_line_coverage_pct:.2f}%")
    table.add_row("Mean Branch Coverage", f"{report.mean_branch_coverage_pct:.2f}%")
    table.add_row(
        "Mutation Score",
        f"{report.mutation_score_pct:.2f}% "
        f"(killed {report.killed_mutants}/{report.total_mutants})",
    )
    table.add_row("Equivalent Mutants Filtered", str(report.filtered_equivalent_mutants))
    table.add_row("Surviving Mutants", str(report.surviving_mutants))
    table.add_row("SLM / LLM Calls", f"{report.slm_calls} / {report.llm_calls}")
    table.add_row("SLM Self-Resolution Rate", f"{report.slm_resolution_rate * 100:.1f}%")
    table.add_row("Escalations (SLM -> LLM)", str(report.total_escalations))
    table.add_row("Total Tokens", f"{report.total_tokens:,}")
    table.add_row("Total Cost (USD)", f"${report.total_cost_usd:.4f}")
    table.add_row("Elapsed Time", f"{report.elapsed_s:.2f}s")
    return table


def _render_text_report(
    metrics: Mapping[str, Any],
    per_symbol_rows: Sequence[Mapping[str, Any]],
    console: Console,
) -> None:
    """Render summary and per-symbol Rich tables to ``console``."""
    summary_raw = metrics.get("summary")
    summary: Mapping[str, Any] = summary_raw if isinstance(summary_raw, Mapping) else {}
    run_id = str(metrics.get("run_id", "unknown"))
    source_pkg = str(metrics.get("source_pkg", ""))

    summary_table = Table(title=f"PyMutRoute Report — {run_id} ({source_pkg})", show_header=True)
    summary_table.add_column("Metric", style="bold cyan")
    summary_table.add_column("Value", justify="right")

    processed = _as_int(summary.get("symbols_processed", 0))
    passed = _as_int(summary.get("symbols_passed", 0))
    pass_rate_pct = _as_float(summary.get("pass_rate", 0.0)) * 100.0
    line_cov = _as_float(summary.get("mean_line_coverage_pct", 0.0))
    branch_cov = _as_float(summary.get("mean_branch_coverage_pct", 0.0))
    mut_score = _as_float(summary.get("mutation_score_pct", 0.0))
    killed = _as_int(summary.get("killed_mutants", 0))
    total_mut = _as_int(summary.get("total_mutants", 0))
    eq_filtered = _as_int(summary.get("filtered_equivalent_mutants", 0))
    surviving = _as_int(summary.get("surviving_mutants", 0))
    slm_calls = _as_int(summary.get("slm_calls", 0))
    llm_calls = _as_int(summary.get("llm_calls", 0))
    slm_res_pct = _as_float(summary.get("slm_resolution_rate", 0.0)) * 100.0
    escalations = _as_int(summary.get("total_escalations", 0))
    total_tokens = _as_int(summary.get("total_tokens", 0))
    total_cost = _as_float(summary.get("total_cost_usd", 0.0))
    elapsed_s = _as_float(summary.get("elapsed_s", 0.0))

    summary_table.add_row("Symbols Passed", f"{passed}/{processed} ({pass_rate_pct:.1f}%)")
    summary_table.add_row("Mean Line Coverage", f"{line_cov:.2f}%")
    summary_table.add_row("Mean Branch Coverage", f"{branch_cov:.2f}%")
    summary_table.add_row("Mutation Score", f"{mut_score:.2f}% ({killed}/{total_mut} killed)")
    summary_table.add_row("Equivalent Filtered", str(eq_filtered))
    summary_table.add_row("Surviving Mutants", str(surviving))
    summary_table.add_row("SLM / LLM Calls", f"{slm_calls} / {llm_calls}")
    summary_table.add_row("SLM Self-Resolution", f"{slm_res_pct:.1f}%")
    summary_table.add_row("Escalations", str(escalations))
    summary_table.add_row("Total Tokens", f"{total_tokens:,}")
    summary_table.add_row("Total Cost (USD)", f"${total_cost:.4f}")
    summary_table.add_row("Elapsed Time", f"{elapsed_s:.2f}s")
    console.print(summary_table)

    if per_symbol_rows:
        sym_table = Table(title="Per-Symbol Metrics", show_header=True)
        sym_table.add_column("Symbol", style="bold")
        sym_table.add_column("Status")
        sym_table.add_column("Line Cov", justify="right")
        sym_table.add_column("Mutants", justify="right")
        sym_table.add_column("Eq. Filt", justify="right")
        sym_table.add_column("SLM/LLM", justify="right")
        sym_table.add_column("Cost", justify="right")

        for row in per_symbol_rows:
            ok = _as_bool(row.get("passed", False))
            status = "[green]PASS[/green]" if ok else "[red]FAIL[/red]"
            sym_table.add_row(
                str(row.get("symbol", "")),
                status,
                f"{_as_float(row.get('line_coverage_pct', 0.0)):.1f}%",
                f"{_as_int(row.get('killed_mutants', 0))}/{_as_int(row.get('total_mutants', 0))}",
                str(_as_int(row.get("filtered_equivalent_mutants", 0))),
                f"{_as_int(row.get('slm_calls', 0))}/{_as_int(row.get('llm_calls', 0))}",
                f"${_as_float(row.get('total_cost_usd', 0.0)):.4f}",
            )
        console.print(sym_table)


def render_markdown_report(
    metrics: Mapping[str, Any],
    per_symbol_rows: Sequence[Mapping[str, Any]],
) -> str:
    """Render a GitHub-Flavored Markdown report suitable for PR comments."""
    run_id = str(metrics.get("run_id", "unknown"))
    source_pkg = str(metrics.get("source_pkg", ""))
    summary_raw = metrics.get("summary")
    summary: Mapping[str, Any] = summary_raw if isinstance(summary_raw, Mapping) else {}
    config_raw = metrics.get("config")
    config: Mapping[str, Any] = config_raw if isinstance(config_raw, Mapping) else {}
    routing_cfg = config.get("routing")
    routing_mode = str(
        routing_cfg.get("mode", "unknown") if isinstance(routing_cfg, Mapping) else "unknown"
    )

    processed = _as_int(summary.get("symbols_processed", 0))
    passed = _as_int(summary.get("symbols_passed", 0))
    pass_rate_pct = _as_float(summary.get("pass_rate", 0.0)) * 100.0
    line_cov = _as_float(summary.get("mean_line_coverage_pct", 0.0))
    branch_cov = _as_float(summary.get("mean_branch_coverage_pct", 0.0))
    mut_score = _as_float(summary.get("mutation_score_pct", 0.0))
    killed = _as_int(summary.get("killed_mutants", 0))
    total_mut = _as_int(summary.get("total_mutants", 0))
    eq_filtered = _as_int(summary.get("filtered_equivalent_mutants", 0))
    surviving = _as_int(summary.get("surviving_mutants", 0))
    slm_calls = _as_int(summary.get("slm_calls", 0))
    llm_calls = _as_int(summary.get("llm_calls", 0))
    slm_res_pct = _as_float(summary.get("slm_resolution_rate", 0.0)) * 100.0
    escalations = _as_int(summary.get("total_escalations", 0))
    total_tokens = _as_int(summary.get("total_tokens", 0))
    total_cost = _as_float(summary.get("total_cost_usd", 0.0))
    elapsed_s = _as_float(summary.get("elapsed_s", 0.0))

    lines: list[str] = [
        PR_COMMENT_MARKER,
        f"## PyMutRoute Test Generation Report (`{source_pkg}`)",
        "",
        f"Run ID: `{run_id}` | Mode: `{routing_mode}` | Elapsed: `{elapsed_s:.2f}s`",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Symbols Passed | {passed}/{processed} ({pass_rate_pct:.1f}%) |",
        f"| Mean Line Coverage | {line_cov:.2f}% |",
        f"| Mean Branch Coverage | {branch_cov:.2f}% |",
        f"| Mutation Score | {mut_score:.2f}% ({killed}/{total_mut} killed) |",
        f"| Equivalent Mutants Filtered | {eq_filtered} (surviving: {surviving}) |",
        f"| SLM / LLM Calls | {slm_calls} / {llm_calls} (escalations: {escalations}) |",
        f"| SLM Self-Resolution Rate | {slm_res_pct:.1f}% |",
        f"| Total Tokens | {total_tokens:,} |",
        f"| Total Cost (USD) | ${total_cost:.4f} |",
    ]

    if per_symbol_rows:
        lines.extend(
            [
                "",
                "<details>",
                f"<summary>Per-Symbol Breakdown ({len(per_symbol_rows)} symbols)</summary>",
                "",
                (
                    "| Symbol | Status | Line Cov | Mutants Killed "
                    "| Eq. Filtered | SLM/LLM | Cost (USD) |"
                ),
                "| --- | :---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in per_symbol_rows:
            sym = str(row.get("symbol", ""))
            status = "PASS" if _as_bool(row.get("passed", False)) else "FAIL"
            s_line = _as_float(row.get("line_coverage_pct", 0.0))
            s_killed = _as_int(row.get("killed_mutants", 0))
            s_total = _as_int(row.get("total_mutants", 0))
            s_eq = _as_int(row.get("filtered_equivalent_mutants", 0))
            s_slm = _as_int(row.get("slm_calls", 0))
            s_llm = _as_int(row.get("llm_calls", 0))
            s_cost = _as_float(row.get("total_cost_usd", 0.0))
            lines.append(
                f"| `{sym}` | {status} | {s_line:.1f}% | {s_killed}/{s_total} "
                f"| {s_eq} | {s_slm}/{s_llm} | ${s_cost:.4f} |"
            )
        lines.extend(["", "</details>"])

    return "\n".join(lines) + "\n"


def estimate_project_cost(
    project_dir: Path,
    config: PyMutRouteConfig,
    *,
    avg_rounds: int = 3,
    escalation_rate: float = 0.25,
) -> CostEstimate:
    """Scan ``project_dir`` with ``RepoSymbolIndex`` and estimate token & USD costs."""
    resolved_dir = project_dir.resolve()
    index = RepoSymbolIndex(resolved_dir)
    symbols = index.discover_symbols(include_tests=False)
    slicer = build_slicer(resolved_dir, config.slicing)

    per_symbol_prompt_tokens: list[int] = []
    for sym in symbols:
        ctx = slicer.slice(sym, max_tokens=config.slicing.max_context_tokens)
        per_symbol_prompt_tokens.append(ctx.token_estimate + _PROMPT_OVERHEAD_TOKENS)

    total_prompt_per_round = sum(per_symbol_prompt_tokens)
    mean_context_tokens = (
        sum(t - _PROMPT_OVERHEAD_TOKENS for t in per_symbol_prompt_tokens) / len(symbols)
        if symbols
        else 0.0
    )

    total_prompt_tokens = total_prompt_per_round * avg_rounds
    est_completion_per_call = min(config.models.slm.max_tokens, _DEFAULT_COMPLETION_TOKENS_CAP)
    total_completion_tokens = len(symbols) * avg_rounds * est_completion_per_call
    total_tokens = total_prompt_tokens + total_completion_tokens

    slm_model = config.models.slm.model
    llm_model = config.models.llm.model

    pure_slm_cost = estimate_cost_usd(slm_model, total_prompt_tokens, total_completion_tokens)
    pure_llm_cost = estimate_cost_usd(llm_model, total_prompt_tokens, total_completion_tokens)

    llm_prompt = round(total_prompt_tokens * escalation_rate)
    llm_completion = round(total_completion_tokens * escalation_rate)
    slm_prompt = total_prompt_tokens - llm_prompt
    slm_completion = total_completion_tokens - llm_completion
    cascaded_cost = round(
        estimate_cost_usd(slm_model, slm_prompt, slm_completion)
        + estimate_cost_usd(llm_model, llm_prompt, llm_completion),
        10,
    )

    scenarios = (
        CostScenario(
            name="Pure-SLM",
            models_label=slm_model,
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=pure_slm_cost,
        ),
        CostScenario(
            name=f"Cascaded ({int(escalation_rate * 100)}% esc.)",
            models_label=f"{slm_model} -> {llm_model}",
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=cascaded_cost,
        ),
        CostScenario(
            name="Pure-LLM",
            models_label=llm_model,
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=pure_llm_cost,
        ),
    )

    return CostEstimate(
        project_dir=resolved_dir,
        module_count=len(index.modules),
        symbol_count=len(symbols),
        avg_rounds=avg_rounds,
        escalation_rate=escalation_rate,
        mean_context_tokens=round(mean_context_tokens, 1),
        scenarios=scenarios,
        budget_cap_usd=config.budget.max_cost_usd,
    )


@app.command("init")
def init_cmd(
    dest: Annotated[
        Path,
        typer.Argument(help="Destination path for the generated YAML config file."),
    ] = Path("pymutroute.yaml"),
    force: Annotated[
        bool,
        typer.Option("--force", "-f", help="Overwrite destination file if it already exists."),
    ] = False,
) -> None:
    """Create a starter ``pymutroute.yaml`` configuration file."""
    console = Console()
    target = dest
    if target.exists() and not force:
        console.print(
            f"[red]Error:[/red] File already exists: {target}. Use --force to overwrite."
        )
        raise typer.Exit(code=1)

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_default_config_yaml_text(), encoding="utf-8")
    console.print(
        Panel.fit(
            f"Created PyMutRoute configuration at [bold cyan]{target}[/bold cyan]\n"
            "Set secrets via environment variables (e.g. [bold]PMR_LLM_API_KEY[/bold]).",
            title="pymutroute init",
            border_style="green",
        )
    )


@app.command("run")
def run_cmd(
    project_dir: Annotated[
        Path,
        typer.Argument(help="Path to the target Python project directory."),
    ],
    pkg: Annotated[
        str,
        typer.Option("--pkg", help="Target Python source package name to generate tests for."),
    ],
    config_path: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Path to PyMutRoute YAML configuration file."),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Directory to write run artifacts and generated tests.",
        ),
    ] = None,
    mode: Annotated[
        RoutingMode | None,
        typer.Option(
            "--mode",
            help="Routing mode override: cascaded, slm_only, llm_only, or predictive.",
        ),
    ] = None,
    predictive_model: Annotated[
        Path | None,
        typer.Option(
            "--predictive-model",
            help="Path to serialized JSON XGBoost predictive router model.",
        ),
    ] = None,
    predictive_threshold: Annotated[
        float | None,
        typer.Option(
            "--predictive-threshold",
            min=0.0,
            max=1.0,
            help="High escalation probability threshold for predictive routing.",
        ),
    ] = None,
    workers: Annotated[
        int | None,
        typer.Option(
            "--workers",
            min=1,
            help="Number of parallel file workers for execution.",
        ),
    ] = None,
    batch_mutants: Annotated[
        int | None,
        typer.Option(
            "--batch-mutants",
            min=1,
            help="Number of mutants grouped per Phase B model call.",
        ),
    ] = None,
    enable_smell_refactor: Annotated[
        bool,
        typer.Option(
            "--enable-smell-refactor",
            help="Run optional post-generation SLM test-smell refactoring with RegressionGate.",
        ),
    ] = False,
    no_slicing: Annotated[
        bool,
        typer.Option("--no-slicing", help="Disable C1 call-graph slicing (whole-file fallback)."),
    ] = False,
    no_eq_filter: Annotated[
        bool,
        typer.Option("--no-eq-filter", help="Disable C2 two-stage equivalent mutant filtering."),
    ] = False,
    max_budget: Annotated[
        float | None,
        typer.Option("--max-budget", min=0.0, help="Override global maximum budget in USD."),
    ] = None,
) -> None:
    """Run the PyMutRoute test generation pipeline on a Python project."""
    from pymutroute.models.openai_compat import ModelClientError

    console = Console()
    if not project_dir.is_dir():
        console.print(f"[red]Error:[/red] Project directory not found: {project_dir}")
        raise typer.Exit(code=1)

    try:
        config = load_config(config_path)
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    routing_updates: dict[str, Any] = {}
    if mode is not None:
        routing_updates["mode"] = mode.value
    if predictive_model is not None:
        routing_updates["predictive_model_path"] = predictive_model
    if predictive_threshold is not None:
        routing_updates["predictive_threshold"] = predictive_threshold
    if routing_updates:
        config = config.model_copy(
            update={"routing": config.routing.model_copy(update=routing_updates)}
        )
    if workers is not None:
        config = config.model_copy(
            update={"execution": config.execution.model_copy(update={"max_workers": workers})}
        )
    if batch_mutants is not None:
        config = config.model_copy(
            update={"mutation": config.mutation.model_copy(update={"batch_size": batch_mutants})}
        )
    if enable_smell_refactor:
        config = config.model_copy(
            update={
                "execution": config.execution.model_copy(update={"enable_smell_refactor": True})
            }
        )
    if no_slicing:
        config = config.model_copy(
            update={"slicing": config.slicing.model_copy(update={"enabled": False})}
        )
    if no_eq_filter:
        config = config.model_copy(
            update={
                "eq_filter": config.eq_filter.model_copy(
                    update={"stage1_enabled": False, "stage2_enabled": False}
                )
            }
        )
    if max_budget is not None:
        config = config.model_copy(
            update={"budget": config.budget.model_copy(update={"max_cost_usd": max_budget})}
        )

    if output_dir is None:
        timestamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
        resolved_output = config.logging.results_dir / f"{config.logging.tag}_{timestamp}"
    else:
        resolved_output = output_dir

    try:
        report = run_pipeline(
            project_dir=project_dir,
            source_pkg=pkg,
            config=config,
            output_dir=resolved_output,
        )
    except (ModelClientError, NotImplementedError, FileNotFoundError, ValueError) as exc:
        console.print(f"[red]Pipeline error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(_build_run_summary_table(report))


@app.command("report")
def report_cmd(
    run_dir: Annotated[
        Path,
        typer.Argument(help="Path to a completed PyMutRoute run directory."),
    ],
    fmt: Annotated[
        ReportFormat,
        typer.Option("--format", "-f", help="Report output format: text, json, html, or markdown."),
    ] = ReportFormat.text,
    out: Annotated[
        Path | None,
        typer.Option("--out", "-o", help="Write rendered report to a file instead of stdout."),
    ] = None,
) -> None:
    """Render a run report from ``metrics.json`` and ``per_symbol.csv``."""
    console = Console()
    try:
        metrics, per_symbol_rows = _load_run_artifacts(run_dir)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        console.print(f"[red]Error loading run artifacts:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if fmt is ReportFormat.text:
        if out is not None:
            record_console = Console(record=True, width=120)
            _render_text_report(metrics, per_symbol_rows, record_console)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(record_console.export_text(), encoding="utf-8")
            console.print(f"Wrote text report to [bold cyan]{out}[/bold cyan]")
        else:
            _render_text_report(metrics, per_symbol_rows, console)
        return

    if fmt is ReportFormat.json:
        payload = {"metrics": metrics, "per_symbol": per_symbol_rows}
        rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    elif fmt is ReportFormat.html:
        rendered = render_html_report(metrics, per_symbol_rows)
    else:
        rendered = render_markdown_report(metrics, per_symbol_rows)

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered, encoding="utf-8")
        console.print(f"Wrote {fmt.value} report to [bold cyan]{out}[/bold cyan]")
    else:
        typer.echo(rendered, nl=False)


@app.command("estimate-cost")
def estimate_cost_cmd(
    project_dir: Annotated[
        Path,
        typer.Argument(help="Path to the target Python project directory."),
    ],
    config_path: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Path to PyMutRoute YAML configuration file."),
    ] = None,
    avg_rounds: Annotated[
        int,
        typer.Option("--avg-rounds", min=1, help="Estimated average agent rounds per symbol."),
    ] = 3,
    escalation_rate: Annotated[
        float,
        typer.Option(
            "--escalation-rate",
            min=0.0,
            max=1.0,
            help="Expected fraction of rounds escalated to Tier 2 LLM in cascaded mode.",
        ),
    ] = 0.25,
) -> None:
    """Estimate token usage and USD cost before running the pipeline."""
    console = Console()
    if not project_dir.is_dir():
        console.print(f"[red]Error:[/red] Project directory not found: {project_dir}")
        raise typer.Exit(code=1)

    try:
        config = load_config(config_path)
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    estimate = estimate_project_cost(
        project_dir,
        config,
        avg_rounds=avg_rounds,
        escalation_rate=escalation_rate,
    )

    console.print(
        Panel.fit(
            f"Project: [bold]{estimate.project_dir}[/bold]\n"
            f"Modules indexed: [cyan]{estimate.module_count}[/cyan] | "
            f"Testable symbols: [cyan]{estimate.symbol_count}[/cyan] | "
            f"Mean sliced context: [cyan]{estimate.mean_context_tokens:.1f}[/cyan] tokens\n"
            f"Assumed avg rounds/symbol: [cyan]{estimate.avg_rounds}[/cyan] | "
            f"Configured budget cap: [cyan]${estimate.budget_cap_usd:.4f}[/cyan]",
            title="PyMutRoute Cost Estimate",
            border_style="cyan",
        )
    )

    pure_llm_cost = estimate.scenarios[-1].estimated_cost_usd
    table = Table(title="Estimated Cost by Routing Strategy", show_header=True)
    table.add_column("Strategy", style="bold")
    table.add_column("Models")
    table.add_column("Prompt Tokens", justify="right")
    table.add_column("Completion Tokens", justify="right")
    table.add_column("Total Tokens", justify="right")
    table.add_column("Est. Cost (USD)", justify="right", style="bold green")
    table.add_column("Savings vs Pure-LLM", justify="right")

    for scenario in estimate.scenarios:
        if pure_llm_cost > 0.0:
            savings_pct = (1.0 - scenario.estimated_cost_usd / pure_llm_cost) * 100.0
            savings_str = f"{savings_pct:.1f}%"
        else:
            savings_str = "0.0%"
        table.add_row(
            scenario.name,
            scenario.models_label,
            f"{scenario.prompt_tokens:,}",
            f"{scenario.completion_tokens:,}",
            f"{scenario.total_tokens:,}",
            f"${scenario.estimated_cost_usd:.4f}",
            savings_str,
        )

    console.print(table)

    cascaded_cost = estimate.scenarios[1].estimated_cost_usd
    if estimate.budget_cap_usd > 0.0 and cascaded_cost > estimate.budget_cap_usd:
        console.print(
            f"[yellow]Warning:[/yellow] Estimated cascaded cost (${cascaded_cost:.4f}) "
            f"exceeds configured budget cap (${estimate.budget_cap_usd:.4f})."
        )


__all__ = [
    "PR_COMMENT_MARKER",
    "CostEstimate",
    "CostScenario",
    "ReportFormat",
    "RoutingMode",
    "app",
    "estimate_project_cost",
    "render_markdown_report",
]
