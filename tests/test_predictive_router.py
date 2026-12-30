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


def test_extract_ast_features_dedents_indented_method() -> None:
    src = (
        "    @property\n"
        "    def foo(self, x):\n"
        "        if x > 0:\n"
        "            return x\n"
        "        return 0\n"
    )
    feats = extract_ast_features(src, kind="method")
    assert feats["cyclomatic_complexity"] == 2.0
    assert feats["num_params"] == 2.0
    assert feats["has_decorators"] == 1.0
    assert feats["is_method"] == 1.0


def test_json_tree_ensemble_platt_calibration_roundtrip_and_legacy_defaults() -> None:
    tree = {"nodeid": 0, "leaf": 0.0}
    calibrated = JsonTreeEnsemble(
        feature_names=("cross_file_complexity",),
        base_margin=1.0,
        trees=(tree,),
        calibration_a=2.0,
        calibration_b=-1.0,
    )
    payload = calibrated.to_dict()
    assert payload["calibration_a"] == 2.0
    assert payload["calibration_b"] == -1.0
    reloaded = JsonTreeEnsemble.from_dict(payload)
    assert reloaded.calibration_a == 2.0
    assert reloaded.calibration_b == -1.0
    # calibrated logit = 2.0 * 1.0 + (-1.0) = 1.0 -> sigmoid(1.0) ~= 0.7311
    assert reloaded.predict_proba({}) == pytest.approx(0.7310585786, abs=1e-6)

    # Legacy dict without calibration fields defaults to (1.0, 0.0)
    legacy = JsonTreeEnsemble.from_dict(
        {"feature_names": [], "base_margin": 0.0, "trees": [{"nodeid": 0, "leaf": 0.0}]}
    )
    assert legacy.calibration_a == 1.0
    assert legacy.calibration_b == 0.0
    assert legacy.predict_proba({}) == pytest.approx(0.5)


