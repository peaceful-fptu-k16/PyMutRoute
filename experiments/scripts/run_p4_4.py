#!/usr/bin/env python3
"""Resumable RQ3 ablation & hyperparameter sensitivity runner for P4.4.

Supports:
- Ablation variants: ``wo_c1``, ``wo_c2_s1``, ``wo_c2_s2`` (and optional baseline merge
  with completed ``full``, ``slm_only``, ``llm_only`` rows from ``results/summary/rq1*.csv``).
- Sensitivity grid sweep: ``k in {1,2,3}`` x ``m in {1,2}`` x ``T in {3,5,8}``
  over routing thresholds ``max_fail_rounds``, ``max_mutant_rounds``,
  ``complexity_threshold``.
- Outputs:
  - ``results/summary/rq3_ablation.csv``
  - ``results/summary/rq3_sensitivity.csv``
  - ``paper/figures/rq3_sensitivity_heatmap.svg`` (pure SVG, no matplotlib needed)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.scripts import run_p4_1 as p41  # noqa: E402

DEFAULT_ABLATION_PROJECTS: tuple[str, ...] = (
    "slugify",
    "blackjack",
    "fuzzywuzzy",
    "keras_preprocessing",
    "stock2",
    "svm",
)
DEFAULT_SENSITIVITY_PROJECTS: tuple[str, ...] = (
    "slugify",
    "blackjack",
    "svm",
)
ABLATION_VARIANTS: tuple[str, ...] = ("wo_c1", "wo_c2_s1", "wo_c2_s2")
DEFAULT_K_VALUES: tuple[int, ...] = (1, 2, 3)
DEFAULT_M_VALUES: tuple[int, ...] = (1, 2)
DEFAULT_T_VALUES: tuple[int, ...] = (3, 5, 8)
AXIAL_SENSITIVITY_POINTS: tuple[tuple[int, int, int], ...] = (
    (1, 1, 5),
    (2, 1, 5),
    (3, 1, 5),
    (2, 2, 5),
    (2, 1, 3),
    (2, 1, 8),
)

SENSITIVITY_CSV_COLUMNS: tuple[str, ...] = (
    "k",
    "m",
    "T",
    "project",
    "seed",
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


@dataclass(frozen=True)
class RunSpec:
    """Single P4.4 experiment cell specification."""

    kind: str  # "ablation" or "sensitivity"
    label: str
    config_name: str
    project: str
    seed: int
    routing_overrides: dict[str, int]
    run_dir: Path


def build_ablation_specs(
    *,
    projects: Sequence[str],
    variants: Sequence[str],
    seeds: Sequence[int],
    output_root: Path,
) -> list[RunSpec]:
    """Construct the ordered list of RQ3 ablation runs."""
    specs: list[RunSpec] = []
    for seed in seeds:
        for variant in variants:
            for project in projects:
                specs.append(
                    RunSpec(
                        kind="ablation",
                        label=variant,
                        config_name=variant,
                        project=project,
                        seed=seed,
                        routing_overrides={},
                        run_dir=output_root / "ablation" / variant / f"seed_{seed}" / project,
                    )
                )
    return specs


def build_sensitivity_specs(
    *,
    projects: Sequence[str],
    k_values: Sequence[int],
    m_values: Sequence[int],
    t_values: Sequence[int],
    seeds: Sequence[int],
    output_root: Path,
    axial: bool = False,
) -> list[RunSpec]:
    """Construct the ordered list of ``k x m x T`` routing sensitivity runs."""
    points = (
        list(AXIAL_SENSITIVITY_POINTS)
        if axial
        else [(k, m, t_val) for k in k_values for m in m_values for t_val in t_values]
    )
    specs: list[RunSpec] = []
    for seed in seeds:
        for k, m, t_val in points:
            label = f"k{k}_m{m}_T{t_val}"
            overrides = {
                "max_fail_rounds": k,
                "max_mutant_rounds": m,
                "complexity_threshold": t_val,
            }
            for project in projects:
                specs.append(
                    RunSpec(
                        kind="sensitivity",
                        label=label,
                        config_name="full",
                        project=project,
                        seed=seed,
                        routing_overrides=overrides,
                        run_dir=(
                            output_root / "sensitivity" / label / f"seed_{seed}" / project
                        ),
                    )
                )
    return specs


def _seed_default_sensitivity_from_p41(
    specs: Sequence[RunSpec],
    *,
    p41_root: Path = REPO_ROOT / "results" / "p4_1",
) -> int:
    """Reuse completed ``full`` runs from ``results/p4_1`` for default ``k=2, m=1, T=5``."""
    reused = 0
    for spec in specs:
        if spec.kind != "sensitivity" or spec.label != "k2_m1_T5":
            continue
        dst_gen = spec.run_dir / "gen_metrics.json"
        dst_eval = spec.run_dir / "eval_metrics.json"
        if dst_gen.is_file() and p41._is_valid_eval_metrics(dst_eval):
            continue
        src_dir = p41_root / "full" / f"seed_{spec.seed}" / spec.project
        src_gen = src_dir / "gen_metrics.json"
        src_eval = src_dir / "eval_metrics.json"
        if not src_gen.is_file() or not p41._is_valid_eval_metrics(src_eval):
            continue
        spec.run_dir.mkdir(parents=True, exist_ok=True)
        for src, dst in ((src_gen, dst_gen), (src_eval, dst_eval)):
            payload = json.loads(src.read_text(encoding="utf-8"))
            payload["method"] = spec.label
            dst.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        reused += 1
    return reused


def _execute_spec(
    spec: RunSpec,
    *,
    image: str,
    max_budget_per_project: float,
    max_consecutive_slm_errors: int,
    max_children: int,
    symbol_jobs: int,
    gen_only: bool,
) -> tuple[dict[str, Any], float]:
    """Run generation + optional isolated Docker evaluation for one ``RunSpec``."""
    eval_path = spec.run_dir / "eval_metrics.json"
    if not gen_only and p41._is_valid_eval_metrics(eval_path):
        data = json.loads(eval_path.read_text(encoding="utf-8"))
        return data, 0.0

    gen_path = spec.run_dir / "gen_metrics.json"
    new_spend = 0.0
    if gen_only and gen_path.is_file():
        data = json.loads(gen_path.read_text(encoding="utf-8"))
        return data, 0.0

    if gen_path.is_file():
        gen_meta = json.loads(gen_path.read_text(encoding="utf-8"))
    else:
        gen_meta = p41._run_pymutroute_project(
            method=spec.label,
            project=spec.project,
            seed=spec.seed,
            run_dir=spec.run_dir,
            max_budget_usd=max_budget_per_project,
            max_consecutive_slm_errors=max_consecutive_slm_errors,
            max_children=max_children,
            symbol_jobs=symbol_jobs,
            config_name=spec.config_name,
            routing_overrides=spec.routing_overrides or None,
        )
        new_spend = float(gen_meta.get("cost_usd", 0.0))

    if gen_only:
        return gen_meta, new_spend

    collected_root = spec.run_dir / "collected_tests"
    p41._collect_valid_tests(
        spec.run_dir / "generated_tests",
        collected_root / spec.project,
    )
    eval_item = p41._run_docker_eval(
        project=spec.project,
        collected_root=collected_root,
        eval_out=spec.run_dir / "eval",
        image=image,
        max_children=max_children,
    )

    record = p41._build_eval_record(
        project=spec.project,
        method=spec.label,
        seed=spec.seed,
        gen_meta=gen_meta,
        eval_item=eval_item,
    )
    eval_path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return record, new_spend


def build_ablation_summary_csv(
    *,
    output_root: Path,
    variants: Sequence[str],
    projects: Sequence[str],
    seeds: Sequence[int],
    rq1_reference_csv: Path | None,
    out_csv: Path,
) -> list[dict[str, Any]]:
    """Combine RQ3 ablation runs with matching baseline/full rows from RQ1."""
    rows: list[dict[str, Any]] = []
    project_set = set(projects)
    seed_set = set(seeds)

    if rq1_reference_csv is not None and rq1_reference_csv.is_file():
        with rq1_reference_csv.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if (
                    row.get("method") in {"slm_only", "full", "llm_only"}
                    and row.get("project") in project_set
                    and int(row.get("seed", 0)) in seed_set
                ):
                    rows.append(dict(row))

    for seed in seeds:
        for variant in variants:
            for project in projects:
                eval_path = (
                    output_root
                    / "ablation"
                    / variant
                    / f"seed_{seed}"
                    / project
                    / "eval_metrics.json"
                )
                if p41._is_valid_eval_metrics(eval_path):
                    data = json.loads(eval_path.read_text(encoding="utf-8"))
                    rows.append({col: data.get(col, 0) for col in p41.SUMMARY_CSV_COLUMNS})

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=p41.SUMMARY_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def build_sensitivity_csv(
    *,
    specs: Sequence[RunSpec],
    out_csv: Path,
) -> list[dict[str, Any]]:
    """Aggregate completed sensitivity grid runs into ``rq3_sensitivity.csv``."""
    rows: list[dict[str, Any]] = []
    for spec in specs:
        eval_path = spec.run_dir / "eval_metrics.json"
        if not p41._is_valid_eval_metrics(eval_path):
            continue
        data = json.loads(eval_path.read_text(encoding="utf-8"))
        rows.append(
            {
                "k": spec.routing_overrides["max_fail_rounds"],
                "m": spec.routing_overrides["max_mutant_rounds"],
                "T": spec.routing_overrides["complexity_threshold"],
                "project": spec.project,
                "seed": spec.seed,
                "pass_rate_pct": data.get("pass_rate_pct", 0.0),
                "line_cov_pct": data.get("line_cov_pct", 0.0),
                "branch_cov_pct": data.get("branch_cov_pct", 0.0),
                "mut_score_all_pct": data.get("mut_score_all_pct", 0.0),
                "mut_score_cov_pct": data.get("mut_score_cov_pct", 0.0),
                "eq_filtered": data.get("eq_filtered", 0),
                "slm_calls": data.get("slm_calls", 0),
                "llm_calls": data.get("llm_calls", 0),
                "escalations": data.get("escalations", 0),
                "cost_usd": data.get("cost_usd", 0.0),
                "elapsed_s": data.get("elapsed_s", 0.0),
            }
        )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SENSITIVITY_CSV_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def render_sensitivity_heatmap_svg(
    rows: Sequence[dict[str, Any]],
    out_svg: Path,
    *,
    title: str = "RQ3 Sensitivity: Mutation Score (%) & Cost (USD) over (k, m, T)",
) -> Path:
    """Render a clean, dependency-free SVG heatmap of ``(k, m) x T`` sensitivity cells."""
    grouped: dict[tuple[int, int, int], list[dict[str, Any]]] = {}
    for row in rows:
        key = (int(row["k"]), int(row["m"]), int(row["T"]))
        grouped.setdefault(key, []).append(row)

    km_pairs = sorted({(k, m) for k, m, _ in grouped}) or [(1, 1), (2, 1), (3, 1)]
    t_vals = sorted({t for _, _, t in grouped}) or [3, 5, 8]

    cell_w, cell_h = 130, 56
    left_pad, top_pad = 120, 75
    width = left_pad + len(t_vals) * cell_w + 40
    height = top_pad + len(km_pairs) * cell_h + 60

    ms_values = [
        sum(float(r["mut_score_all_pct"]) for r in vals) / len(vals)
        for vals in grouped.values()
        if vals
    ]
    lo = min(ms_values) if ms_values else 0.0
    hi = max(ms_values) if ms_values else 100.0
    span = max(hi - lo, 1e-6)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width // 2}" y="28" text-anchor="middle" font-family="Arial,sans-serif" '
        f'font-size="15" font-weight="bold" fill="#1e293b">{escape(title)}</text>',
    ]

    for col_idx, t_val in enumerate(t_vals):
        cx = left_pad + col_idx * cell_w + cell_w // 2
        parts.append(
            f'<text x="{cx}" y="58" text-anchor="middle" font-family="Arial,sans-serif" '
            f'font-size="13" font-weight="bold" fill="#334155">T = {t_val}</text>'
        )

    for row_idx, (k_val, m_val) in enumerate(km_pairs):
        cy = top_pad + row_idx * cell_h + cell_h // 2 + 4
        parts.append(
            f'<text x="{left_pad - 12}" y="{cy}" text-anchor="end" '
            f'font-family="Arial,sans-serif" font-size="13" fill="#334155">'
            f'k={k_val}, m={m_val}</text>'
        )
        for col_idx, t_val in enumerate(t_vals):
            x = left_pad + col_idx * cell_w
            y = top_pad + row_idx * cell_h
            cell_rows = grouped.get((k_val, m_val, t_val), [])
            if cell_rows:
                avg_ms = sum(float(r["mut_score_all_pct"]) for r in cell_rows) / len(cell_rows)
                avg_cost = sum(float(r["cost_usd"]) for r in cell_rows) / len(cell_rows)
                norm = max(0.0, min(1.0, (avg_ms - lo) / span))
                red = int(239 - norm * 165)
                green = int(246 - (1.0 - norm) * 60)
                blue = int(255 - norm * 140)
                fill = f"rgb({red},{green},{blue})"
                text_main = f"{avg_ms:.1f}%"
                text_sub = f"${avg_cost:.3f}"
            else:
                fill = "#f8fafc"
                text_main = "n/a"
                text_sub = ""
            parts.append(
                f'<rect x="{x + 3}" y="{y + 3}" width="{cell_w - 6}" height="{cell_h - 6}" '
                f'rx="6" fill="{fill}" stroke="#cbd5e1" stroke-width="1"/>'
            )
            parts.append(
                f'<text x="{x + cell_w // 2}" y="{y + 25}" text-anchor="middle" '
                f'font-family="Arial,sans-serif" font-size="13" font-weight="bold" '
                f'fill="#0f172a">{escape(text_main)}</text>'
            )
            if text_sub:
                parts.append(
                    f'<text x="{x + cell_w // 2}" y="{y + 42}" text-anchor="middle" '
                    f'font-family="Arial,sans-serif" font-size="11" fill="#475569">'
                    f'{escape(text_sub)}</text>'
                )

    parts.append("</svg>")
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return out_svg


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Resumable P4.4 (RQ3 Ablation & Sensitivity) runner"
    )
    parser.add_argument(
        "--mode",
        choices=("ablation", "sensitivity", "all"),
        default="all",
        help="Run RQ3 ablation variants, sensitivity grid, or both.",
    )
    parser.add_argument("--projects", nargs="+", default=None)
    parser.add_argument("--variants", nargs="+", default=list(ABLATION_VARIANTS))
    parser.add_argument("--k-values", nargs="+", type=int, default=list(DEFAULT_K_VALUES))
    parser.add_argument("--m-values", nargs="+", type=int, default=list(DEFAULT_M_VALUES))
    parser.add_argument("--t-values", nargs="+", type=int, default=list(DEFAULT_T_VALUES))
    parser.add_argument(
        "--axial",
        action="store_true",
        help="Run 6-point axial sensitivity sweep around default (k=2, m=1, T=5).",
    )
    parser.add_argument("--seeds", nargs="+", type=int, default=[42])
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--symbol-jobs", type=int, default=1)
    parser.add_argument("--max-children", type=int, default=3)
    parser.add_argument("--max-budget-per-project", type=float, default=0.25)
    parser.add_argument("--total-budget-cap", type=float, default=8.0)
    parser.add_argument("--max-consecutive-slm-errors", type=int, default=3)
    parser.add_argument("--image", default=p41.DEFAULT_IMAGE)
    parser.add_argument("--gen-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output-root", type=Path, default=REPO_ROOT / "results" / "p4_4")
    parser.add_argument(
        "--rq1-csv",
        type=Path,
        default=REPO_ROOT / "results" / "summary" / "rq1.csv",
    )
    parser.add_argument(
        "--summary-dir",
        type=Path,
        default=REPO_ROOT / "results" / "summary",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    p41._load_dotenv_safe(REPO_ROOT / ".env")

    ablation_projects = args.projects or list(DEFAULT_ABLATION_PROJECTS)
    sensitivity_projects = args.projects or list(DEFAULT_SENSITIVITY_PROJECTS)

    specs: list[RunSpec] = []
    if args.mode in {"ablation", "all"}:
        specs.extend(
            build_ablation_specs(
                projects=ablation_projects,
                variants=args.variants,
                seeds=args.seeds,
                output_root=args.output_root,
            )
        )
    if args.mode in {"sensitivity", "all"}:
        sens_list = build_sensitivity_specs(
            projects=sensitivity_projects,
            k_values=args.k_values,
            m_values=args.m_values,
            t_values=args.t_values,
            seeds=args.seeds,
            output_root=args.output_root,
            axial=args.axial,
        )
        reused_default = _seed_default_sensitivity_from_p41(sens_list)
        if reused_default:
            print(
                f"[p4.4] Reused {reused_default} baseline full runs for k2_m1_T5.",
                flush=True,
            )
        specs.extend(sens_list)

    pending = [
        s
        for s in specs
        if not (
            (s.run_dir / "gen_metrics.json").is_file()
            if args.gen_only
            else p41._is_valid_eval_metrics(s.run_dir / "eval_metrics.json")
        )
    ]
    print(
        f"[p4.4] mode={args.mode} total_cells={len(specs)} pending={len(pending)} "
        f"per_proj_cap=${args.max_budget_per_project:.2f} total_cap=${args.total_budget_cap:.2f}",
        flush=True,
    )
    if args.dry_run:
        est_max = len(pending) * args.max_budget_per_project
        print(f"[p4.4][dry-run] Upper-bound API cap for pending cells: ${est_max:.2f}")
        for idx, spec in enumerate(specs[:12], 1):
            print(f"  {idx:2d}. {spec.kind:11s} {spec.label:12s} {spec.project} seed={spec.seed}")
        if len(specs) > 12:
            print(f"  ... ({len(specs) - 12} more specs)")
        return 0

    spent = 0.0
    lock = threading.Lock()
    if args.jobs <= 1:
        for spec in specs:
            if spent >= args.total_budget_cap:
                print(
                    f"[p4.4][BUDGET-CAP] ${spent:.4f} >= ${args.total_budget_cap:.2f}",
                    flush=True,
                )
                return 4
            _, delta = _execute_spec(
                spec,
                image=args.image,
                max_budget_per_project=args.max_budget_per_project,
                max_consecutive_slm_errors=args.max_consecutive_slm_errors,
                max_children=args.max_children,
                symbol_jobs=args.symbol_jobs,
                gen_only=args.gen_only,
            )
            spent += delta
    else:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futs = [
                pool.submit(
                    _execute_spec,
                    spec,
                    image=args.image,
                    max_budget_per_project=args.max_budget_per_project,
                    max_consecutive_slm_errors=args.max_consecutive_slm_errors,
                    max_children=args.max_children,
                    symbol_jobs=args.symbol_jobs,
                    gen_only=args.gen_only,
                )
                for spec in specs
            ]
            for fut in as_completed(futs):
                _, delta = fut.result()
                with lock:
                    spent += delta

    if not args.gen_only:
        if args.mode in {"ablation", "all"}:
            ref_csv = args.rq1_csv
            if not ref_csv.is_file():
                alt = args.summary_dir / "rq1_batch1.csv"
                ref_csv = alt if alt.is_file() else ref_csv
            ab_rows = build_ablation_summary_csv(
                output_root=args.output_root,
                variants=args.variants,
                projects=ablation_projects,
                seeds=args.seeds,
                rq1_reference_csv=ref_csv,
                out_csv=args.summary_dir / "rq3_ablation.csv",
            )
            print(f"[p4.4] Wrote {len(ab_rows)} rows to {args.summary_dir / 'rq3_ablation.csv'}")
        if args.mode in {"sensitivity", "all"}:
            sens_specs = [s for s in specs if s.kind == "sensitivity"]
            sens_rows = build_sensitivity_csv(
                specs=sens_specs,
                out_csv=args.summary_dir / "rq3_sensitivity.csv",
            )
            fig_path = REPO_ROOT / "paper" / "figures" / "rq3_sensitivity_heatmap.svg"
            render_sensitivity_heatmap_svg(sens_rows, fig_path)
            print(f"[p4.4] Wrote {len(sens_rows)} rows and SVG heatmap {fig_path}")

    print(f"[p4.4] Completed cleanly. New API spend: ${spent:.4f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
