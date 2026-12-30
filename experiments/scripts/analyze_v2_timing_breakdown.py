#!/usr/bin/env python3
"""Analyze per-phase generation timing breakdown across PyMutRoute v2_main runs."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

TIMING_PHASES: tuple[str, ...] = (
    "slice_s",
    "phase_a_slm_s",
    "phase_a_llm_s",
    "phase_a_pytest_s",
    "mutmut_init_s",
    "mutmut_exec_s",
    "mutmut_show_s",
    "c2_filter_s",
    "phase_b_slm_s",
    "phase_b_llm_s",
    "phase_b_pytest_s",
)

CSV_FIELDS: tuple[str, ...] = (
    "scope",
    "method",
    "project",
    "n_runs",
    *TIMING_PHASES,
    "wall_total_s",
    "cpu_sum_elapsed_s",
    "parallel_speedup",
    *(f"{phase[:-2]}_pct" for phase in TIMING_PHASES),
)


def _load_runs(results_root: Path, methods: Sequence[str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for method in methods:
        method_dir = results_root / method
        if not method_dir.is_dir():
            continue
        for gm_path in sorted(method_dir.glob("seed_*/*/gen_metrics.json")):
            meta = json.loads(gm_path.read_text(encoding="utf-8"))
            timing = meta.get("timing") or {}
            wall_s = float(timing.get("wall_total_s", meta.get("elapsed_s", 0.0)) or 0.0)
            cpu_s = float(meta.get("cpu_sum_elapsed_s", 0.0) or 0.0)
            if cpu_s <= 0.0:
                cpu_s = sum(float(timing.get(p, 0.0) or 0.0) for p in TIMING_PHASES)
            rec: dict[str, Any] = {
                "method": method,
                "project": str(meta.get("project", gm_path.parent.name)),
                "seed": str(meta.get("seed", gm_path.parent.parent.name)),
                "wall_total_s": wall_s,
                "cpu_sum_elapsed_s": cpu_s,
            }
            for phase in TIMING_PHASES:
                rec[phase] = float(timing.get(phase, 0.0) or 0.0)
            records.append(rec)
    return records


def _aggregate_row(
    scope: str,
    method: str,
    project: str,
    items: Sequence[dict[str, Any]],
    *,
    reducer: str,
) -> dict[str, str | int | float]:
    n_runs = len(items)
    row: dict[str, str | int | float] = {
        "scope": scope,
        "method": method,
        "project": project,
        "n_runs": n_runs,
    }

    def _reduce(values: Sequence[float]) -> float:
        if reducer == "sum":
            return sum(values)
        if reducer == "median":
            return statistics.median(values)
        return statistics.fmean(values)

    phase_vals: dict[str, float] = {}
    for phase in TIMING_PHASES:
        val = _reduce([float(item[phase]) for item in items])
        phase_vals[phase] = val
        row[phase] = round(val, 4)

    wall_val = _reduce([float(item["wall_total_s"]) for item in items])
    cpu_val = _reduce([float(item["cpu_sum_elapsed_s"]) for item in items])
    row["wall_total_s"] = round(wall_val, 4)
    row["cpu_sum_elapsed_s"] = round(cpu_val, 4)

    if reducer == "sum":
        speedup = cpu_val / wall_val if wall_val > 0.0 else 0.0
    else:
        ratios = [
            float(item["cpu_sum_elapsed_s"]) / float(item["wall_total_s"])
            for item in items
            if float(item["wall_total_s"]) > 0.0
        ]
        speedup = _reduce(ratios) if ratios else 0.0
    row["parallel_speedup"] = round(speedup, 4)

    phase_total = sum(phase_vals.values())
    denom = phase_total if phase_total > 0.0 else cpu_val
    for phase in TIMING_PHASES:
        pct = (100.0 * phase_vals[phase] / denom) if denom > 0.0 else 0.0
        row[f"{phase[:-2]}_pct"] = round(pct, 2)
    return row


def analyze_timing_breakdown(
    *,
    results_root: Path = Path("results/v2_main"),
    out_csv: Path = Path("results/summary/v2_timing_breakdown.csv"),
    methods: Sequence[str] = ("v2_full", "pure_llm"),
) -> list[dict[str, str | int | float]]:
    """Compute timing phase aggregates and write them to ``out_csv``."""
    records = _load_runs(results_root, methods)
    if not records:
        raise RuntimeError(f"No gen_metrics.json files found under {results_root}")

    rows: list[dict[str, str | int | float]] = []
    by_method: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_method_proj: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_method[str(rec["method"])].append(rec)
        by_method_proj[(str(rec["method"]), str(rec["project"]))].append(rec)

    for method in methods:
        items = by_method.get(method, [])
        if not items:
            continue
        rows.append(_aggregate_row("overall_mean", method, "ALL", items, reducer="mean"))
        rows.append(_aggregate_row("overall_median", method, "ALL", items, reducer="median"))
        rows.append(_aggregate_row("overall_sum", method, "ALL", items, reducer="sum"))

    for method in methods:
        projects = sorted(proj for m, proj in by_method_proj if m == method)
        for proj in projects:
            rows.append(
                _aggregate_row(
                    "project_mean",
                    method,
                    proj,
                    by_method_proj[(method, proj)],
                    reducer="mean",
                )
            )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return rows


def _print_summary(rows: Sequence[dict[str, str | int | float]]) -> None:
    overall = [r for r in rows if r["scope"] in {"overall_mean", "overall_sum"}]
    print("=== v2_main Phase Timing Breakdown ===")
    for r in overall:
        if r["scope"] == "overall_mean":
            mean_wall = float(r["wall_total_s"])
            print(
                f"\nMethod: {r['method']} (n={r['n_runs']} runs) | "
                f"mean wall={mean_wall:.1f}s ({mean_wall / 60:.2f}m) | "
                f"mean cpu_sum={float(r['cpu_sum_elapsed_s']):.1f}s | "
                f"mean speedup={float(r['parallel_speedup']):.2f}x"
            )
            for phase in TIMING_PHASES:
                pct = float(r[f"{phase[:-2]}_pct"])
                val = float(r[phase])
                if val > 0.0 or pct > 0.0:
                    print(f"  - {phase:18s}: {val:8.2f}s/run ({pct:5.2f}%)")
        else:
            print(
                f"  [sum] wall_total={float(r['wall_total_s']) / 3600:.2f}h | "
                f"cpu_sum={float(r['cpu_sum_elapsed_s']) / 3600:.2f}h | "
                f"eff_parallel={float(r['parallel_speedup']):.2f}x"
            )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for timing breakdown analysis."""
    parser = argparse.ArgumentParser(description="Analyze v2_main timing phase breakdown.")
    parser.add_argument("--results-root", type=Path, default=Path("results/v2_main"))
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=Path("results/summary/v2_timing_breakdown.csv"),
    )
    parser.add_argument("--methods", nargs="+", default=["v2_full", "pure_llm"])
    args = parser.parse_args(argv)
    rows = analyze_timing_breakdown(
        results_root=args.results_root,
        out_csv=args.out_csv,
        methods=args.methods,
    )
    _print_summary(rows)
    print(f"\nSaved breakdown CSV -> {args.out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
