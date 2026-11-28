"""Execution-guided cascaded SLM->LLM routing module (C3)."""

from __future__ import annotations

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
from pymutroute.router.policies import (
    CascadedPolicy,
    LlmOnlyPolicy,
    SlmOnlyPolicy,
    build_router,
)

__all__ = [
    "TRIGGER_BUDGET_CAP_DOWNGRADE",
    "TRIGGER_CROSS_FILE_COMPLEXITY",
    "TRIGGER_DEFAULT_SLM",
    "TRIGGER_FAIL_ROUNDS_EXCEEDED",
    "TRIGGER_FORCED_LLM",
    "TRIGGER_FORCED_SLM",
    "TRIGGER_STUBBORN_MUTANT",
    "CascadedPolicy",
    "LlmOnlyPolicy",
    "RoutingDecision",
    "RoutingPolicy",
    "SlmOnlyPolicy",
    "build_router",
]