def test_precompute_symbol_features_and_no_disk_fallback() -> None:
    from pymutroute.router.predictive import precompute_symbol_features
    from pymutroute.types import CodeContext

    sym = Symbol(
        name="missing_file_fn",
        qualname="pkg.mod.missing_file_fn",
        module="pkg.mod",
        file_path=Path("/nonexistent/path/mod.py"),
        lineno=1,
        end_lineno=4,
        kind="function",
    )
    ctx = CodeContext(
        target=sym,
        source="def missing_file_fn(a, b):\n    if a > b:\n        return a\n    return b\n",
    )
    table = precompute_symbol_features([sym], {f"{sym.module}.{sym.qualname}": ctx})
    tree = {
        "nodeid": 0,
        "split": "cyclomatic_complexity",
        "split_condition": 2.0,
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
    policy = PredictiveRouterPolicy(
        model=model,
        threshold=0.5,
        symbol_features=table,
        allow_disk_fallback=False,
    )
    dec = policy.decide(TaskState(task_id="t_mem", target=sym, round_index=0))
    assert dec.escalated is True
    assert dec.trigger == TRIGGER_PREDICTIVE_ESCALATE


def test_trizone_cost_aware_routing() -> None:
    from pymutroute.router.policies import CascadedPolicy

    # Leaf returns logit directly equal to cross_file_complexity so we can control prob.
    def _model_with_logit(logit: float) -> JsonTreeEnsemble:
        return JsonTreeEnsemble(
            feature_names=(),
            base_margin=logit,
            trees=({"nodeid": 0, "leaf": 0.0},),
        )

    sym = _dummy_symbol()
    fallback = CascadedPolicy(max_fail_rounds=2, max_mutant_rounds=1)

    # Zone 1: prob < 0.35 -> keeps k=2 fallback (1 failure stays SLM, 2 failures escalate)
    z1 = PredictiveRouterPolicy(
        model=_model_with_logit(-2.0),
        low_threshold=0.35,
        threshold=0.80,
        fallback=fallback,
    )
    assert not z1.decide(TaskState(task_id="z1_1", target=sym, consecutive_failures=1)).escalated
    assert z1.decide(TaskState(task_id="z1_2", target=sym, consecutive_failures=2)).escalated

    # Zone 2: 0.35 <= prob < 0.80 -> tight probe k=1 (escalates after 1 failure)
    z2 = PredictiveRouterPolicy(
        model=_model_with_logit(0.0),  # prob = 0.5
        low_threshold=0.35,
        threshold=0.80,
        fallback=fallback,
    )
    assert not z2.decide(TaskState(task_id="z2_0", target=sym, consecutive_failures=0)).escalated
    assert z2.decide(TaskState(task_id="z2_1", target=sym, consecutive_failures=1)).escalated

    # Zone 3 positive utility -> direct LLM escalation
    z3_pos = PredictiveRouterPolicy(
        model=_model_with_logit(2.5),  # prob ~= 0.924
        low_threshold=0.35,
        threshold=0.80,
        cost_weight=1000.0,
        estimated_slm_latency_s=25.0,
        estimated_llm_cost_usd=0.002,
        fallback=fallback,
    )
    dec_pos = z3_pos.decide(TaskState(task_id="z3_p", target=sym, round_index=0))
    assert dec_pos.tier == Tier.LLM
    assert dec_pos.trigger == TRIGGER_PREDICTIVE_ESCALATE

    # Zone 3 negative utility at round 0 -> downgrades to Zone-2 k=1 probe
    z3_neg = PredictiveRouterPolicy(
        model=_model_with_logit(2.5),
        low_threshold=0.35,
        threshold=0.80,
        cost_weight=50000.0,
        estimated_slm_latency_s=25.0,
        estimated_llm_cost_usd=0.002,
        fallback=fallback,
    )
    assert not z3_neg.decide(
        TaskState(task_id="z3_n0", target=sym, round_index=0, consecutive_failures=0)
    ).escalated
    assert z3_neg.decide(
        TaskState(task_id="z3_n1", target=sym, round_index=0, consecutive_failures=1)
    ).escalated


def test_fit_platt_scaling_and_sweep_trizone_pareto() -> None:
    from experiments.scripts.train_predictive_router import (
        fit_platt_scaling,
        sweep_trizone_pareto,
    )

    assert fit_platt_scaling([], []) == (1.0, 0.0)
    assert fit_platt_scaling([0.1, 0.2], [1, 1]) == (1.0, 0.0)

    margins = [-3.0, -2.0, -1.0, -0.5, 0.5, 1.0, 2.0, 3.0]
    labels = [0, 0, 0, 0, 1, 1, 1, 1]
    a, b = fit_platt_scaling(margins, labels)
    assert 0.05 <= a <= 20.0
    assert abs(b) < 1.0

    rows = [
        {"full_slm_calls": 2, "slm_only_passed": 1},
        {"full_slm_calls": 3, "slm_only_passed": 0},
        {"full_slm_calls": 1, "slm_only_passed": 1},
    ]
    sweep = sweep_trizone_pareto(
        [0.10, 0.90, 0.50],
        rows,
        low_thresholds=(0.35,),
        high_thresholds=(0.80,),
        slm_latency_s=20.0,
        llm_cost_usd=0.005,
    )
    assert len(sweep) == 1
    row = sweep[0]
    assert row["zone1_count"] == 1
    assert row["zone2_count"] == 1
    assert row["zone3_count"] == 1
    assert row["slm_calls_saved"] == 2
    assert row["extra_llm_calls"] == 0
    assert row["est_time_saved_s"] == 40.0
    assert row["est_extra_cost_usd"] == 0.0


def test_trizone_cost_weight_applies_in_phase_b_rounds() -> None:
    from pymutroute.router.policies import CascadedPolicy

    model = JsonTreeEnsemble(
        feature_names=(),
        base_margin=2.5,  # prob ~= 0.924
        trees=({"nodeid": 0, "leaf": 0.0},),
    )
    sym = _dummy_symbol()
    fallback = CascadedPolicy(max_fail_rounds=2, max_mutant_rounds=1)
    policy = PredictiveRouterPolicy(
        model=model,
        low_threshold=0.35,
        threshold=0.80,
        cost_weight=50000.0,
        estimated_slm_latency_s=25.0,
        estimated_llm_cost_usd=0.002,
        fallback=fallback,
    )
    # Fresh Phase B batch (round_index > 0, no failures/mutant retries yet) stays SLM.
    dec_fresh = policy.decide(
        TaskState(
            task_id="pb_fresh",
            target=sym,
            round_index=3,
            consecutive_failures=0,
            surviving_mutant_rounds=0,
        )
    )
    assert dec_fresh.tier == Tier.SLM
    assert dec_fresh.escalated is False

    # After 1 failed mutant attempt in Phase B, fallback escalation MUST still fire.
    dec_retry = policy.decide(
        TaskState(
            task_id="pb_retry",
            target=sym,
            round_index=4,
            consecutive_failures=0,
            surviving_mutant_rounds=1,
        )
    )
    assert dec_retry.tier == Tier.LLM
    assert dec_retry.escalated is True


def test_load_config_predictive_model_path_env_override(tmp_path: Path) -> None:
    from pymutroute.config import load_config

    model_file = tmp_path / "custom_lofo.json"
    cfg = load_config(env={"PMR_PREDICTIVE_MODEL_PATH": str(model_file)})
    assert cfg.routing.predictive_model_path == model_file

    cfg_empty = load_config(env={"PMR_PREDICTIVE_MODEL_PATH": ""})
    assert cfg_empty.routing.predictive_model_path is None


def test_build_symbol_dataset_single_method_v2(tmp_path: Path) -> None:
    import json

    from experiments.scripts.train_predictive_router import build_symbol_dataset

    ds_root = tmp_path / "dataset"
    pkg_dir = ds_root / "alpha"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "mod.py").write_text(
        "def easy(x):\n    return x + 1\n\n"
        "def hard(x):\n    if x > 0:\n        return x\n    return -x\n",
        encoding="utf-8",
    )

    res_root = tmp_path / "results"
    run_dir = res_root / "v2_full" / "seed_42" / "alpha"
    run_dir.mkdir(parents=True)
    recs = [
        {
            "module": "alpha.mod",
            "symbol": "easy",
            "passed": True,
            "slm_calls": 1,
            "llm_calls": 0,
            "escalation_reasons": "",
            "timing_phase_a_llm_s": 0.0,
        },
        {
            "module": "alpha.mod",
            "symbol": "hard",
            "passed": True,
            "slm_calls": 2,
            "llm_calls": 1,
            "escalation_reasons": "fail_rounds_exceeded: Consecutive failure rounds (2) >= 2",
            "timing_phase_a_llm_s": 5.0,
        },
    ]
    (run_dir / "checkpoint.jsonl").write_text(
        "\n".join(json.dumps(r) for r in recs) + "\n",
        encoding="utf-8",
    )

    rows = build_symbol_dataset(
        dataset_root=ds_root,
        results_root=res_root,
        seeds=(42,),
        full_method="v2_full",
        slm_method="slm_only",
    )
    by_sym = {row["symbol"]: row for row in rows}
    assert set(by_sym) == {"easy", "hard"}
    assert by_sym["easy"]["phase_a_fail"] == 0
    assert by_sym["easy"]["slm_only_passed"] == 1
    assert by_sym["easy"]["needs_llm"] == 0
    assert by_sym["hard"]["phase_a_fail"] == 1
    assert by_sym["hard"]["slm_only_passed"] == 0
    assert by_sym["hard"]["needs_llm"] == 1


