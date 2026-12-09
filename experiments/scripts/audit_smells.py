"""Offline P4.9 AST test-smell audit across generated test suites."""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from pymutroute.smells.detector import ALL_SMELL_KINDS, detect_smells_in_dir

DEFAULT_METHODS = ("pynguin", "coverup", "slm_only", "llm_only", "full")


def _locate_test_dir(project_dir: Path) -> Path | None:
    collected = project_dir / "collected_tests"
    if collected.is_dir() and any(collected.rglob("test_*.py")):
        return collected
    generated = project_dir / "generated_tests"
    if generated.is_dir() and any(generated.rglob("test_*.py")):
        return generated
    return None


def run_audit(
    *,
    results_root: Path = Path("results/p4_1"),
    methods: Sequence[str] = DEFAULT_METHODS,
    seeds: Sequence[int] = (42,),
    out_csv: Path = Path("results/summary/smells_seed42.csv"),
    summary_csv: Path = Path("results/summary/smells_summary_seed42.csv"),
) -> tuple[Path, Path]:
    """Scan generated suites under ``results_root`` and write detailed & summary CSVs."""
    detail_rows: list[dict[str, str | int | float]] = []
    agg_counts: dict[str, dict[str, int | float]] = defaultdict(
        lambda: {
            "projects": 0,
            "files": 0,
            "test_functions": 0,
            "total_smells": 0,
            **{kind: 0 for kind in ALL_SMELL_KINDS},
        }
    )

    for method in methods:
        for seed in seeds:
            seed_dir = results_root / method / f"seed_{seed}"
            if not seed_dir.is_dir():
                continue
            for proj_dir in sorted(p for p in seed_dir.iterdir() if p.is_dir()):
                test_dir = _locate_test_dir(proj_dir)
                if test_dir is None:
                    counts = {kind: 0 for kind in ALL_SMELL_KINDS}
                    files = 0
                    test_fns = 0
                    tot_smells = 0
                    per_test = 0.0
                else:
                    suite = detect_smells_in_dir(test_dir)
                    counts = suite.counts_by_kind()
                    files = suite.total_files
                    test_fns = suite.total_test_functions
                    tot_smells = suite.total_smells
                    per_test = suite.smells_per_test

                detail_rows.append(
                    {
                        "project": proj_dir.name,
                        "method": method,
                        "seed": seed,
                        "files": files,
                        "test_functions": test_fns,
                        "total_smells": tot_smells,
                        "smells_per_test": f"{per_test:.4f}",
                        **counts,
                    }
                )
                agg = agg_counts[method]
                agg["projects"] = int(agg["projects"]) + 1
                agg["files"] = int(agg["files"]) + files
                agg["test_functions"] = int(agg["test_functions"]) + test_fns
                agg["total_smells"] = int(agg["total_smells"]) + tot_smells
                for kind in ALL_SMELL_KINDS:
                    agg[kind] = int(agg[kind]) + counts[kind]

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    detail_fields = [
        "project",
        "method",
        "seed",
        "files",
        "test_functions",
        "total_smells",
        "smells_per_test",
        *ALL_SMELL_KINDS,
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=detail_fields)
        writer.writeheader()
        writer.writerows(detail_rows)

    summary_fields = [
        "method",
        "projects",
        "files",
        "test_functions",
        "total_smells",
        "smells_per_test",
        *ALL_SMELL_KINDS,
    ]
    summary_rows: list[dict[str, str | int]] = []
    for method in methods:
        if method not in agg_counts:
            continue
        agg = agg_counts[method]
        test_fns = int(agg["test_functions"])
        tot_smells = int(agg["total_smells"])
        per_test = (tot_smells / test_fns) if test_fns > 0 else 0.0
        summary_rows.append(
            {
                "method": method,
                "projects": int(agg["projects"]),
                "files": int(agg["files"]),
                "test_functions": test_fns,
                "total_smells": tot_smells,
                "smells_per_test": f"{per_test:.4f}",
                **{kind: int(agg[kind]) for kind in ALL_SMELL_KINDS},
            }
        )

    with summary_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=summary_fields)
        writer.writeheader()
        writer.writerows(summary_rows)

    return out_csv, summary_csv


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for offline AST test-smell audit."""
    parser = argparse.ArgumentParser(description="Audit P4.1 suites for AST test smells (P4.9).")
    parser.add_argument("--results-root", type=Path, default=Path("results/p4_1"))
    parser.add_argument("--methods", nargs="+", default=list(DEFAULT_METHODS))
    parser.add_argument("--seeds", type=int, nargs="+", default=[42])
    parser.add_argument("--out-csv", type=Path, default=Path("results/summary/smells_seed42.csv"))
    parser.add_argument(
        "--summary-csv",
        type=Path,
        default=Path("results/summary/smells_summary_seed42.csv"),
    )
    args = parser.parse_args(argv)
    out_csv, summary_csv = run_audit(
        results_root=args.results_root,
        methods=args.methods,
        seeds=args.seeds,
        out_csv=args.out_csv,
        summary_csv=args.summary_csv,
    )
    print(f"Wrote {out_csv} and {summary_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
