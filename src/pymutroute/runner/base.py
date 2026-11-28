"""Abstract protocol for sandboxed test runners."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from pymutroute.types import RunResult


@runtime_checkable
class TestRunner(Protocol):
    """Interface for running generated test files in an isolated sandbox."""

    def run(
        self,
        project_dir: Path,
        test_file: Path,
        *,
        source_pkg: str,
        timeout_s: float = 30.0,
    ) -> RunResult:
        """Execute ``test_file`` against ``project_dir`` and return execution + coverage results."""
        ...


__all__ = ["TestRunner"]
