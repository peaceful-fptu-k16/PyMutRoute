"""Automatic LaTeX (booktabs) and Markdown table generator from ``results/summary/*.csv`` (P4.7).

Reads summary CSV files produced during Phase 4 and emits:
- LaTeX tables with ``booktabs`` rules for ``results/reproduced_tables/*.tex``
- GitHub-Flavored Markdown tables for ``results/reproduced_tables/markdown/*.md``
"""

from __future__ import annotations

import argparse
import csv
from collections.abc import Sequence
from pathlib import Path

_LATEX_SPECIAL_CHARS: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

_TABLE_METADATA: dict[str, tuple[str, str]] = {
    "rq1": (
        "RQ1: Effectiveness Comparison Across Benchmarks",
        "tab:rq1-effectiveness",
    ),
    "rq1_bugs": (
        "RQ1: Real-Bug Detection on Verified BugsInPy Subset",
        "tab:rq1-bugs",
    ),
    "rq2_cost": (
        "RQ2: Token Usage, API Cost, and SLM Resolution Rate",
        "tab:rq2-cost",
    ),
    "rq3_ablation": (
        "RQ3: Ablation Study of C1 (Slicing), C2 (Filter), and C3 (Routing)",
        "tab:rq3-ablation",
    ),
    "c2_filter_prf": (
        "C2 Equivalent Mutant Filter Precision, Recall, F1, and Inter-Rater Agreement",
        "tab:c2-filter-prf",
    ),
    "rq1_summary": (
        "RQ1 Summary (All 20 Projects and Independent Project Families)",
        "tab:rq1-summary",
    ),
    "rq1_rq2_stats": (
        "Wilcoxon Signed-Rank Tests (Holm-Bonferroni Adjusted) and Vargha-Delaney A12 Effect Sizes",
        "tab:rq1-rq2-stats",
    ),
    "pareto_frontier": (
        "Cost-Effectiveness Pareto Frontier (Tier 2 API USD vs. Mutation Score)",
        "tab:pareto-frontier",
    ),
    "rq1_bugs_summary": (
        "BugsInPy Per-Project Real-Bug Detection Summary (26 Verified Bugs)",
        "tab:rq1-bugs-summary",
    ),
    "rq_predictive_router": (
        "P4.8 Predictive Router (XGBoost) Leave-One-Family-Out Cross-Validation",
        "tab:rq-predictive-router",
    ),
    "smells_summary": (
        "P4.9 AST Test-Smell Audit Summary Across 300 Generated Test Suites",
        "tab:smells-summary",
    ),
    "rq3_sensitivity": (
        "RQ3: Axial Hyperparameter Sensitivity Around Default (k=2, m=1, T=5)",
        "tab:rq3-sensitivity",
    ),
    "rq_predictive_router_live": (
        "P4.8 Live Online Validation of PredictiveRouterPolicy vs. Cascaded Full",
        "tab:rq-predictive-router-live",
    ),
    "test_smells_before_after": (
        "P4.9 Live Local-SLM Test-Smell Refactoring Under RegressionGate",
        "tab:test-smells-before-after",
    ),
    "v2_rq1": (
        "PyMutRoute v2.0 vs. Pure-LLM v2.0 Full Per-Run Results (120 Runs)",
        "tab:v2-rq1",
    ),
    "v2_rq1_summary": (
        "PyMutRoute v2.0 Effectiveness, Cost, and Execution Time Summary (60 Runs per Method)",
        "tab:v2-rq1-summary",
    ),
    "v2_rq1_stats": (
        "PyMutRoute v2.0 Wilcoxon Signed-Rank Tests (Holm-Bonferroni) and Vargha-Delaney A12",
        "tab:v2-rq1-stats",
    ),
    "v2_ablation_seed42": (
        "PyMutRoute v2.0 Package 2 Per-Project Results on Six Core Repositories (Seed 42)",
        "tab:v2-ablation-seed42",
    ),
    "v2_ablation_summary": (
        "PyMutRoute v2.0 Speed Ablation and Predictive Tri-Zone Summary (6 Core Projects, Seed 42)",
        "tab:v2-ablation-summary",
    ),
    "v2_timing_breakdown": (
        "PyMutRoute v2.0 Per-Phase CPU and Wall-Clock Timing Breakdown (120 Runs)",
        "tab:v2-timing-breakdown",
    ),
    "v2_predictive_router_lofo": (
        "PyMutRoute v2.0 Nested LOFO-CV of Platt-Calibrated XGBoost Router (1,056 Symbols)",
        "tab:v2-predictive-router-lofo",
    ),
    "v2_predictive_router_pareto": (
        "PyMutRoute v2.0 Tri-Zone Routing Pareto Sweep Over Calibrated Probability Thresholds",
        "tab:v2-predictive-router-pareto",
    ),
    "v2_c2_filter_audit": (
        "C2 Equivalent Mutant Filter v2.0 Counterfactual (180 Gold) and Live (60 Runs) Audit",
        "tab:v2-c2-filter-audit",
    ),
    "v2_rq1_bugs": (
        "PyMutRoute Real-Bug Detection on 26 Verified BugsInPy Bugs",
        "tab:v2-rq1-bugs",
    ),
    "v2_rq1_bugs_summary": (
        "BugsInPy Per-Project Real-Bug Detection Summary (26 Verified Bugs)",
        "tab:v2-rq1-bugs-summary",
    ),
    "v2_component_ablation_seed42": (
        "Per-Project Component Ablation Results on Six Core Repositories (Seed 42)",
        "tab:v2-component-ablation-seed42",
    ),
    "v2_unified_ablation_summary": (
        (
            "Unified Same-Hardware Ablation Summary "
            "(Component, Engine, and Routing; 6 Core Repos, Seed 42)"
        ),
        "tab:v2-unified-ablation-summary",
    ),
    "v2_pure_stats": (
        (
            "Single-Version PyMutRoute Wilcoxon Signed-Rank Tests "
            "(Holm-Bonferroni, m=4) and Vargha-Delaney A12"
        ),
        "tab:v2-pure-stats",
    ),
    "v2_pure_family_summary": (
        (
            "Single-Version PyMutRoute Summary Across All 20 Repos, "
            "7 Independent Families, and 19 Non-doudizhu Repos"
        ),
        "tab:v2-pure-family-summary",
    ),
    "v2_smells_all": (
        "AST Test-Smell Audit Per Run (PyMutRoute and Pure-LLM, 120 Test Suites)",
        "tab:v2-smells-all",
    ),
    "v2_smells_summary": (
        "AST Test-Smell Audit Summary (PyMutRoute and Pure-LLM, 60 Runs Each)",
        "tab:v2-smells-summary",
    ),
}


