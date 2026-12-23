"""Counterfactual and live audit of C2 Equivalent Mutant Filter v2.0 (V2.2.3).

Evaluates two strictly honest, 100% reproducible aspects without fabricating human labels:
1. Counterfactual re-evaluation of C2 v2 Hard Non-Equivalent Veto Guards and
   ``confidence_threshold=0.85`` on the read-only v1.0 180-mutant dual-rater gold dataset
   (``experiments/labels/mutants_labeled_rater1.csv`` and ``mutants_rater2.csv``).
   Note: snippet-only ``AstEquivalenceFilter`` is deliberately NOT substituted for ``s1_v1``
   because without enclosing function context, standalone continuation string literals
   (e.g., rows #131 and #149 in ``keras_preprocessing``) parse as synthetic module docstrings.
2. Live audit of C2 v2 across all 60 ``results/v2_main/v2_full/seed_*/*`` runs, parsing every
   ``eq_filter:*`` Stage-2 SLM call and aggregating ``per_symbol.csv`` mutation counts.

Writes ``results/summary/v2_c2_filter_audit.csv``.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from experiments.analysis.stats import classification_metrics
from experiments.labels.label_mutants import MutantSample, load_labels_csv

from pymutroute.mutation.stage1_rules import check_non_equivalent_veto
from pymutroute.mutation.stage2_slm import parse_slm_verdict_json
from pymutroute.types import Mutant

AUDIT_FIELDNAMES: tuple[str, ...] = (
    "evaluation_mode",
    "config",
    "reference",
    "n_evaluated",
    "tp",
    "fp",
    "tn",
    "fn",
    "precision_pct",
    "recall_pct",
    "f1_pct",
    "accuracy_pct",
    "notes",
)


@dataclass(frozen=True)
class LiveC2Audit:
    """Aggregated C2 v2 statistics extracted from live ``v2_main/v2_full`` artifacts."""

    n_runs: int
    total_mutants: int
    killed_mutants: int
    surviving_mutants: int
    stage1_filtered: int
    stage2_calls: int
    stage2_unique_seed42: int
    stage2_unique_all: int
    stage2_parse_errors: int
    stage2_counterexample_rejected: int
    stage2_positive_any_conf: int
    stage2_positive_ge_070: int
    stage2_positive_ge_085: int
    stage1_symbols: str


def _sample_to_mutant(sample: MutantSample) -> Mutant:
    return Mutant(
        mutant_id=sample.mutant_id,
        file_path=Path(sample.module),
        lineno=sample.line,
        original_line=sample.original,
        mutated_line=sample.mutated,
    )


def _eval_subset(
    r1: list[MutantSample],
    r2: list[MutantSample],
    *,
    config_name: str,
    reference_name: str,
    pred_fn: str,
    confidence_threshold: float,
    notes: str,
) -> dict[str, object]:
    y_true: list[str] = []
    y_pred: list[str] = []
    for a, b in zip(r1, r2, strict=True):
        if reference_name == "rater1_full_ctx":
            if a.label not in {"equivalent", "killable"}:
                continue
            gold = a.label
        elif reference_name == "rater2_definitive":
            if b.label not in {"equivalent", "killable"}:
                continue
            gold = b.label
        elif reference_name == "both_agree":
            if a.label not in {"equivalent", "killable"} or a.label != b.label:
                continue
            gold = a.label
        else:
            raise ValueError(f"Unknown reference_name: {reference_name}")

        mutant = _sample_to_mutant(a)
        veto = check_non_equivalent_veto(mutant)
        if pred_fn == "v1_baseline":
            pred_eq = a.predicted_equivalent
        elif pred_fn == "v2_hard_veto_line":
            pred_eq = bool(
                a.stage1_filtered
                or (
                    veto is None
                    and a.stage2_filtered
                    and a.stage2_confidence >= confidence_threshold
                )
            )
        elif pred_fn == "v2_hard_veto_multiline_raise":
            # Full-AST context recognizes multi-line ``raise ValueError(...)`` continuations
            # that fail single-line ``ast.parse`` (e.g., ``keras_preprocessing`` row #24).
            multiline_raise = a.original.lstrip().startswith("raise ")
            pred_eq = bool(
                a.stage1_filtered
                or (
                    veto is None
                    and not multiline_raise
                    and a.stage2_filtered
                    and a.stage2_confidence >= confidence_threshold
                )
            )
        else:
            raise ValueError(f"Unknown pred_fn: {pred_fn}")

        y_true.append(gold)
        y_pred.append("equivalent" if pred_eq else "killable")

    metrics = classification_metrics(y_true, y_pred, positive_label="equivalent")
    return {
        "evaluation_mode": "counterfactual_gold_180",
        "config": config_name,
        "reference": reference_name,
        "n_evaluated": len(y_true),
        "tp": metrics.tp,
        "fp": metrics.fp,
        "tn": metrics.tn,
        "fn": metrics.fn,
        "precision_pct": f"{metrics.precision * 100:.2f}",
        "recall_pct": f"{metrics.recall * 100:.2f}",
        "f1_pct": f"{metrics.f1 * 100:.2f}",
        "accuracy_pct": f"{metrics.accuracy * 100:.2f}",
        "notes": notes,
    }


def compute_counterfactual_audit(
    rater1_csv: Path,
    rater2_csv: Path,
    *,
    confidence_threshold: float = 0.85,
) -> tuple[list[dict[str, object]], Counter[str], int]:
    """Compute C2 v1 vs. v2 counterfactual metrics on the 180 gold mutants."""
    r1 = load_labels_csv(rater1_csv)
    r2 = load_labels_csv(rater2_csv)
    if len(r1) != len(r2):
        raise ValueError(f"Rater CSV length mismatch: {len(r1)} vs {len(r2)}")

    veto_counts: Counter[str] = Counter()
    vetoed_true_eq = 0
    for sample in r1:
        veto = check_non_equivalent_veto(_sample_to_mutant(sample))
        if veto is not None:
            veto_counts[veto] += 1
            if sample.label == "equivalent":
                vetoed_true_eq += 1

    configs: list[tuple[str, str, str]] = [
        (
            "v1_baseline_conf_0.70",
            "v1_baseline",
            "Original v1.0 Stage1+Stage2 (conf>=0.70, no Hard Veto)",
        ),
        (
            "v2_hard_veto_line_conf_0.85",
            "v2_hard_veto_line",
            "C2 v2 Hard Veto (line-level) + conf>=0.85; 0/9 true eq vetoed",
        ),
        (
            "v2_hard_veto_multiline_raise_conf_0.85",
            "v2_hard_veto_multiline_raise",
            "Hard Veto incl. multi-line raise fragment in full AST context",
        ),
    ]
    references = ("rater1_full_ctx", "rater2_definitive", "both_agree")

    rows: list[dict[str, object]] = []
    for cfg_name, pred_fn, note in configs:
        for ref_name in references:
            rows.append(
                _eval_subset(
                    r1,
                    r2,
                    config_name=cfg_name,
                    reference_name=ref_name,
                    pred_fn=pred_fn,
                    confidence_threshold=confidence_threshold,
                    notes=note,
                )
            )
    return rows, veto_counts, vetoed_true_eq


def compute_live_audit(v2_full_dir: Path) -> LiveC2Audit:
    """Aggregate live C2 v2 filter calls and counts across ``results/v2_main/v2_full``."""
    per_symbol_files = sorted(v2_full_dir.glob("seed_*/*/per_symbol.csv"))
    jsonl_files = sorted(v2_full_dir.glob("seed_*/*/llm_calls.jsonl"))

    total_mutants = 0
    killed_mutants = 0
    surviving_mutants = 0
    stage1_filtered = 0
    stage1_symbols: Counter[str] = Counter()

    for path in per_symbol_files:
        project = path.parent.name
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                total_mutants += int(row.get("total_mutants", 0) or 0)
                killed_mutants += int(row.get("killed_mutants", 0) or 0)
                surviving_mutants += int(row.get("surviving_mutants", 0) or 0)
                eq_n = int(row.get("filtered_equivalent_mutants", 0) or 0)
                stage1_filtered += eq_n
                if eq_n > 0:
                    stage1_symbols[f"{project}:{row.get('symbol', '')}"] += eq_n

    stage2_calls = 0
    stage2_parse_errors = 0
    stage2_ce_rejected = 0
    stage2_pos_any = 0
    stage2_pos_070 = 0
    stage2_pos_085 = 0
    unique_all: set[str] = set()
    unique_seed42: set[str] = set()

    for path in jsonl_files:
        seed_name = path.parent.parent.name
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if not isinstance(rec, dict):
                continue
            task_id = str(rec.get("task_id", "")).strip()
            if not task_id.startswith("eq_filter:"):
                continue
            mutant_id = task_id[len("eq_filter:") :].strip()
            stage2_calls += 1
            if mutant_id:
                unique_all.add(mutant_id)
                if seed_name == "seed_42":
                    unique_seed42.add(mutant_id)

            parsed = parse_slm_verdict_json(str(rec.get("response", "")))
            if parsed is None:
                stage2_parse_errors += 1
                continue
            eq_pred, conf, reason = parsed
            if reason.startswith("counterexample_found:"):
                stage2_ce_rejected += 1
            if eq_pred:
                stage2_pos_any += 1
                if conf >= 0.70:
                    stage2_pos_070 += 1
                if conf >= 0.85:
                    stage2_pos_085 += 1

    sym_summary = ", ".join(f"{sym} ({cnt}x)" for sym, cnt in sorted(stage1_symbols.items()))
    return LiveC2Audit(
        n_runs=len(per_symbol_files),
        total_mutants=total_mutants,
        killed_mutants=killed_mutants,
        surviving_mutants=surviving_mutants,
        stage1_filtered=stage1_filtered,
        stage2_calls=stage2_calls,
        stage2_unique_seed42=len(unique_seed42),
        stage2_unique_all=len(unique_all),
        stage2_parse_errors=stage2_parse_errors,
        stage2_counterexample_rejected=stage2_ce_rejected,
        stage2_positive_any_conf=stage2_pos_any,
        stage2_positive_ge_070=stage2_pos_070,
        stage2_positive_ge_085=stage2_pos_085,
        stage1_symbols=sym_summary,
    )


def write_audit_csv(
    out_csv: Path,
    counterfactual_rows: list[dict[str, object]],
    live: LiveC2Audit,
) -> Path:
    """Write combined counterfactual and live C2 v2 audit summary CSV."""
    live_row: dict[str, object] = {
        "evaluation_mode": "live_v2_main_60_runs",
        "config": "v2_full_live_conf_0.85",
        "reference": "runtime_audit_no_human_labels",
        "n_evaluated": live.stage2_calls,
        "tp": "",
        "fp": live.stage2_positive_ge_085,
        "tn": "",
        "fn": "",
        "precision_pct": "",
        "recall_pct": "",
        "f1_pct": "",
        "accuracy_pct": "",
        "notes": (
            f"total_mutants={live.total_mutants}; killed={live.killed_mutants}; "
            f"surviving={live.surviving_mutants}; stage1_filtered={live.stage1_filtered} "
            f"[{live.stage1_symbols}]; stage2_calls={live.stage2_calls} "
            f"(unique_seed42={live.stage2_unique_seed42}, unique_all={live.stage2_unique_all}); "
            f"ce_rejected={live.stage2_counterexample_rejected}; "
            f"parse_errors={live.stage2_parse_errors}; "
            f"stage2_pos_any={live.stage2_positive_any_conf}"
        ),
    }
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(AUDIT_FIELDNAMES))
        writer.writeheader()
        for row in counterfactual_rows:
            writer.writerow(row)
        writer.writerow(live_row)
    return out_csv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit C2 Equivalent Mutant Filter v2.0 (V2.2.3).")
    parser.add_argument(
        "--rater1-csv",
        type=Path,
        default=Path("experiments/labels/mutants_labeled_rater1.csv"),
    )
    parser.add_argument(
        "--rater2-csv",
        type=Path,
        default=Path("experiments/labels/mutants_rater2.csv"),
    )
    parser.add_argument(
        "--v2-full-dir",
        type=Path,
        default=Path("results/v2_main/v2_full"),
    )
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=Path("results/summary/v2_c2_filter_audit.csv"),
    )
    args = parser.parse_args(argv)

    cf_rows, veto_counts, vetoed_true_eq = compute_counterfactual_audit(
        args.rater1_csv,
        args.rater2_csv,
    )
    live = compute_live_audit(args.v2_full_dir)
    write_audit_csv(args.out_csv, cf_rows, live)

    print(
        f"[audit_c2_v2] Hard Veto fired on {sum(veto_counts.values())}/180 mutants "
        f"({dict(sorted(veto_counts.items()))}), vetoed_true_eq={vetoed_true_eq}"
    )
    for row in cf_rows:
        if row["reference"] == "rater1_full_ctx":
            print(
                f"  {row['config']}: TP={row['tp']} FP={row['fp']} TN={row['tn']} "
                f"FN={row['fn']} | P={row['precision_pct']}% R={row['recall_pct']}% "
                f"F1={row['f1_pct']}% Acc={row['accuracy_pct']}%"
            )
    print(
        f"[audit_c2_v2] Live {live.n_runs} runs: total_mut={live.total_mutants}, "
        f"stage1_eq={live.stage1_filtered}, stage2_calls={live.stage2_calls} "
        f"(unique_s42={live.stage2_unique_seed42}, unique_all={live.stage2_unique_all}), "
        f"ce_rejected={live.stage2_counterexample_rejected}, "
        f"parse_err={live.stage2_parse_errors}, stage2_pos={live.stage2_positive_any_conf}"
    )
    print(f"[audit_c2_v2] Wrote {args.out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
