"""Model client abstractions, pricing table, OpenAI-compatible client, and offline fake."""

from pymutroute.models.base import ModelClient
from pymutroute.models.fake import FakeModelClient
from pymutroute.models.openai_compat import ModelClientError, OpenAICompatClient
from pymutroute.models.pricing import MODEL_PRICING, ModelPrice, estimate_cost_usd, lookup_price

__all__ = [
    "MODEL_PRICING",
    "FakeModelClient",
    "ModelClient",
    "ModelClientError",
    "ModelPrice",
    "OpenAICompatClient",
    "estimate_cost_usd",
    "lookup_price",
]
