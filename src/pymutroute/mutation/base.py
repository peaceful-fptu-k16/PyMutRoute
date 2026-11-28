"""Protocol interfaces for mutation engines and equivalent mutant filters (C2)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from pymutroute.types import CodeContext, FilterVerdict, Mutant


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
    """Wrapper around a mutation testing backend (e.g., mutmut) returning surviving mutants."""

    def run(
        self,
        project_dir: Path,
        source_pkg: str,
        test_dir: Path,
        *,
        covered_only: bool = True,
        timeout_s: int = 120,
    ) -> list[Mutant]:
        """Execute mutation testing on ``source_pkg`` and return surviving mutants."""
        ...


__all__ = ["EquivalenceFilter", "MutationEngine"]
