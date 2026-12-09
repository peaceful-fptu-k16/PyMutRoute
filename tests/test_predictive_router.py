"""Unit tests for P4.8 Predictive Router and static AST feature extractor."""

from __future__ import annotations

from pathlib import Path

import pytest

from pymutroute.config import BudgetConfig, RoutingConfig
from pymutroute.router import (
    TRIGGER_BUDGET_CAP_DOWNGRADE,
    TRIGGER_DEFAULT_SLM,
    TRIGGER_PREDICTIVE_ESCALATE,
    JsonTreeEnsemble,
    PredictiveRouterPolicy,
    build_router,
    extract_ast_features,
)
from pymutroute.types import ErrorKind, Symbol, TaskState, Tier


def _dummy_symbol() -> Symbol:
    return Symbol(
        name="calc",
        qualname="pkg.mod.calc",
        module="pkg.mod",
        file_path=Path("pkg/mod.py"),
        lineno=1,
        end_lineno=15,
        kind="function",
    )


def test_extract_ast_features_counts_branches_loops_and_handlers() -> None:
    src = """
@cached
def calc(a, b, *args, **kwargs):
    total = 0
    for item in args:
        if item > 0 and b > 0:
            total += item
    try:
        return total / b
    except ZeroDivisionError:
        return 0
"""
    feats = extract_ast_features(src, kind="function")
    assert feats["symbol_loc"] == 10.0
    assert feats["cyclomatic_complexity"] == 5.0  # 1 + for + if + boolop_extra + except
    assert feats["num_params"] == 4.0
    assert feats["has_decorators"] == 1.0
    assert feats["has_exception_handlers"] == 1.0
    assert feats["has_loops"] == 1.0
    assert feats["is_class"] == 0.0


def test_json_tree_ensemble_prediction_and_roundtrip(tmp_path: Path) -> None:
    # Single split: cross_file_complexity < 4 -> leaf -2.0 else leaf +2.0
    tree = {
        "nodeid": 0,
        "split": "cross_file_complexity",
        "split_condition": 4.0,
        "yes": 1,
        "no": 2,
        "missing": 2,
        "children": [
            {"nodeid": 1, "leaf": -2.0},
            {"nodeid": 2, "leaf": 2.0},
        ],
    }
    model = JsonTreeEnsemble(
        feature_names=("cross_file_complexity",),
        base_margin=0.0,
        trees=(tree,),
    )
    saved = model.save_json_file(tmp_path / "router.json")
    loaded = JsonTreeEnsemble.from_json_file(saved)

    low_prob = loaded.predict_proba({"cross_file_complexity": 2.0})
    high_prob = loaded.predict_proba({"cross_file_complexity": 7.0})
    assert low_prob < 0.2
    assert high_prob > 0.8


def test_predictive_policy_routing_budget_guard_and_build_router(tmp_path: Path) -> None:
    tree = {
        "nodeid": 0,
        "split": "cross_file_complexity",
        "split_condition": 4.0,
        "yes": 1,
        "no": 2,
        "missing": 1,
        "children": [
            {"nodeid": 1, "leaf": -2.0},
            {"nodeid": 2, "leaf": 2.0},
        ],
    }
    model_path = tmp_path / "model.json"
    JsonTreeEnsemble(
        feature_names=("cross_file_complexity",),
        base_margin=0.0,
        trees=(tree,),
    ).save_json_file(model_path)

    cfg = RoutingConfig(
        mode="predictive",
        predictive_model_path=model_path,
        predictive_threshold=0.5,
    )
    policy = build_router(cfg, BudgetConfig(max_cost_usd=0.10))
    assert isinstance(policy, PredictiveRouterPolicy)

    sym = _dummy_symbol()
    low_state = TaskState(
        task_id="t1",
        target=sym,
        cross_file_complexity=1,
        last_error_kind=ErrorKind.NONE,
    )
    low_dec = policy.decide(low_state)
    assert low_dec.tier == Tier.SLM
    assert low_dec.escalated is False
    assert low_dec.trigger == TRIGGER_DEFAULT_SLM

    high_state = TaskState(
        task_id="t2",
        target=sym,
        cross_file_complexity=6,
        total_cost_usd=0.02,
    )
    high_dec = policy.decide(high_state)
    assert high_dec.tier == Tier.LLM
    assert high_dec.escalated is True
    assert high_dec.trigger == TRIGGER_PREDICTIVE_ESCALATE

    capped_state = TaskState(
        task_id="t3",
        target=sym,
        cross_file_complexity=6,
        total_cost_usd=0.10,
    )
    capped_dec = policy.decide(capped_state)
    assert capped_dec.tier == Tier.SLM
    assert capped_dec.escalated is False
    assert capped_dec.trigger == TRIGGER_BUDGET_CAP_DOWNGRADE

    # Fallback when no model path provided
    fallback_policy = build_router(RoutingConfig(mode="predictive", max_fail_rounds=2))
    assert fallback_policy.decide(
        TaskState(task_id="t4", target=sym, consecutive_failures=2)
    ).escalated

    with pytest.raises(ValueError, match="threshold"):
        PredictiveRouterPolicy(threshold=1.5)


