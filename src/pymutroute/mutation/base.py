"""Protocol interfaces and schemas for mutation engines and equivalent mutant filters (C2)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from pymutroute.types import CodeContext, FilterVerdict, Mutant


@dataclass(frozen=True)
class MutationRunResult:
    """Summary of a mutation testing run including total/killed counts and surviving mutants."""

    total_mutants: int
    killed_count: int
    surviving_mutants: tuple[Mutant, ...] = ()
    aborted: bool = False
    show_s: float = 0.0


@runtime_checkable
class EquivalenceFilter(Protocol):
    """Classifier determining whether a surviving mutant is semantically equivalent."""

    def is_equivalent(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> FilterVerdict:
        """Evaluate whether ``mutant`` preserves the observable semantics of the original code."""
        ...


@runtime_checkable
class MutationEngine(Protocol):
    """Wrapper around a mutation testing backend (e.g., mutmut) returning mutation results."""

    def run(
        self,
        project_dir: Path,
        source_pkg: str,
        test_dir: Path,
        *,
        covered_only: bool = True,
        timeout_s: int = 120,
    ) -> MutationRunResult:
        """Execute mutation testing on ``source_pkg`` and return total, killed, and surviving."""
        ...


__all__ = ["EquivalenceFilter", "MutationEngine", "MutationRunResult"]
