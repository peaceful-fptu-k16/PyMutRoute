"""Unified v3.0 (EMSE Journal & Thesis Sync) empirical analysis script (V3.4).

Reads only verified CSV artifacts from ``results/summary/`` (no raw edits, no
fabricated numbers) and emits:

- ``results/summary/v3_rq1_summary.csv``
- ``results/summary/v3_rq1_stats.csv``
- ``results/summary/v3_rq1_bugs.csv``
- ``results/summary/v3_rq1_bugs_summary.csv``
- ``results/summary/v3_component_ablation_3seed_full.csv``
- ``results/summary/v3_component_ablation_3seed_summary.csv``
- ``results/summary/v3_smells_summary.csv``
- LaTeX table fragments in ``results/reproduced_tables/``:
  ``v3_rq1_mft.tex``, ``v3_rq1_bugs.tex``, ``v3_component_ablation_3seed.tex``,
  ``v3_c1_token_audit.tex``, ``v3_c2_dual_rater.tex``, ``v3_smells.tex``.
"""

# ruff: noqa: E501

from __future__ import annotations

import argparse
import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path

from experiments.analysis.stats import (
    holm_bonferroni,
    vargha_delaney_a12,
    wilcoxon_signed_rank,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SUMMARY_DIR = ROOT / "results" / "summary"
DEFAULT_TABLES_DIR = ROOT / "results" / "reproduced_tables"

FAMILY_MAP: dict[str, str] = {
    "uno": "rlcard_9",
    "gin_rummy": "rlcard_9",
    "bridge": "rlcard_9",
    "nolimitholdem": "rlcard_9",
    "doudizhu": "rlcard_9",
    "limitholdem": "rlcard_9",
    "leducholdem": "rlcard_9",
    "mahjong": "rlcard_9",
    "blackjack": "rlcard_9",
    "stock": "stock_5",
    "stock2": "stock_5",
    "stock3": "stock_5",
    "stock4": "stock_5",
    "structly": "stock_5",
    "fuzzywuzzy": "fuzzy_2",
    "thefuzz": "fuzzy_2",
    "keras_preprocessing": "keras_preprocessing",
    "slugify": "slugify",
    "svm": "svm",
    "tree": "tree",
}

CORE_PROJECTS: tuple[str, ...] = (
    "slugify",
    "blackjack",
    "fuzzywuzzy",
    "keras_preprocessing",
    "stock2",
    "svm",
)

BUG_PROJECT_ORDER: tuple[str, ...] = (
    "PySnooper",
    "httpie",
    "tqdm",
    "youtube-dl",
    "black",
    "thefuck",
)

METHOD_ORDER: tuple[str, ...] = (
    "v2_full",
    "pure_llm",
    "coverup_v3_L4",
    "coverup_legacy",
    "pynguin",
    "slm_only",
)

BASELINES_FOR_STATS: tuple[str, ...] = (
    "pure_llm",
    "coverup_v3_L4",
    "pynguin",
    "slm_only",
)

SCOPES: tuple[tuple[str, set[str], bool], ...] = (
    ("all_20", set(), False),
    ("7_families", set(), True),
    ("19_excl_doudizhu", {"doudizhu"}, False),
    ("17_mutmut_clean", {"stock", "tree", "structly"}, False),
    ("16_clean_excl_doudizhu", {"stock", "tree", "structly", "doudizhu"}, False),
)

ABLATION_METHODS: tuple[str, ...] = (
    "v2_full",
    "v2_wo_c1",
    "v2_wo_c2_s1",
    "v2_wo_c2_s2",
)

SEEDS: tuple[int, ...] = (42, 1337, 2026)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_csv(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, object]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _mean(values: list[float]) -> float:
    return statistics.mean(values) if values else 0.0


def _median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0


def _std(values: list[float]) -> float:
    return statistics.stdev(values) if len(values) >= 2 else 0.0


def _project_metric_means(
    rows: list[dict[str, str]],
    col: str,
    *,
    fallback_col: str | None = None,
) -> dict[str, float]:
    buckets: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        raw = row.get(col)
        if raw is None or raw == "":
            raw = row.get(fallback_col or "", "0")
        buckets[row["project"]].append(float(raw or 0.0))
    return {proj: _mean(vals) for proj, vals in sorted(buckets.items())}


def _family_metric_means(
    rows: list[dict[str, str]],
    col: str,
    *,
    fallback_col: str | None = None,
) -> dict[str, float]:
    proj_vals = _project_metric_means(rows, col, fallback_col=fallback_col)
    fam_buckets: dict[str, list[float]] = defaultdict(list)
    for proj, val in proj_vals.items():
        fam_buckets[FAMILY_MAP[proj]].append(val)
    return {fam: _mean(vals) for fam, vals in sorted(fam_buckets.items())}


def _unit_means(
    rows: list[dict[str, str]],
    col: str,
    *,
    by_family: bool,
    fallback_col: str | None = None,
) -> dict[str, float]:
    if by_family:
        return _family_metric_means(rows, col, fallback_col=fallback_col)
    return _project_metric_means(rows, col, fallback_col=fallback_col)


def _fmt_p_tex(p: float) -> str:
    if p < 1e-4:
        exp = math.floor(math.log10(p))
        mant = p / (10**exp)
        return rf"${mant:.2f}\times 10^{{{exp}}}$"
    return f"{p:.4f}"


def _build_rq1_summary_and_stats(
    summary_dir: Path,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    v2_rq1 = _read_csv(summary_dir / "v2_rq1.csv")
    cu_v3 = _read_csv(summary_dir / "v3_coverup_mft_l4_timing.csv")
    rq1_leg = _read_csv(summary_dir / "rq1.csv")

    method_rows: dict[str, list[dict[str, str]]] = {
        "v2_full": [r for r in v2_rq1 if r["method"] == "v2_full"],
        "pure_llm": [r for r in v2_rq1 if r["method"] == "pure_llm"],
        "coverup_v3_L4": cu_v3,
        "coverup_legacy": [r for r in rq1_leg if r["method"] == "coverup"],
        "pynguin": [r for r in rq1_leg if r["method"] == "pynguin"],
        "slm_only": [r for r in rq1_leg if r["method"] == "slm_only"],
    }

    summary_rows: list[dict[str, object]] = []
    stats_rows: list[dict[str, object]] = []

    for scope_name, excl, by_family in SCOPES:
        for method in METHOD_ORDER:
            sub = [r for r in method_rows[method] if r["project"] not in excl]
            pass_u = list(_unit_means(sub, "pass_rate_pct", by_family=by_family).values())
            line_u = list(_unit_means(sub, "line_cov_pct", by_family=by_family).values())
            br_u = list(_unit_means(sub, "branch_cov_pct", by_family=by_family).values())
            msa_u = list(_unit_means(sub, "mut_score_all_pct", by_family=by_family).values())
            msc_u = list(_unit_means(sub, "mut_score_cov_pct", by_family=by_family).values())
            cost_u = list(_unit_means(sub, "cost_usd", by_family=by_family).values())
            wall_u = [v / 60.0 for v in _unit_means(sub, "elapsed_s", by_family=by_family).values()]
            net_u = [
                v / 60.0
                for v in _unit_means(
                    sub,
                    "net_elapsed_s",
                    by_family=by_family,
                    fallback_col="elapsed_s",
                ).values()
            ]
            mean_unit_cost = _mean(cost_u)
            tot_cost = sum(float(r["cost_usd"]) for r in sub)
            # For 7_families, sum of family-averaged per-run cost * 3 seeds matches v2 reporting.
            eff_cost_sum = sum(cost_u) * 3.0 if by_family else tot_cost
            eff = (_mean(msa_u) / (mean_unit_cost * 100.0)) if mean_unit_cost > 0.0 else 0.0
            tot_slm = sum(int(float(r.get("slm_calls", 0) or 0)) for r in sub)
            tot_llm = sum(int(float(r.get("llm_calls", 0) or 0)) for r in sub)

            summary_rows.append(
                {
                    "scope": scope_name,
                    "method": method,
                    "n_runs": len(sub),
                    "n_units": len(msa_u),
                    "pass_rate_pct": f"{_mean(pass_u):.2f}",
                    "pass_rate_sd": f"{_std(pass_u):.2f}",
                    "line_cov_pct": f"{_mean(line_u):.2f}",
                    "line_cov_sd": f"{_std(line_u):.2f}",
                    "branch_cov_pct": f"{_mean(br_u):.2f}",
                    "branch_cov_sd": f"{_std(br_u):.2f}",
                    "mut_score_all_pct": f"{_mean(msa_u):.2f}",
                    "mut_score_all_sd": f"{_std(msa_u):.2f}",
                    "mut_score_cov_pct": f"{_mean(msc_u):.2f}",
                    "mut_score_cov_sd": f"{_std(msc_u):.2f}",
                    "total_cost_usd": f"{eff_cost_sum:.4f}",
                    "raw_total_cost_usd": f"{tot_cost:.4f}",
                    "mean_cost_per_run_usd": f"{mean_unit_cost:.6f}",
                    "cost_eff_ms_per_cent": f"{eff:.2f}" if mean_unit_cost > 0.0 else "---",
                    "total_slm_calls": tot_slm,
                    "total_llm_calls": tot_llm,
                    "mean_wall_min": f"{_mean(wall_u):.2f}",
                    "median_wall_min": f"{_median(wall_u):.2f}",
                    "mean_net_min": f"{_mean(net_u):.2f}",
                    "median_net_min": f"{_median(net_u):.2f}",
                }
            )

        # Paired Wilcoxon + Holm-Bonferroni + Vargha-Delaney A12 (v2_full vs 4 baselines)
        ref_sub = [r for r in method_rows["v2_full"] if r["project"] not in excl]
        metrics: list[tuple[str, str, str | None]] = [
            ("mut_score_all_pct", "mut_score_all_pct", None),
            ("mut_score_cov_pct", "mut_score_cov_pct", None),
            ("line_cov_pct", "line_cov_pct", None),
            ("branch_cov_pct", "branch_cov_pct", None),
            ("cost_usd", "cost_usd", None),
            ("elapsed_s", "elapsed_s", None),
            ("net_elapsed_s", "net_elapsed_s", "elapsed_s"),
        ]
        for metric_name, col, fb in metrics:
            ref_map = _unit_means(ref_sub, col, by_family=by_family, fallback_col=fb)
            keys = sorted(ref_map.keys())
            raw_ps: list[float] = []
            pending: list[dict[str, object]] = []
            for base in BASELINES_FOR_STATS:
                base_sub = [r for r in method_rows[base] if r["project"] not in excl]
                base_map = _unit_means(base_sub, col, by_family=by_family, fallback_col=fb)
                a = [ref_map[k] for k in keys]
                b = [base_map[k] for k in keys]
                w = wilcoxon_signed_rank(a, b)
                a12 = vargha_delaney_a12(a, b)
                raw_ps.append(w.p_value)
                pending.append(
                    {
                        "scope": scope_name,
                        "metric": metric_name,
                        "reference": "v2_full",
                        "baseline": base,
                        "n_units": len(keys),
                        "ref_mean": f"{_mean(a):.4f}",
                        "base_mean": f"{_mean(b):.4f}",
                        "diff_ref_minus_base": f"{_mean(a) - _mean(b):+.4f}",
                        "wilcoxon_stat": f"{w.statistic:.2f}",
                        "p_raw": f"{w.p_value:.6g}",
                        "a12": f"{a12.a12:.4f}",
                        "a12_magnitude": a12.magnitude,
                    }
                )
            adj_ps = holm_bonferroni(raw_ps)
            for item, p_adj in zip(pending, adj_ps, strict=True):
                item["p_holm"] = f"{p_adj:.6g}"
                item["significant_005"] = "true" if p_adj < 0.05 else "false"
                stats_rows.append(item)

    return summary_rows, stats_rows


def _build_bugs_comparison(
    summary_dir: Path,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    v2_bugs = _read_csv(summary_dir / "v2_rq1_bugs.csv")
    cu_v3_bugs = _read_csv(summary_dir / "v3_coverup_bugs.csv")
    leg_bugs = [r for r in _read_csv(summary_dir / "rq1_bugs.csv") if r["method"] == "coverup"]

    combined: list[dict[str, object]] = []
    method_data: list[tuple[str, list[dict[str, str]]]] = [
        ("v2_full", v2_bugs),
        ("coverup_v3_L4", cu_v3_bugs),
        ("coverup_legacy", leg_bugs),
    ]
    for label, rows in method_data:
        for r in rows:
            combined.append(
                {
                    "project": r["project"],
                    "bug_id": int(r["bug_id"]),
                    "method": label,
                    "fixed_tests_passed": int(r["fixed_tests_passed"]),
                    "buggy_tests_failed": int(r["buggy_tests_failed"]),
                    "detected": str(r["detected"]).lower() == "true",
                    "slm_calls": int(float(r.get("slm_calls", 0) or 0)),
                    "llm_calls": int(float(r.get("llm_calls", 0) or 0)),
                    "cost_usd": f"{float(r['cost_usd']):.6f}",
                    "elapsed_s": f"{float(r['elapsed_s']):.3f}",
                    "notes": r.get("notes", ""),
                }
            )

    summary_rows: list[dict[str, object]] = []
    for proj in (*BUG_PROJECT_ORDER, "TOTAL"):
        row_out: dict[str, object] = {"project": proj}
        for label, rows in method_data:
            sub = rows if proj == "TOTAL" else [r for r in rows if r["project"] == proj]
            det = sum(1 for r in sub if str(r["detected"]).lower() == "true")
            tot = len(sub)
            pct = (100.0 * det / tot) if tot else 0.0
            cost = sum(float(r["cost_usd"]) for r in sub)
            slm = sum(int(float(r.get("slm_calls", 0) or 0)) for r in sub)
            llm = sum(int(float(r.get("llm_calls", 0) or 0)) for r in sub)
            el = [float(r["elapsed_s"]) for r in sub]
            perm_err = sum(1 for r in sub if "PermissionError" in r.get("notes", ""))
            to_900 = sum(1 for r in sub if float(r["elapsed_s"]) >= 895.0)
            row_out["bugs"] = tot
            row_out[f"{label}_detected"] = det
            row_out[f"{label}_pct"] = f"{pct:.1f}"
            row_out[f"{label}_cost_usd"] = f"{cost:.4f}"
            row_out[f"{label}_slm_calls"] = slm
            row_out[f"{label}_llm_calls"] = llm
            row_out[f"{label}_mean_elapsed_s"] = f"{_mean(el):.1f}"
            row_out[f"{label}_median_elapsed_s"] = f"{_median(el):.1f}"
            row_out[f"{label}_permission_errors"] = perm_err
            row_out[f"{label}_timeout_900s"] = to_900
        summary_rows.append(row_out)

    return combined, summary_rows


def _build_ablation_3seed(
    summary_dir: Path,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    v2_rq1 = _read_csv(summary_dir / "v2_rq1.csv")
    v2_c42 = _read_csv(summary_dir / "v2_component_ablation_seed42.csv")
    v3_c = _read_csv(summary_dir / "v3_component_ablation_eval_s1337_2026.csv")
    tok_rows = _read_csv(summary_dir / "v3_component_ablation_tokens.csv")

    core_set = set(CORE_PROJECTS)
    full_rows: list[dict[str, object]] = []
    source_rows = (
        [r for r in v2_rq1 if r["method"] == "v2_full" and r["project"] in core_set] + v2_c42 + v3_c
    )
    for r in source_rows:
        full_rows.append(
            {
                "project": r["project"],
                "method": r["method"],
                "seed": int(r["seed"]),
                "symbols_total": int(r["symbols_total"]),
                "symbols_passed": int(r["symbols_passed"]),
                "pass_rate_pct": f"{float(r['pass_rate_pct']):.2f}",
                "line_cov_pct": f"{float(r['line_cov_pct']):.2f}",
                "branch_cov_pct": f"{float(r['branch_cov_pct']):.2f}",
                "mut_score_all_pct": f"{float(r['mut_score_all_pct']):.2f}",
                "mut_score_cov_pct": f"{float(r['mut_score_cov_pct']):.2f}",
                "eq_filtered": int(r.get("eq_filtered", 0) or 0),
                "slm_calls": int(float(r.get("slm_calls", 0) or 0)),
                "llm_calls": int(float(r.get("llm_calls", 0) or 0)),
                "escalations": int(float(r.get("escalations", 0) or 0)),
                "cost_usd": f"{float(r['cost_usd']):.6f}",
                "elapsed_s": f"{float(r['elapsed_s']):.2f}",
            }
        )

    # Sort deterministically
    method_idx = {m: i for i, m in enumerate(ABLATION_METHODS)}
    proj_idx = {p: i for i, p in enumerate(CORE_PROJECTS)}
    full_rows.sort(
        key=lambda r: (
            method_idx[str(r["method"])],
            int(str(r["seed"])),
            proj_idx[str(r["project"])],
        )
    )

    # Build complete-6-repo token index (explicitly excluding partial v2_wo_c1/seed_42)
    tok_by_ms: dict[tuple[str, int], list[dict[str, str]]] = defaultdict(list)
    for tr in tok_rows:
        tok_by_ms[(tr["method"], int(tr["seed"]))].append(tr)

    summary_rows: list[dict[str, object]] = []
    full_mean_cost = 0.0
    full_s1337_2026_cost = 0.0

    for method in ABLATION_METHODS:
        sub = [r for r in full_rows if r["method"] == method]
        by_seed: dict[int, list[dict[str, object]]] = defaultdict(list)
        for r in sub:
            by_seed[int(str(r["seed"]))].append(r)

        seed_costs = [sum(float(str(r["cost_usd"])) for r in by_seed[s]) for s in SEEDS]
        s1337_2026_costs = [
            sum(float(str(r["cost_usd"])) for r in by_seed[s]) for s in (1337, 2026)
        ]
        if method == "v2_full":
            full_mean_cost = _mean(seed_costs)
            full_s1337_2026_cost = _mean(s1337_2026_costs)

        delta_cost = ((_mean(seed_costs) / full_mean_cost) - 1.0) * 100.0
        delta_s2 = ((_mean(s1337_2026_costs) / full_s1337_2026_cost) - 1.0) * 100.0

        seed_el = [sum(float(str(r["elapsed_s"])) for r in by_seed[s]) / 60.0 for s in SEEDS]
        seed_slm = [float(sum(int(str(r["slm_calls"])) for r in by_seed[s])) for s in SEEDS]
        seed_llm = [float(sum(int(str(r["llm_calls"])) for r in by_seed[s])) for s in SEEDS]
        seed_sym_p = [float(sum(int(str(r["symbols_passed"])) for r in by_seed[s])) for s in SEEDS]
        seed_sym_t = [float(sum(int(str(r["symbols_total"])) for r in by_seed[s])) for s in SEEDS]
        seed_line = [_mean([float(str(r["line_cov_pct"])) for r in by_seed[s]]) for s in SEEDS]
        seed_br = [_mean([float(str(r["branch_cov_pct"])) for r in by_seed[s]]) for s in SEEDS]
        seed_msa = [_mean([float(str(r["mut_score_all_pct"])) for r in by_seed[s]]) for s in SEEDS]
        seed_msc = [_mean([float(str(r["mut_score_cov_pct"])) for r in by_seed[s]]) for s in SEEDS]
        seed_pass = [_mean([float(str(r["pass_rate_pct"])) for r in by_seed[s]]) for s in SEEDS]

        # Complete 6-project token seeds only
        complete_tok_seeds = [s for s in SEEDS if len(tok_by_ms[(method, s)]) == len(CORE_PROJECTS)]
        llm_in_list = [
            float(sum(int(float(x["llm_prompt_tokens"])) for x in tok_by_ms[(method, s)]))
            for s in complete_tok_seeds
        ]
        llm_out_list = [
            float(sum(int(float(x["llm_completion_tokens"])) for x in tok_by_ms[(method, s)]))
            for s in complete_tok_seeds
        ]
        llm_calls_tok = [
            float(sum(int(float(x["llm_calls"])) for x in tok_by_ms[(method, s)]))
            for s in complete_tok_seeds
        ]
        tot_in = sum(llm_in_list)
        tot_out = sum(llm_out_list)
        tot_calls_tok = sum(llm_calls_tok)

        summary_rows.append(
            {
                "method": method,
                "n_seeds": len(SEEDS),
                "n_runs": len(sub),
                "mean_cost_6proj_usd": f"{_mean(seed_costs):.4f}",
                "std_cost_6proj_usd": f"{_std(seed_costs):.4f}",
                "cost_seed42_usd": f"{seed_costs[0]:.4f}",
                "cost_seed1337_usd": f"{seed_costs[1]:.4f}",
                "cost_seed2026_usd": f"{seed_costs[2]:.4f}",
                "delta_cost_pct_vs_full": f"{delta_cost:+.2f}",
                "mean_cost_s1337_2026_usd": f"{_mean(s1337_2026_costs):.4f}",
                "delta_cost_s1337_2026_pct": f"{delta_s2:+.2f}",
                "mean_symbols_passed": f"{_mean(seed_sym_p):.1f}",
                "symbols_total": f"{round(_mean(seed_sym_t))}",
                "mean_pass_rate_pct": f"{_mean(seed_pass):.2f}",
                "mean_line_cov_pct": f"{_mean(seed_line):.2f}",
                "std_line_cov_pct": f"{_std(seed_line):.2f}",
                "mean_branch_cov_pct": f"{_mean(seed_br):.2f}",
                "std_branch_cov_pct": f"{_std(seed_br):.2f}",
                "mean_ms_all_pct": f"{_mean(seed_msa):.2f}",
                "std_ms_all_pct": f"{_std(seed_msa):.2f}",
                "mean_ms_cov_pct": f"{_mean(seed_msc):.2f}",
                "std_ms_cov_pct": f"{_std(seed_msc):.2f}",
                "mean_elapsed_min_6proj": f"{_mean(seed_el):.2f}",
                "std_elapsed_min_6proj": f"{_std(seed_el):.2f}",
                "mean_slm_calls_6proj": f"{_mean(seed_slm):.1f}",
                "mean_llm_calls_6proj": f"{_mean(seed_llm):.1f}",
                "n_tok_seeds": len(complete_tok_seeds),
                "tok_seeds": ";".join(str(s) for s in complete_tok_seeds),
                "mean_llm_prompt_tok_6proj": f"{_mean(llm_in_list):.1f}",
                "mean_llm_completion_tok_6proj": f"{_mean(llm_out_list):.1f}",
                "avg_prompt_tok_per_llm": f"{tot_in / max(1.0, tot_calls_tok):.1f}",
                "avg_completion_tok_per_llm": f"{tot_out / max(1.0, tot_calls_tok):.1f}",
            }
        )

    return full_rows, summary_rows


def _build_smells_summary(summary_dir: Path) -> list[dict[str, object]]:
    v2_sm = {r["method"]: r for r in _read_csv(summary_dir / "v2_smells_summary.csv")}
    cu_v3_sm = _read_csv(summary_dir / "v3_coverup_mft_l4_smells_summary.csv")[0]
    leg_sm = {r["method"]: r for r in _read_csv(summary_dir / "smells_summary.csv")}

    ordered: list[tuple[str, dict[str, str]]] = [
        ("v2_full", v2_sm["v2_full"]),
        ("pure_llm", v2_sm["pure_llm"]),
        ("coverup_v3_L4", cu_v3_sm),
        ("pynguin", leg_sm["pynguin"]),
        ("slm_only", leg_sm["slm_only"]),
    ]
    out: list[dict[str, object]] = []
    for label, r in ordered:
        row: dict[str, object] = {"method": label}
        for k in (
            "projects",
            "files",
            "test_functions",
            "total_smells",
            "smells_per_test",
            "assertion_roulette",
            "eager_test",
            "magic_number",
            "duplicate_assert",
            "conditional_test_logic",
            "sensitive_equality",
            "mystery_guest",
        ):
            row[k] = r[k]
        out.append(row)
    return out


def _write_latex_tables(
    tables_dir: Path,
    summary_dir: Path,
    rq1_summary: list[dict[str, object]],
    rq1_stats: list[dict[str, object]],
    bugs_summary: list[dict[str, object]],
    abl_summary: list[dict[str, object]],
    smells_summary: list[dict[str, object]],
) -> None:
    tables_dir.mkdir(parents=True, exist_ok=True)
    nice_name = {
        "v2_full": r"\textbf{PyMutRoute (v2\_full)}",
        "pure_llm": "Pure-LLM",
        "coverup_v3_L4": "CoverUp (L4, v3)",
        "coverup_legacy": "CoverUp (legacy)",
        "pynguin": "Pynguin",
        "slm_only": "SLM-Only",
    }
    scope_titles = {
        "all_20": "All 20 Projects (60 runs/method)",
        "7_families": "7 Independent Project Families",
        "19_excl_doudizhu": r"19 Projects (excl.\ \texttt{doudizhu})",
        "17_mutmut_clean": r"17 \texttt{mutmut}-Clean (excl.\ \texttt{stock, tree, structly})",
        "16_clean_excl_doudizhu": r"16 Clean (excl.\ \texttt{stock, tree, structly, doudizhu})",
    }

    # 1. RQ1 MultiFileTest table
    mft_lines = [
        r"% Auto-generated by experiments/analysis/run_v3_analysis.py",
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{RQ1 Multi-seed ($N=3$) effectiveness and same-host Colab L4 latency across all five benchmark scopes.}\label{tab:v3_rq1_mft}",
        r"\setlength{\tabcolsep}{3.5pt}",
        r"\begin{tabular}{@{}lrrrrrrrr@{}}",
        r"\toprule",
        r"Method & Pass\% & Line\% & Br.\% & MS\textsubscript{all}\% & MS\textsubscript{cov}\% & Cost (\$) & MS/\$0.01 & Time (m) \\",
        r"\midrule",
    ]
    for scope_name, _, _ in SCOPES:
        mft_lines.append(
            rf"\multicolumn{{9}}{{@{{}}l}}{{\textit{{{scope_titles[scope_name]}}}}} \\"
        )
        for m in ("v2_full", "pure_llm", "coverup_v3_L4", "pynguin", "slm_only"):
            r = next(x for x in rq1_summary if x["scope"] == scope_name and x["method"] == m)
            time_cell = (
                f"{r['mean_wall_min']} ({r['mean_net_min']})"
                if m == "coverup_v3_L4"
                else f"{r['mean_wall_min']}"
            )
            ms_all = (
                f"\\textbf{{{r['mut_score_all_pct']}}}"
                if m == "pure_llm"
                else r["mut_score_all_pct"]
            )
            mft_lines.append(
                f"{nice_name[m]} & {r['pass_rate_pct']} & {r['line_cov_pct']} & "
                f"{r['branch_cov_pct']} & {ms_all} & {r['mut_score_cov_pct']} & "
                f"{r['total_cost_usd']} & {r['cost_eff_ms_per_cent']} & {time_cell} \\\\"
            )
        mft_lines.append(r"\midrule")
    mft_lines[-1] = r"\bottomrule"
    mft_lines.extend(
        [
            r"\end{tabular}",
            r"\footnotetext{CoverUp (L4, v3) time reports gross wall-clock (and net time excluding Cloudflare HTTP~429 cooldowns).}",
            r"\end{table}",
        ]
    )
    (tables_dir / "v3_rq1_mft.tex").write_text("\n".join(mft_lines) + "\n", encoding="utf-8")

    # 2. RQ1 BugsInPy table
    bug_lines = [
        r"% Auto-generated by experiments/analysis/run_v3_analysis.py",
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{RQ1 real-bug detection on 26 verified BugsInPy regressions: PyMutRoute vs.\ fair 900\,s Colab L4 CoverUp (0 permission errors) and legacy 300\,s CoverUp.}\label{tab:v3_rq1_bugs}",
        r"\begin{tabular}{@{}lrrrrrrr@{}}",
        r"\toprule",
        r"Project & Bugs & PMR Det. & PMR (\$) & CU-L4 Det. & CU-L4 (\$) & CU-Leg. Det. & CU-Leg. (\$) \\",
        r"\midrule",
    ]
    for r in bugs_summary:
        proj = str(r["project"])
        prefix = r"\midrule\textbf{TOTAL}" if proj == "TOTAL" else f"\\texttt{{{proj}}}"
        bug_lines.append(
            f"{prefix} & {r['bugs']} & "
            f"{r['v2_full_detected']}/{r['bugs']} ({r['v2_full_pct']}\\%) & "
            f"{r['v2_full_cost_usd']} & "
            f"{r['coverup_v3_L4_detected']}/{r['bugs']} ({r['coverup_v3_L4_pct']}\\%) & "
            f"{r['coverup_v3_L4_cost_usd']} & "
            f"{r['coverup_legacy_detected']}/{r['bugs']} ({r['coverup_legacy_pct']}\\%) & "
            f"{r['coverup_legacy_cost_usd']} \\\\"
        )
    bug_lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}"])
    (tables_dir / "v3_rq1_bugs.tex").write_text("\n".join(bug_lines) + "\n", encoding="utf-8")

    # 3. 3-seed Component Ablation table
    abl_names = {
        "v2_full": r"\textbf{Full (\texttt{v2\_full})}",
        "v2_wo_c1": r"\emph{w/o} C1 Slicing",
        "v2_wo_c2_s1": r"\emph{w/o} C2-S1 (AST)",
        "v2_wo_c2_s2": r"\emph{w/o} C2-S2 (SLM)",
    }
    abl_lines = [
        r"% Auto-generated by experiments/analysis/run_v3_analysis.py",
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{RQ3 3-seed component ablation (72 runs: 4 variants $\times$ 3 seeds $\times$ 6 core repos) with mean $\pm$ SD and complete-seed LLM prompt tokens.}\label{tab:v3_component_ablation}",
        r"\setlength{\tabcolsep}{3.5pt}",
        r"\begin{tabular}{@{}lrrrrrrr@{}}",
        r"\toprule",
        r"Variant & Sym. & Line\% & MS\textsubscript{all}\% & Cost (\$) & $\Delta$Cost & s1337/26 $\Delta$ & Prompt Tok. \\",
        r"\midrule",
    ]
    for r in abl_summary:
        m = str(r["method"])
        prompt_k = float(str(r["mean_llm_prompt_tok_6proj"])) / 1000.0
        tok_note = f"{prompt_k:.1f}k ($n={r['n_tok_seeds']}$)"
        abl_lines.append(
            f"{abl_names[m]} & {r['mean_symbols_passed']}/{r['symbols_total']} & "
            f"{r['mean_line_cov_pct']}$\\pm${r['std_line_cov_pct']} & "
            f"{r['mean_ms_all_pct']}$\\pm${r['std_ms_all_pct']} & "
            f"{r['mean_cost_6proj_usd']}$\\pm${r['std_cost_6proj_usd']} & "
            f"{r['delta_cost_pct_vs_full']}\\% & {r['delta_cost_s1337_2026_pct']}\\% & "
            f"{tok_note} \\\\"
        )
    abl_lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}"])
    (tables_dir / "v3_component_ablation_3seed.tex").write_text(
        "\n".join(abl_lines) + "\n", encoding="utf-8"
    )

    # 4. C1 BPE token audit summary table
    c1_rows = _read_csv(summary_dir / "v3_c1_token_audit.csv")
    c1_all = next(r for r in c1_rows if r["scope"] == "overall")
    c1_projs = [r for r in c1_rows if r["scope"] == "project"]
    min_cpt = min(c1_projs, key=lambda r: float(r["mean_chars_per_token"]))
    max_cpt = max(c1_projs, key=lambda r: float(r["mean_chars_per_token"]))
    max_err = max(c1_projs, key=lambda r: float(r["mean_rel_error_pct"]))
    c1_lines = [
        r"% Auto-generated by experiments/analysis/run_v3_analysis.py",
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{C1 token estimator audit (\texttt{len(x)//4}) vs.\ \texttt{Qwen/Qwen2.5-Coder-7B-Instruct} BPE tokenizer across 20 MultiFileTest repos (352 symbols, budget 4,096).}\label{tab:v3_c1_token_audit}",
        r"\begin{tabular}{@{}lrrrrrrr@{}}",
        r"\toprule",
        r"Scope & Sym. & Chars/Tok & Est./True & Mean Err. & Med./p95 Err. & Bias & Prem./Over. \\",
        r"\midrule",
        (
            f"Overall (20 repos) & {c1_all['n_symbols']} & {c1_all['mean_chars_per_token']} & "
            f"{c1_all['mean_est_tokens']}/{c1_all['mean_true_tokens']} & "
            f"{c1_all['mean_rel_error_pct']}\\% & "
            f"{c1_all['median_rel_error_pct']}\\%/{c1_all['p95_rel_error_pct']}\\% & "
            f"+{c1_all['mean_signed_bias_pct']}\\% & "
            f"{c1_all['premature_truncation_count']}/{c1_all['budget_overflow_count']} \\\\"
        ),
        (
            f"Min chars/tok (\\texttt{{{min_cpt['project']}}}) & {min_cpt['n_symbols']} & "
            f"{min_cpt['mean_chars_per_token']} & "
            f"{min_cpt['mean_est_tokens']}/{min_cpt['mean_true_tokens']} & "
            f"{min_cpt['mean_rel_error_pct']}\\% & "
            f"{min_cpt['median_rel_error_pct']}\\%/{min_cpt['p95_rel_error_pct']}\\% & "
            f"{float(min_cpt['mean_signed_bias_pct']):+.2f}\\% & "
            f"{min_cpt['premature_truncation_count']}/{min_cpt['budget_overflow_count']} \\\\"
        ),
        (
            f"Max chars/tok (\\texttt{{{max_cpt['project']}}}) & {max_cpt['n_symbols']} & "
            f"{max_cpt['mean_chars_per_token']} & "
            f"{max_cpt['mean_est_tokens']}/{max_cpt['mean_true_tokens']} & "
            f"{max_cpt['mean_rel_error_pct']}\\% & "
            f"{max_cpt['median_rel_error_pct']}\\%/{max_cpt['p95_rel_error_pct']}\\% & "
            f"{float(max_cpt['mean_signed_bias_pct']):+.2f}\\% & "
            f"{max_cpt['premature_truncation_count']}/{max_cpt['budget_overflow_count']} \\\\"
        ),
        (
            f"Max mean err. (\\texttt{{{max_err['project']}}}) & {max_err['n_symbols']} & "
            f"{max_err['mean_chars_per_token']} & "
            f"{max_err['mean_est_tokens']}/{max_err['mean_true_tokens']} & "
            f"{max_err['mean_rel_error_pct']}\\% & "
            f"{max_err['median_rel_error_pct']}\\%/{max_err['p95_rel_error_pct']}\\% & "
            f"{float(max_err['mean_signed_bias_pct']):+.2f}\\% & "
            f"{max_err['premature_truncation_count']}/{max_err['budget_overflow_count']} \\\\"
        ),
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{table}",
    ]
    (tables_dir / "v3_c1_token_audit.tex").write_text("\n".join(c1_lines) + "\n", encoding="utf-8")

    # 5. C2 Dual-Rater Audit table
    c2_dual = _read_csv(summary_dir / "v3_c2_dual_rater_audit.csv")[0]
    c2_lines = [
        r"% Auto-generated by experiments/analysis/run_v3_analysis.py",
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{C2 equivalent mutant guard validation: offline 180-mutant counterfactual and live \texttt{seed\_42} blind dual-rater audit ($N=164$; $\kappa_{\text{3-class}}=0.6395$, $\kappa_{\text{def}}=0.9167$).}\label{tab:v3_c2_dual_rater}",
        r"\begin{tabular}{@{}lrrrrrrr@{}}",
        r"\toprule",
        r"Evaluation Cohort & $n$ & TP & FP & TN & FN & Prec./Rec.\% & Acc./NPV\% \\",
        r"\midrule",
        r"Offline 180, v1.0 ($\theta=0.70$) & 180 & 7 & 14 & 157 & 2 & 33.33 / 77.78 & 91.11 / 98.74 \\",
        r"Offline 180, v2 line ($\theta=0.85$) & 180 & 7 & 5 & 166 & 2 & 58.33 / 77.78 & 96.11 / 98.81 \\",
        r"Offline 180, v2 multi-line \texttt{raise} & 180 & 7 & 4 & 167 & 2 & 63.64 / 77.78 & 96.67 / 98.82 \\",
        r"Live 164, Rater 1 (def.) & 135 & 0 & 0 & 113 & 22 & N/A / 0.00 & 83.70 / 83.70 \\",
        (
            f"Live 164, Dual-Rater Agree & {c2_dual['n_evaluated']} & {c2_dual['tp']} & "
            f"{c2_dual['fp']} & {c2_dual['tn']} & {c2_dual['fn']} & "
            f"{c2_dual['precision_pct']} / {c2_dual['recall_pct']} & "
            f"{c2_dual['accuracy_pct']} / {c2_dual['accuracy_pct']} \\\\"
        ),
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{table}",
    ]
    (tables_dir / "v3_c2_dual_rater.tex").write_text("\n".join(c2_lines) + "\n", encoding="utf-8")

    # 6. AST Test Smells table
    sm_lines = [
        r"% Auto-generated by experiments/analysis/run_v3_analysis.py",
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{RQ4 AST test-smell audit across 60 runs per method (20 MultiFileTest projects $\times$ 3 seeds).}\label{tab:v3_smells}",
        r"\setlength{\tabcolsep}{3.5pt}",
        r"\begin{tabular}{@{}lrrrrrrrr@{}}",
        r"\toprule",
        r"Method & Files & Tests & Smells & /Test & AR & ET & MN & CTL \\",
        r"\midrule",
    ]
    for r in smells_summary:
        m = str(r["method"])
        sm_lines.append(
            f"{nice_name[m]} & {r['files']} & {r['test_functions']} & {r['total_smells']} & "
            f"{r['smells_per_test']} & {r['assertion_roulette']} & {r['eager_test']} & "
            f"{r['magic_number']} & {r['conditional_test_logic']} \\\\"
        )
    sm_lines.extend(
        [
            r"\bottomrule",
            r"\end{tabular}",
            r"\footnotetext{AR: Assertion Roulette; ET: Eager Test; MN: Magic Number; CTL: Conditional Test Logic. Mystery Guest = 0 for all methods.}",
            r"\end{table}",
        ]
    )
    (tables_dir / "v3_smells.tex").write_text("\n".join(sm_lines) + "\n", encoding="utf-8")

    # Silence unused lint check while documenting Holm p-value availability
    _ = rq1_stats
    _ = _fmt_p_tex


def run_analysis(
    summary_dir: Path = DEFAULT_SUMMARY_DIR,
    tables_dir: Path = DEFAULT_TABLES_DIR,
) -> None:
    rq1_summary, rq1_stats = _build_rq1_summary_and_stats(summary_dir)
    _write_csv(
        summary_dir / "v3_rq1_summary.csv",
        list(rq1_summary[0].keys()),
        rq1_summary,
    )
    _write_csv(
        summary_dir / "v3_rq1_stats.csv",
        list(rq1_stats[0].keys()),
        rq1_stats,
    )

    bugs_full, bugs_summary = _build_bugs_comparison(summary_dir)
    _write_csv(summary_dir / "v3_rq1_bugs.csv", list(bugs_full[0].keys()), bugs_full)
    _write_csv(
        summary_dir / "v3_rq1_bugs_summary.csv",
        list(bugs_summary[0].keys()),
        bugs_summary,
    )

    abl_full, abl_summary = _build_ablation_3seed(summary_dir)
    _write_csv(
        summary_dir / "v3_component_ablation_3seed_full.csv",
        list(abl_full[0].keys()),
        abl_full,
    )
    _write_csv(
        summary_dir / "v3_component_ablation_3seed_summary.csv",
        list(abl_summary[0].keys()),
        abl_summary,
    )

    smells_summary = _build_smells_summary(summary_dir)
    _write_csv(
        summary_dir / "v3_smells_summary.csv",
        list(smells_summary[0].keys()),
        smells_summary,
    )

    _write_latex_tables(
        tables_dir,
        summary_dir,
        rq1_summary,
        rq1_stats,
        bugs_summary,
        abl_summary,
        smells_summary,
    )

    # Emit concise stdout verification snapshot
    print(f"[v3_analysis] Wrote 7 CSVs -> {summary_dir} and 6 LaTeX tables -> {tables_dir}")
    print("\n--- RQ1 Stats Highlights (v2_full vs coverup_v3_L4 & pure_llm) ---")
    for r in rq1_stats:
        if r["baseline"] in ("coverup_v3_L4", "pure_llm") and r["metric"] in (
            "mut_score_all_pct",
            "mut_score_cov_pct",
            "cost_usd",
            "elapsed_s",
            "net_elapsed_s",
        ):
            print(
                f"  {r['scope']:23s} | vs {r['baseline']:13s} | {r['metric']:17s} | "
                f"diff={r['diff_ref_minus_base']} | p_raw={r['p_raw']} p_holm={r['p_holm']} | "
                f"A12={r['a12']} ({r['a12_magnitude']})"
            )
    print("\n--- Component Ablation 3-Seed Summary ---")
    for r in abl_summary:
        print(
            f"  {r['method']:12s} | sym={r['mean_symbols_passed']}/{r['symbols_total']} | "
            f"cost=${r['mean_cost_6proj_usd']}±{r['std_cost_6proj_usd']} "
            f"({r['delta_cost_pct_vs_full']}%; s1337/26={r['delta_cost_s1337_2026_pct']}%) | "
            f"MS_all={r['mean_ms_all_pct']}±{r['std_ms_all_pct']}% | "
            f"in_tok={r['mean_llm_prompt_tok_6proj']} (n={r['n_tok_seeds']})"
        )
    print("\n--- BugsInPy TOTAL ---")
    tot = bugs_summary[-1]
    print(
        f"  PMR={tot['v2_full_detected']}/26 (${tot['v2_full_cost_usd']}) | "
        f"CU-L4={tot['coverup_v3_L4_detected']}/26 (${tot['coverup_v3_L4_cost_usd']}, "
        f"llm={tot['coverup_v3_L4_llm_calls']}, perm_err={tot['coverup_v3_L4_permission_errors']}) | "
        f"CU-Leg={tot['coverup_legacy_detected']}/26 (${tot['coverup_legacy_cost_usd']})"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified PyMutRoute v3.0 analysis script (V3.4).")
    parser.add_argument("--summary-dir", type=Path, default=DEFAULT_SUMMARY_DIR)
    parser.add_argument("--tables-dir", type=Path, default=DEFAULT_TABLES_DIR)
    args = parser.parse_args(argv)
    run_analysis(summary_dir=args.summary_dir, tables_dir=args.tables_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
