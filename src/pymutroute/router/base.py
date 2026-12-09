"""Abstract protocol and decision schema for execution-guided routing (C3)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Protocol, runtime_checkable

from pymutroute.types import TaskState, Tier

TRIGGER_DEFAULT_SLM: Final[str] = "default_slm"
TRIGGER_FAIL_ROUNDS_EXCEEDED: Final[str] = "fail_rounds_exceeded"
TRIGGER_STUBBORN_MUTANT: Final[str] = "stubborn_mutant"
TRIGGER_CROSS_FILE_COMPLEXITY: Final[str] = "cross_file_complexity"
TRIGGER_BUDGET_CAP_DOWNGRADE: Final[str] = "budget_cap_downgrade"
TRIGGER_FORCED_SLM: Final[str] = "forced_slm"
TRIGGER_FORCED_LLM: Final[str] = "forced_llm"


@dataclass(frozen=True)
class RoutingDecision:
    """Immutable routing decision returned by a ``RoutingPolicy``."""

    tier: Tier
    escalated: bool
    reason: str
    trigger: str


@runtime_checkable
class RoutingPolicy(Protocol):
    """Pure, deterministic policy mapping a ``TaskState`` snapshot to a ``RoutingDecision``."""

    def decide(self, state: TaskState) -> RoutingDecision:
        """Select the model tier for the next generation round without performing I/O."""
        ...


__all__ = [
    "TRIGGER_BUDGET_CAP_DOWNGRADE",
    "TRIGGER_CROSS_FILE_COMPLEXITY",
    "TRIGGER_DEFAULT_SLM",
    "TRIGGER_FAIL_ROUNDS_EXCEEDED",
    "TRIGGER_FORCED_LLM",
    "TRIGGER_FORCED_SLM",
    "TRIGGER_STUBBORN_MUTANT",
    "RoutingDecision",
    "RoutingPolicy",
]
