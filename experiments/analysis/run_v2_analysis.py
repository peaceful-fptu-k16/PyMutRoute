#!/usr/bin/env python3
"""Reproducible statistical analysis and publication SVG generator for PyMutRoute v2.0."""

from __future__ import annotations

import argparse
import csv
import html
import statistics
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from experiments.analysis.pareto import ParetoPoint, compute_pareto_frontier
from experiments.analysis.stats import (
    holm_bonferroni,
    vargha_delaney_a12,
    wilcoxon_signed_rank,
)

V2_RQ1_COLUMNS: tuple[str, ...] = (
    "project",
    "method",
    "seed",
    "symbols_total",
    "symbols_passed",
    "pass_rate_pct",
    "line_cov_pct",
    "branch_cov_pct",
    "mut_score_all_pct",
    "mut_score_cov_pct",
    "eq_filtered",
    "slm_calls",
    "llm_calls",
    "escalations",
    "cost_usd",
    "elapsed_s",
)

V1_METHOD_MAP: tuple[tuple[str, str], ...] = (
    ("full", "v1_full"),
    ("llm_only", "v1_llm_only"),
    ("coverup", "v1_coverup"),
    ("slm_only", "v1_slm_only"),
    ("pynguin", "v1_pynguin"),
)

ABLATION_ORDER: tuple[str, ...] = (
    "v2_full",
    "pure_llm",
    "v2_predictive_trizone",
    "v2_ablation_no_persistent",
    "v2_ablation_no_batch",
    "v2_ablation_no_early_stop",
    "v2_ablation_no_parallel",
)

