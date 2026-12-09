"""Unit tests for C3 execution-guided cascaded SLM->LLM routing policies."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pymutroute.config import BudgetConfig, RoutingConfig
from pymutroute.router import (
    TRIGGER_BUDGET_CAP_DOWNGRADE,
    TRIGGER_CROSS_FILE_COMPLEXITY,
    TRIGGER_DEFAULT_SLM,
    TRIGGER_FAIL_ROUNDS_EXCEEDED,
    TRIGGER_FORCED_LLM,
    TRIGGER_FORCED_SLM,
    TRIGGER_STUBBORN_MUTANT,
    CascadedPolicy,
    LlmOnlyPolicy,
    RoutingDecision,
    RoutingPolicy,
    SlmOnlyPolicy,
    build_router,
)
from pymutroute.types import Symbol, TaskState, Tier


def _make_state(
    *,
    consecutive_failures: int = 0,
    surviving_mutant_rounds: int = 0,
    cross_file_complexity: int = 0,
    total_cost_usd: float = 0.0,
) -> TaskState:
    target = Symbol(
        name="compute",
        qualname="pkg.mod.compute",
        module="pkg.mod",
        file_path=Path("pkg/mod.py"),
        lineno=10,
        end_lineno=25,
    )
    return TaskState(
        task_id="task-001",
        target=target,
        consecutive_failures=consecutive_failures,
        surviving_mutant_rounds=surviving_mutant_rounds,
        cross_file_complexity=cross_file_complexity,
        total_cost_usd=total_cost_usd,
    )


def test_policies_conform_to_routing_policy_protocol() -> None:
    assert isinstance(CascadedPolicy(), RoutingPolicy)
    assert isinstance(SlmOnlyPolicy(), RoutingPolicy)
    assert isinstance(LlmOnlyPolicy(), RoutingPolicy)


@pytest.mark.parametrize(
    (
        "fail_active",
        "mutant_active",
        "complexity_active",
        "expected_tier",
        "expected_escalated",
        "expected_trigger",
    ),
    [
        # (k, m, T) truth table — all 8 combinations with priority: k > m > T
        (False, False, False, Tier.SLM, False, TRIGGER_DEFAULT_SLM),
        (False, False, True, Tier.LLM, True, TRIGGER_CROSS_FILE_COMPLEXITY),
        (False, True, False, Tier.LLM, True, TRIGGER_STUBBORN_MUTANT),
        (False, True, True, Tier.LLM, True, TRIGGER_STUBBORN_MUTANT),
        (True, False, False, Tier.LLM, True, TRIGGER_FAIL_ROUNDS_EXCEEDED),
        (True, False, True, Tier.LLM, True, TRIGGER_FAIL_ROUNDS_EXCEEDED),
        (True, True, False, Tier.LLM, True, TRIGGER_FAIL_ROUNDS_EXCEEDED),
        (True, True, True, Tier.LLM, True, TRIGGER_FAIL_ROUNDS_EXCEEDED),
    ],
)
def test_cascaded_policy_truth_table(
    fail_active: bool,
    mutant_active: bool,
    complexity_active: bool,
    expected_tier: Tier,
    expected_escalated: bool,
    expected_trigger: str,
) -> None:
    policy = CascadedPolicy(
        max_fail_rounds=2,
        max_mutant_rounds=1,
        complexity_threshold=5,
    )
    state = _make_state(
        consecutive_failures=2 if fail_active else 1,
        surviving_mutant_rounds=1 if mutant_active else 0,
        cross_file_complexity=5 if complexity_active else 4,
    )

    decision = policy.decide(state)

    assert isinstance(decision, RoutingDecision)
    assert decision.tier is expected_tier
    assert decision.escalated is expected_escalated
    assert decision.trigger == expected_trigger
    assert decision.reason != ""


@pytest.mark.parametrize(
    ("field_name", "value", "expected_tier", "expected_trigger"),
    [
        # Threshold k = 2
        ("consecutive_failures", 1, Tier.SLM, TRIGGER_DEFAULT_SLM),
        ("consecutive_failures", 2, Tier.LLM, TRIGGER_FAIL_ROUNDS_EXCEEDED),
        ("consecutive_failures", 3, Tier.LLM, TRIGGER_FAIL_ROUNDS_EXCEEDED),
        # Threshold m = 2
        ("surviving_mutant_rounds", 1, Tier.SLM, TRIGGER_DEFAULT_SLM),
        ("surviving_mutant_rounds", 2, Tier.LLM, TRIGGER_STUBBORN_MUTANT),
        ("surviving_mutant_rounds", 4, Tier.LLM, TRIGGER_STUBBORN_MUTANT),
        # Threshold T = 5
        ("cross_file_complexity", 4, Tier.SLM, TRIGGER_DEFAULT_SLM),
        ("cross_file_complexity", 5, Tier.LLM, TRIGGER_CROSS_FILE_COMPLEXITY),
        ("cross_file_complexity", 9, Tier.LLM, TRIGGER_CROSS_FILE_COMPLEXITY),
    ],
)
def test_cascaded_policy_exact_boundaries(
    field_name: str,
    value: int,
    expected_tier: Tier,
    expected_trigger: str,
) -> None:
    policy = CascadedPolicy(
        max_fail_rounds=2,
        max_mutant_rounds=2,
        complexity_threshold=5,
    )
    base_state = _make_state()
    state = replace(base_state, **{field_name: value})

    decision = policy.decide(state)

    assert decision.tier is expected_tier
    assert decision.escalated is (expected_tier is Tier.LLM)
    assert decision.trigger == expected_trigger


@pytest.mark.parametrize(
    ("spent_cost", "max_budget", "expected_tier", "expected_escalated", "expected_trigger"),
    [
        (0.99, 1.0, Tier.LLM, True, TRIGGER_FAIL_ROUNDS_EXCEEDED),
        (1.00, 1.0, Tier.SLM, False, TRIGGER_BUDGET_CAP_DOWNGRADE),
        (1.50, 1.0, Tier.SLM, False, TRIGGER_BUDGET_CAP_DOWNGRADE),
        (0.00, 0.0, Tier.SLM, False, TRIGGER_BUDGET_CAP_DOWNGRADE),
        (100.0, None, Tier.LLM, True, TRIGGER_FAIL_ROUNDS_EXCEEDED),
    ],
)
def test_cascaded_policy_budget_guard(
    spent_cost: float,
    max_budget: float | None,
    expected_tier: Tier,
    expected_escalated: bool,
    expected_trigger: str,
) -> None:
    policy = CascadedPolicy(
        max_fail_rounds=2,
        max_mutant_rounds=1,
        complexity_threshold=5,
        max_budget_usd=max_budget,
    )
    state = _make_state(consecutive_failures=2, total_cost_usd=spent_cost)

    decision = policy.decide(state)

    assert decision.tier is expected_tier
    assert decision.escalated is expected_escalated
    assert decision.trigger == expected_trigger


def test_cascaded_policy_budget_guard_does_not_override_default_slm() -> None:
    policy = CascadedPolicy(
        max_fail_rounds=2,
        max_mutant_rounds=1,
        complexity_threshold=5,
        max_budget_usd=0.5,
    )
    state = _make_state(total_cost_usd=2.0)

    decision = policy.decide(state)

    assert decision.tier is Tier.SLM
    assert decision.escalated is False
    assert decision.trigger == TRIGGER_DEFAULT_SLM


def test_slm_only_policy_always_returns_slm() -> None:
    policy = SlmOnlyPolicy()
    state = _make_state(
        consecutive_failures=99,
        surviving_mutant_rounds=99,
        cross_file_complexity=99,
        total_cost_usd=99.0,
    )

    decision = policy.decide(state)

    assert decision.tier is Tier.SLM
    assert decision.escalated is False
    assert decision.trigger == TRIGGER_FORCED_SLM


@pytest.mark.parametrize(
    ("spent_cost", "max_budget", "expected_tier", "expected_trigger"),
    [
        (0.0, None, Tier.LLM, TRIGGER_FORCED_LLM),
        (50.0, None, Tier.LLM, TRIGGER_FORCED_LLM),
        (0.49, 0.5, Tier.LLM, TRIGGER_FORCED_LLM),
        (0.50, 0.5, Tier.SLM, TRIGGER_BUDGET_CAP_DOWNGRADE),
        (1.25, 0.5, Tier.SLM, TRIGGER_BUDGET_CAP_DOWNGRADE),
        (0.0, 0.0, Tier.SLM, TRIGGER_BUDGET_CAP_DOWNGRADE),
    ],
)
def test_llm_only_policy_and_budget_guard(
    spent_cost: float,
    max_budget: float | None,
    expected_tier: Tier,
    expected_trigger: str,
) -> None:
    policy = LlmOnlyPolicy(max_budget_usd=max_budget)
    state = _make_state(total_cost_usd=spent_cost)

    decision = policy.decide(state)

    assert decision.tier is expected_tier
    assert decision.escalated is False
    assert decision.trigger == expected_trigger


def test_build_router_cascaded_with_and_without_budget() -> None:
    cfg = RoutingConfig(
        mode="cascaded",
        max_fail_rounds=3,
        max_mutant_rounds=2,
        complexity_threshold=7,
    )
    budget = BudgetConfig(max_cost_usd=0.75)

    policy_with_budget = build_router(cfg, budget)
    assert isinstance(policy_with_budget, CascadedPolicy)
    assert policy_with_budget.max_fail_rounds == 3
    assert policy_with_budget.max_mutant_rounds == 2
    assert policy_with_budget.complexity_threshold == 7
    assert policy_with_budget.max_budget_usd == 0.75

    policy_no_budget = build_router(cfg)
    assert isinstance(policy_no_budget, CascadedPolicy)
    assert policy_no_budget.max_budget_usd is None


def test_build_router_slm_only_and_llm_only() -> None:
    slm_policy = build_router(RoutingConfig(mode="slm_only"), BudgetConfig(max_cost_usd=0.5))
    assert isinstance(slm_policy, SlmOnlyPolicy)

    llm_policy = build_router(RoutingConfig(mode="llm_only"), BudgetConfig(max_cost_usd=0.5))
    assert isinstance(llm_policy, LlmOnlyPolicy)
    assert llm_policy.max_budget_usd == 0.5

    llm_policy_no_budget = build_router(RoutingConfig(mode="llm_only"))
    assert isinstance(llm_policy_no_budget, LlmOnlyPolicy)
    assert llm_policy_no_budget.max_budget_usd is None


def test_policy_validation_rejects_negative_values() -> None:
    with pytest.raises(ValueError, match="max_fail_rounds"):
        CascadedPolicy(max_fail_rounds=-1)
    with pytest.raises(ValueError, match="max_mutant_rounds"):
        CascadedPolicy(max_mutant_rounds=-1)
    with pytest.raises(ValueError, match="complexity_threshold"):
        CascadedPolicy(complexity_threshold=-1)
    with pytest.raises(ValueError, match="max_budget_usd"):
        CascadedPolicy(max_budget_usd=-0.01)
    with pytest.raises(ValueError, match="max_budget_usd"):
        LlmOnlyPolicy(max_budget_usd=-1.0)


def test_decide_is_pure_and_deterministic() -> None:
    policy = CascadedPolicy(max_fail_rounds=2, max_mutant_rounds=1, complexity_threshold=5)
    state = _make_state(consecutive_failures=2, surviving_mutant_rounds=1, cross_file_complexity=6)

    first = policy.decide(state)
    second = policy.decide(state)

    assert first == second
    assert state.consecutive_failures == 2
    assert state.surviving_mutant_rounds == 1
    assert state.cross_file_complexity == 6
