"""P4.3 (RQ2 Cost & Pareto Frontier) + preliminary P4.7 statistical summary script.

Reads logged experiment CSVs (`results/summary/rq1_batch1.csv` and `rq1_bugs.csv`) and
`experiments/benchmarks.lock` (LOC per project) to produce:
- ``results/summary/rq2_cost.csv``
- ``results/summary/pareto_frontier.csv`` & ``paper/figures/pareto.svg``
- ``results/summary/rq1_rq2_stats.csv`` (Wilcoxon signed-rank + Vargha-Delaney A12)
- LaTeX & Markdown tables via ``experiments/analysis/make_tables.py``
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

from experiments.analysis.make_tables import generate_tables
from experiments.analysis.pareto import (
    ParetoPoint,
    compute_pareto_frontier,
    export_pareto_csv,
    export_pareto_svg,
)
from experiments.analysis.stats import vargha_delaney_a12, wilcoxon_signed_rank

ROOT = Path(__file__).resolve().parent.parent.parent
SUMMARY_DIR = ROOT / "results" / "summary"
PAPER_TABLES = ROOT / "paper" / "tables"
PAPER_FIGURES = ROOT / "paper" / "figures"
THESIS_TABLES = ROOT / "thesis" / "tables"

_LOCK_ROW_RE = re.compile(r"^\|\s*\d+\s*\|\s*`([^`]+)`\s*\|\s*\d+\s*\|\s*([\d,]+)\s*\|")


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
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    rq1_rows = load_csv_rows(SUMMARY_DIR / "rq1_batch1.csv")
    locs = load_project_locs(ROOT / "experiments" / "benchmarks.lock")

    # Index by (project, method)
    by_pm: dict[tuple[str, str], dict[str, str]] = {}
    projects: list[str] = []
    methods: list[str] = []
    for row in rq1_rows:
        proj = row["project"]
        meth = row["method"]
        by_pm[(proj, meth)] = row
        if proj not in projects:
            projects.append(proj)
        if meth not in methods:
            methods.append(meth)

    # 1. Build results/summary/rq2_cost.csv
    rq2_rows: list[dict[str, object]] = []
    for proj in projects:
        loc = locs.get(proj, 0)
        llm_only_cost = float(by_pm[(proj, "llm_only")]["cost_usd"])
        coverup_cost = float(by_pm[(proj, "coverup")]["cost_usd"])
        for meth in ("pynguin", "slm_only", "coverup", "full", "llm_only"):
            r = by_pm[(proj, meth)]
            slm_calls = int(r["slm_calls"])
            llm_calls = int(r["llm_calls"])
            total_calls = slm_calls + llm_calls
            slm_share = round(100.0 * slm_calls / total_calls, 2) if total_calls > 0 else 0.0
            cost = float(r["cost_usd"])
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
                    "escalations": int(r["escalations"]),
                    "cost_usd": round(cost, 6),
                    "cost_per_100_loc": cost_per_100,
                    "elapsed_s": round(float(r["elapsed_s"]), 2),
                    "savings_vs_llm_only_pct": sav_llm,
                    "savings_vs_coverup_pct": sav_cov,
                }
            )

    # Append macro/total summary row per method
    total_loc = sum(locs.get(p, 0) for p in projects)
    total_llm_only_cost = sum(float(by_pm[(p, "llm_only")]["cost_usd"]) for p in projects)
    total_coverup_cost = sum(float(by_pm[(p, "coverup")]["cost_usd"]) for p in projects)
    for meth in ("pynguin", "slm_only", "coverup", "full", "llm_only"):
        slm_tot = sum(int(by_pm[(p, meth)]["slm_calls"]) for p in projects)
        llm_tot = sum(int(by_pm[(p, meth)]["llm_calls"]) for p in projects)
        esc_tot = sum(int(by_pm[(p, meth)]["escalations"]) for p in projects)
        cost_tot = sum(float(by_pm[(p, meth)]["cost_usd"]) for p in projects)
        time_tot = sum(float(by_pm[(p, meth)]["elapsed_s"]) for p in projects)
        tot_calls = slm_tot + llm_tot
        rq2_rows.append(
            {
                "project": "TOTAL_6_PROJECTS",
                "loc": total_loc,
                "method": meth,
                "slm_calls": slm_tot,
                "llm_calls": llm_tot,
                "slm_share_pct": round(100.0 * slm_tot / tot_calls, 2) if tot_calls > 0 else 0.0,
                "escalations": esc_tot,
                "cost_usd": round(cost_tot, 6),
                "cost_per_100_loc": round(cost_tot / (total_loc / 100.0), 6) if total_loc else 0.0,
                "elapsed_s": round(time_tot, 2),
                "savings_vs_llm_only_pct": round(
                    100.0 * (total_llm_only_cost - cost_tot) / total_llm_only_cost, 2
                ),
                "savings_vs_coverup_pct": round(
                    100.0 * (total_coverup_cost - cost_tot) / total_coverup_cost, 2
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
    write_csv(SUMMARY_DIR / "rq2_cost.csv", rq2_fields, rq2_rows)

    # 2. Pareto Frontier (Cost vs Macro Mutation Score All across 6 MultiFileTest projects)
    pareto_inputs: list[ParetoPoint] = []
    for meth in ("pynguin", "slm_only", "coverup", "full", "llm_only"):
        cost_tot = sum(float(by_pm[(p, meth)]["cost_usd"]) for p in projects)
        ms_macro = sum(float(by_pm[(p, meth)]["mut_score_all_pct"]) for p in projects) / len(
            projects
        )
        line_macro = sum(float(by_pm[(p, meth)]["line_cov_pct"]) for p in projects) / len(projects)
        label_map = {
            "pynguin": "Pynguin 0.48",
            "slm_only": "PyMutRoute (SLM-only)",
            "coverup": "CoverUp 0.6.3",
            "full": "PyMutRoute (Full)",
            "llm_only": "PyMutRoute (LLM-only)",
        }
        pareto_inputs.append(
            ParetoPoint(
                label=label_map[meth],
                cost_usd=round(cost_tot, 6),
                mutation_score_pct=round(ms_macro, 2),
                extra={"line_cov_pct": round(line_macro, 2)},
            )
        )

    frontier = compute_pareto_frontier(pareto_inputs)
    export_pareto_csv(frontier, SUMMARY_DIR / "pareto_frontier.csv")
    export_pareto_svg(
        frontier,
        PAPER_FIGURES / "pareto.svg",
        title="Pareto Frontier: API Cost vs. Mutation Score (6 MultiFileTest Projects, Seed 42)",
    )

    # 3. Pairwise Wilcoxon signed-rank + Vargha-Delaney A12 (full vs each baseline)
    stat_rows: list[dict[str, object]] = []
    metrics_to_test = [
        ("line_cov_pct", "higher"),
        ("branch_cov_pct", "higher"),
        ("mut_score_all_pct", "higher"),
        ("cost_usd", "lower"),
    ]
    for baseline in ("pynguin", "slm_only", "coverup", "llm_only"):
        for metric_col, direction in metrics_to_test:
            xs = [float(by_pm[(p, "full")][metric_col]) for p in projects]
            ys = [float(by_pm[(p, baseline)][metric_col]) for p in projects]
            w = wilcoxon_signed_rank(xs, ys)
            a12 = vargha_delaney_a12(xs, ys)
            mean_full = sum(xs) / len(xs)
            mean_base = sum(ys) / len(ys)
            stat_rows.append(
                {
                    "comparison": f"full_vs_{baseline}",
                    "metric": metric_col,
                    "better_direction": direction,
                    "mean_full": round(mean_full, 4),
                    "mean_baseline": round(mean_base, 4),
                    "delta": round(mean_full - mean_base, 4),
                    "wilcoxon_stat": round(w.statistic, 4),
                    "p_value": round(w.p_value, 4),
                    "significant_005": w.significant,
                    "a12": round(a12.a12, 4),
                    "effect_magnitude": a12.magnitude,
                }
            )

    write_csv(
        SUMMARY_DIR / "rq1_rq2_stats.csv",
        [
            "comparison",
            "metric",
            "better_direction",
            "mean_full",
            "mean_baseline",
            "delta",
            "wilcoxon_stat",
            "p_value",
            "significant_005",
            "a12",
            "effect_magnitude",
        ],
        stat_rows,
    )

    # 4. Also produce a compact BugsInPy per-project summary CSV for paper tables
    bugs_rows = load_csv_rows(SUMMARY_DIR / "rq1_bugs.csv")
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
            "coverup_cost_usd": round(sum(bug_agg[p]["coverup_cost"] for p in bug_projects), 4),
        }
    )
    write_csv(
        SUMMARY_DIR / "rq1_bugs_summary.csv",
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
    generated = generate_tables(SUMMARY_DIR, PAPER_TABLES, THESIS_TABLES)
    print(f"Generated {len(generated)} table pairs (LaTeX + Markdown).")
    print("Pareto Frontier:")
    for pt in frontier:
        mark = "*PARETO*" if pt.is_pareto else "dominated"
        print(
            f"  {pt.label:24s} | cost=${pt.cost_usd:.4f} | "
            f"MS={pt.mutation_score_pct:6.2f}% | {mark}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