STATS_METRICS: tuple[str, ...] = (
    "elapsed_s",
    "cost_usd",
    "mut_score_all_pct",
    "mut_score_cov_pct",
    "line_cov_pct",
    "branch_cov_pct",
)


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_csv(
    path: Path,
    fieldnames: Sequence[str],
    rows: Sequence[dict[str, Any]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def sync_v2_rq1(src_csv: Path, dst_csv: Path) -> list[dict[str, str]]:
    """Normalize and sort the 120-row v2_main CSV into ``results/summary/v2_rq1.csv``."""
    rows = _read_csv_rows(src_csv)
    rows.sort(key=lambda r: (r["method"], int(r["seed"]), r["project"]))
    _write_csv(dst_csv, V2_RQ1_COLUMNS, rows)
    return rows


def _summarize_group(label: str, rows: Sequence[dict[str, str]]) -> dict[str, str | int | float]:
    n = len(rows)
    total_cost = sum(float(r["cost_usd"]) for r in rows)
    ms_all_vals = [float(r["mut_score_all_pct"]) for r in rows]
    time_mins = [float(r["elapsed_s"]) / 60.0 for r in rows]
    ms_all_mean = statistics.fmean(ms_all_vals)
    eff = ms_all_mean / ((total_cost / n) * 100.0) if total_cost > 0.0 else 0.0
    return {
        "method": label,
        "n_runs": n,
        "pass_rate_pct": round(statistics.fmean(float(r["pass_rate_pct"]) for r in rows), 2),
        "line_cov_pct": round(statistics.fmean(float(r["line_cov_pct"]) for r in rows), 2),
        "branch_cov_pct": round(statistics.fmean(float(r["branch_cov_pct"]) for r in rows), 2),
        "ms_all_mean_pct": round(ms_all_mean, 2),
        "ms_all_median_pct": round(statistics.median(ms_all_vals), 2),
        "ms_cov_mean_pct": round(statistics.fmean(float(r["mut_score_cov_pct"]) for r in rows), 2),
        "total_cost_usd": round(total_cost, 4),
        "cost_eff_ms_per_cent": round(eff, 2),
        "mean_time_min": round(statistics.fmean(time_mins), 2),
        "median_time_min": round(statistics.median(time_mins), 2),
    }


def build_v2_rq1_summary(
    v2_rows: Sequence[dict[str, str]],
    v1_rows: Sequence[dict[str, str]],
    out_csv: Path,
) -> list[dict[str, str | int | float]]:
    """Build 7-method v2+v1 summary table plus doudizhu sensitivity rows."""
    summary_rows: list[dict[str, str | int | float]] = []
    v2_full_rows = [r for r in v2_rows if r["method"] == "v2_full"]
    v2_pure_rows = [r for r in v2_rows if r["method"] == "pure_llm"]
    summary_rows.append(_summarize_group("v2_full", v2_full_rows))
    summary_rows.append(_summarize_group("v2_pure_llm", v2_pure_rows))

    for src_name, dst_name in V1_METHOD_MAP:
        subset = [r for r in v1_rows if r["method"] == src_name]
        if subset:
            summary_rows.append(_summarize_group(dst_name, subset))

    excl_rows = [
        r
        for r in v2_full_rows
        if not (r["project"] == "doudizhu" and float(r["line_cov_pct"]) == 0.0)
    ]
    if excl_rows:
        summary_rows.append(_summarize_group("v2_full_excl_doudizhu_0", excl_rows))

    full_19_rows = [r for r in v2_full_rows if r["project"] != "doudizhu"]
    if full_19_rows:
        summary_rows.append(_summarize_group("v2_full_excl_doudizhu_19", full_19_rows))

    pure_19_rows = [r for r in v2_pure_rows if r["project"] != "doudizhu"]
    if pure_19_rows:
        summary_rows.append(_summarize_group("v2_pure_llm_excl_doudizhu_19", pure_19_rows))

    fields = [
        "method",
        "n_runs",
        "pass_rate_pct",
        "line_cov_pct",
        "branch_cov_pct",
        "ms_all_mean_pct",
        "ms_all_median_pct",
        "ms_cov_mean_pct",
        "total_cost_usd",
        "cost_eff_ms_per_cent",
        "mean_time_min",
        "median_time_min",
    ]
    _write_csv(out_csv, fields, summary_rows)
    return summary_rows


def _build_paired_stats_scope(
    scope: str,
    full_map: dict[Any, dict[str, float]],
    baselines: Sequence[tuple[str, dict[Any, dict[str, float]]]],
) -> list[dict[str, str | int | float]]:
    out: list[dict[str, str | int | float]] = []
    for metric in STATS_METRICS:
        raw_pvals: list[float] = []
        pending: list[dict[str, str | int | float]] = []
        for comp_name, base_map in baselines:
            common_keys = sorted(set(full_map) & set(base_map))
            if not common_keys:
                continue
            xs = [full_map[k][metric] for k in common_keys]
            ys = [base_map[k][metric] for k in common_keys]
            w_res = wilcoxon_signed_rank(xs, ys)
            a12_res = vargha_delaney_a12(xs, ys)
            x_mean = statistics.fmean(xs)
            y_mean = statistics.fmean(ys)
            delta = x_mean - y_mean
            delta_pct = (delta / y_mean * 100.0) if y_mean != 0.0 else 0.0
            raw_pvals.append(w_res.p_value)
            pending.append(
                {
                    "scope": scope,
                    "comparison": f"v2_full_vs_{comp_name}",
                    "metric": metric,
                    "n_pairs": len(common_keys),
                    "v2_full_mean": round(x_mean, 4),
                    "baseline_mean": round(y_mean, 4),
                    "delta": round(delta, 4),
                    "delta_pct": round(delta_pct, 2),
                    "w_stat": round(w_res.statistic, 4),
                    "p_raw": w_res.p_value,
                    "p_adj_holm": 0.0,
                    "sig_adj_005": "false",
                    "a12": round(a12_res.a12, 4),
                    "a12_magnitude": a12_res.magnitude,
                }
            )
        if not pending:
            continue
        adj_pvals = holm_bonferroni(raw_pvals)
        for row, p_adj in zip(pending, adj_pvals, strict=True):
            row["p_adj_holm"] = p_adj
            row["sig_adj_005"] = "true" if p_adj < 0.05 else "false"
            out.append(row)
    return out


def _index_runs(rows: Sequence[dict[str, str]]) -> dict[tuple[int, str], dict[str, float]]:
    idx: dict[tuple[int, str], dict[str, float]] = {}
    for r in rows:
        idx[(int(r["seed"]), r["project"])] = {m: float(r[m]) for m in STATS_METRICS}
    return idx


def _project_means(
    run_map: dict[tuple[int, str], dict[str, float]],
) -> dict[str, dict[str, float]]:
    grouped: dict[str, list[dict[str, float]]] = defaultdict(list)
    for (_seed, proj), vals in run_map.items():
        grouped[proj].append(vals)
    return {
        proj: {m: statistics.fmean(item[m] for item in items) for m in STATS_METRICS}
        for proj, items in sorted(grouped.items())
    }


def build_v2_rq1_stats(
    v2_rows: Sequence[dict[str, str]],
    v1_rows: Sequence[dict[str, str]],
    out_csv: Path,
) -> list[dict[str, str | int | float]]:
    """Compute Wilcoxon + Holm-Bonferroni + A12 at both project (n=20) and run (n=60) levels."""
    full_run = _index_runs([r for r in v2_rows if r["method"] == "v2_full"])
    baselines_run = [
        ("v2_pure_llm", _index_runs([r for r in v2_rows if r["method"] == "pure_llm"])),
        ("v1_full", _index_runs([r for r in v1_rows if r["method"] == "full"])),
        ("v1_llm_only", _index_runs([r for r in v1_rows if r["method"] == "llm_only"])),
        ("v1_coverup", _index_runs([r for r in v1_rows if r["method"] == "coverup"])),
    ]
    full_proj = _project_means(full_run)
    baselines_proj = [(name, _project_means(rmap)) for name, rmap in baselines_run]

    rows = _build_paired_stats_scope("project_level_20", full_proj, baselines_proj)
    rows.extend(_build_paired_stats_scope("run_level_60", full_run, baselines_run))

    fields = [
        "scope",
        "comparison",
        "metric",
        "n_pairs",
        "v2_full_mean",
        "baseline_mean",
        "delta",
        "delta_pct",
        "w_stat",
        "p_raw",
        "p_adj_holm",
        "sig_adj_005",
        "a12",
        "a12_magnitude",
    ]
    _write_csv(out_csv, fields, rows)
    return rows


def build_v2_ablation_summary(
    ablation_csv: Path,
    out_csv: Path,
) -> list[dict[str, str | int | float]]:
    """Aggregate the 42-row Package 2 CSV into canonical 7-method + non-outlier summary."""
    all_rows = _read_csv_rows(ablation_csv)
    by_method: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in all_rows:
        by_method[row["method"]].append(row)

    ref_full = by_method["v2_full"]
    ref_pure = by_method["pure_llm"]
    full_tot_t = sum(float(r["elapsed_s"]) for r in ref_full)
    full_tot_c = sum(float(r["cost_usd"]) for r in ref_full)
    pure_tot_c = sum(float(r["cost_usd"]) for r in ref_pure)

    def _agg(label: str, items: Sequence[dict[str, str]], scale_ref: float = 1.0) -> dict[str, Any]:
        n = len(items)
        tot_t_min = sum(float(r["elapsed_s"]) for r in items) / 60.0
        mean_t_min = tot_t_min / n
        tot_c = sum(float(r["cost_usd"]) for r in items)
        ms_all = statistics.fmean(float(r["mut_score_all_pct"]) for r in items)
        eff = ms_all / ((tot_c / n) * 100.0) if tot_c > 0.0 else 0.0
        d_t = ((tot_t_min * 60.0) - (full_tot_t * scale_ref)) / (full_tot_t * scale_ref) * 100.0
        d_cf = (tot_c - (full_tot_c * scale_ref)) / (full_tot_c * scale_ref) * 100.0
        d_cp = (tot_c - (pure_tot_c * scale_ref)) / (pure_tot_c * scale_ref) * 100.0
        return {
            "method": label,
            "n_projects": n,
            "mean_time_min": round(mean_t_min, 2),
            "total_time_min": round(tot_t_min, 2),
            "delta_time_vs_v2_full_pct": round(d_t, 1),
            "ms_all_pct": round(ms_all, 2),
            "ms_cov_pct": round(statistics.fmean(float(r["mut_score_cov_pct"]) for r in items), 2),
            "line_cov_pct": round(statistics.fmean(float(r["line_cov_pct"]) for r in items), 2),
            "branch_cov_pct": round(statistics.fmean(float(r["branch_cov_pct"]) for r in items), 2),
            "slm_calls": sum(int(r["slm_calls"]) for r in items),
            "llm_calls": sum(int(r["llm_calls"]) for r in items),
            "escalations": sum(int(r["escalations"]) for r in items),
            "total_cost_usd": round(tot_c, 4),
            "delta_cost_vs_v2_full_pct": round(d_cf, 1),
            "delta_cost_vs_pure_llm_pct": round(d_cp, 1),
            "cost_eff_ms_per_cent": round(eff, 2),
        }

    summary_rows: list[dict[str, Any]] = []
    for method in ABLATION_ORDER:
        if method in by_method:
            summary_rows.append(_agg(method, by_method[method]))

    pred_excl = [r for r in by_method.get("v2_predictive_trizone", []) if r["project"] != "slugify"]
    if pred_excl:
        full_excl_t = sum(float(r["elapsed_s"]) for r in ref_full if r["project"] != "slugify")
        full_excl_c = sum(float(r["cost_usd"]) for r in ref_full if r["project"] != "slugify")
        pure_excl_c = sum(float(r["cost_usd"]) for r in ref_pure if r["project"] != "slugify")
        tot_t_min = sum(float(r["elapsed_s"]) for r in pred_excl) / 60.0
        tot_c = sum(float(r["cost_usd"]) for r in pred_excl)
        ms_all = statistics.fmean(float(r["mut_score_all_pct"]) for r in pred_excl)
        n = len(pred_excl)
        summary_rows.append(
            {
                "method": "v2_predictive_trizone_excl_slugify",
                "n_projects": n,
                "mean_time_min": round(tot_t_min / n, 2),
                "total_time_min": round(tot_t_min, 2),
                "delta_time_vs_v2_full_pct": round(
                    ((tot_t_min * 60.0) - full_excl_t) / full_excl_t * 100.0, 1
                ),
                "ms_all_pct": round(ms_all, 2),
                "ms_cov_pct": round(
                    statistics.fmean(float(r["mut_score_cov_pct"]) for r in pred_excl), 2
                ),
                "line_cov_pct": round(
                    statistics.fmean(float(r["line_cov_pct"]) for r in pred_excl), 2
                ),
                "branch_cov_pct": round(
                    statistics.fmean(float(r["branch_cov_pct"]) for r in pred_excl), 2
                ),
                "slm_calls": sum(int(r["slm_calls"]) for r in pred_excl),
                "llm_calls": sum(int(r["llm_calls"]) for r in pred_excl),
                "escalations": sum(int(r["escalations"]) for r in pred_excl),
                "total_cost_usd": round(tot_c, 4),
                "delta_cost_vs_v2_full_pct": round((tot_c - full_excl_c) / full_excl_c * 100.0, 1),
                "delta_cost_vs_pure_llm_pct": round((tot_c - pure_excl_c) / pure_excl_c * 100.0, 1),
                "cost_eff_ms_per_cent": round(ms_all / ((tot_c / n) * 100.0), 2),
            }
        )

    fields = [
        "method",
        "n_projects",
        "mean_time_min",
        "total_time_min",
        "delta_time_vs_v2_full_pct",
        "ms_all_pct",
        "ms_cov_pct",
        "line_cov_pct",
        "branch_cov_pct",
        "slm_calls",
        "llm_calls",
        "escalations",
        "total_cost_usd",
        "delta_cost_vs_v2_full_pct",
        "delta_cost_vs_pure_llm_pct",
        "cost_eff_ms_per_cent",
    ]
    _write_csv(out_csv, fields, summary_rows)
    return summary_rows


def render_v2_speed_cost_pareto_svg(
    summary_rows: Sequence[dict[str, str | int | float]],
) -> str:
    """Render two-panel Cost vs. MS_all and Time vs. MS_all SVG chart (n=60 runs/method)."""
    width, height = 920, 420
    keep = {
        "v2_full",
        "v2_pure_llm",
        "v1_full",
        "v1_llm_only",
        "v1_coverup",
        "v1_pynguin",
        "v1_slm_only",
    }
    rows = [r for r in summary_rows if str(r["method"]) in keep]
    by_name = {str(r["method"]): r for r in rows}

    colors = {
        "v2_full": "#0284c7",
        "v2_pure_llm": "#7c3aed",
        "v1_full": "#0f766e",
        "v1_llm_only": "#64748b",
        "v1_coverup": "#d97706",
        "v1_pynguin": "#6b7280",
        "v1_slm_only": "#dc2626",
    }
    cost_offsets = {
        "v2_full": (-10, -14, "middle"),
        "v2_pure_llm": (0, -12, "middle"),
        "v1_full": (10, 18, "start"),
        "v1_llm_only": (-10, -12, "end"),
        "v1_coverup": (10, 4, "start"),
        "v1_pynguin": (10, -8, "start"),
        "v1_slm_only": (10, 4, "start"),
    }
    time_offsets = {
        "v2_full": (12, 16, "start"),
        "v2_pure_llm": (12, -10, "start"),
        "v1_full": (-10, -12, "end"),
        "v1_llm_only": (0, -14, "middle"),
        "v1_coverup": (12, 4, "start"),
        "v1_pynguin": (10, -8, "start"),
        "v1_slm_only": (-10, 4, "end"),
    }

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect width="{width}" height="{height}" fill="#ffffff"/>',
        '  <defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" '
        'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#0284c7"/></marker></defs>',
        f'  <text x="{width / 2:.0f}" y="26" text-anchor="middle" font-size="16" '
        'font-weight="bold" fill="#0f172a">'
        "PyMutRoute v2.0 vs. v1.0 Baselines (20 Repos &#215; 3 Seeds = 60 Runs / Method)</text>",
    ]

    # Left panel: Total Cost (USD / 60 runs) vs MS_all (%)
    lx0, ly0, lw, lh = 68.0, 62.0, 355.0, 290.0
    max_cost = 6.0
    lines.append(
        f'  <text x="{lx0 + lw / 2:.1f}" y="50" text-anchor="middle" font-size="12.5" '
        'font-weight="bold" fill="#1e293b">Total API Cost (USD / 60 runs) vs. MS_all</text>'
    )
    for i in range(6):
        f = i / 5.0
        gx = lx0 + f * lw
        gy = ly0 + (1.0 - f) * lh
        lines.append(
            f'  <line x1="{gx:.1f}" y1="{ly0}" x2="{gx:.1f}" y2="{ly0 + lh}" stroke="#e2e8f0"/>'
        )
        lines.append(
            f'  <line x1="{lx0}" y1="{gy:.1f}" x2="{lx0 + lw}" y2="{gy:.1f}" stroke="#e2e8f0"/>'
        )
        lines.append(
            f'  <text x="{gx:.1f}" y="{ly0 + lh + 18}" text-anchor="middle" '
            f'font-size="10.5" fill="#475569">${f * max_cost:.1f}</text>'
        )
        lines.append(
            f'  <text x="{lx0 - 8}" y="{gy + 4:.1f}" text-anchor="end" '
            f'font-size="10.5" fill="#475569">{f * 100:.0f}%</text>'
        )
    lines.append(
        f'  <line x1="{lx0}" y1="{ly0}" x2="{lx0}" y2="{ly0 + lh}" '
        'stroke="#334155" stroke-width="1.3"/>'
    )
    lines.append(
        f'  <line x1="{lx0}" y1="{ly0 + lh}" x2="{lx0 + lw}" y2="{ly0 + lh}" '
        'stroke="#334155" stroke-width="1.3"/>'
    )

    p_pts = compute_pareto_frontier(
        [
            ParetoPoint(
                label=str(r["method"]),
                cost_usd=float(r["total_cost_usd"]),
                mutation_score_pct=float(r["ms_all_mean_pct"]),
            )
            for r in rows
        ]
    )
    frontier = [p for p in p_pts if p.is_pareto]
    if len(frontier) >= 2:
        poly = " ".join(
            f"{lx0 + (p.cost_usd / max_cost) * lw:.1f},"
            f"{ly0 + (1.0 - p.mutation_score_pct / 100.0) * lh:.1f}"
            for p in frontier
        )
        lines.append(
            f'  <polyline points="{poly}" fill="none" stroke="#0284c7" '
            'stroke-width="2" stroke-dasharray="5,4"/>'
        )
    for pt in p_pts:
        px = lx0 + (pt.cost_usd / max_cost) * lw
        py = ly0 + (1.0 - pt.mutation_score_pct / 100.0) * lh
        rad = 7.5 if pt.label.startswith("v2_") else 5.5
        stroke = "#0f172a" if pt.is_pareto else "#ffffff"
        lines.append(
            f'  <circle cx="{px:.1f}" cy="{py:.1f}" r="{rad}" '
            f'fill="{colors.get(pt.label, "#475569")}" stroke="{stroke}" stroke-width="1.5"/>'
        )
        dx, dy, anc = cost_offsets.get(pt.label, (8, -8, "start"))
        lines.append(
            f'  <text x="{px + dx:.1f}" y="{py + dy:.1f}" text-anchor="{anc}" '
            f'font-size="10" font-weight="{"bold" if pt.label.startswith("v2_") else "normal"}" '
            f'fill="#0f172a">{html.escape(pt.label)}</text>'
        )
    lines.append(
        f'  <text x="{lx0 + lw / 2:.1f}" y="{height - 26}" text-anchor="middle" '
        'font-size="11" fill="#334155">Total Tier-2 API Cost (USD, lower is better)</text>'
    )
    lines.append(
        f'  <text x="18" y="{ly0 + lh / 2:.1f}" text-anchor="middle" font-size="11" '
        f'fill="#334155" transform="rotate(-90 18 {ly0 + lh / 2:.1f})">'
        "Mean Mutation Score — All Lines (%)</text>"
    )

    # Right panel: Mean Wall Time (min/repo) vs MS_all (%)
    rx0, ry0, rw, rh = 524.0, 62.0, 355.0, 290.0
    max_time = 70.0
    lines.append(
        f'  <text x="{rx0 + rw / 2:.1f}" y="50" text-anchor="middle" font-size="12.5" '
        'font-weight="bold" fill="#1e293b">Mean Wall Time (min/repo) vs. MS_all</text>'
    )
    for i in range(6):
        f = i / 5.0
        gx = rx0 + f * rw
        gy = ry0 + (1.0 - f) * rh
        lines.append(
            f'  <line x1="{gx:.1f}" y1="{ry0}" x2="{gx:.1f}" y2="{ry0 + rh}" stroke="#e2e8f0"/>'
        )
        lines.append(
            f'  <line x1="{rx0}" y1="{gy:.1f}" x2="{rx0 + rw}" y2="{gy:.1f}" stroke="#e2e8f0"/>'
        )
        lines.append(
            f'  <text x="{gx:.1f}" y="{ry0 + rh + 18}" text-anchor="middle" '
            f'font-size="10.5" fill="#475569">{f * max_time:.0f}m</text>'
        )
        lines.append(
            f'  <text x="{rx0 - 8}" y="{gy + 4:.1f}" text-anchor="end" '
            f'font-size="10.5" fill="#475569">{f * 100:.0f}%</text>'
        )
    lines.append(
        f'  <line x1="{rx0}" y1="{ry0}" x2="{rx0}" y2="{ry0 + rh}" '
        'stroke="#334155" stroke-width="1.3"/>'
    )
    lines.append(
        f'  <line x1="{rx0}" y1="{ry0 + rh}" x2="{rx0 + rw}" y2="{ry0 + rh}" '
        'stroke="#334155" stroke-width="1.3"/>'
    )

    if "v1_full" in by_name and "v2_full" in by_name:
        v1 = by_name["v1_full"]
        v2 = by_name["v2_full"]
        x1 = rx0 + (float(v1["mean_time_min"]) / max_time) * rw
        y1 = ry0 + (1.0 - float(v1["ms_all_mean_pct"]) / 100.0) * rh
        x2 = rx0 + (float(v2["mean_time_min"]) / max_time) * rw
        y2 = ry0 + (1.0 - float(v2["ms_all_mean_pct"]) / 100.0) * rh
        lines.append(
            f'  <line x1="{x1 - 7:.1f}" y1="{y1:.1f}" x2="{x2 + 10:.1f}" y2="{y2:.1f}" '
            'stroke="#0284c7" stroke-width="2.2" marker-end="url(#arr)"/>'
        )
        lines.append(
            f'  <text x="{(x1 + x2) / 2:.1f}" y="{y2 + 18:.1f}" text-anchor="middle" '
            'font-size="10.5" font-weight="bold" fill="#0369a1">'
            "&#8722;90.3% (10.35&#215; faster, p_adj=7.64e-6)</text>"
        )

    for r in rows:
        label = str(r["method"])
        tx = rx0 + (float(r["mean_time_min"]) / max_time) * rw
        ty = ry0 + (1.0 - float(r["ms_all_mean_pct"]) / 100.0) * rh
        rad = 7.5 if label.startswith("v2_") else 5.5
        lines.append(
            f'  <circle cx="{tx:.1f}" cy="{ty:.1f}" r="{rad}" '
            f'fill="{colors.get(label, "#475569")}" stroke="#0f172a" stroke-width="1.2"/>'
        )
        dx, dy, anc = time_offsets.get(label, (8, -8, "start"))
        lines.append(
            f'  <text x="{tx + dx:.1f}" y="{ty + dy:.1f}" text-anchor="{anc}" '
            f'font-size="10" font-weight="{"bold" if label.startswith("v2_") else "normal"}" '
            f'fill="#0f172a">{html.escape(label)}</text>'
        )

    lines.append(
        f'  <text x="{rx0 + rw / 2:.1f}" y="{height - 26}" text-anchor="middle" '
        'font-size="11" fill="#334155">Mean Wall-Clock Time per Repo (minutes, lower is better)'
        "</text>"
    )
    lines.append(
        '  <text x="460" y="408" text-anchor="middle" font-size="9.5" fill="#64748b">'
        "Dashed blue line marks non-dominated Cost vs. MS_all Pareto frontier. "
        "Internal DeepSeek pricing shown (gateway billing ≈ 2.97&#215; uniformly).</text>"
    )
    lines.append("</svg>\n")
    return "\n".join(lines)


def render_v2_ablation_speedup_svg(
    ablation_summary: Sequence[dict[str, str | int | float]],
) -> str:
    """Render two-panel horizontal bar chart for Package 2 ablation & Tri-Zone (seed=42)."""
    width, height = 920, 440
    rows = [r for r in ablation_summary if str(r["method"]) in ABLATION_ORDER]
    label_map = {
        "v2_full": "v2_full (cascaded)",
        "pure_llm": "pure_llm",
        "v2_predictive_trizone": "v2_predictive_trizone*",
        "v2_ablation_no_persistent": "no_persistent",
        "v2_ablation_no_batch": "no_batch (B=1)",
        "v2_ablation_no_early_stop": "no_early_stop",
        "v2_ablation_no_parallel": "no_parallel (W=1)",
    }
    color_map = {
        "v2_full": "#0284c7",
        "pure_llm": "#7c3aed",
        "v2_predictive_trizone": "#059669",
        "v2_ablation_no_persistent": "#94a3b8",
        "v2_ablation_no_batch": "#f59e0b",
        "v2_ablation_no_early_stop": "#ea580c",
        "v2_ablation_no_parallel": "#dc2626",
    }

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'  <text x="{width / 2:.0f}" y="28" text-anchor="middle" font-size="16" '
        'font-weight="bold" fill="#0f172a">'
        "Package 2: Speed Ablation &amp; LOFO Predictive Tri-Zone "
        "(6 Core Projects, Seed 42)</text>",
    ]

    lx0, ly0, lw, lh = 195.0, 68.0, 290.0, 310.0
    rx0, ry0, rw = 570.0, 68.0, 215.0
    max_t = 120.0
    max_c = 0.30
    row_h = lh / max(1, len(rows))
    bar_h = row_h * 0.58

    lines.append(
        f'  <text x="{lx0 + lw / 2:.1f}" y="54" text-anchor="middle" font-size="12" '
        'font-weight="bold" fill="#1e293b">Total Wall Time (min, 6 repos)</text>'
    )
    lines.append(
        f'  <text x="{rx0 + rw / 2:.1f}" y="54" text-anchor="middle" font-size="12" '
        'font-weight="bold" fill="#1e293b">Total API Cost ($) &amp; MS_all</text>'
    )
    for t in (0, 30, 60, 90, 120):
        gx = lx0 + (t / max_t) * lw
        lines.append(
            f'  <line x1="{gx:.1f}" y1="{ly0}" x2="{gx:.1f}" y2="{ly0 + lh}" stroke="#e2e8f0"/>'
        )
        lines.append(
            f'  <text x="{gx:.1f}" y="{ly0 + lh + 18}" text-anchor="middle" '
            f'font-size="10.5" fill="#475569">{t}m</text>'
        )
    for c in (0.0, 0.1, 0.2, 0.3):
        gx = rx0 + (c / max_c) * rw
        lines.append(
            f'  <line x1="{gx:.1f}" y1="{ry0}" x2="{gx:.1f}" y2="{ry0 + lh}" stroke="#e2e8f0"/>'
        )
        lines.append(
            f'  <text x="{gx:.1f}" y="{ry0 + lh + 18}" text-anchor="middle" '
            f'font-size="10.5" fill="#475569">${c:.2f}</text>'
        )

    for idx, r in enumerate(rows):
        m = str(r["method"])
        cy = ly0 + idx * row_h + (row_h - bar_h) / 2.0
        mid = cy + bar_h / 2.0
        col = color_map.get(m, "#475569")
        tot_t = float(r["total_time_min"])
        d_t = float(r["delta_time_vs_v2_full_pct"])
        tot_c = float(r["total_cost_usd"])
        ms_all = float(r["ms_all_pct"])
        tw = (tot_t / max_t) * lw
        cw = (tot_c / max_c) * rw

        lines.append(
            f'  <text x="{lx0 - 10}" y="{mid + 4:.1f}" text-anchor="end" '
            f'font-size="11" font-weight="{"bold" if m == "v2_full" else "normal"}" '
            f'fill="#0f172a">{html.escape(label_map.get(m, m))}</text>'
        )
        lines.append(
            f'  <rect x="{lx0}" y="{cy:.1f}" width="{tw:.1f}" height="{bar_h:.1f}" '
            f'rx="3" fill="{col}"/>'
        )
        lines.append(
            f'  <text x="{lx0 + tw + 6:.1f}" y="{mid + 4:.1f}" font-size="10" '
            f'fill="#1e293b">{tot_t:.1f}m ({d_t:+.1f}%)</text>'
        )
        lines.append(
            f'  <rect x="{rx0}" y="{cy:.1f}" width="{cw:.1f}" height="{bar_h:.1f}" '
            f'rx="3" fill="{col}"/>'
        )
        lines.append(
            f'  <text x="{rx0 + cw + 6:.1f}" y="{mid + 4:.1f}" font-size="10" '
            f'fill="#1e293b">${tot_c:.3f} | {ms_all:.1f}%</text>'
        )

    lines.append(
        f'  <line x1="{lx0}" y1="{ly0}" x2="{lx0}" y2="{ly0 + lh}" '
        'stroke="#334155" stroke-width="1.3"/>'
    )
    lines.append(
        f'  <line x1="{rx0}" y1="{ry0}" x2="{rx0}" y2="{ry0 + lh}" '
        'stroke="#334155" stroke-width="1.3"/>'
    )
    lines.append(
        f'  <text x="{width / 2:.0f}" y="{height - 16}" text-anchor="middle" '
        'font-size="9.5" fill="#64748b">'
        "*v2_predictive_trizone (LOFO 0.85/0.92): &#8722;57.9% SLM calls; "
        "83.48% MS_all on 5/6 repos excl. slugify Phase-A outlier.</text>"
    )
    lines.append("</svg>\n")
    return "\n".join(lines)


