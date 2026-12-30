"""Token pricing table and USD cost estimation for supported models."""

from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelPrice:
    """USD price per 1,000,000 input and output tokens."""

    input_per_million: float
    output_per_million: float


# Reference prices in USD per 1M tokens (local/self-hosted SLMs are $0.0).
MODEL_PRICING: dict[str, ModelPrice] = {
    # Local / self-hosted Tier 1 SLMs
    "qwen2.5-coder:7b-instruct": ModelPrice(0.0, 0.0),
    "qwen2.5-coder:14b-instruct": ModelPrice(0.0, 0.0),
    "qwen2.5-coder:32b-instruct": ModelPrice(0.0, 0.0),
    "qwen2.5-coder-7b-instruct": ModelPrice(0.0, 0.0),
    "deepseek-coder:6.7b": ModelPrice(0.0, 0.0),
    "fake-slm": ModelPrice(0.0, 0.0),
    # OpenRouter Tier 1 SLMs (USD per 1M tokens, verified 2026-11-28)
    "qwen/qwen3-coder-30b-a3b-instruct": ModelPrice(0.07, 0.28),
    "qwen/qwen3.5-9b": ModelPrice(0.085, 0.125),
    "qwen/qwen3-14b": ModelPrice(0.12, 0.24),
    "qwen/qwen-2.5-coder-32b-instruct": ModelPrice(0.66, 1.00),
    # Frontier / API models (direct & OpenRouter)
    "gpt-4o": ModelPrice(2.50, 10.00),
    "gpt-4o-mini": ModelPrice(0.15, 0.60),
    "gpt-4.1": ModelPrice(2.00, 8.00),
    "gpt-4.1-mini": ModelPrice(0.40, 1.60),
    "deepseek-chat": ModelPrice(0.27, 1.10),
    "deepseek-v4-pro": ModelPrice(0.27, 1.10),
    "deepseek-v4.1-flash": ModelPrice(0.14, 0.28),
    "deepseek/deepseek-chat-v3.1": ModelPrice(0.25, 0.95),
    "deepseek/deepseek-chat": ModelPrice(0.26, 1.03),
    "deepseek-reasoner": ModelPrice(0.55, 2.19),
    "claude-3-5-sonnet": ModelPrice(3.00, 15.00),
    "claude-3-5-haiku": ModelPrice(0.80, 4.00),
}

_ZERO_PRICE = ModelPrice(0.0, 0.0)


def lookup_price(model_id: str) -> ModelPrice:
    """Look up token pricing for ``model_id`` using exact, prefix, or provider-stripped match."""
    normalized = model_id.strip().lower()
    if normalized in MODEL_PRICING:
        return MODEL_PRICING[normalized]

    # Longest prefix match so "gpt-4o-mini-2024-07-18" resolves to "gpt-4o-mini" before "gpt-4o".
    for key in sorted(MODEL_PRICING, key=len, reverse=True):
        if normalized.startswith(key):
            return MODEL_PRICING[key]

    # Support OpenRouter-style "provider/model" slugs (e.g. "openai/gpt-4o" -> "gpt-4o").
    if "/" in normalized:
        stripped = normalized.split("/", 1)[1]
        if stripped in MODEL_PRICING:
            return MODEL_PRICING[stripped]
        for key in sorted(MODEL_PRICING, key=len, reverse=True):
            if stripped.startswith(key):
                return MODEL_PRICING[key]

    logger.debug("No pricing entry for model %r; defaulting to $0.0", model_id)
    return _ZERO_PRICE


def estimate_cost_usd(
    model_id: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Estimate call cost in USD from model identifier and token counts."""
    if prompt_tokens < 0 or completion_tokens < 0:
        raise ValueError("Token counts must be non-negative")
    price = lookup_price(model_id)
    cost = (
        prompt_tokens * price.input_per_million + completion_tokens * price.output_per_million
    ) / 1_000_000.0
    return round(cost, 10)


__all__ = ["MODEL_PRICING", "ModelPrice", "estimate_cost_usd", "lookup_price"]
