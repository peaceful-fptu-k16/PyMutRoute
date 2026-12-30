"""Deterministic offline fake ModelClient for unit tests."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from pymutroute.logging_utils import LLMCallLogger
from pymutroute.models.pricing import estimate_cost_usd
from pymutroute.types import Completion, Message, Tier

ResponseProvider = Sequence[str] | Callable[[Sequence[Message]], str]


def _deterministic_token_count(text: str) -> int:
    """Compute a deterministic, network-free token count approximation."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


class FakeModelClient:
    """Offline deterministic ModelClient returning queued or callable responses."""

    def __init__(
        self,
        responses: ResponseProvider,
        *,
        model_id: str = "fake-slm",
        tier: Tier = Tier.SLM,
        latency_s: float = 0.001,
        cycle: bool = False,
        call_logger: LLMCallLogger | None = None,
    ) -> None:
        self._responses = responses
        self._model_id = model_id
        self._tier = tier
        self._latency_s = latency_s
        self._cycle = cycle
        self._call_logger = call_logger
        self._index = 0
        self.calls: list[list[Message]] = []

    @property
    def tier(self) -> Tier:
        return self._tier

    @property
    def model_id(self) -> str:
        return self._model_id

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        seed: int | None = None,
        task_id: str = "",
    ) -> Completion:
        """Return the next scripted or dynamically generated completion."""
        _ = (max_tokens, temperature, seed)
        msg_list = list(messages)
        self.calls.append(msg_list)

        if callable(self._responses):
            text = self._responses(msg_list)
        else:
            if not self._responses:
                raise IndexError("FakeModelClient has no responses configured")
            if self._index >= len(self._responses):
                if self._cycle:
                    self._index = 0
                else:
                    raise IndexError(
                        f"FakeModelClient exhausted after {len(self._responses)} response(s)"
                    )
            text = self._responses[self._index]
            self._index += 1

        prompt_text = "\n".join(m.content for m in msg_list)
        prompt_tokens = _deterministic_token_count(prompt_text)
        completion_tokens = _deterministic_token_count(text)
        cost_usd = estimate_cost_usd(self._model_id, prompt_tokens, completion_tokens)

        completion = Completion(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            latency_s=self._latency_s,
            model_id=self._model_id,
            tier=self._tier,
        )
        if self._call_logger is not None:
            self._call_logger.log_call(task_id=task_id, messages=msg_list, completion=completion)
        return completion


__all__ = ["FakeModelClient", "ResponseProvider"]
