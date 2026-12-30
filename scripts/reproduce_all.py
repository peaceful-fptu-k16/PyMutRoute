"""End-to-end offline verification and table-reproduction suite for PyMutRoute.

Executes Steps 0-7 without modifying tracked files under ``results/summary/``:
  - Step 0: SHA-256 manifest verification (``results/MANIFEST.sha256``).
  - Step 1, 3, 7: Re-runs ``experiments/analysis/run_v3_analysis.py`` on a
    staged copy of archived inputs to reproduce Tables 4, 5, 6, 8, and 11.
  - Step 2: Re-runs ``experiments/analysis/analyze_tco.py`` to reproduce the
    45-row Total Cost of Ownership (TCO) sensitivity matrix (Table 7).
  - Step 4: Verifies the C1 token-estimator audit summary (Table 2).
  - Step 5: Verifies nested 7-fold LOFO-CV pre-router metrics (Table 9).
  - Step 6: Re-computes C2 offline counterfactual & blind dual-rater Cohen's
    kappa from raw annotation CSVs via ``audit_c2_v2.py`` (Table 10).

All generated files are placed in ``results/reproduced_tables/`` (gitignored).
"""

from __future__ import annotations

import csv
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUMMARY_DIR = ROOT / "results" / "summary"
OUT_DIR = ROOT / "results" / "reproduced_tables"
WORK_SUMMARY = OUT_DIR / "work_summary"


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _stage_summary_inputs() -> None:
    if WORK_SUMMARY.exists():
        shutil.rmtree(WORK_SUMMARY)
    WORK_SUMMARY.mkdir(parents=True, exist_ok=True)
    for src in sorted(SUMMARY_DIR.glob("*.csv")):
        shutil.copy2(src, WORK_SUMMARY / src.name)


