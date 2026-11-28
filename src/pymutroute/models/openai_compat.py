"""OpenAI-compatible HTTP model client backed by httpx."""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType
from typing import Any

import httpx

from pymutroute.config import load_config
from pymutroute.logging_utils import LLMCallLogger
from pymutroute.models.pricing import estimate_cost_usd
from pymutroute.types import Completion, Message, Tier

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class ModelClientError(RuntimeError):
    """Raised when an OpenAI-compatible model endpoint fails after retries."""


def _estimate_tokens_fallback(text: str) -> int:
    """Rough deterministic token count fallback when server omits usage metadata."""
    if not text:
        return 0
    return max(1, len(text) // 4)


class OpenAICompatClient:
    """Client for OpenAI-compatible ``/chat/completions`` endpoints (Ollama, vLLM, OpenAI, etc.)."""

    def __init__(
        self,
        *,
        base_url: str,
        model_id: str,
        tier: Tier,
        api_key: str = "",
        timeout_s: float = 60.0,
        max_retries: int = 2,
        retry_backoff_s: float = 0.5,
        call_logger: LLMCallLogger | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model_id = model_id
        self._tier = tier
        self._api_key = api_key
        self._timeout_s = timeout_s
        self._max_retries = max_retries
        self._retry_backoff_s = retry_backoff_s
        self._call_logger = call_logger
        self._owns_client = http_client is None
        self._client = (
            http_client
            if http_client is not None
            else httpx.Client(timeout=httpx.Timeout(timeout_s))
        )

    @property
    def tier(self) -> Tier:
        return self._tier

    @property
    def model_id(self) -> str:
        return self._model_id

    def close(self) -> None:
        """Close the underlying httpx.Client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> OpenAICompatClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def _is_anthropic_protocol(self) -> bool:
        return self._api_key.startswith("sk-ant-")

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        seed: int | None = None,
        task_id: str = "",
    ) -> Completion:
        """Send a chat completion request with lightweight retry on 429/5xx."""
        if self._is_anthropic_protocol():
            url = f"{self._base_url}/messages"
            headers: dict[str, str] = {
                "Content-Type": "application/json",
                "x-api-key": self._api_key,
                "anthropic-version": "2023-06-01",
            }
            system_parts = [m.content for m in messages if m.role == "system"]
            non_system = [
                {"role": m.role, "content": m.content} for m in messages if m.role != "system"
            ]
            payload: dict[str, Any] = {
                "model": self._model_id,
                "messages": non_system or [{"role": "user", "content": ""}],
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
            if system_parts:
                payload["system"] = "\n\n".join(system_parts)
        else:
            url = f"{self._base_url}/chat/completions"
            headers = {"Content-Type": "application/json"}
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"

            payload = {
                "model": self._model_id,
                "messages": [{"role": m.role, "content": m.content} for m in messages],
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
            if seed is not None:
                payload["seed"] = seed

        start = time.perf_counter()
        last_error: str = ""
        response: httpx.Response | None = None

        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.post(url, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                last_error = f"HTTP transport error: {exc}"
                if attempt < self._max_retries:
                    delay = self._retry_backoff_s * (2**attempt)
                    logger.warning(
                        "Transient error calling %s (attempt %d/%d): %s; retrying in %.2fs",
                        self._model_id,
                        attempt + 1,
                        self._max_retries + 1,
                        exc,
                        delay,
                    )
                    if delay > 0:
                        time.sleep(delay)
                    continue
                raise ModelClientError(last_error) from exc

            if response.status_code == 200:
                break

            last_error = f"HTTP {response.status_code}: {response.text[:300]}"
            if response.status_code in _RETRYABLE_STATUS_CODES and attempt < self._max_retries:
                delay = self._retry_backoff_s * (2**attempt)
                logger.warning(
                    "Retryable status %d from %s (attempt %d/%d); retrying in %.2fs",
                    response.status_code,
                    self._model_id,
                    attempt + 1,
                    self._max_retries + 1,
                    delay,
                )
                if delay > 0:
                    time.sleep(delay)
                continue
            raise ModelClientError(last_error)

        if response is None or response.status_code != 200:
            raise ModelClientError(last_error or "Model request failed without response")

        latency_s = round(time.perf_counter() - start, 6)
        data = response.json()
        text = self._extract_text(data)
        prompt_tokens, completion_tokens = self._extract_usage(data, messages, text)
        cost_usd = estimate_cost_usd(self._model_id, prompt_tokens, completion_tokens)

        completion = Completion(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            latency_s=latency_s,
            model_id=self._model_id,
            tier=self._tier,
        )
        if self._call_logger is not None:
            self._call_logger.log_call(task_id=task_id, messages=messages, completion=completion)
        return completion

    @staticmethod
    def _extract_text(data: dict[str, Any]) -> str:
        # Anthropic Messages API response format
        if isinstance(data.get("content"), list):
            parts = [
                str(block["text"])
                for block in data["content"]
                if isinstance(block, dict) and block.get("type") == "text" and "text" in block
            ]
            if parts:
                return "\n".join(parts)

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ModelClientError(f"Malformed response: missing choices in {data!r}")
        first = choices[0]
        if not isinstance(first, dict):
            raise ModelClientError(f"Malformed choice item: {first!r}")
        message = first.get("message")
        if not isinstance(message, dict) or "content" not in message:
            raise ModelClientError(f"Malformed choice message: {first!r}")
        content = message["content"]
        return "" if content is None else str(content)

    @staticmethod
    def _extract_usage(
        data: dict[str, Any],
        messages: Sequence[Message],
        text: str,
    ) -> tuple[int, int]:
        usage = data.get("usage")
        if isinstance(usage, dict):
            prompt_raw = usage.get("prompt_tokens")
            comp_raw = usage.get("completion_tokens")
            if isinstance(prompt_raw, int) and isinstance(comp_raw, int):
                return max(0, prompt_raw), max(0, comp_raw)
            in_raw = usage.get("input_tokens")
            out_raw = usage.get("output_tokens")
            if isinstance(in_raw, int) and isinstance(out_raw, int):
                return max(0, in_raw), max(0, out_raw)
        prompt_joined = "\n".join(m.content for m in messages)
        return _estimate_tokens_fallback(prompt_joined), _estimate_tokens_fallback(text)


def _check_models_cli() -> int:
    """Minimal connectivity check invoked by ``make check-models``."""
    default_cfg = Path("configs/default.yaml")
    cfg = load_config(default_cfg if default_cfg.is_file() else None)
    ping = [Message(role="user", content="Reply with OK.")]
    failed = False

    for tier, ep in ((Tier.SLM, cfg.models.slm), (Tier.LLM, cfg.models.llm)):
        if tier == Tier.LLM and not ep.api_key:
            print(f"[SKIP] {tier.value.upper()} ({ep.model}): PMR_LLM_API_KEY not set")
            continue
        try:
            with OpenAICompatClient(
                base_url=ep.base_url,
                model_id=ep.model,
                tier=tier,
                api_key=ep.api_key,
                timeout_s=min(ep.timeout_s, 15.0),
                max_retries=0,
            ) as client:
                res = client.complete(ping, max_tokens=5, temperature=0.0)
            print(
                f"[OK]   {tier.value.upper()} ({ep.model}): "
                f"{res.latency_s:.2f}s, tokens={res.prompt_tokens}+{res.completion_tokens}, "
                f"cost=${res.cost_usd:.6f}"
            )
        except Exception as exc:
            print(f"[FAIL] {tier.value.upper()} ({ep.model} @ {ep.base_url}): {exc}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(_check_models_cli())


__all__ = ["ModelClientError", "OpenAICompatClient"]
