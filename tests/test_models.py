"""Unit tests for model pricing, FakeModelClient, and OpenAICompatClient."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest

from pymutroute.logging_utils import LLMCallLogger
from pymutroute.models import (
    FakeModelClient,
    ModelClient,
    ModelClientError,
    OpenAICompatClient,
    estimate_cost_usd,
    lookup_price,
)
from pymutroute.types import Message, Tier


def test_pricing_exact_prefix_and_unknown() -> None:
    assert estimate_cost_usd("qwen2.5-coder:7b-instruct", 10_000, 5_000) == 0.0
    # gpt-4o: $2.50 / 1M input, $10.00 / 1M output
    assert estimate_cost_usd("gpt-4o", 1_000_000, 1_000_000) == pytest.approx(12.50)
    # Longest-prefix match: gpt-4o-mini-2024-07-18 must resolve to gpt-4o-mini, not gpt-4o
    mini_price = lookup_price("gpt-4o-mini-2024-07-18")
    assert mini_price.input_per_million == pytest.approx(0.15)
    assert mini_price.output_per_million == pytest.approx(0.60)
    # Claude dated snapshot prefix match
    assert lookup_price("claude-3-5-sonnet-20241022").output_per_million == pytest.approx(15.0)
    # Unknown model defaults to $0.0
    assert estimate_cost_usd("my-custom-local-model", 500, 500) == 0.0


def test_pricing_rejects_negative_tokens() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        estimate_cost_usd("gpt-4o", -1, 10)


def test_fake_model_client_sequence_callable_and_logging(tmp_path: Path) -> None:
    logger = LLMCallLogger("20261128-1000-fake", results_dir=tmp_path)
    client = FakeModelClient(
        ["def test_a(): assert True", "def test_b(): assert 1 == 1"],
        model_id="gpt-4o-mini",
        tier=Tier.LLM,
        call_logger=logger,
    )
    assert isinstance(client, ModelClient)

    msgs = [Message(role="user", content="Generate a test for add().")]
    c1 = client.complete(msgs, task_id="t1")
    c2 = client.complete(msgs, task_id="t2")
    assert c1.text == "def test_a(): assert True"
    assert c2.text == "def test_b(): assert 1 == 1"
    assert c1.prompt_tokens > 0
    assert c1.completion_tokens > 0
    assert c1.cost_usd > 0.0
    assert len(client.calls) == 2
    assert len(logger.read_records()) == 2

    with pytest.raises(IndexError, match="exhausted"):
        client.complete(msgs)

    # Callable provider
    dyn = FakeModelClient(lambda m: f"echo:{m[-1].content}", tier=Tier.SLM)
    c3 = dyn.complete(msgs)
    assert c3.text == "echo:Generate a test for add()."
    assert c3.cost_usd == 0.0


def test_openai_compat_client_success_and_logging(tmp_path: Path) -> None:
    captured_headers: dict[str, str] = {}
    captured_body: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        captured_body.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "assert add(1, 2) == 3"}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30},
            },
        )

    transport = httpx.MockTransport(handler)
    logger = LLMCallLogger("20261128-1000-http", results_dir=tmp_path)
    with httpx.Client(transport=transport) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="gpt-4o",
            tier=Tier.LLM,
            api_key="test-key",
            call_logger=logger,
            http_client=http_client,
        )
        assert isinstance(client, ModelClient)
        comp = client.complete(
            [Message(role="user", content="Test add")],
            max_tokens=128,
            temperature=0.0,
            seed=7,
            task_id="task-add",
        )

    assert comp.text == "assert add(1, 2) == 3"
    assert comp.prompt_tokens == 120
    assert comp.completion_tokens == 30
    assert comp.cost_usd == pytest.approx(estimate_cost_usd("gpt-4o", 120, 30))
    assert comp.latency_s >= 0.0
    assert captured_headers.get("authorization") == "Bearer test-key"
    assert captured_body.get("seed") == 7
    records = logger.read_records()
    assert len(records) == 1
    assert records[0].task_id == "task-add"


def test_openai_compat_client_retries_429_and_503() -> None:
    attempts = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, text="rate limited")
        if attempts["count"] == 2:
            return httpx.Response(503, text="upstream busy")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="qwen2.5-coder:7b-instruct",
            tier=Tier.SLM,
            max_retries=2,
            retry_backoff_s=0.0,
            http_client=http_client,
        )
        comp = client.complete([Message(role="user", content="ping")])

    assert attempts["count"] == 3
    assert comp.text == "ok"
    assert comp.cost_usd == 0.0


def test_openai_compat_client_fails_fast_on_401_and_missing_usage_fallback() -> None:
    attempts = {"count": 0}

    def fail_401(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(401, text="invalid api key")

    with httpx.Client(transport=httpx.MockTransport(fail_401)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="gpt-4o",
            tier=Tier.LLM,
            max_retries=2,
            retry_backoff_s=0.0,
            http_client=http_client,
        )
        with pytest.raises(ModelClientError, match="HTTP 401"):
            client.complete([Message(role="user", content="hi")])
    assert attempts["count"] == 1

    def no_usage(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello world"}}]})

    with httpx.Client(transport=httpx.MockTransport(no_usage)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="qwen2.5-coder:7b-instruct",
            tier=Tier.SLM,
            http_client=http_client,
        )
        comp = client.complete([Message(role="user", content="hello")])
    assert comp.prompt_tokens >= 1
    assert comp.completion_tokens >= 1


def test_openai_compat_client_fails_fast_on_cost_limit_exceeded_429() -> None:
    attempts = {"count": 0}

    def fail_quota(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(
            429,
            text='{"error":{"code":"cost_limit_exceeded","message":"Cost limit exceeded"}}',
        )

    with httpx.Client(transport=httpx.MockTransport(fail_quota)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="deepseek-v4-pro",
            tier=Tier.LLM,
            max_retries=2,
            retry_backoff_s=0.0,
            http_client=http_client,
        )
        with pytest.raises(ModelClientError, match="cost_limit_exceeded"):
            client.complete([Message(role="user", content="hi")])
    assert attempts["count"] == 1


def test_openai_compat_client_retries_transient_429_beyond_default_max_retries() -> None:
    attempts = {"count": 0}

    def transient_429(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] <= 4:
            return httpx.Response(429, text="<html>rate limited</html>")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok-after-429"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(transient_429)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="deepseek-v4-pro",
            tier=Tier.LLM,
            max_retries=2,
            retry_backoff_s=0.0,
            http_client=http_client,
        )
        comp = client.complete([Message(role="user", content="ping")])

    assert attempts["count"] == 5
    assert comp.text == "ok-after-429"


def test_openai_compat_client_retries_cloudflare_520_522_and_200_error_envelope() -> None:
    attempts = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(520, text="<html>origin error</html>")
        if attempts["count"] == 2:
            return httpx.Response(522, text="<html>origin timeout</html>")
        if attempts["count"] == 3:
            return httpx.Response(
                200,
                json={
                    "type": "error",
                    "error": {"type": "api_error", "message": "upstream server error"},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "recovered"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="deepseek-v4-pro",
            tier=Tier.LLM,
            max_retries=2,
            retry_backoff_s=0.0,
            http_client=http_client,
        )
        comp = client.complete([Message(role="user", content="ping")])

    assert attempts["count"] == 4
    assert comp.text == "recovered"


def test_openai_compat_client_retries_incomplete_chunked_read() -> None:
    attempts = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise httpx.RemoteProtocolError(
                "peer closed connection without sending complete message body "
                "(incomplete chunked read)"
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "chunk-ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="deepseek-v4-pro",
            tier=Tier.LLM,
            max_retries=2,
            retry_backoff_s=0.0,
            http_client=http_client,
        )
        comp = client.complete([Message(role="user", content="ping")])

    assert attempts["count"] == 3
    assert comp.text == "chunk-ok"


@pytest.mark.live
def test_live_slm_endpoint_ping() -> None:
    base_url = os.environ.get("PMR_SLM_BASE_URL")
    model = os.environ.get("PMR_SLM_MODEL")
    if not base_url or not model:
        pytest.skip("PMR_SLM_BASE_URL / PMR_SLM_MODEL not configured")
    with OpenAICompatClient(
        base_url=base_url,
        model_id=model,
        tier=Tier.SLM,
        api_key=os.environ.get("PMR_SLM_API_KEY", ""),
        timeout_s=15.0,
        max_retries=0,
    ) as client:
        comp = client.complete([Message(role="user", content="Reply with OK.")], max_tokens=5)
    assert comp.text != ""


def test_openai_compat_client_default_keepalive_limits() -> None:
    with OpenAICompatClient(
        base_url="https://mock.local/v1",
        model_id="gpt-4o",
        tier=Tier.LLM,
    ) as client:
        pool = client._client._transport._pool  # type: ignore[attr-defined]
        assert pool._max_keepalive_connections == 4
        assert pool._keepalive_expiry == pytest.approx(15.0)


def test_openai_compat_client_retry_stats_and_reset() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="temporary overload")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = OpenAICompatClient(
            base_url="https://mock.local/v1",
            model_id="deepseek-v4-pro",
            tier=Tier.LLM,
            max_retries=2,
            retry_backoff_s=0.0,
            http_client=http_client,
        )
        comp = client.complete([Message(role="user", content="ping")])
        assert comp.text == "ok"
        stats = client.retry_stats()
        assert stats["retries"] == 1
        assert stats["overhead_s"] >= 0.0
        assert len(stats["events"]) == 1
        client.reset_retry_stats()
        assert client.retry_stats() == {"retries": 0, "overhead_s": 0.0, "events": []}