def _run(cmd: list[str]) -> None:
    env_python = sys.executable
    full_cmd = [env_python if c == "PY" else c for c in cmd]
    proc = subprocess.run(full_cmd, cwd=ROOT, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise SystemExit(proc.returncode)


def _find_row(rows: list[dict[str, str]], **criteria: str) -> dict[str, str]:
    for row in rows:
        if all(row.get(k) == v for k, v in criteria.items()):
            return row
    raise AssertionError(f"Row not found for criteria: {criteria}")


def main() -> int:
    """Run all offline verification steps and print a concise summary."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    checks: list[tuple[str, str, str]] = []

    # Step 0: Cryptographic SHA-256 manifest verification
    _run(["PY", "scripts/build_replication_manifest.py", "--verify"])
    manifest_lines = [
        ln
        for ln in (ROOT / "results" / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    checks.append(("Step 0", "MANIFEST.sha256", f"{len(manifest_lines)} files verified"))

    # Stage archived summary CSVs so reproduction never mutates tracked artifacts
    _stage_summary_inputs()

    # Step 1, 3, 7: Unified RQ1/RQ3/RQ4 analysis
    _run(
        [
            "PY",
            "-m",
            "experiments.analysis.run_v3_analysis",
            "--summary-dir",
            str(WORK_SUMMARY),
            "--tables-dir",
            str(OUT_DIR),
        ]
    )

    rq1_rows = _read_rows(WORK_SUMMARY / "v3_rq1_summary.csv")
    pmr_all = _find_row(rq1_rows, scope="all_20", method="v2_full")
    pure_all = _find_row(rq1_rows, scope="all_20", method="pure_llm")
    cu_clean = _find_row(rq1_rows, scope="17_mutmut_clean", method="coverup_v3_L4")
    assert pmr_all["mut_score_all_pct"] == "71.60"
    assert pure_all["mut_score_all_pct"] == "79.85"
    assert pmr_all["total_cost_usd"] == "2.6260"
    assert cu_clean["mut_score_all_pct"] == "67.74"
    checks.append(
        (
            "Step 1",
            "Tables 4-5 (MultiFileTest)",
            f"MS_all={pmr_all['mut_score_all_pct']}% vs Pure-LLM {pure_all['mut_score_all_pct']}%, "
            f"Cost=${pmr_all['total_cost_usd']}",
        )
    )

    bugs_rows = _read_rows(WORK_SUMMARY / "v3_rq1_bugs_summary.csv")
    bugs_tot = _find_row(bugs_rows, project="TOTAL")
    assert bugs_tot["v2_full_detected"] == "13"
    assert bugs_tot["coverup_v3_L4_detected"] == "8"
    assert bugs_tot["v2_full_cost_usd"] == "0.1938"
    assert bugs_tot["coverup_v3_L4_cost_usd"] == "1.2016"
    checks.append(
        (
            "Step 1b",
            "Table 6 (BugsInPy 26)",
            f"PyMutRoute {bugs_tot['v2_full_detected']}/26 (${bugs_tot['v2_full_cost_usd']}) "
            f"vs CoverUp {bugs_tot['coverup_v3_L4_detected']}/26 "
            f"(${bugs_tot['coverup_v3_L4_cost_usd']})",
        )
    )

    # Step 2: 45-row TCO sensitivity matrix
    tco_csv = OUT_DIR / "v3_tco_sensitivity.csv"
    tco_tex = OUT_DIR / "v3_tco_sensitivity.tex"
    tco_md = OUT_DIR / "v3_tco_sensitivity.md"
    _run(
        [
            "PY",
            "-m",
            "experiments.analysis.analyze_tco",
            "--timing-csv",
            str(SUMMARY_DIR / "v2_timing_breakdown.csv"),
            "--rq1-summary-csv",
            str(SUMMARY_DIR / "v2_rq1_summary.csv"),
            "--rq1-runs-csv",
            str(SUMMARY_DIR / "v2_rq1.csv"),
            "--out-csv",
            str(tco_csv),
            "--out-tex",
            str(tco_tex),
            "--out-md",
            str(tco_md),
        ]
    )
    tco_rows = _read_rows(tco_csv)
    assert len(tco_rows) == 45, f"Expected 45 TCO rows, got {len(tco_rows)}"
    checks.append(("Step 2", "Table 7 (TCO matrix)", f"{len(tco_rows)} configurations reproduced"))

    # Step 3: 3-seed component ablation (72 runs)
    abl_rows = _read_rows(WORK_SUMMARY / "v3_component_ablation_3seed_summary.csv")
    wo_c1 = _find_row(abl_rows, method="v2_wo_c1")
    assert wo_c1["delta_cost_pct_vs_full"] == "+40.20"
    assert wo_c1["delta_cost_s1337_2026_pct"] == "+33.10"
    checks.append(
        (
            "Step 3",
            "Table 8 (3-seed ablation)",
            f"w/o C1 delta={wo_c1['delta_cost_pct_vs_full']}% "
            f"(s1337/26={wo_c1['delta_cost_s1337_2026_pct']}%)",
        )
    )

    # Step 4: C1 token-estimator audit against Qwen2.5-Coder-7B-Instruct BPE
    c1_rows = _read_rows(SUMMARY_DIR / "v3_c1_token_audit.csv")
    c1_ov = _find_row(c1_rows, scope="overall")
    assert c1_ov["n_symbols"] == "352"
    assert c1_ov["mean_chars_per_token"] == "4.111"
    assert c1_ov["budget_overflow_count"] == "0"
    checks.append(
        (
            "Step 4",
            "Table 2 (C1 BPE audit)",
            f"{c1_ov['n_symbols']} symbols, {c1_ov['mean_chars_per_token']} chars/tok, "
            f"overflow={c1_ov['budget_overflow_count']}",
        )
    )

    # Step 5: Nested 7-fold LOFO-CV pre-router verification
    lofo_rows = _read_rows(SUMMARY_DIR / "v2_predictive_router_lofo.csv")
    lofo_ov = _find_row(lofo_rows, scope="overall_lofo_cv", threshold="0.50")
    assert lofo_ov["n_samples"] == "1056"
    assert lofo_ov["roc_auc"] == "0.7103"
    assert lofo_ov["pr_auc"] == "0.9620"
    checks.append(
        (
            "Step 5",
            "Table 9 (LOFO-CV router)",
            f"n={lofo_ov['n_samples']}, ROC-AUC={lofo_ov['roc_auc']}, PR-AUC={lofo_ov['pr_auc']}",
        )
    )

    # Step 6: Re-compute C2 offline counterfactual & blind dual-rater audit from raw CSV labels
    c2_out = OUT_DIR / "v2_c2_filter_audit.csv"
    c2_dual_out = OUT_DIR / "v3_c2_dual_rater_audit.csv"
    _run(
        [
            "PY",
            "-m",
            "experiments.scripts.audit_c2_v2",
            "--rater1-csv",
            "experiments/labels/mutants_labeled_rater1.csv",
            "--rater2-csv",
            "experiments/labels/mutants_rater2.csv",
            "--v2-human-csv",
            "experiments/labels/v2_blind_rater1.csv",
            "--v2-human-rater2-csv",
            "experiments/labels/v2_blind_rater2.csv",
            "--out-csv",
            str(c2_out),
            "--dual-rater-out-csv",
            str(c2_dual_out),
        ]
    )
    dual_rows = _read_rows(c2_dual_out)
    agree_row = _find_row(dual_rows, reference="both_raters_agree_definitive")
    assert agree_row["n_evaluated"] == "129"
    assert agree_row["tn"] == "109"
    assert agree_row["fn"] == "20"
    assert "kappa_3class=0.6395" in agree_row["notes"]
    assert "kappa_def=0.9167" in agree_row["notes"]
    checks.append(
        (
            "Step 6",
            "Table 10 (C2 dual-rater)",
            f"agreed n={agree_row['n_evaluated']}, kappa_3=0.6395, kappa_def=0.9167, "
            f"TP/FP/TN/FN={agree_row['tp']}/{agree_row['fp']}/{agree_row['tn']}/{agree_row['fn']}",
        )
    )

    # Step 7: AST test-smell audit summary
    smell_rows = _read_rows(WORK_SUMMARY / "v3_smells_summary.csv")
    sm_pmr = _find_row(smell_rows, method="v2_full")
    sm_cu = _find_row(smell_rows, method="coverup_v3_L4")
    assert sm_pmr["smells_per_test"] == "1.0446"
    assert sm_pmr["mystery_guest"] == "0"
    assert sm_cu["smells_per_test"] == "1.4900"
    checks.append(
        (
            "Step 7",
            "Table 11 (AST smells)",
            f"PyMutRoute={sm_pmr['smells_per_test']} vs CoverUp={sm_cu['smells_per_test']} "
            f"(Mystery Guest={sm_pmr['mystery_guest']})",
        )
    )

    print("\n=== PyMutRoute Offline Paper Verification ===")
    for step, target, detail in checks:
        print(f"  [PASS] {step:<7} | {target:<26} | {detail}")
    print(f"\nALL PAPER TABLES VERIFIED ({len(checks)}/{len(checks)} checks passed).")
    print(f"Generated LaTeX/CSV verification artifacts written to: {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
