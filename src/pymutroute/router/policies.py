"""Concrete routing policies for C3 cascaded SLM->LLM routing and ablations."""

from __future__ import annotations

from dataclasses import dataclass

from pymutroute.config import BudgetConfig, RoutingConfig
from pymutroute.router.base import (
    TRIGGER_BUDGET_CAP_DOWNGRADE,
    TRIGGER_CROSS_FILE_COMPLEXITY,
    TRIGGER_DEFAULT_SLM,
    TRIGGER_FAIL_ROUNDS_EXCEEDED,
    TRIGGER_FORCED_LLM,
    TRIGGER_FORCED_SLM,
    TRIGGER_STUBBORN_MUTANT,
    RoutingDecision,
    RoutingPolicy,
)
from pymutroute.types import TaskState, Tier


def _validate_budget(max_budget_usd: float | None) -> None:
    if max_budget_usd is not None and max_budget_usd < 0.0:
        raise ValueError(f"max_budget_usd must be >= 0.0, got {max_budget_usd}")


@dataclass(frozen=True)
class CascadedPolicy:
    """Execution-guided cascaded SLM->LLM routing policy (C3).

    Starts on Tier 1 (SLM) by default and escalates to Tier 2 (LLM) when any of the
    three execution/structural triggers fires (evaluated in priority order):

    1. ``state.consecutive_failures >= max_fail_rounds`` (threshold *k*)
    2. ``state.surviving_mutant_rounds >= max_mutant_rounds`` (threshold *m*)
    3. ``state.cross_file_complexity >= complexity_threshold`` (threshold *T*)

    If ``max_budget_usd`` is configured and ``state.total_cost_usd >= max_budget_usd``,
    any escalation to Tier 2 is downgraded back to Tier 1 with trigger
    ``"budget_cap_downgrade"`` to guarantee hard cost bounds.
    """

    max_fail_rounds: int = 2
    max_mutant_rounds: int = 1
    complexity_threshold: int = 5
    max_budget_usd: float | None = None

    def __post_init__(self) -> None:
        if self.max_fail_rounds < 0:
            raise ValueError(f"max_fail_rounds must be >= 0, got {self.max_fail_rounds}")
        if self.max_mutant_rounds < 0:
            raise ValueError(f"max_mutant_rounds must be >= 0, got {self.max_mutant_rounds}")
        if self.complexity_threshold < 0:
            raise ValueError(f"complexity_threshold must be >= 0, got {self.complexity_threshold}")
        _validate_budget(self.max_budget_usd)

    def decide(self, state: TaskState) -> RoutingDecision:
        """Evaluate execution/structural triggers and budget guard on ``state``."""
        trigger: str | None = None
        reason = ""

        if state.consecutive_failures >= self.max_fail_rounds:
            trigger = TRIGGER_FAIL_ROUNDS_EXCEEDED
            reason = (
                f"Consecutive failure rounds ({state.consecutive_failures}) "
                f">= threshold k ({self.max_fail_rounds}); escalating to LLM."
            )
        elif state.surviving_mutant_rounds >= self.max_mutant_rounds:
            trigger = TRIGGER_STUBBORN_MUTANT
            reason = (
                f"Surviving mutant rounds ({state.surviving_mutant_rounds}) "
                f">= threshold m ({self.max_mutant_rounds}); escalating to LLM."
            )
        elif state.cross_file_complexity >= self.complexity_threshold:
            trigger = TRIGGER_CROSS_FILE_COMPLEXITY
            reason = (
                f"Cross-file complexity ({state.cross_file_complexity}) "
                f">= threshold T ({self.complexity_threshold}); escalating to LLM."
            )

        if trigger is None:
            return RoutingDecision(
                tier=Tier.SLM,
                escalated=False,
                reason="No escalation trigger active; staying on Tier 1 SLM.",
                trigger=TRIGGER_DEFAULT_SLM,
            )

        if self.max_budget_usd is not None and state.total_cost_usd >= self.max_budget_usd:
            return RoutingDecision(
                tier=Tier.SLM,
                escalated=False,
                reason=(
                    f"Budget cap reached ({state.total_cost_usd:.4f} >= "
                    f"{self.max_budget_usd:.4f} USD); downgraded trigger "
                    f"'{trigger}' to Tier 1 SLM."
                ),
                trigger=TRIGGER_BUDGET_CAP_DOWNGRADE,
            )

        return RoutingDecision(
            tier=Tier.LLM,
            escalated=True,
            reason=reason,
            trigger=trigger,
        )


