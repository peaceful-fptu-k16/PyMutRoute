"""Train and LOFO-CV evaluate the P4.8 XGBoost Predictive Router offline."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pymutroute.router.predictive import (
    AST_FEATURE_NAMES,
    JsonTreeEnsemble,
    extract_ast_features,
)
from pymutroute.slicer.ast_slicer import CallGraphSlicer

PROJECT_FAMILIES: dict[str, str] = {
    "blackjack": "rlcard_family",
    "bridge": "rlcard_family",
    "doudizhu": "rlcard_family",
    "gin_rummy": "rlcard_family",
    "leducholdem": "rlcard_family",
    "limitholdem": "rlcard_family",
    "mahjong": "rlcard_family",
    "nolimitholdem": "rlcard_family",
    "uno": "rlcard_family",
    "stock": "stock_family",
    "stock2": "stock_family",
    "stock3": "stock_family",
    "stock4": "stock_family",
    "structly": "stock_family",
    "fuzzywuzzy": "fuzzy_family",
    "thefuzz": "fuzzy_family",
}

FEATURE_COLUMNS: tuple[str, ...] = (*AST_FEATURE_NAMES, "cross_file_complexity")


def project_family(project: str) -> str:
    """Return canonical independent project family name for LOFO CV grouping."""
    return PROJECT_FAMILIES.get(project, project)


def _norm_module(proj: str, mod: str) -> str:
    """Normalize package-prefix differences between host slicing and container runs."""
    cur = mod.strip()
    prefix = f"{proj}."
    while cur.startswith(prefix):
        cur = cur[len(prefix) :]
    if cur in {"", "__init__", proj} or cur.endswith(".__init__"):
        base = cur[: -len(".__init__")] if cur.endswith(".__init__") else ""
        return "__pkg__" if base in {"", proj} else base
    return cur


def _load_checkpoint_index(
    results_root: Path,
    method: str,
    seed: int,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    index: dict[tuple[str, str, str], dict[str, Any]] = {}
    seed_dir = results_root / method / f"seed_{seed}"
    if not seed_dir.is_dir():
        return index
    for cp in sorted(seed_dir.glob("*/checkpoint.jsonl")):
        proj = cp.parent.name
        for line in cp.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            key = (proj, str(rec.get("module", "")), str(rec.get("symbol", "")))
            index[key] = rec
    return index


def build_symbol_dataset(
    *,
    dataset_root: Path = Path("third_party/ProjectTest/dataset/Python"),
    results_root: Path = Path("results/p4_1"),
    seeds: Sequence[int] = (42,),
) -> list[dict[str, Any]]:
    """Combine static AST/C1 features with ground-truth SLM/Full escalation outcomes."""
    rows: list[dict[str, Any]] = []
    if not dataset_root.is_dir():
        raise FileNotFoundError(f"Benchmark dataset root not found: {dataset_root}")

    static_cache: dict[tuple[str, str, str], dict[str, float]] = {}
    for proj_dir in sorted(p for p in dataset_root.iterdir() if p.is_dir()):
        proj = proj_dir.name
        slicer = CallGraphSlicer(proj_dir)
        for sym in slicer.discover_symbols(proj_dir):
            ctx = slicer.slice(sym, max_tokens=4096)
            feats = extract_ast_features(ctx.source, kind=sym.kind)
            feats["cross_file_complexity"] = float(ctx.cross_file_complexity)
            norm_mod = _norm_module(proj, sym.module)
            leaf_mod = norm_mod.rsplit(".", 1)[-1]
            static_cache[(proj, norm_mod, sym.name)] = feats
            static_cache.setdefault((proj, leaf_mod, sym.name), feats)
            static_cache.setdefault((proj, norm_mod, sym.qualname), feats)

    for seed in seeds:
        slm_cp = _load_checkpoint_index(results_root, "slm_only", seed)
        full_cp = _load_checkpoint_index(results_root, "full", seed)
        all_keys = sorted(set(slm_cp.keys()) | set(full_cp.keys()))
        for key in all_keys:
            proj, mod, sym_name = key
            slm_rec = slm_cp.get(key)
            full_rec = full_cp.get(key)
            if slm_rec is None or full_rec is None:
                continue
            norm_mod = _norm_module(proj, mod)
            cached_feats = static_cache.get((proj, norm_mod, sym_name)) or static_cache.get(
                (proj, norm_mod.rsplit(".", 1)[-1], sym_name)
            )
            if cached_feats is None:
                continue

            slm_passed = bool(slm_rec.get("passed", False))
            full_llm_calls = int(full_rec.get("llm_calls", 0) or 0)
            full_slm_calls = int(full_rec.get("slm_calls", 0) or 0)
            # y=1: SLM alone failed OR full cascaded pipeline required Tier-2 escalation
            needs_llm = int((not slm_passed) or (full_llm_calls > 0))
            fixed_proactive = int(float(cached_feats["cross_file_complexity"]) >= 5.0)
            rows.append(
                {
                    "project": proj,
                    "family": project_family(proj),
                    "seed": seed,
                    "module": mod,
                    "symbol": sym_name,
                    "needs_llm": needs_llm,
                    "slm_only_passed": int(slm_passed),
                    "full_slm_calls": full_slm_calls,
                    "full_llm_calls": full_llm_calls,
                    "fixed_t_escalate": fixed_proactive,
                    **cached_feats,
                }
            )
    return rows


def _extract_base_margin(booster: Any) -> float:
    config = json.loads(booster.save_config())
    raw_score = str(config["learner"]["learner_model_param"]["base_score"]).strip()
    if raw_score.startswith("[") and raw_score.endswith("]"):
        raw_score = raw_score[1:-1].strip()
    prob = float(raw_score)
    prob = min(max(prob, 1e-6), 1.0 - 1e-6)
    return math.log(prob / (1.0 - prob))


def _remap_tree_features(node: dict[str, Any], feature_names: Sequence[str]) -> dict[str, Any]:
    """Map default XGBoost ``f0``..``fN`` split names to human feature names."""
    out = dict(node)
    split = out.get("split")
    if isinstance(split, str) and split.startswith("f") and split[1:].isdigit():
        idx = int(split[1:])
        if 0 <= idx < len(feature_names):
            out["split"] = feature_names[idx]
    children = out.get("children")
    if isinstance(children, list):
        out["children"] = [_remap_tree_features(child, feature_names) for child in children]
    return out


def booster_to_json_ensemble(clf: Any, feature_names: Sequence[str]) -> JsonTreeEnsemble:
    """Export an ``xgboost.XGBClassifier`` binary model to ``JsonTreeEnsemble``."""
    booster = clf.get_booster()
    trees = tuple(
        _remap_tree_features(json.loads(tree_str), feature_names)
        for tree_str in booster.get_dump(dump_format="json")
    )
    base_margin = _extract_base_margin(booster)
    return JsonTreeEnsemble(
        feature_names=tuple(feature_names),
        base_margin=base_margin,
        trees=trees,
    )


def train_and_evaluate(
    *,
    dataset_root: Path = Path("third_party/ProjectTest/dataset/Python"),
    results_root: Path = Path("results/p4_1"),
    seeds: Sequence[int] = (42,),
    out_model: Path = Path("results/models/predictive_router_seed42.json"),
    out_csv: Path = Path("results/summary/rq_predictive_router_seed42.csv"),
    features_out: Path = Path("results/models/symbol_features_seed42.json"),
) -> tuple[Path, Path]:
    """Run Leave-One-Project-Family-Out CV and export portable JSON XGBoost model."""
    from sklearn.metrics import (  # type: ignore[import-untyped]
        average_precision_score,
        f1_score,
        roc_auc_score,
    )
    from xgboost import XGBClassifier

    dataset = build_symbol_dataset(
        dataset_root=dataset_root,
        results_root=results_root,
        seeds=seeds,
    )
    if not dataset:
        raise RuntimeError("No matched checkpoint records found to train PredictiveRouter.")

    x_all = [[float(row[col]) for col in FEATURE_COLUMNS] for row in dataset]
    y_all = [int(row["needs_llm"]) for row in dataset]
    families = [str(row["family"]) for row in dataset]
    unique_families = sorted(set(families))

    def _make_clf() -> XGBClassifier:
        return XGBClassifier(
            n_estimators=40,
            max_depth=3,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            min_child_weight=3,
            reg_lambda=2.0,
            eval_metric="logloss",
            random_state=42,
        )

    oof_probs: list[float] = [0.0] * len(dataset)
    fold_rows: list[dict[str, str | int | float]] = []

    for held_out in unique_families:
        train_idx = [i for i, fam in enumerate(families) if fam != held_out]
        test_idx = [i for i, fam in enumerate(families) if fam == held_out]
        x_tr = [x_all[i] for i in train_idx]
        y_tr = [y_all[i] for i in train_idx]
        x_te = [x_all[i] for i in test_idx]
        y_te = [y_all[i] for i in test_idx]

        clf = _make_clf()
        clf.fit(x_tr, y_tr)
        probs = clf.predict_proba(x_te)[:, 1]
        for local_i, global_i in enumerate(test_idx):
            oof_probs[global_i] = float(probs[local_i])

        preds_05 = [1 if p >= 0.5 else 0 for p in probs]
        acc = sum(int(p == y) for p, y in zip(preds_05, y_te, strict=True)) / len(y_te)
        auc = float(roc_auc_score(y_te, probs)) if len(set(y_te)) > 1 else float("nan")
        f1 = float(f1_score(y_te, preds_05, zero_division=0))
        fixed_acc = sum(
            int(dataset[i]["fixed_t_escalate"] == y_all[i]) for i in test_idx
        ) / len(test_idx)
        fold_rows.append(
            {
                "scope": f"lofo_family:{held_out}",
                "n_samples": len(test_idx),
                "pos_rate": f"{sum(y_te) / len(y_te):.4f}",
                "threshold": "0.50",
                "roc_auc": f"{auc:.4f}" if not math.isnan(auc) else "nan",
                "pr_auc": (
                    f"{average_precision_score(y_te, probs):.4f}"
                    if len(set(y_te)) > 1
                    else "nan"
                ),
                "accuracy": f"{acc:.4f}",
                "f1": f"{f1:.4f}",
                "fixed_t5_accuracy": f"{fixed_acc:.4f}",
                "slm_calls_avoided_by_round0_pred": sum(
                    min(2, int(dataset[i]["full_slm_calls"]))
                    for li, i in enumerate(test_idx)
                    if preds_05[li] == 1 and y_all[i] == 1
                ),
            }
        )

    # Overall LOFO-CV metrics across all symbols and threshold sweep
    overall_auc = float(roc_auc_score(y_all, oof_probs))
    overall_ap = float(average_precision_score(y_all, oof_probs))
    summary_rows: list[dict[str, str | int | float]] = []
    for thr in (0.30, 0.50, 0.65, 0.75, 0.85):
        preds = [1 if p >= thr else 0 for p in oof_probs]
        acc = sum(int(p == y) for p, y in zip(preds, y_all, strict=True)) / len(y_all)
        f1 = float(f1_score(y_all, preds, zero_division=0))
        fixed_acc = sum(
            int(dataset[i]["fixed_t_escalate"] == y_all[i]) for i in range(len(dataset))
        ) / len(dataset)
        avoided_slm_calls = sum(
            min(2, int(dataset[i]["full_slm_calls"]))
            for i, p in enumerate(preds)
            if p == 1 and y_all[i] == 1
        )
        summary_rows.append(
            {
                "scope": "overall_lofo_cv",
                "n_samples": len(dataset),
                "pos_rate": f"{sum(y_all) / len(y_all):.4f}",
                "threshold": f"{thr:.2f}",
                "roc_auc": f"{overall_auc:.4f}",
                "pr_auc": f"{overall_ap:.4f}",
                "accuracy": f"{acc:.4f}",
                "f1": f"{f1:.4f}",
                "fixed_t5_accuracy": f"{fixed_acc:.4f}",
                "slm_calls_avoided_by_round0_pred": avoided_slm_calls,
            }
        )

    # Fit full model on all observations and verify pure-Python JSON parity
    full_clf = _make_clf()
    full_clf.fit(x_all, y_all)
    ensemble = booster_to_json_ensemble(full_clf, FEATURE_COLUMNS)
    xgb_full_probs = full_clf.predict_proba(x_all)[:, 1]
    json_full_probs = [
        ensemble.predict_proba(dict(zip(FEATURE_COLUMNS, row, strict=True))) for row in x_all
    ]
    max_diff = max(
        abs(float(xp) - jp) for xp, jp in zip(xgb_full_probs, json_full_probs, strict=True)
    )
    if max_diff > 1e-4:
        raise RuntimeError(f"JSON tree inference diverged from XGBoost by {max_diff:.6f}")

    ensemble.save_json_file(out_model)

    feat_lookup: dict[str, dict[str, float]] = {}
    for row in dataset:
        feat_lookup[f"{row['module']}.{row['symbol']}"] = {
            col: float(row[col]) for col in AST_FEATURE_NAMES
        }
    features_out.parent.mkdir(parents=True, exist_ok=True)
    features_out.write_text(json.dumps(feat_lookup, indent=2), encoding="utf-8")

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    all_out_rows = summary_rows + fold_rows
    fieldnames = [
        "scope",
        "n_samples",
        "pos_rate",
        "threshold",
        "roc_auc",
        "pr_auc",
        "accuracy",
        "f1",
        "fixed_t5_accuracy",
        "slm_calls_avoided_by_round0_pred",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_out_rows)

    return out_model, out_csv


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for P4.8 predictive router training and LOFO CV."""
    parser = argparse.ArgumentParser(description="Train P4.8 Predictive Router (XGBoost LOFO CV).")
    parser.add_argument(
        "--dataset-root",
        type=Path,
        default=Path("third_party/ProjectTest/dataset/Python"),
    )
    parser.add_argument("--results-root", type=Path, default=Path("results/p4_1"))
    parser.add_argument("--seeds", type=int, nargs="+", default=[42])
    parser.add_argument(
        "--out-model",
        type=Path,
        default=Path("results/models/predictive_router_seed42.json"),
    )
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=Path("results/summary/rq_predictive_router_seed42.csv"),
    )
    parser.add_argument(
        "--features-out",
        type=Path,
        default=Path("results/models/symbol_features_seed42.json"),
    )
    args = parser.parse_args(argv)
    out_model, out_csv = train_and_evaluate(
        dataset_root=args.dataset_root,
        results_root=args.results_root,
        seeds=args.seeds,
        out_model=args.out_model,
        out_csv=args.out_csv,
        features_out=args.features_out,
    )
    print(f"Saved model -> {out_model} and LOFO CV summary -> {out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