def test_xgboost_booster_export_parity() -> None:
    """Exported JsonTreeEnsemble should match XGBClassifier probabilities exactly."""
    xgb = pytest.importorskip("xgboost")
    from experiments.scripts.train_predictive_router import booster_to_json_ensemble

    x = [[float(i), float(i % 3)] for i in range(1, 21)]
    y = [0 if i <= 3 else 1 for i in range(1, 21)]  # imbalanced -> non-0.5 base_score
    clf = xgb.XGBClassifier(n_estimators=5, max_depth=2, learning_rate=0.2, random_state=42)
    clf.fit(x, y)

    ensemble = booster_to_json_ensemble(clf, ("alpha", "beta"))
    xgb_probs = clf.predict_proba(x)[:, 1]
    for row, expected in zip(x, xgb_probs, strict=True):
        got = ensemble.predict_proba({"alpha": row[0], "beta": row[1]})
        assert abs(got - float(expected)) < 1e-4


def test_predictive_policy_onthefly_ast_and_fallback_escalation(tmp_path: Path) -> None:
    """PredictiveRouterPolicy extracts AST features from disk and falls back on failures."""
    src_file = tmp_path / "mod.py"
    src_file.write_text(
        "@dec\n"
        "def hard(a, b, c):\n"
        "    for i in range(a):\n"
        "        if i > b:\n"
        "            return c\n"
        "    return 0\n",
        encoding="utf-8",
    )
    # Tree splits on cyclomatic_complexity >= 3 -> +2.0 else -2.0
    tree = {
        "nodeid": 0,
        "split": "cyclomatic_complexity",
        "split_condition": 3.0,
        "yes": 1,
        "no": 2,
        "missing": 1,
        "children": [
            {"nodeid": 1, "leaf": -2.0},
            {"nodeid": 2, "leaf": 2.0},
        ],
    }
    model = JsonTreeEnsemble(
        feature_names=("cyclomatic_complexity",),
        base_margin=0.0,
        trees=(tree,),
    )
    sym = Symbol(
        name="hard",
        qualname="pkg.mod.hard",
        module="pkg.mod",
        file_path=src_file,
        lineno=1,
        end_lineno=6,
        kind="function",
    )
    policy = PredictiveRouterPolicy(model=model, threshold=0.5)
    # Round 0 triggers predictive escalation via on-the-fly AST features (CC=3)
    dec = policy.decide(TaskState(task_id="t_ast", target=sym, round_index=0))
    assert dec.escalated is True
    assert dec.trigger == TRIGGER_PREDICTIVE_ESCALATE

    # Simple symbol stays Tier 1 on Round 0, then escalates via CascadedPolicy at k=2 failures
    simple_file = tmp_path / "simple.py"
    simple_file.write_text("def id_fn(x):\n    return x\n", encoding="utf-8")
    simple_sym = Symbol(
        name="id_fn",
        qualname="pkg.simple.id_fn",
        module="pkg.simple",
        file_path=simple_file,
        lineno=1,
        end_lineno=2,
        kind="function",
    )
    dec_r0 = policy.decide(TaskState(task_id="t_s0", target=simple_sym, consecutive_failures=0))
    assert dec_r0.escalated is False
    assert dec_r0.trigger == TRIGGER_DEFAULT_SLM

    dec_fail = policy.decide(TaskState(task_id="t_s2", target=simple_sym, consecutive_failures=2))
    assert dec_fail.escalated is True
    assert dec_fail.tier == Tier.LLM
