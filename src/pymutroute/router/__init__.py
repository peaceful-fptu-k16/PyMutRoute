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
from pymutroute.router.predictive import (
    ALL_PREDICTIVE_FEATURES,
    AST_FEATURE_NAMES,
    STATE_FEATURE_NAMES,
    TRIGGER_PREDICTIVE_ESCALATE,
    JsonTreeEnsemble,
    PredictiveRouterPolicy,
    build_state_features,
    extract_ast_features,
)

__all__ = [
    "ALL_PREDICTIVE_FEATURES",
    "AST_FEATURE_NAMES",
    "STATE_FEATURE_NAMES",
    "TRIGGER_BUDGET_CAP_DOWNGRADE",
    "TRIGGER_CROSS_FILE_COMPLEXITY",
    "TRIGGER_DEFAULT_SLM",
    "TRIGGER_FAIL_ROUNDS_EXCEEDED",
    "TRIGGER_FORCED_LLM",
    "TRIGGER_FORCED_SLM",
    "TRIGGER_PREDICTIVE_ESCALATE",
    "TRIGGER_STUBBORN_MUTANT",
    "CascadedPolicy",
    "JsonTreeEnsemble",
    "LlmOnlyPolicy",
    "PredictiveRouterPolicy",
    "RoutingDecision",
    "RoutingPolicy",
    "SlmOnlyPolicy",
    "build_router",
    "build_state_features",
    "extract_ast_features",
]
