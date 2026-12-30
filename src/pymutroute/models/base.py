"""Abstract protocol for SLM/LLM model clients."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from pymutroute.types import Completion, Message, Tier


@runtime_checkable
class ModelClient(Protocol):
    """Unified interface for Tier 1 (SLM) and Tier 2 (LLM) language model clients."""

    @property
    def tier(self) -> Tier:
        """Return the routing tier served by this client."""
        ...

    @property
    def model_id(self) -> str:
        """Return the provider model identifier."""
        ...

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        seed: int | None = None,
        task_id: str = "",
    ) -> Completion:
        """Generate a completion for the given chat messages."""
        ...


__all__ = ["ModelClient"]
