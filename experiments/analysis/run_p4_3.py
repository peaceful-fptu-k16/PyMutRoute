"""P4.3 (RQ2 Cost & Pareto Frontier) + P4.7 statistical summary & family-aggregation script.

Reads logged experiment CSVs (``results/summary/rq1.csv`` across all 20 projects x 3 seeds,
or falls back to ``rq1_batch*.csv`` / ``rq1_batch1.csv`` plus ``rq1_bugs.csv``) and
``experiments/benchmarks.lock`` (LOC per project) to produce:
- ``results/summary/rq1_summary.csv`` (macro all-20 + family-aggregated mean ± std)
- ``results/summary/rq2_cost.csv``
- ``results/summary/pareto_frontier.csv`` & ``paper/figures/pareto.svg``
- ``results/summary/rq1_rq2_stats.csv`` (Wilcoxon signed-rank + Vargha-Delaney A12
  at both all-project and project-family scopes)
- ``results/summary/rq1_bugs_summary.csv``
- LaTeX & Markdown tables via ``experiments/analysis/make_tables.py``
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from experiments.analysis.make_tables import generate_tables
from experiments.analysis.pareto import (
    ParetoPoint,
    compute_pareto_frontier,
    export_pareto_csv,
    export_pareto_svg,
)
from experiments.analysis.stats import (
    holm_bonferroni,
    mean_std,
    vargha_delaney_a12,
    wilcoxon_signed_rank,
)

ROOT = Path(__file__).resolve().parent.parent.parent
SUMMARY_DIR = ROOT / "results" / "summary"
PAPER_TABLES = ROOT / "paper" / "tables"
PAPER_FIGURES = ROOT / "paper" / "figures"
THESIS_TABLES = ROOT / "thesis" / "tables"

_LOCK_ROW_RE = re.compile(r"^#?\s*\|\s*\d+\s*\|\s*`?([^`|\s]+)`?\s*\|\s*\d+\s*\|\s*([\d,]+)\s*\|")
_METHODS_ORDER = ("pynguin", "slm_only", "coverup", "full", "llm_only")

PROJECT_FAMILIES: dict[str, str] = {
    "stock": "family_stock",
    "stock2": "family_stock",
    "stock3": "family_stock",
    "stock4": "family_stock",
    "structly": "family_stock",
    "fuzzywuzzy": "family_fuzz",
    "thefuzz": "family_fuzz",
    "blackjack": "family_rlcard",
    "gin_rummy": "family_rlcard",
    "bridge": "family_rlcard",
    "nolimitholdem": "family_rlcard",
    "doudizhu": "family_rlcard",
    "limitholdem": "family_rlcard",
    "leducholdem": "family_rlcard",
    "mahjong": "family_rlcard",
    "uno": "family_rlcard",
}


def load_project_locs(lock_path: Path) -> dict[str, int]:
    """Parse per-project LOC from ``experiments/benchmarks.lock``."""
    locs: dict[str, int] = {}
    if not lock_path.is_file():
        return locs
    for line in lock_path.read_text(encoding="utf-8").splitlines():
        m = _LOCK_ROW_RE.match(line.strip())
        if m:
            locs[m.group(1)] = int(m.group(2).replace(",", ""))
    return locs


def load_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def resolve_rq1_rows(
    summary_dir: Path, rq1_csv: Path | None = None
) -> tuple[list[dict[str, str]], str]:
    """Load RQ1 rows from ``rq1.csv`` (preferred), combined batches, or ``rq1_batch1.csv``."""
    if rq1_csv is not None and rq1_csv.is_file():
        return load_csv_rows(rq1_csv), rq1_csv.name

    canonical = summary_dir / "rq1.csv"
    if canonical.is_file():
        return load_csv_rows(canonical), "rq1.csv"

    batch_files = sorted(summary_dir.glob("rq1_batch[0-9].csv"))
    if batch_files:
        seen: set[tuple[str, str, str]] = set()
        merged: list[dict[str, str]] = []
        for path in batch_files:
            for row in load_csv_rows(path):
                key = (row["project"], row["method"], row.get("seed", "42"))
                if key not in seen:
                    seen.add(key)
                    merged.append(row)
        return merged, f"{len(batch_files)}_batches"

    raise FileNotFoundError(f"No rq1.csv or rq1_batch*.csv found in {summary_dir}")


def aggregate_per_project(
    rq1_rows: list[dict[str, str]],
) -> tuple[dict[tuple[str, str], dict[str, float]], list[str], list[int]]:
    """Average multi-seed metrics for each ``(project, method)`` pair."""
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    projects: list[str] = []
    seeds: set[int] = set()
    for row in rq1_rows:
        proj = row["project"]
        meth = row["method"]
        grouped[(proj, meth)].append(row)
        if proj not in projects:
            projects.append(proj)
        if "seed" in row and str(row["seed"]).strip():
            seeds.add(int(row["seed"]))

    numeric_cols = (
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
    by_pm: dict[tuple[str, str], dict[str, float]] = {}
    for key, items in grouped.items():
        agg: dict[str, float] = {"n_seeds": float(len(items))}
        for col in numeric_cols:
            vals = [float(it.get(col, 0.0) or 0.0) for it in items]
            mu, sd = mean_std(vals)
            agg[col] = mu
            agg[f"{col}_std"] = sd
        by_pm[key] = agg
    return by_pm, projects, sorted(seeds)


def aggregate_families(
    by_pm: dict[tuple[str, str], dict[str, float]],
    projects: list[str],
    methods: tuple[str, ...],
) -> tuple[dict[tuple[str, str], dict[str, float]], list[str]]:
    """Collapse same-family projects (``stock*``, ``fuzz*``, ``rlcard``) into single units."""
    families: dict[str, list[str]] = defaultdict(list)
    family_order: list[str] = []
    for proj in projects:
        fam = PROJECT_FAMILIES.get(proj, f"single_{proj}")
        families[fam].append(proj)
        if fam not in family_order:
            family_order.append(fam)

    cols = (
        "pass_rate_pct",
        "line_cov_pct",
        "branch_cov_pct",
        "mut_score_all_pct",
        "mut_score_cov_pct",
        "cost_usd",
        "elapsed_s",
    )
    by_fm: dict[tuple[str, str], dict[str, float]] = {}
    for fam in family_order:
        members = families[fam]
        for meth in methods:
            avail = [by_pm[(p, meth)] for p in members if (p, meth) in by_pm]
            if not avail:
                continue
            by_fm[(fam, meth)] = {
                c: sum(a[c] for a in avail) / len(avail) for c in cols
            }
    return by_fm, family_order


def run_analysis(
    *,
    summary_dir: Path = SUMMARY_DIR,
    rq1_csv: Path | None = None,
    paper_tables: Path = PAPER_TABLES,
    paper_figures: Path = PAPER_FIGURES,
    thesis_tables: Path = THESIS_TABLES,
    locks_path: Path = ROOT / "experiments" / "benchmarks.lock",
) -> dict[str, Any]:
    """Execute full P4.3 + P4.7 analysis pipeline and emit CSV/SVG/LaTeX/Markdown outputs."""
    rq1_rows, source_tag = resolve_rq1_rows(summary_dir, rq1_csv)
    locs = load_project_locs(locks_path)
    by_pm, projects, seeds = aggregate_per_project(rq1_rows)
    present_methods = tuple(m for m in _METHODS_ORDER if any((p, m) in by_pm for p in projects))

    # 0. Build rq1_summary.csv (macro all-projects + family-aggregated mean ± std)
    rq1_sum_rows: list[dict[str, object]] = []
    by_fm, family_order = aggregate_families(by_pm, projects, present_methods)
    for scope_name, unit_list, table_map in (
        (f"ALL_{len(projects)}_PROJECTS", projects, by_pm),
        (f"FAMILY_{len(family_order)}_UNITS", family_order, by_fm),
    ):
        for meth in present_methods:
            avail = [table_map[(u, meth)] for u in unit_list if (u, meth) in table_map]
            if not avail:
                continue
            p_mu, p_sd = mean_std([a["pass_rate_pct"] for a in avail])
            l_mu, l_sd = mean_std([a["line_cov_pct"] for a in avail])
            b_mu, b_sd = mean_std([a["branch_cov_pct"] for a in avail])
            ma_mu, ma_sd = mean_std([a["mut_score_all_pct"] for a in avail])
            mc_mu, mc_sd = mean_std([a["mut_score_cov_pct"] for a in avail])
            c_mu, _ = mean_std([a["cost_usd"] for a in avail])
            rq1_sum_rows.append(
                {
                    "scope": scope_name,
                    "method": meth,
                    "units": len(avail),
                    "seeds": len(seeds),
                    "pass_rate": f"{p_mu:.2f} ± {p_sd:.2f}",
                    "line_cov": f"{l_mu:.2f} ± {l_sd:.2f}",
                    "branch_cov": f"{b_mu:.2f} ± {b_sd:.2f}",
                    "mut_score_all": f"{ma_mu:.2f} ± {ma_sd:.2f}",
                    "mut_score_cov": f"{mc_mu:.2f} ± {mc_sd:.2f}",
                    "mean_cost_per_proj_usd": round(c_mu, 4),
                }
            )
    write_csv(
        summary_dir / "rq1_summary.csv",
        [
            "scope",
            "method",
            "units",
            "seeds",
            "pass_rate",
            "line_cov",
            "branch_cov",
            "mut_score_all",
            "mut_score_cov",
            "mean_cost_per_proj_usd",
        ],
        rq1_sum_rows,
    )

    # 1. Build rq2_cost.csv (per-project seed-averaged cost + macro total)
    rq2_rows: list[dict[str, object]] = []
    for proj in projects:
        loc = locs.get(proj, 0)
        llm_only_cost = by_pm.get((proj, "llm_only"), {}).get("cost_usd", 0.0)
        coverup_cost = by_pm.get((proj, "coverup"), {}).get("cost_usd", 0.0)
        for meth in present_methods:
            if (proj, meth) not in by_pm:
                continue
            r = by_pm[(proj, meth)]
            slm_calls = round(r["slm_calls"], 1)
            llm_calls = round(r["llm_calls"], 1)
            total_calls = r["slm_calls"] + r["llm_calls"]
            slm_share = round(100.0 * r["slm_calls"] / total_calls, 2) if total_calls > 0 else 0.0
            cost = r["cost_usd"]
            cost_per_100 = round(cost / (loc / 100.0), 6) if loc > 0 else 0.0
            sav_llm = (
                round(100.0 * (llm_only_cost - cost) / llm_only_cost, 2)
                if llm_only_cost > 0
                else 0.0
            )
            sav_cov = (
                round(100.0 * (coverup_cost - cost) / coverup_cost, 2) if coverup_cost > 0 else 0.0
            )
            rq2_rows.append(
                {
                    "project": proj,
                    "loc": loc,
                    "method": meth,
                    "slm_calls": slm_calls,
                    "llm_calls": llm_calls,
                    "slm_share_pct": slm_share,
                    "escalations": round(r["escalations"], 1),
                    "cost_usd": round(cost, 6),
                    "cost_per_100_loc": cost_per_100,
                    "elapsed_s": round(r["elapsed_s"], 2),
                    "savings_vs_llm_only_pct": sav_llm,
                    "savings_vs_coverup_pct": sav_cov,
                }
            )

    total_loc = sum(locs.get(p, 0) for p in projects)
    total_llm_only_cost = sum(
        by_pm[(p, "llm_only")]["cost_usd"] for p in projects if (p, "llm_only") in by_pm
    )
    total_coverup_cost = sum(
        by_pm[(p, "coverup")]["cost_usd"] for p in projects if (p, "coverup") in by_pm
    )
    for meth in present_methods:
        avail_p = [p for p in projects if (p, meth) in by_pm]
        slm_tot = sum(by_pm[(p, meth)]["slm_calls"] for p in avail_p)
        llm_tot = sum(by_pm[(p, meth)]["llm_calls"] for p in avail_p)
        esc_tot = sum(by_pm[(p, meth)]["escalations"] for p in avail_p)
        cost_tot = sum(by_pm[(p, meth)]["cost_usd"] for p in avail_p)
        time_tot = sum(by_pm[(p, meth)]["elapsed_s"] for p in avail_p)
        tot_calls = slm_tot + llm_tot
        rq2_rows.append(
            {
                "project": f"TOTAL_{len(avail_p)}_PROJECTS",
                "loc": total_loc,
                "method": meth,
                "slm_calls": round(slm_tot, 1),
                "llm_calls": round(llm_tot, 1),
                "slm_share_pct": round(100.0 * slm_tot / tot_calls, 2) if tot_calls > 0 else 0.0,
                "escalations": round(esc_tot, 1),
                "cost_usd": round(cost_tot, 6),
                "cost_per_100_loc": round(cost_tot / (total_loc / 100.0), 6) if total_loc else 0.0,
                "elapsed_s": round(time_tot, 2),
                "savings_vs_llm_only_pct": (
                    round(100.0 * (total_llm_only_cost - cost_tot) / total_llm_only_cost, 2)
                    if total_llm_only_cost > 0
                    else 0.0
                ),
                "savings_vs_coverup_pct": (
                    round(100.0 * (total_coverup_cost - cost_tot) / total_coverup_cost, 2)
                    if total_coverup_cost > 0
                    else 0.0
                ),
            }
        )

    rq2_fields = [
        "project",
        "loc",
        "method",
        "slm_calls",
        "llm_calls",
        "slm_share_pct",
        "escalations",
        "cost_usd",
        "cost_per_100_loc",
        "elapsed_s",
        "savings_vs_llm_only_pct",
        "savings_vs_coverup_pct",
    ]
    write_csv(summary_dir / "rq2_cost.csv", rq2_fields, rq2_rows)

    # 2. Pareto Frontier
    label_map = {
        "pynguin": "Pynguin 0.48",
        "slm_only": "PyMutRoute (SLM-only)",
        "coverup": "CoverUp 0.6.3",
        "full": "PyMutRoute (Full)",
        "llm_only": "PyMutRoute (LLM-only)",
    }
    pareto_inputs: list[ParetoPoint] = []
    for meth in present_methods:
        avail_p = [p for p in projects if (p, meth) in by_pm]
        cost_tot = sum(by_pm[(p, meth)]["cost_usd"] for p in avail_p)
        ms_macro = sum(by_pm[(p, meth)]["mut_score_all_pct"] for p in avail_p) / len(avail_p)
        line_macro = sum(by_pm[(p, meth)]["line_cov_pct"] for p in avail_p) / len(avail_p)
        pareto_inputs.append(
            ParetoPoint(
                label=label_map.get(meth, meth),
                cost_usd=round(cost_tot, 6),
                mutation_score_pct=round(ms_macro, 2),
                extra={"line_cov_pct": round(line_macro, 2)},
            )
        )

    frontier = compute_pareto_frontier(pareto_inputs)
    export_pareto_csv(frontier, summary_dir / "pareto_frontier.csv")
    seed_desc = f"Seeds {','.join(str(s) for s in seeds)}" if seeds else "Seed 42"
    export_pareto_svg(
        frontier,
        paper_figures / "pareto.svg",
        title=(
            f"Pareto Frontier: Mean API Cost vs. Mutation Score "
            f"({len(projects)} Projects, {seed_desc})"
        ),
    )

    # 3. Pairwise Wilcoxon signed-rank + Vargha-Delaney A12 (All projects + Family-aggregated)
    stat_rows: list[dict[str, object]] = []
    raw_p_values: list[float] = []
    group_indices: dict[tuple[str, str], list[int]] = defaultdict(list)
    metrics_to_test = [
        ("line_cov_pct", "higher"),
        ("branch_cov_pct", "higher"),
        ("mut_score_all_pct", "higher"),
        ("cost_usd", "lower"),
    ]
    for scope_name, unit_list, table_map in (
        (f"all_{len(projects)}", projects, by_pm),
        (f"family_{len(family_order)}", family_order, by_fm),
    ):
        for baseline in ("pynguin", "slm_only", "coverup", "llm_only"):
            paired = [
                u for u in unit_list if (u, "full") in table_map and (u, baseline) in table_map
            ]
            if not paired:
                continue
            for metric_col, direction in metrics_to_test:
                xs = [table_map[(u, "full")][metric_col] for u in paired]
                ys = [table_map[(u, baseline)][metric_col] for u in paired]
                w = wilcoxon_signed_rank(xs, ys)
                a12 = vargha_delaney_a12(xs, ys)
                mean_full = sum(xs) / len(xs)
                mean_base = sum(ys) / len(ys)
                row_idx = len(stat_rows)
                raw_p_values.append(w.p_value)
                group_indices[(scope_name, metric_col)].append(row_idx)
                stat_rows.append(
                    {
                        "scope": scope_name,
                        "comparison": f"full_vs_{baseline}",
                        "metric": metric_col,
                        "n_units": len(paired),
                        "better_direction": direction,
                        "mean_full": round(mean_full, 4),
                        "mean_baseline": round(mean_base, 4),
                        "delta": round(mean_full - mean_base, 4),
                        "wilcoxon_stat": round(w.statistic, 4),
                        "p_value": round(w.p_value, 4),
                        "significant_005": w.significant,
                        "p_adj": 0.0,
                        "significant_adj_005": False,
                        "a12": round(a12.a12, 4),
                        "effect_magnitude": a12.magnitude,
                    }
                )

    for indices in group_indices.values():
        adj_ps = holm_bonferroni([raw_p_values[i] for i in indices])
        for row_idx, adj_p in zip(indices, adj_ps, strict=True):
            stat_rows[row_idx]["p_adj"] = round(adj_p, 4)
            stat_rows[row_idx]["significant_adj_005"] = adj_p < 0.05

    write_csv(
        summary_dir / "rq1_rq2_stats.csv",
        [
            "scope",
            "comparison",
            "metric",
            "n_units",
            "better_direction",
            "mean_full",
            "mean_baseline",
            "delta",
            "wilcoxon_stat",
            "p_value",
            "significant_005",
            "p_adj",
            "significant_adj_005",
            "a12",
            "effect_magnitude",
        ],
        stat_rows,
    )

    # 4. Also produce a compact BugsInPy per-project summary CSV if rq1_bugs.csv exists
    bugs_path = summary_dir / "rq1_bugs.csv"
    if bugs_path.is_file():
        bugs_rows = load_csv_rows(bugs_path)
        bug_agg: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        bug_projects: list[str] = []
        for row in bugs_rows:
            p = row["project"]
            m = row["method"]
            if p not in bug_projects:
                bug_projects.append(p)
            bug_agg[p][f"{m}_total"] += 1
            if str(row["detected"]).lower() == "true":
                bug_agg[p][f"{m}_detected"] += 1
            bug_agg[p][f"{m}_cost"] += float(row["cost_usd"])

        bugs_summary_rows: list[dict[str, object]] = []
        for p in bug_projects:
            n = int(bug_agg[p]["full_total"])
            f_det = int(bug_agg[p]["full_detected"])
            c_det = int(bug_agg[p]["coverup_detected"])
            bugs_summary_rows.append(
                {
                    "project": p,
                    "bugs": n,
                    "full_detected": f"{f_det}/{n} ({100.0 * f_det / n:.1f}%)",
                    "full_cost_usd": round(bug_agg[p]["full_cost"], 4),
                    "coverup_detected": f"{c_det}/{n} ({100.0 * c_det / n:.1f}%)",
                    "coverup_cost_usd": round(bug_agg[p]["coverup_cost"], 4),
                }
            )
        tot_n = sum(int(bug_agg[p]["full_total"]) for p in bug_projects)
        tot_f = sum(int(bug_agg[p]["full_detected"]) for p in bug_projects)
        tot_c = sum(int(bug_agg[p]["coverup_detected"]) for p in bug_projects)
        bugs_summary_rows.append(
            {
                "project": "TOTAL",
                "bugs": tot_n,
                "full_detected": f"{tot_f}/{tot_n} ({100.0 * tot_f / tot_n:.1f}%)",
                "full_cost_usd": round(sum(bug_agg[p]["full_cost"] for p in bug_projects), 4),
                "coverup_detected": f"{tot_c}/{tot_n} ({100.0 * tot_c / tot_n:.1f}%)",
                "coverup_cost_usd": round(
                    sum(bug_agg[p]["coverup_cost"] for p in bug_projects), 4
                ),
            }
        )
        write_csv(
            summary_dir / "rq1_bugs_summary.csv",
            [
                "project",
                "bugs",
                "full_detected",
                "full_cost_usd",
                "coverup_detected",
                "coverup_cost_usd",
            ],
            bugs_summary_rows,
        )

    # 5. Generate LaTeX (paper/tables/*.tex) & Markdown (thesis/tables/*.md)
    generated = generate_tables(summary_dir, paper_tables, thesis_tables)
    return {
        "source": source_tag,
        "projects": len(projects),
        "families": len(family_order),
        "seeds": seeds,
        "tables": len(generated),
        "frontier": frontier,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run P4.3 cost/Pareto and P4.7 stats/table build")
    parser.add_argument("--rq1-csv", type=Path, default=None)
    parser.add_argument("--summary-dir", type=Path, default=SUMMARY_DIR)
    args = parser.parse_args(argv)

    res = run_analysis(summary_dir=args.summary_dir, rq1_csv=args.rq1_csv)
    print(
        f"[p4.3] source={res['source']} projects={res['projects']} "
        f"families={res['families']} seeds={res['seeds']} tables={res['tables']}"
    )
    for pt in res["frontier"]:
        mark = "*PARETO*" if pt.is_pareto else "dominated"
        print(
            f"  {pt.label:24s} | cost=${pt.cost_usd:.4f} | "
            f"MS={pt.mutation_score_pct:6.2f}% | {mark}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