def render_v2_timing_breakdown_svg(timing_csv: Path) -> str:
    """Render stacked horizontal bar chart of mean CPU phase timings (n=60 runs each)."""
    width, height = 880, 360
    rows = [r for r in _read_csv_rows(timing_csv) if r["scope"] == "overall_mean"]
    segments: tuple[tuple[str, str, str], ...] = (
        ("phase_a_slm_s", "Phase A SLM", "#dc2626"),
        ("phase_a_llm_s", "Phase A LLM", "#0284c7"),
        ("phase_b_llm_s", "Phase B LLM", "#7c3aed"),
        ("mutmut_init_s", "mutmut init", "#f59e0b"),
        ("mutmut_exec_s", "mutmut exec", "#10b981"),
        ("pytest_all", "pytest + cov", "#64748b"),
        ("other_s", "C2 / show / other", "#cbd5e1"),
    )

    def _extract_seg(r: dict[str, str]) -> dict[str, float]:
        return {
            "phase_a_slm_s": float(r["phase_a_slm_s"]),
            "phase_a_llm_s": float(r["phase_a_llm_s"]),
            "phase_b_llm_s": float(r["phase_b_llm_s"]),
            "mutmut_init_s": float(r["mutmut_init_s"]),
            "mutmut_exec_s": float(r["mutmut_exec_s"]),
            "pytest_all": float(r["phase_a_pytest_s"]) + float(r["phase_b_pytest_s"]),
            "other_s": (
                float(r["c2_filter_s"])
                + float(r["mutmut_show_s"])
                + float(r["phase_b_slm_s"])
                + float(r["slice_s"])
            ),
        }

    x0, y0, plot_w = 158.0, 82.0, 660.0
    max_cpu = 1750.0
    bar_h = 56.0
    gap = 48.0

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'  <text x="{width / 2:.0f}" y="28" text-anchor="middle" font-size="16" '
        'font-weight="bold" fill="#0f172a">'
        "Per-Phase Mean CPU Time Breakdown (20 Repos &#215; 3 Seeds = 60 Runs / Method)</text>",
        f'  <text x="{width / 2:.0f}" y="48" text-anchor="middle" font-size="11" '
        'fill="#475569">Parallelism (symbol_jobs=6 on 12 vCPU) compresses CPU-sum time '
        "into 6.11m (v2_full, 4.29&#215;) and 5.24m (pure_llm, 3.51&#215;) wall time</text>",
    ]

    for tick in (0, 250, 500, 750, 1000, 1250, 1500, 1750):
        gx = x0 + (tick / max_cpu) * plot_w
        lines.append(
            f'  <line x1="{gx:.1f}" y1="{y0 - 8}" x2="{gx:.1f}" '
            f'y2="{y0 + 2 * bar_h + gap + 12}" stroke="#e2e8f0"/>'
        )
        lines.append(
            f'  <text x="{gx:.1f}" y="{y0 + 2 * bar_h + gap + 28}" text-anchor="middle" '
            f'font-size="10.5" fill="#475569">{tick}s</text>'
        )

    for idx, r in enumerate(rows):
        method = str(r["method"])
        cpu_sum = float(r["cpu_sum_elapsed_s"])
        wall_m = float(r["wall_total_s"]) / 60.0
        eff_spd = float(r["parallel_speedup"])
        segs = _extract_seg(r)
        by = y0 + idx * (bar_h + gap)
        lines.append(
            f'  <text x="{x0 - 12}" y="{by + bar_h / 2 - 2:.1f}" text-anchor="end" '
            f'font-size="12" font-weight="bold" fill="#0f172a">{html.escape(method)}</text>'
        )
        lines.append(
            f'  <text x="{x0 - 12}" y="{by + bar_h / 2 + 14:.1f}" text-anchor="end" '
            f'font-size="10" fill="#475569">wall {wall_m:.2f}m ({eff_spd:.2f}&#215;)</text>'
        )
        cur_x = x0
        for key, _lbl, col in segments:
            val = segs[key]
            if val <= 0.0:
                continue
            sw = (val / max_cpu) * plot_w
            pct = (val / cpu_sum * 100.0) if cpu_sum > 0.0 else 0.0
            lines.append(
                f'  <rect x="{cur_x:.1f}" y="{by:.1f}" width="{sw:.1f}" '
                f'height="{bar_h:.1f}" fill="{col}"/>'
            )
            if sw >= 54.0:
                txt_col = "#0f172a" if col in {"#f59e0b", "#cbd5e1"} else "#ffffff"
                lines.append(
                    f'  <text x="{cur_x + sw / 2:.1f}" y="{by + bar_h / 2 + 4:.1f}" '
                    f'text-anchor="middle" font-size="10" font-weight="bold" '
                    f'fill="{txt_col}">{pct:.1f}%</text>'
                )
            cur_x += sw
        lines.append(
            f'  <text x="{cur_x + 6:.1f}" y="{by + bar_h / 2 + 4:.1f}" font-size="10.5" '
            f'font-weight="bold" fill="#0f172a">{cpu_sum:.0f}s</text>'
        )

    # Bottom legend
    leg_y = 296.0
    leg_x = 122.0
    for idx, (_key, lbl, col) in enumerate(segments):
        lx = leg_x + (idx % 4) * 180.0
        ly = leg_y + (idx // 4) * 24.0
        lines.append(
            f'  <rect x="{lx:.1f}" y="{ly:.1f}" width="13" height="13" rx="2" fill="{col}"/>'
        )
        lines.append(
            f'  <text x="{lx + 19:.1f}" y="{ly + 11:.1f}" font-size="10.5" '
            f'fill="#1e293b">{html.escape(lbl)}</text>'
        )

    lines.append("</svg>\n")
    return "\n".join(lines)


def run_all(
    *,
    v2_main_csv: Path = Path("results/v2_main/v2_rq1.csv"),
    v1_rq1_csv: Path = Path("results/summary/rq1.csv"),
    ablation_csv: Path = Path("results/summary/v2_ablation_seed42.csv"),
    timing_csv: Path = Path("results/summary/v2_timing_breakdown.csv"),
    summary_dir: Path = Path("results/summary"),
    figures_dir: Path = Path("results/reproduced_tables/figures"),
) -> dict[str, Path]:
    """Generate all v2.0 summary CSVs and publication SVG charts."""
    v2_rq1_out = summary_dir / "v2_rq1.csv"
    v2_rows = sync_v2_rq1(v2_main_csv, v2_rq1_out)
    v1_rows = _read_csv_rows(v1_rq1_csv)

    rq1_summary_out = summary_dir / "v2_rq1_summary.csv"
    summary_rows = build_v2_rq1_summary(v2_rows, v1_rows, rq1_summary_out)

    rq1_stats_out = summary_dir / "v2_rq1_stats.csv"
    build_v2_rq1_stats(v2_rows, v1_rows, rq1_stats_out)

    ablation_summary_out = summary_dir / "v2_ablation_summary.csv"
    ab_summary_rows = build_v2_ablation_summary(ablation_csv, ablation_summary_out)

    figures_dir.mkdir(parents=True, exist_ok=True)
    fig_pareto = figures_dir / "v2_speed_cost_pareto.svg"
    fig_pareto.write_text(render_v2_speed_cost_pareto_svg(summary_rows), encoding="utf-8")

    fig_ablation = figures_dir / "v2_ablation_speedup.svg"
    fig_ablation.write_text(render_v2_ablation_speedup_svg(ab_summary_rows), encoding="utf-8")

    fig_timing = figures_dir / "v2_timing_breakdown.svg"
    fig_timing.write_text(render_v2_timing_breakdown_svg(timing_csv), encoding="utf-8")

    return {
        "v2_rq1": v2_rq1_out,
        "v2_rq1_summary": rq1_summary_out,
        "v2_rq1_stats": rq1_stats_out,
        "v2_ablation_summary": ablation_summary_out,
        "fig_pareto": fig_pareto,
        "fig_ablation": fig_ablation,
        "fig_timing": fig_timing,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for PyMutRoute v2.0 statistical summaries and SVG figures."""
    parser = argparse.ArgumentParser(description="Generate PyMutRoute v2.0 CSV summaries and SVGs.")
    parser.add_argument("--v2-main-csv", type=Path, default=Path("results/v2_main/v2_rq1.csv"))
    parser.add_argument("--v1-rq1-csv", type=Path, default=Path("results/summary/rq1.csv"))
    parser.add_argument(
        "--ablation-csv",
        type=Path,
        default=Path("results/summary/v2_ablation_seed42.csv"),
    )
    parser.add_argument(
        "--timing-csv",
        type=Path,
        default=Path("results/summary/v2_timing_breakdown.csv"),
    )
    parser.add_argument("--summary-dir", type=Path, default=Path("results/summary"))
    parser.add_argument(
        "--figures-dir", type=Path, default=Path("results/reproduced_tables/figures")
    )
    args = parser.parse_args(argv)

    outputs = run_all(
        v2_main_csv=args.v2_main_csv,
        v1_rq1_csv=args.v1_rq1_csv,
        ablation_csv=args.ablation_csv,
        timing_csv=args.timing_csv,
        summary_dir=args.summary_dir,
        figures_dir=args.figures_dir,
    )
    for name, path in outputs.items():
        print(f"[v2_analysis] {name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