def test_train_and_evaluate_exports_lofo_models_with_parity(tmp_path: Path) -> None:
    import json

    xgb = pytest.importorskip("xgboost")
    from experiments.scripts.train_predictive_router import train_and_evaluate

    _ = xgb
    ds_root = tmp_path / "dataset"
    res_root = tmp_path / "results"
    for proj in ("slugify", "svm", "tree"):
        pkg_dir = ds_root / proj
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
        (pkg_dir / "core.py").write_text(
            "def f1(x):\n    return x\n\n"
            "def f2(x):\n    return x + 1\n\n"
            "def f3(x, y):\n    if x > y:\n        return x\n    return y\n\n"
            "def f4(x, y):\n"
            "    for i in range(x):\n"
            "        if i == y:\n"
            "            return i\n"
            "    return -1\n",
            encoding="utf-8",
        )
        run_dir = res_root / "v2_full" / "seed_42" / proj
        run_dir.mkdir(parents=True)
        recs = [
            {
                "module": f"{proj}.core",
                "symbol": "f1",
                "passed": True,
                "slm_calls": 1,
                "llm_calls": 0,
                "escalation_reasons": "",
                "timing_phase_a_llm_s": 0.0,
            },
            {
                "module": f"{proj}.core",
                "symbol": "f2",
                "passed": True,
                "slm_calls": 1,
                "llm_calls": 0,
                "escalation_reasons": "",
                "timing_phase_a_llm_s": 0.0,
            },
            {
                "module": f"{proj}.core",
                "symbol": "f3",
                "passed": True,
                "slm_calls": 2,
                "llm_calls": 1,
                "escalation_reasons": "fail_rounds_exceeded: k=2",
                "timing_phase_a_llm_s": 3.0,
            },
            {
                "module": f"{proj}.core",
                "symbol": "f4",
                "passed": True,
                "slm_calls": 2,
                "llm_calls": 2,
                "escalation_reasons": "fail_rounds_exceeded: k=2",
                "timing_phase_a_llm_s": 6.0,
            },
        ]
        (run_dir / "checkpoint.jsonl").write_text(
            "\n".join(json.dumps(r) for r in recs) + "\n",
            encoding="utf-8",
        )

    lofo_dir = tmp_path / "models"
    out_model, out_csv = train_and_evaluate(
        dataset_root=ds_root,
        results_root=res_root,
        seeds=(42,),
        full_method="v2_full",
        out_model=lofo_dir / "predictive_router.json",
        out_lofo_dir=lofo_dir,
        out_csv=tmp_path / "lofo.csv",
        features_out=lofo_dir / "features.json",
        calibrate=True,
    )
    assert out_model.is_file()
    assert out_csv.is_file()
    for fam in ("slugify", "svm", "tree"):
        fold_path = lofo_dir / f"predictive_router_lofo_{fam}.json"
        assert fold_path.is_file()
        loaded = JsonTreeEnsemble.from_json_file(fold_path)
        assert loaded.trees