@dataclass(frozen=True)
class SlmOnlyPolicy:
    """Ablation / Pure-SLM baseline policy that always routes to Tier 1 (SLM)."""

    def decide(self, state: TaskState) -> RoutingDecision:
        """Always select Tier 1 SLM regardless of task state."""
        del state
        return RoutingDecision(
            tier=Tier.SLM,
            escalated=False,
            reason="Routing mode is slm_only; forcing Tier 1 SLM.",
            trigger=TRIGGER_FORCED_SLM,
        )


@dataclass(frozen=True)
class LlmOnlyPolicy:
    """Ablation / Pure-LLM baseline policy that routes to Tier 2 (LLM) within budget."""

    max_budget_usd: float | None = None

    def __post_init__(self) -> None:
        _validate_budget(self.max_budget_usd)

    def decide(self, state: TaskState) -> RoutingDecision:
        """Select Tier 2 LLM unless the configured budget cap has been reached."""
        if self.max_budget_usd is not None and state.total_cost_usd >= self.max_budget_usd:
            return RoutingDecision(
                tier=Tier.SLM,
                escalated=False,
                reason=(
                    f"Budget cap reached ({state.total_cost_usd:.4f} >= "
                    f"{self.max_budget_usd:.4f} USD); downgraded forced LLM to Tier 1 SLM."
                ),
                trigger=TRIGGER_BUDGET_CAP_DOWNGRADE,
            )

        return RoutingDecision(
            tier=Tier.LLM,
            escalated=False,
            reason="Routing mode is llm_only; forcing Tier 2 LLM.",
            trigger=TRIGGER_FORCED_LLM,
        )


def build_router(
    cfg: RoutingConfig,
    budget_cfg: BudgetConfig | None = None,
) -> RoutingPolicy:
    """Construct a ``RoutingPolicy`` from routing and optional budget configurations.

    A configured ``budget_cfg.max_cost_usd <= 0.0`` is normalized to ``None`` (unlimited).
    """
    max_budget_usd = (
        budget_cfg.max_cost_usd
        if budget_cfg is not None and budget_cfg.max_cost_usd > 0.0
        else None
    )

    if cfg.mode == "cascaded":
        return CascadedPolicy(
            max_fail_rounds=cfg.max_fail_rounds,
            max_mutant_rounds=cfg.max_mutant_rounds,
            complexity_threshold=cfg.complexity_threshold,
            max_budget_usd=max_budget_usd,
        )
    if cfg.mode == "slm_only":
        return SlmOnlyPolicy()
    if cfg.mode == "llm_only":
        return LlmOnlyPolicy(max_budget_usd=max_budget_usd)
    if cfg.mode == "predictive":
        from pymutroute.router.predictive import JsonTreeEnsemble, PredictiveRouterPolicy

        model = (
            JsonTreeEnsemble.from_json_file(cfg.predictive_model_path)
            if cfg.predictive_model_path is not None
            else None
        )
        fallback = CascadedPolicy(
            max_fail_rounds=cfg.max_fail_rounds,
            max_mutant_rounds=cfg.max_mutant_rounds,
            complexity_threshold=cfg.complexity_threshold,
            max_budget_usd=max_budget_usd,
        )
        return PredictiveRouterPolicy(
            model=model,
            threshold=cfg.predictive_threshold,
            low_threshold=cfg.predictive_low_threshold,
            cost_weight=cfg.predictive_cost_weight,
            estimated_slm_latency_s=cfg.estimated_slm_latency_s,
            estimated_llm_cost_usd=cfg.estimated_llm_cost_usd,
            max_budget_usd=max_budget_usd,
            fallback=fallback,
        )

    raise ValueError(f"Unsupported routing mode: {cfg.mode!r}")


__all__ = [
    "CascadedPolicy",
    "LlmOnlyPolicy",
    "SlmOnlyPolicy",
    "build_router",
]
