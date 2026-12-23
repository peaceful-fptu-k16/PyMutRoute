"""Train and LOFO-CV evaluate the P4.8 XGBoost Predictive Router offline."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pymutroute.router.predictive import (
    AST_FEATURE_NAMES,
    JsonTreeEnsemble,
    _sigmoid,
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
    full_method: str = "full",
    slm_method: str | None = "slm_only",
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

    use_paired_slm = slm_method is not None and (results_root / slm_method).is_dir()

    for seed in seeds:
        full_cp = _load_checkpoint_index(results_root, full_method, seed)
        if use_paired_slm:
            assert slm_method is not None
            slm_cp = _load_checkpoint_index(results_root, slm_method, seed)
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
                        "phase_a_fail": int(not slm_passed),
                        "slm_only_passed": int(slm_passed),
                        "full_slm_calls": full_slm_calls,
                        "full_llm_calls": full_llm_calls,
                        "fixed_t_escalate": fixed_proactive,
                        **cached_feats,
                    }
                )
        else:
            for key in sorted(full_cp.keys()):
                proj, mod, sym_name = key
                full_rec = full_cp[key]
                norm_mod = _norm_module(proj, mod)
                cached_feats = static_cache.get((proj, norm_mod, sym_name)) or static_cache.get(
                    (proj, norm_mod.rsplit(".", 1)[-1], sym_name)
                )
                if cached_feats is None:
                    continue

                reasons = str(full_rec.get("escalation_reasons", ""))
                pa_llm = float(full_rec.get("timing_phase_a_llm_s", 0.0) or 0.0)
                passed = bool(full_rec.get("passed", False))
                full_llm_calls = int(full_rec.get("llm_calls", 0) or 0)
                full_slm_calls = int(full_rec.get("slm_calls", 0) or 0)
                phase_a_fail = int(
                    ("fail_rounds_exceeded" in reasons)
                    or ("cross_file_complexity" in reasons)
                    or (pa_llm > 0.0)
                    or (not passed)
                )
                slm_passed = not bool(phase_a_fail)
                needs_llm = int(phase_a_fail or (full_llm_calls > 0))
                fixed_proactive = int(float(cached_feats["cross_file_complexity"]) >= 5.0)
                rows.append(
                    {
                        "project": proj,
                        "family": project_family(proj),
                        "seed": seed,
                        "module": mod,
                        "symbol": sym_name,
                        "needs_llm": needs_llm,
                        "phase_a_fail": phase_a_fail,
                        "slm_only_passed": int(slm_passed),
                        "full_slm_calls": full_slm_calls,
                        "full_llm_calls": full_llm_calls,
                        "fixed_t_escalate": fixed_proactive,
                        **cached_feats,
                    }
                )
    return rows


def _prob_to_logit(prob: float) -> float:
    clamped = min(max(prob, 1e-6), 1.0 - 1e-6)
    return math.log(clamped / (1.0 - clamped))


def fit_platt_scaling(
    margins: Sequence[float],
    labels: Sequence[int],
    *,
    max_iter: int = 50,
    l2: float = 1e-2,
) -> tuple[float, float]:
    """Fit 1D logistic calibration ``p = sigmoid(a * margin + b)`` via Newton-Raphson."""
    if not margins or len(margins) != len(labels):
        return 1.0, 0.0
    if len(set(labels)) < 2:
        return 1.0, 0.0

    a = 1.0
    b = 0.0
    for _ in range(max_iter):
        g_a = l2 * (a - 1.0)
        g_b = l2 * b
        h_aa = l2
        h_ab = 0.0
        h_bb = l2
        for m, y in zip(margins, labels, strict=True):
            p = _sigmoid(a * m + b)
            diff = p - float(y)
            w = max(p * (1.0 - p), 1e-8)
            g_a += diff * m
            g_b += diff
            h_aa += w * m * m
            h_ab += w * m
            h_bb += w
        det = h_aa * h_bb - h_ab * h_ab
        if abs(det) < 1e-12:
            break
        step_a = (h_bb * g_a - h_ab * g_b) / det
        step_b = (-h_ab * g_a + h_aa * g_b) / det
        a = min(max(a - step_a, 0.05), 20.0)
        b -= step_b
        if max(abs(step_a), abs(step_b)) < 1e-6:
            break
    return a, b


def sweep_trizone_pareto(
    probs: Sequence[float],
    rows: Sequence[Mapping[str, Any]],
    *,
    low_thresholds: Sequence[float] = (0.25, 0.35, 0.45),
    high_thresholds: Sequence[float] = (0.65, 0.75, 0.85, 0.90),
    slm_latency_s: float = 25.0,
    llm_cost_usd: float = 0.002,
) -> list[dict[str, float | int]]:
    """Simulate Tri-Zone routing over ``(tau_low, tau_high)`` pairs for Pareto trade-offs."""
    results: list[dict[str, float | int]] = []
    for tau_low in low_thresholds:
        for tau_high in high_thresholds:
            if tau_low >= tau_high:
                continue
            z1 = z2 = z3 = 0
            slm_calls_saved = 0
            extra_llm_calls = 0
            for prob, row in zip(probs, rows, strict=True):
                if prob < tau_low:
                    z1 += 1
                elif prob < tau_high:
                    z2 += 1
                else:
                    z3 += 1
                    slm_calls_saved += min(2, int(row.get("full_slm_calls", 0) or 0))
                    if int(row.get("slm_only_passed", 0) or 0) == 1:
                        extra_llm_calls += 1
            results.append(
                {
                    "tau_low": round(float(tau_low), 4),
                    "tau_high": round(float(tau_high), 4),
                    "zone1_count": z1,
                    "zone2_count": z2,
                    "zone3_count": z3,
                    "slm_calls_saved": slm_calls_saved,
                    "extra_llm_calls": extra_llm_calls,
                    "est_time_saved_s": round(slm_calls_saved * slm_latency_s, 2),
                    "est_extra_cost_usd": round(extra_llm_calls * llm_cost_usd, 6),
                }
            )
    return results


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


def booster_to_json_ensemble(
    clf: Any,
    feature_names: Sequence[str],
    *,
    calibration_a: float = 1.0,
    calibration_b: float = 0.0,
) -> JsonTreeEnsemble:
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
        calibration_a=calibration_a,
        calibration_b=calibration_b,
    )


def _resolve_scale_pos_weight(labels: Sequence[int], raw_setting: str) -> float:
    setting = raw_setting.strip().lower()
    if setting == "auto":
        pos = sum(1 for y in labels if y == 1)
        neg = len(labels) - pos
        return float(neg / pos) if pos > 0 else 1.0
    if setting in {"none", ""}:
        return 1.0
    return float(setting)


def train_and_evaluate(
    *,
    dataset_root: Path = Path("third_party/ProjectTest/dataset/Python"),
    results_root: Path = Path("results/p4_1"),
    seeds: Sequence[int] = (42,),
    out_model: Path = Path("results/models/predictive_router_seed42.json"),
    out_csv: Path = Path("results/summary/rq_predictive_router_seed42.csv"),
    features_out: Path = Path("results/models/symbol_features_seed42.json"),
    target: str = "phase_a_fail",
    scale_pos_weight: str = "auto",
    calibrate: bool = False,
    pareto_out: Path | None = None,
    full_method: str = "full",
    slm_method: str | None = "slm_only",
    out_lofo_dir: Path | None = None,
) -> tuple[Path, Path]:
    """Run Leave-One-Project-Family-Out CV and export portable JSON XGBoost model."""
    from sklearn.metrics import (  # type: ignore[import-untyped]
        average_precision_score,
        f1_score,
        roc_auc_score,
    )
    from xgboost import XGBClassifier

    if target not in {"phase_a_fail", "needs_llm"}:
        raise ValueError(f"Unsupported target '{target}'; expected phase_a_fail or needs_llm.")

    dataset = build_symbol_dataset(
        dataset_root=dataset_root,
        results_root=results_root,
        seeds=seeds,
        full_method=full_method,
        slm_method=slm_method,
    )
    if not dataset:
        raise RuntimeError("No matched checkpoint records found to train PredictiveRouter.")

    x_all = [[float(row[col]) for col in FEATURE_COLUMNS] for row in dataset]
    y_all = [int(row[target]) for row in dataset]
    families = [str(row["family"]) for row in dataset]
    unique_families = sorted(set(families))

    def _make_clf(y_train: Sequence[int]) -> XGBClassifier:
        spw = _resolve_scale_pos_weight(y_train, scale_pos_weight)
        return XGBClassifier(
            n_estimators=40,
            max_depth=3,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            min_child_weight=3,
            reg_lambda=2.0,
            scale_pos_weight=spw,
            eval_metric="logloss",
            random_state=42,
        )

    oof_raw_probs: list[float] = [0.0] * len(dataset)
    oof_probs: list[float] = [0.0] * len(dataset)
    fold_rows: list[dict[str, str | int | float]] = []

    for held_out in unique_families:
        train_idx = [i for i, fam in enumerate(families) if fam != held_out]
        test_idx = [i for i, fam in enumerate(families) if fam == held_out]
        x_tr = [x_all[i] for i in train_idx]
        y_tr = [y_all[i] for i in train_idx]
        x_te = [x_all[i] for i in test_idx]
        y_te = [y_all[i] for i in test_idx]

        clf = _make_clf(y_tr)
        clf.fit(x_tr, y_tr)
        probs = clf.predict_proba(x_te)[:, 1]
        for local_i, global_i in enumerate(test_idx):
            oof_raw_probs[global_i] = float(probs[local_i])

        fold_a = 1.0
        fold_b = 0.0
        if calibrate:
            inner_families = sorted({families[i] for i in train_idx})
            if len(inner_families) >= 2:
                inner_oof_margins: list[float] = [0.0] * len(train_idx)
                for inner_held in inner_families:
                    in_tr = [i for i in train_idx if families[i] != inner_held]
                    in_te_local = [
                        li for li, i in enumerate(train_idx) if families[i] == inner_held
                    ]
                    in_te_global = [train_idx[li] for li in in_te_local]
                    in_clf = _make_clf([y_all[i] for i in in_tr])
                    in_clf.fit([x_all[i] for i in in_tr], [y_all[i] for i in in_tr])
                    in_probs = in_clf.predict_proba([x_all[i] for i in in_te_global])[:, 1]
                    for li, p in zip(in_te_local, in_probs, strict=True):
                        inner_oof_margins[li] = _prob_to_logit(float(p))
                fold_a, fold_b = fit_platt_scaling(inner_oof_margins, y_tr)
            cal_probs = [_sigmoid(fold_a * _prob_to_logit(float(p)) + fold_b) for p in probs]
        else:
            cal_probs = [float(p) for p in probs]

        for local_i, global_i in enumerate(test_idx):
            oof_probs[global_i] = cal_probs[local_i]

        if out_lofo_dir is not None:
            fold_ensemble = booster_to_json_ensemble(
                clf,
                FEATURE_COLUMNS,
                calibration_a=fold_a,
                calibration_b=fold_b,
            )
            fold_json_probs = [
                fold_ensemble.predict_proba(dict(zip(FEATURE_COLUMNS, row, strict=True)))
                for row in x_te
            ]
            fold_max_diff = max(
                abs(ep - jp) for ep, jp in zip(cal_probs, fold_json_probs, strict=True)
            )
            if fold_max_diff > 1e-4:
                raise RuntimeError(
                    f"LOFO JSON tree inference ({held_out}) diverged by {fold_max_diff:.6f}"
                )
            fold_ensemble.save_json_file(out_lofo_dir / f"predictive_router_lofo_{held_out}.json")

        preds_05 = [1 if p >= 0.5 else 0 for p in cal_probs]
        acc = sum(int(p == y) for p, y in zip(preds_05, y_te, strict=True)) / len(y_te)
        auc = float(roc_auc_score(y_te, cal_probs)) if len(set(y_te)) > 1 else float("nan")
        f1 = float(f1_score(y_te, preds_05, zero_division=0))
        fixed_acc = sum(int(dataset[i]["fixed_t_escalate"] == y_all[i]) for i in test_idx) / len(
            test_idx
        )
        fold_rows.append(
            {
                "scope": f"lofo_family:{held_out}",
                "n_samples": len(test_idx),
                "pos_rate": f"{sum(y_te) / len(y_te):.4f}",
                "threshold": "0.50",
                "roc_auc": f"{auc:.4f}" if not math.isnan(auc) else "nan",
                "pr_auc": (
                    f"{average_precision_score(y_te, cal_probs):.4f}"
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

    cal_a = 1.0
    cal_b = 0.0
    if calibrate:
        oof_margins = [_prob_to_logit(p) for p in oof_raw_probs]
        cal_a, cal_b = fit_platt_scaling(oof_margins, y_all)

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

    if pareto_out is not None:
        pareto_rows = sweep_trizone_pareto(
            oof_probs,
            dataset,
            low_thresholds=(0.25, 0.35, 0.50, 0.65, 0.75, 0.80, 0.85),
            high_thresholds=(0.65, 0.75, 0.80, 0.85, 0.90, 0.92, 0.95),
        )
        pareto_out.parent.mkdir(parents=True, exist_ok=True)
        pareto_fields = [
            "tau_low",
            "tau_high",
            "zone1_count",
            "zone2_count",
            "zone3_count",
            "slm_calls_saved",
            "extra_llm_calls",
            "est_time_saved_s",
            "est_extra_cost_usd",
        ]
        with pareto_out.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=pareto_fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(pareto_rows)

    # Fit full model on all observations and verify pure-Python JSON parity
    full_clf = _make_clf(y_all)
    full_clf.fit(x_all, y_all)
    ensemble = booster_to_json_ensemble(
        full_clf,
        FEATURE_COLUMNS,
        calibration_a=cal_a,
        calibration_b=cal_b,
    )
    xgb_full_probs = full_clf.predict_proba(x_all)[:, 1]
    expected_full_probs = [
        _sigmoid(cal_a * _prob_to_logit(float(xp)) + cal_b) if calibrate else float(xp)
        for xp in xgb_full_probs
    ]
    json_full_probs = [
        ensemble.predict_proba(dict(zip(FEATURE_COLUMNS, row, strict=True))) for row in x_all
    ]
    max_diff = max(
        abs(ep - jp) for ep, jp in zip(expected_full_probs, json_full_probs, strict=True)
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
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_out_rows)

    return out_model, out_csv


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for P4.8 / v2 predictive router training and LOFO CV."""
    parser = argparse.ArgumentParser(description="Train Predictive Router (XGBoost LOFO CV).")
    parser.add_argument(
        "--dataset-root",
        type=Path,
        default=Path("third_party/ProjectTest/dataset/Python"),
    )
    parser.add_argument("--results-root", type=Path, default=Path("results/p4_1"))
    parser.add_argument("--full-method", type=str, default="full")
    parser.add_argument("--slm-method", type=str, default="slm_only")
    parser.add_argument("--seeds", type=int, nargs="+", default=[42])
    parser.add_argument(
        "--target",
        choices=["phase_a_fail", "needs_llm"],
        default="phase_a_fail",
    )
    parser.add_argument("--scale-pos-weight", type=str, default="auto")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--pareto-out", type=Path, default=None)
    parser.add_argument("--out-lofo-dir", type=Path, default=None)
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
        target=args.target,
        scale_pos_weight=args.scale_pos_weight,
        calibrate=args.calibrate,
        pareto_out=args.pareto_out,
        full_method=args.full_method,
        slm_method=args.slm_method,
        out_lofo_dir=args.out_lofo_dir,
    )
    print(f"Saved model -> {out_model} and LOFO CV summary -> {out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