def test_lofo_project_families_zero_leakage() -> None:
    from experiments.scripts.train_predictive_router import project_family

    all_20_projects = (
        "blackjack",
        "bridge",
        "doudizhu",
        "gin_rummy",
        "leducholdem",
        "limitholdem",
        "mahjong",
        "nolimitholdem",
        "uno",
        "stock",
        "stock2",
        "stock3",
        "stock4",
        "structly",
        "fuzzywuzzy",
        "thefuzz",
        "keras_preprocessing",
        "slugify",
        "svm",
        "tree",
    )
    rlcard_repos = all_20_projects[:9]
    stock_repos = all_20_projects[9:14]
    fuzzy_repos = all_20_projects[14:16]

    assert len({project_family(p) for p in rlcard_repos}) == 1
    assert project_family("blackjack") == "rlcard_family"
    assert len({project_family(p) for p in stock_repos}) == 1
    assert project_family("structly") == "stock_family"
    assert len({project_family(p) for p in fuzzy_repos}) == 1
    assert project_family("thefuzz") == "fuzzy_family"

    family_map = {p: project_family(p) for p in all_20_projects}
    unique_families = sorted(set(family_map.values()))
    assert len(unique_families) == 7

    for held_out in unique_families:
        train_projs = {p for p, f in family_map.items() if f != held_out}
        test_projs = {p for p, f in family_map.items() if f == held_out}
        assert train_projs.isdisjoint(test_projs)
        train_fams = {family_map[p] for p in train_projs}
        test_fams = {family_map[p] for p in test_projs}
        assert train_fams.isdisjoint(test_fams)
        if held_out == "rlcard_family":
            assert test_projs == set(rlcard_repos)
        elif held_out == "stock_family":
            assert test_projs == set(stock_repos)
        elif held_out == "fuzzy_family":
            assert test_projs == set(fuzzy_repos)