def escape_latex(text: str) -> str:
    """Escape special LaTeX characters in table cell text."""
    return "".join(_LATEX_SPECIAL_CHARS.get(ch, ch) for ch in text)


def _is_numeric_cell(value: str) -> bool:
    """Return True if a cell looks numeric (for right-alignment in tables)."""
    stripped = value.strip().replace(",", "").replace("%", "").replace("$", "")
    if not stripped:
        return False
    # Handle mean ± std format
    head = stripped.split("±")[0].split("+/-")[0].strip()
    try:
        float(head)
        return True
    except ValueError:
        return False


def _infer_column_alignments(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Infer ``l`` (text) or ``r`` (numeric) alignment for each column."""
    alignments: list[str] = []
    for col_idx in range(len(headers)):
        col_vals = [row[col_idx] for row in rows if col_idx < len(row) and row[col_idx].strip()]
        if col_vals and all(_is_numeric_cell(v) for v in col_vals):
            alignments.append("r")
        else:
            alignments.append("l")
    return alignments


def read_summary_csv(csv_path: Path) -> tuple[list[str], list[list[str]]]:
    """Read header and rows from a summary CSV file."""
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        all_rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not all_rows:
        raise ValueError(f"Summary CSV is empty: {csv_path}")
    return all_rows[0], all_rows[1:]


def render_latex_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    caption: str,
    label: str,
) -> str:
    """Render a LaTeX ``table`` environment using ``booktabs``."""
    alignments = _infer_column_alignments(headers, rows)
    col_spec = "".join(alignments)
    header_line = " & ".join(f"\\textbf{{{escape_latex(h)}}}" for h in headers) + r" \\"

    lines: list[str] = [
        "% Auto-generated by experiments/analysis/make_tables.py — DO NOT EDIT MANUALLY",
        r"\begin{table}[t]",
        r"  \centering",
        f"  \\caption{{{escape_latex(caption)}}}",
        f"  \\label{{{label}}}",
        f"  \\begin{{tabular}}{{{col_spec}}}",
        r"    \toprule",
        f"    {header_line}",
        r"    \midrule",
    ]

    for row in rows:
        padded = [row[i] if i < len(row) else "" for i in range(len(headers))]
        escaped = " & ".join(escape_latex(cell) for cell in padded)
        lines.append(f"    {escaped} \\\\")

    lines.extend(
        [
            r"    \bottomrule",
            r"  \end{tabular}",
            r"\end{table}",
            "",
        ]
    )
    return "\n".join(lines)


def render_markdown_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    title: str,
) -> str:
    """Render a GitHub-Flavored Markdown table suitable for thesis chapters."""
    alignments = _infer_column_alignments(headers, rows)
    sep_cells = ["---:" if a == "r" else "---" for a in alignments]

    def _clean(cell: str) -> str:
        return cell.replace("|", r"\|").strip()

    lines: list[str] = [
        "<!-- Auto-generated by experiments/analysis/make_tables.py -->",
        f"### {title}",
        "",
        "| " + " | ".join(_clean(h) for h in headers) + " |",
        "| " + " | ".join(sep_cells) + " |",
    ]
    for row in rows:
        padded = [row[i] if i < len(row) else "" for i in range(len(headers))]
        lines.append("| " + " | ".join(_clean(cell) for cell in padded) + " |")
    lines.append("")
    return "\n".join(lines)


def generate_tables(
    summary_dir: Path,
    latex_dir: Path,
    markdown_dir: Path,
) -> dict[str, tuple[Path, Path]]:
    """Convert every ``*.csv`` in ``summary_dir`` into ``.tex`` and ``.md`` tables."""
    if not summary_dir.is_dir():
        raise FileNotFoundError(f"Summary directory not found: {summary_dir}")

    latex_dir.mkdir(parents=True, exist_ok=True)
    markdown_dir.mkdir(parents=True, exist_ok=True)

    generated: dict[str, tuple[Path, Path]] = {}
    for csv_path in sorted(summary_dir.glob("*.csv")):
        stem = csv_path.stem
        headers, rows = read_summary_csv(csv_path)
        default_caption = stem.replace("_", " ").title()
        caption, label = _TABLE_METADATA.get(stem, (default_caption, f"tab:{stem}"))

        tex_path = latex_dir / f"{stem}.tex"
        md_path = markdown_dir / f"{stem}.md"

        tex_path.write_text(
            render_latex_table(headers, rows, caption=caption, label=label),
            encoding="utf-8",
        )
        md_path.write_text(
            render_markdown_table(headers, rows, title=caption),
            encoding="utf-8",
        )
        generated[stem] = (tex_path, md_path)

    return generated


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for generating paper and thesis tables."""
    parser = argparse.ArgumentParser(
        description="Generate LaTeX (booktabs) and Markdown tables from results/summary/*.csv."
    )
    parser.add_argument("--summary-dir", type=Path, default=Path("results/summary"))
    parser.add_argument("--latex-dir", type=Path, default=Path("results/reproduced_tables"))
    parser.add_argument(
        "--markdown-dir", type=Path, default=Path("results/reproduced_tables/markdown")
    )
    args = parser.parse_args(argv)

    generated = generate_tables(args.summary_dir, args.latex_dir, args.markdown_dir)
    for stem, (tex_path, md_path) in generated.items():
        print(f"[make_tables] {stem}: {tex_path} | {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

__all__ = [
    "escape_latex",
    "generate_tables",
    "main",
    "read_summary_csv",
    "render_latex_table",
    "render_markdown_table",
]
