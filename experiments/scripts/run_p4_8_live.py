#!/usr/bin/env python3
"""Live validation runner for P4.8 PredictiveRouterPolicy vs. Cascaded Full."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.scripts import run_p4_1 as p41  # noqa: E402

DEFAULT_PROJECTS: tuple[str, ...] = (
    "slugify",
    "blackjack",
    "fuzzywuzzy",
    "keras_preprocessing",
    "stock2",
    "svm",
)

LIVE_P48_COLUMNS: tuple[str, ...] = (
    "project",
    "seed",
    "full_elapsed_s",
    "pred_elapsed_s",
    "speedup_pct",
    "full_slm_calls",
    "pred_slm_calls",
    "full_llm_calls",
    "pred_llm_calls",
    "full_cost_usd",
    "pred_cost_usd",
    "full_ms_all_pct",
    "pred_ms_all_pct",
    "full_line_cov_pct",
    "pred_line_cov_pct",
)


def _execute_project(
    project: str,
    *,
    seed: int,
    output_root: Path,
    image: str,
    max_budget_per_project: float,
    max_consecutive_slm_errors: int,
    max_children: int,
    symbol_jobs: int,
    gen_only: bool,
) -> tuple[dict[str, Any], float]:
    run_dir = output_root / f"seed_{seed}" / project
    eval_path = run_dir / "eval_metrics.json"
    if not gen_only and p41._is_valid_eval_metrics(eval_path):
        return json.loads(eval_path.read_text(encoding="utf-8")), 0.0

    gen_path = run_dir / "gen_metrics.json"
    new_spend = 0.0
    if gen_only and gen_path.is_file():
        return json.loads(gen_path.read_text(encoding="utf-8")), 0.0

    if gen_path.is_file():
        gen_meta = json.loads(gen_path.read_text(encoding="utf-8"))
    else:
        gen_meta = p41._run_pymutroute_project(
            method="predictive",
            project=project,
            seed=seed,
            run_dir=run_dir,
            max_budget_usd=max_budget_per_project,
            max_consecutive_slm_errors=max_consecutive_slm_errors,
            max_children=max_children,
            symbol_jobs=symbol_jobs,
            config_name="predictive",
        )
        new_spend = float(gen_meta.get("cost_usd", 0.0))

    if gen_only:
        return gen_meta, new_spend

    collected_root = run_dir / "collected_tests"
    p41._collect_valid_tests(run_dir / "generated_tests", collected_root / project)
    eval_item = p41._run_docker_eval(
        project=project,
        collected_root=collected_root,
        eval_out=run_dir / "eval",
        image=image,
        max_children=max_children,
    )
    record = p41._build_eval_record(
        project=project,
        method="predictive",
        seed=seed,
        gen_meta=gen_meta,
        eval_item=eval_item,
    )
    eval_path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return record, new_spend


def build_live_comparison_csv(
    *,
    projects: list[str],
    seed: int,
    output_root: Path,
    rq1_csv: Path,
    out_csv: Path,
) -> list[dict[str, Any]]:
    """Join completed ``predictive`` runs against Seed-42 ``full`` baselines in ``rq1.csv``."""
    full_by_proj: dict[str, dict[str, str]] = {}
    if rq1_csv.is_file():
        with rq1_csv.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("method") == "full" and int(row.get("seed", 0)) == seed:
                    full_by_proj[row["project"]] = row

    rows: list[dict[str, Any]] = []
    for project in projects:
        eval_path = output_root / f"seed_{seed}" / project / "eval_metrics.json"
        if not p41._is_valid_eval_metrics(eval_path):
            continue
        pred = json.loads(eval_path.read_text(encoding="utf-8"))
        base = full_by_proj.get(project, {})
        full_t = float(base.get("elapsed_s", 0.0) or 0.0)
        pred_t = float(pred.get("elapsed_s", 0.0) or 0.0)
        speedup_pct = round(100.0 * (full_t - pred_t) / full_t, 2) if full_t > 0 else 0.0
        rows.append(
            {
                "project": project,
                "seed": seed,
                "full_elapsed_s": round(full_t, 2),
                "pred_elapsed_s": round(pred_t, 2),
                "speedup_pct": speedup_pct,
                "full_slm_calls": int(base.get("slm_calls", 0) or 0),
                "pred_slm_calls": int(pred.get("slm_calls", 0) or 0),
                "full_llm_calls": int(base.get("llm_calls", 0) or 0),
                "pred_llm_calls": int(pred.get("llm_calls", 0) or 0),
                "full_cost_usd": round(float(base.get("cost_usd", 0.0) or 0.0), 6),
                "pred_cost_usd": round(float(pred.get("cost_usd", 0.0) or 0.0), 6),
                "full_ms_all_pct": round(float(base.get("mut_score_all_pct", 0.0) or 0.0), 2),
                "pred_ms_all_pct": round(float(pred.get("mut_score_all_pct", 0.0) or 0.0), 2),
                "full_line_cov_pct": round(float(base.get("line_cov_pct", 0.0) or 0.0), 2),
                "pred_line_cov_pct": round(float(pred.get("line_cov_pct", 0.0) or 0.0), 2),
            }
        )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(LIVE_P48_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live P4.8 Predictive Router benchmark runner.")
    parser.add_argument("--projects", nargs="+", default=list(DEFAULT_PROJECTS))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--symbol-jobs", type=int, default=1)
    parser.add_argument("--max-children", type=int, default=3)
    parser.add_argument("--max-budget-per-project", type=float, default=0.25)
    parser.add_argument("--total-budget-cap", type=float, default=2.0)
    parser.add_argument("--max-consecutive-slm-errors", type=int, default=3)
    parser.add_argument("--image", default=p41.DEFAULT_IMAGE)
    parser.add_argument("--gen-only", action="store_true")
    parser.add_argument("--output-root", type=Path, default=REPO_ROOT / "results" / "p4_8")
    parser.add_argument(
        "--rq1-csv", type=Path, default=REPO_ROOT / "results" / "summary" / "rq1.csv"
    )
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=REPO_ROOT / "results" / "summary" / "rq_predictive_router_live.csv",
    )
    args = parser.parse_args(argv)
    p41._load_dotenv_safe(REPO_ROOT / ".env")

    spent = 0.0
    lock = threading.Lock()
    if args.jobs <= 1:
        for proj in args.projects:
            if spent >= args.total_budget_cap:
                print(
                    f"[p4.8][BUDGET-CAP] ${spent:.4f} >= ${args.total_budget_cap:.2f}",
                    flush=True,
                )
                return 4
            _, delta = _execute_project(
                proj,
                seed=args.seed,
                output_root=args.output_root,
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
                    _execute_project,
                    proj,
                    seed=args.seed,
                    output_root=args.output_root,
                    image=args.image,
                    max_budget_per_project=args.max_budget_per_project,
                    max_consecutive_slm_errors=args.max_consecutive_slm_errors,
                    max_children=args.max_children,
                    symbol_jobs=args.symbol_jobs,
                    gen_only=args.gen_only,
                )
                for proj in args.projects
            ]
            for fut in as_completed(futs):
                _, delta = fut.result()
                with lock:
                    spent += delta

    if not args.gen_only:
        rows = build_live_comparison_csv(
            projects=list(args.projects),
            seed=args.seed,
            output_root=args.output_root,
            rq1_csv=args.rq1_csv,
            out_csv=args.out_csv,
        )
        print(f"[p4.8] Wrote {len(rows)} rows to {args.out_csv}", flush=True)

    print(f"[p4.8] Completed cleanly. New API spend: ${spent:.4f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
