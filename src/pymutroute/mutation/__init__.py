"""Mutation engine wrapper and two-stage equivalent mutant filter (C2)."""

from __future__ import annotations

from pymutroute.mutation.base import EquivalenceFilter, MutationEngine, MutationRunResult
from pymutroute.mutation.engine import (
    MutationSession,
    MutmutEngine,
    parse_mutmut_results,
    parse_mutmut_results_summary,
    parse_mutmut_show,
)
from pymutroute.mutation.stage1_rules import (
    AstEquivalenceFilter,
    NoOpEquivalenceFilter,
    check_non_equivalent_veto,
)
from pymutroute.mutation.stage2_slm import (
    CachedEquivalenceFilter,
    SlmEquivalenceFilter,
    TwoStageEquivalenceFilter,
    build_equivalence_filter,
    parse_slm_verdict_json,
)

__all__ = [
    "AstEquivalenceFilter",
    "CachedEquivalenceFilter",
    "EquivalenceFilter",
    "MutationEngine",
    "MutationRunResult",
    "MutationSession",
    "MutmutEngine",
    "NoOpEquivalenceFilter",
    "SlmEquivalenceFilter",
    "TwoStageEquivalenceFilter",
    "build_equivalence_filter",
    "check_non_equivalent_veto",
    "parse_mutmut_results",
    "parse_mutmut_results_summary",
    "parse_mutmut_show",
    "parse_slm_verdict_json",
]
