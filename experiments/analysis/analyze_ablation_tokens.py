"""Forensic per-call token and cost decomposition for Component Ablations (v3.0).

Scans ``v2_full``, ``v2_wo_c1``, ``v2_wo_c2_s1``, and ``v2_wo_c2_s2`` runs across
all available seeds (e.g., ``42, 1337, 2026``), parses ``llm_calls.jsonl``,
``gen_metrics.json``, and optional ``eval_metrics.json``, and quantifies whether
the seed-42 ``w/o C2-S1`` / ``w/o C2-S2`` cost spikes reflect completion-token
stochasticity or a systematic difference.

Outputs:
- ``results/summary/v3_component_ablation_tokens.csv`` (per variant x seed x project)
- ``results/summary/v3_component_ablation_3seed_summary.csv`` (aggregated per variant)
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

DEFAULT_PROJECTS: tuple[str, ...] = (
    "slugify",
    "blackjack",
    "fuzzywuzzy",
    "keras_preprocessing",
    "stock2",
    "svm",
)
DEFAULT_METHODS: tuple[str, ...] = (
    "v2_full",
    "v2_wo_c1",
    "v2_wo_c2_s1",
    "v2_wo_c2_s2",
)
DETAIL_FIELDNAMES: tuple[str, ...] = (
    "method",
    "seed",
    "project",
    "slm_calls",
    "llm_calls",
    "eq_filter_slm_calls",
    "eq_filtered",
    "llm_prompt_tokens",
    "llm_completion_tokens",
    "slm_prompt_tokens",
    "slm_completion_tokens",
    "avg_prompt_tok_per_llm",
    "avg_completion_tok_per_llm",
    "phase_a_llm_cost_usd",
    "phase_b_llm_cost_usd",
    "total_cost_usd",
    "elapsed_s",
    "ms_all_pct",
)
SUMMARY_FIELDNAMES: tuple[str, ...] = (
    "method",
    "n_seeds",
    "n_runs",
    "mean_cost_6proj_usd",
    "std_cost_6proj_usd",
    "delta_cost_pct_vs_full",
    "mean_elapsed_min_6proj",
    "mean_slm_calls_6proj",
    "mean_llm_calls_6proj",
    "mean_llm_prompt_tok_6proj",
    "mean_llm_completion_tok_6proj",
    "avg_completion_tok_per_llm",
    "mean_ms_all_pct",
)


def _mean_std(vals: list[float]) -> tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    mu = sum(vals) / len(vals)
    if len(vals) < 2:
        return mu, 0.0
    var = sum((v - mu) ** 2 for v in vals) / (len(vals) - 1)
    return mu, math.sqrt(var)


def _locate_run_dir(roots: list[Path], method: str, seed: int, project: str) -> Path | None:
    for root in roots:
        cand = root / method / f"seed_{seed}" / project
        if (cand / "gen_metrics.json").is_file():
            return cand
    return None


def parse_run_tokens(run_dir: Path, method: str, seed: int, project: str) -> dict[str, object]:
    """Extract per-tier call counts, tokens, and Phase A/B cost from a run directory."""
    gm = json.loads((run_dir / "gen_metrics.json").read_text(encoding="utf-8"))
    em_path = run_dir / "eval_metrics.json"
    em = json.loads(em_path.read_text(encoding="utf-8")) if em_path.is_file() else {}

    slm_prompt = slm_completion = 0
    llm_prompt = llm_completion = 0
    eq_filter_calls = 0
    phase_a_llm_cost = phase_b_llm_cost = 0.0
    jsonl_llm_calls = jsonl_slm_calls = 0

    jsonl_path = run_dir / "llm_calls.jsonl"
    if jsonl_path.is_file():
        for raw_line in jsonl_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            tier = str(rec.get("tier", "")).lower()
            task_id = str(rec.get("task_id", "")).lower()
            pt = int(rec.get("prompt_tokens", 0) or 0)
            ct = int(rec.get("completion_tokens", 0) or 0)
            cost = float(rec.get("cost_usd", 0.0) or 0.0)

            if task_id.startswith("eq_filter:"):
                eq_filter_calls += 1

            if tier == "llm":
                jsonl_llm_calls += 1
                llm_prompt += pt
                llm_completion += ct
                if "phase_b" in task_id or "mut" in task_id or "kill" in task_id:
                    phase_b_llm_cost += cost
                else:
                    phase_a_llm_cost += cost
            elif tier == "slm":
                jsonl_slm_calls += 1
                slm_prompt += pt
                slm_completion += ct

    slm_calls = int(gm.get("slm_calls", jsonl_slm_calls) or jsonl_slm_calls)
    llm_calls = int(gm.get("llm_calls", jsonl_llm_calls) or jsonl_llm_calls)
    denom_llm = max(1, jsonl_llm_calls or llm_calls)
    return {
        "method": method,
        "seed": seed,
        "project": project,
        "slm_calls": slm_calls,
        "llm_calls": llm_calls,
        "eq_filter_slm_calls": eq_filter_calls,
        "eq_filtered": int(gm.get("eq_filtered", 0) or 0),
        "llm_prompt_tokens": llm_prompt,
        "llm_completion_tokens": llm_completion,
        "slm_prompt_tokens": slm_prompt,
        "slm_completion_tokens": slm_completion,
        "avg_prompt_tok_per_llm": round(llm_prompt / denom_llm, 1) if llm_prompt else 0.0,
        "avg_completion_tok_per_llm": (
            round(llm_completion / denom_llm, 1) if llm_completion else 0.0
        ),
        "phase_a_llm_cost_usd": round(phase_a_llm_cost, 6),
        "phase_b_llm_cost_usd": round(phase_b_llm_cost, 6),
        "total_cost_usd": round(float(gm.get("cost_usd", 0.0) or 0.0), 6),
        "elapsed_s": round(float(gm.get("elapsed_s", 0.0) or 0.0), 2),
        "ms_all_pct": (round(float(em.get("mut_score_all_pct", 0.0) or 0.0), 2) if em else ""),
    }


def analyze_roots(
    roots: list[Path],
    *,
    projects: tuple[str, ...] = DEFAULT_PROJECTS,
    methods: tuple[str, ...] = DEFAULT_METHODS,
    seeds: tuple[int, ...] = (42, 1337, 2026),
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    detail_rows: list[dict[str, object]] = []
    for method in methods:
        for seed in seeds:
            for project in projects:
                run_dir = _locate_run_dir(roots, method, seed, project)
                if run_dir is None:
                    continue
                detail_rows.append(parse_run_tokens(run_dir, method, seed, project))

    summary_rows: list[dict[str, object]] = []
    full_mean_cost = 0.0
    for idx, method in enumerate(methods):
        m_rows = [r for r in detail_rows if r["method"] == method]
        if not m_rows:
            continue
        by_seed: dict[int, list[dict[str, object]]] = {}
        for r in m_rows:
            by_seed.setdefault(int(str(r["seed"])), []).append(r)

        seed_costs = [sum(float(str(r["total_cost_usd"])) for r in sr) for sr in by_seed.values()]
        seed_mins = [sum(float(str(r["elapsed_s"])) for r in sr) / 60.0 for sr in by_seed.values()]
        seed_slm = [sum(int(str(r["slm_calls"])) for r in sr) for sr in by_seed.values()]
        seed_llm = [sum(int(str(r["llm_calls"])) for r in sr) for sr in by_seed.values()]
        seed_lp = [sum(int(str(r["llm_prompt_tokens"])) for r in sr) for sr in by_seed.values()]
        seed_lc = [sum(int(str(r["llm_completion_tokens"])) for r in sr) for sr in by_seed.values()]
        mu_cost, sd_cost = _mean_std(seed_costs)
        if idx == 0 or method == "v2_full":
            full_mean_cost = mu_cost
        delta_pct = (
            round((mu_cost - full_mean_cost) / full_mean_cost * 100.0, 2)
            if full_mean_cost > 0
            else 0.0
        )
        tot_llm = sum(seed_llm)
        tot_lc = sum(seed_lc)
        ms_vals = [float(str(r["ms_all_pct"])) for r in m_rows if r["ms_all_pct"] != ""]
        mu_ms = round(sum(ms_vals) / len(ms_vals), 2) if ms_vals else ""

        summary_rows.append(
            {
                "method": method,
                "n_seeds": len(by_seed),
                "n_runs": len(m_rows),
                "mean_cost_6proj_usd": round(mu_cost, 4),
                "std_cost_6proj_usd": round(sd_cost, 4),
                "delta_cost_pct_vs_full": delta_pct,
                "mean_elapsed_min_6proj": round(sum(seed_mins) / len(seed_mins), 2),
                "mean_slm_calls_6proj": round(sum(seed_slm) / len(seed_slm), 1),
                "mean_llm_calls_6proj": round(sum(seed_llm) / len(seed_llm), 1),
                "mean_llm_prompt_tok_6proj": round(sum(seed_lp) / len(seed_lp), 1),
                "mean_llm_completion_tok_6proj": round(sum(seed_lc) / len(seed_lc), 1),
                "avg_completion_tok_per_llm": round(tot_lc / tot_llm, 1) if tot_llm else 0.0,
                "mean_ms_all_pct": mu_ms,
            }
        )
    return detail_rows, summary_rows


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Decompose per-call tokens & cost across Component Ablation seeds."
    )
    parser.add_argument(
        "--roots",
        type=Path,
        nargs="+",
        required=True,
        help="One or more experiment roots containing <method>/seed_<seed>/<project>/ dirs.",
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 1337, 2026])
    parser.add_argument("--projects", nargs="+", default=list(DEFAULT_PROJECTS))
    parser.add_argument("--methods", nargs="+", default=list(DEFAULT_METHODS))
    parser.add_argument(
        "--detail-csv",
        type=Path,
        default=Path("results/summary/v3_component_ablation_tokens.csv"),
    )
    parser.add_argument(
        "--summary-csv",
        type=Path,
        default=Path("results/summary/v3_component_ablation_3seed_summary.csv"),
    )
    args = parser.parse_args(argv)

    detail_rows, summary_rows = analyze_roots(
        args.roots,
        projects=tuple(args.projects),
        methods=tuple(args.methods),
        seeds=tuple(args.seeds),
    )
    _write_csv(args.detail_csv, DETAIL_FIELDNAMES, detail_rows)
    _write_csv(args.summary_csv, SUMMARY_FIELDNAMES, summary_rows)

    print(
        f"[ablation_tokens] {len(detail_rows)} runs -> {args.detail_csv} | "
        f"{len(summary_rows)} summary rows -> {args.summary_csv}"
    )
    for row in summary_rows:
        mu_c = float(str(row["mean_cost_6proj_usd"]))
        sd_c = float(str(row["std_cost_6proj_usd"]))
        dc_p = float(str(row["delta_cost_pct_vs_full"]))
        print(
            f"  {row['method']!s:14s} seeds={row['n_seeds']} runs={row['n_runs']:2d} "
            f"cost=${mu_c:.4f}±{sd_c:.4f} ({dc_p:+.1f}%) "
            f"llm={row['mean_llm_calls_6proj']} avg_out_tok={row['avg_completion_tok_per_llm']} "
            f"time={row['mean_elapsed_min_6proj']}m"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
