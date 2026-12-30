#!/usr/bin/env python3
"""Live local-SLM validation runner for P4.9 TestSmellRefactorer + RegressionGate."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.scripts import run_p4_1 as p41  # noqa: E402

from pymutroute.config import load_config  # noqa: E402
from pymutroute.models.openai_compat import OpenAICompatClient  # noqa: E402
from pymutroute.runner.pytest_runner import PytestSandboxRunner  # noqa: E402
from pymutroute.smells.detector import detect_smells_in_dir  # noqa: E402
from pymutroute.smells.refactor import TestSmellRefactorer  # noqa: E402
from pymutroute.types import Tier  # noqa: E402

DEFAULT_PROJECTS: tuple[str, ...] = (
    "slugify",
    "blackjack",
    "fuzzywuzzy",
    "keras_preprocessing",
    "stock2",
    "svm",
)

P49_COLUMNS: tuple[str, ...] = (
    "project",
    "seed",
    "files_total",
    "files_attempted",
    "files_accepted",
    "files_rejected",
    "smells_before",
    "smells_after",
    "smell_reduction_pct",
    "smells_per_test_before",
    "smells_per_test_after",
    "ms_all_before_pct",
    "ms_all_after_pct",
    "line_cov_before_pct",
    "line_cov_after_pct",
    "pass_rate_before_pct",
    "pass_rate_after_pct",
    "slm_calls",
    "cost_usd",
)


def _refactor_project(
    project: str,
    *,
    seed: int,
    source_root: Path,
    output_root: Path,
    max_files_per_project: int,
) -> dict[str, Any]:
    run_dir = output_root / f"seed_{seed}" / project
    meta_path = run_dir / "refactor_meta.json"
    if meta_path.is_file():
        return json.loads(meta_path.read_text(encoding="utf-8"))

    src_tests_dir = source_root / "full" / f"seed_{seed}" / project / "collected_tests" / project
    if not src_tests_dir.is_dir():
        raise FileNotFoundError(f"Source baseline tests not found: {src_tests_dir}")

    refactored_tests_dir = run_dir / "refactored_tests" / project
    if refactored_tests_dir.exists():
        shutil.rmtree(refactored_tests_dir)
    refactored_tests_dir.mkdir(parents=True, exist_ok=True)
    for tf in sorted(src_tests_dir.glob("test_*.py")):
        shutil.copy2(tf, refactored_tests_dir / tf.name)

    before_suite = detect_smells_in_dir(refactored_tests_dir)
    smelly_files = sorted(
        (fr.total_smells, refactored_tests_dir / Path(fr.file_path).name)
        for fr in before_suite.file_reports
        if fr.total_smells > 0
    )
    smelly_files.reverse()
    selected = [path for _, path in smelly_files[:max_files_per_project]]

    cfg = load_config(REPO_ROOT / "experiments" / "configs" / "slm_only.yaml")
    slm_cfg = cfg.models.slm
    slm_client = OpenAICompatClient(
        base_url=slm_cfg.base_url,
        model_id=slm_cfg.model,
        tier=Tier.SLM,
        api_key=slm_cfg.api_key,
        timeout_s=slm_cfg.timeout_s,
        max_retries=slm_cfg.max_retries,
    )
    runner = PytestSandboxRunner()
    refactorer = TestSmellRefactorer(client=slm_client, runner=runner, seed=seed)

    files_attempted = 0
    files_accepted = 0
    files_rejected = 0
    total_calls = 0
    total_cost = 0.0
    file_logs: list[dict[str, Any]] = []

    try:
        with tempfile.TemporaryDirectory(prefix=f"pmr_p49_{project}_") as tmp_str:
            tmp_work = Path(tmp_str).resolve()
            p41._prepare_tmp_project_copy(project, tmp_work)
            work_tests_dir = tmp_work / "tests"
            work_tests_dir.mkdir(parents=True, exist_ok=True)

            for tf in selected:
                work_tf = work_tests_dir / tf.name
                shutil.copy2(tf, work_tf)
                files_attempted += 1
                try:
                    res = refactorer.refactor_file(
                        tmp_work,
                        work_tf,
                        source_pkg=project,
                        timeout_s=30.0,
                    )
                    total_calls += res.model_calls
                    total_cost += res.cost_usd
                    if res.applied:
                        shutil.copy2(work_tf, tf)
                        files_accepted += 1
                    else:
                        files_rejected += 1
                    file_logs.append(
                        {
                            "file": tf.name,
                            "applied": res.applied,
                            "smells_before": res.smells_before,
                            "smells_after": res.smells_after,
                            "reason": res.verdict.reason if res.verdict else "skipped",
                        }
                    )
                except Exception as exc:  # pragma: no cover - safeguard live transport
                    files_rejected += 1
                    file_logs.append(
                        {
                            "file": tf.name,
                            "applied": False,
                            "smells_before": 0,
                            "smells_after": 0,
                            "reason": f"{type(exc).__name__}: {exc}",
                        }
                    )
                print(
                    f"[p4.9][{project}] {tf.name}: "
                    f"{'ACCEPTED' if file_logs[-1]['applied'] else 'REJECTED'} "
                    f"({file_logs[-1]['smells_before']} -> {file_logs[-1]['smells_after']})",
                    flush=True,
                )
    finally:
        slm_client.close()

    after_suite = detect_smells_in_dir(refactored_tests_dir)
    meta: dict[str, Any] = {
        "project": project,
        "seed": seed,
        "files_total": len(list(refactored_tests_dir.glob("test_*.py"))),
        "files_attempted": files_attempted,
        "files_accepted": files_accepted,
        "files_rejected": files_rejected,
        "smells_before": before_suite.total_smells,
        "smells_after": after_suite.total_smells,
        "smells_per_test_before": round(before_suite.smells_per_test, 4),
        "smells_per_test_after": round(after_suite.smells_per_test, 4),
        "slm_calls": total_calls,
        "cost_usd": round(total_cost, 6),
        "details": file_logs,
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta


def _evaluate_projects(
    projects: list[str],
    *,
    seed: int,
    output_root: Path,
    image: str,
    max_children: int,
    rq1_csv: Path,
    out_csv: Path,
) -> list[dict[str, Any]]:
    full_by_proj: dict[str, dict[str, str]] = {}
    if rq1_csv.is_file():
        with rq1_csv.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("method") == "full" and int(row.get("seed", 0)) == seed:
                    full_by_proj[row["project"]] = row

    rows: list[dict[str, Any]] = []
    for project in projects:
        run_dir = output_root / f"seed_{seed}" / project
        meta_path = run_dir / "refactor_meta.json"
        if not meta_path.is_file():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        eval_metrics_path = run_dir / "eval_metrics.json"
        if eval_metrics_path.is_file():
            after_eval = json.loads(eval_metrics_path.read_text(encoding="utf-8"))
        else:
            collected_root = run_dir / "refactored_tests"
            eval_item = p41._run_docker_eval(
                project=project,
                collected_root=collected_root,
                eval_out=run_dir / "eval",
                image=image,
                max_children=max_children,
            )
            pc = eval_item.get("pytest_cov", {})
            ma = eval_item.get("mutmut_all_lines", {})
            after_eval = {
                "pass_rate_pct": round(float(pc.get("pass_rate_pct", 0.0)), 2),
                "line_cov_pct": round(float(pc.get("line_coverage_pct", 0.0)), 2),
                "mut_score_all_pct": round(float(ma.get("mutation_score_pct", 0.0)), 2),
            }
            eval_metrics_path.write_text(
                json.dumps(after_eval, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )

        base = full_by_proj.get(project, {})
        sb = int(meta["smells_before"])
        sa = int(meta["smells_after"])
        red_pct = round(100.0 * (sb - sa) / sb, 2) if sb > 0 else 0.0
        rows.append(
            {
                "project": project,
                "seed": seed,
                "files_total": int(meta["files_total"]),
                "files_attempted": int(meta["files_attempted"]),
                "files_accepted": int(meta["files_accepted"]),
                "files_rejected": int(meta["files_rejected"]),
                "smells_before": sb,
                "smells_after": sa,
                "smell_reduction_pct": red_pct,
                "smells_per_test_before": meta["smells_per_test_before"],
                "smells_per_test_after": meta["smells_per_test_after"],
                "ms_all_before_pct": round(float(base.get("mut_score_all_pct", 0.0) or 0.0), 2),
                "ms_all_after_pct": after_eval["mut_score_all_pct"],
                "line_cov_before_pct": round(float(base.get("line_cov_pct", 0.0) or 0.0), 2),
                "line_cov_after_pct": after_eval["line_cov_pct"],
                "pass_rate_before_pct": round(float(base.get("pass_rate_pct", 0.0) or 0.0), 2),
                "pass_rate_after_pct": after_eval["pass_rate_pct"],
                "slm_calls": int(meta["slm_calls"]),
                "cost_usd": meta["cost_usd"],
            }
        )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(P49_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live P4.9 local-SLM smell refactoring runner.")
    parser.add_argument("--projects", nargs="+", default=list(DEFAULT_PROJECTS))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-files-per-project", type=int, default=6)
    parser.add_argument("--max-children", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--image", default=p41.DEFAULT_IMAGE)
    parser.add_argument("--refactor-only", action="store_true")
    parser.add_argument("--eval-only", action="store_true")
    parser.add_argument("--source-root", type=Path, default=REPO_ROOT / "results" / "p4_1")
    parser.add_argument("--output-root", type=Path, default=REPO_ROOT / "results" / "p4_9")
    parser.add_argument(
        "--rq1-csv", type=Path, default=REPO_ROOT / "results" / "summary" / "rq1.csv"
    )
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=REPO_ROOT / "results" / "summary" / "test_smells_before_after.csv",
    )
    args = parser.parse_args(argv)
    p41._load_dotenv_safe(REPO_ROOT / ".env")

    if not args.eval_only:
        if args.jobs > 1:
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                futs = {
                    pool.submit(
                        _refactor_project,
                        proj,
                        seed=args.seed,
                        source_root=args.source_root,
                        output_root=args.output_root,
                        max_files_per_project=args.max_files_per_project,
                    ): proj
                    for proj in args.projects
                }
                for fut in as_completed(futs):
                    proj = futs[fut]
                    meta = fut.result()
                    print(
                        f"[p4.9][refactor] {proj}: "
                        f"accepted={meta['files_accepted']}/{meta['files_attempted']} "
                        f"smells={meta['smells_before']}->{meta['smells_after']} "
                        f"cost=${meta['cost_usd']:.4f}",
                        flush=True,
                    )
        else:
            for proj in args.projects:
                meta = _refactor_project(
                    proj,
                    seed=args.seed,
                    source_root=args.source_root,
                    output_root=args.output_root,
                    max_files_per_project=args.max_files_per_project,
                )
                print(
                    f"[p4.9][refactor] {proj}: "
                    f"accepted={meta['files_accepted']}/{meta['files_attempted']} "
                    f"smells={meta['smells_before']}->{meta['smells_after']} "
                    f"cost=${meta['cost_usd']:.4f}",
                    flush=True,
                )

    if not args.refactor_only:
        rows = _evaluate_projects(
            list(args.projects),
            seed=args.seed,
            output_root=args.output_root,
            image=args.image,
            max_children=args.max_children,
            rq1_csv=args.rq1_csv,
            out_csv=args.out_csv,
        )
        print(f"[p4.9] Wrote {len(rows)} rows to {args.out_csv}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
