"""Abstract interface and shared utilities for context slicing (C1)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from pymutroute.types import CodeContext, Symbol


def estimate_tokens(text: str) -> int:
    """Return a deterministic token estimate (~4 characters per token)."""
    if not text:
        return 0
    return max(1, len(text) // 4)


@runtime_checkable
class ContextSlicer(Protocol):
    """Protocol implemented by all context slicing strategies (C1)."""

    def slice(self, target: Symbol, *, max_tokens: int) -> CodeContext:
        """Build a token-budgeted CodeContext for the given target symbol."""
        ...

    def discover_symbols(self, project_dir: Path) -> list[Symbol]:
        """Discover all sliceable Python symbols within a project directory."""
        ...


__all__ = ["ContextSlicer", "estimate_tokens"]
