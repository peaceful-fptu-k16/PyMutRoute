"""Unit tests for run_id generation and JSONL LLM call logging."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from pymutroute.logging_utils import (
    LLMCallLogger,
    compute_prompt_hash,
    generate_run_id,
    read_llm_calls,
)
from pymutroute.types import Completion, Message, Tier


def test_generate_run_id_format_and_sanitization() -> None:
    fixed_dt = datetime(2026, 11, 28, 9, 5, tzinfo=UTC)
    assert generate_run_id("pilot_v1", now=fixed_dt) == "20261128-0905-pilot_v1"
    assert generate_run_id("my weird / tag!", now=fixed_dt) == "20261128-0905-my-weird-tag"
    assert generate_run_id("   ", now=fixed_dt) == "20261128-0905-run"


def test_compute_prompt_hash_is_deterministic() -> None:
    msgs = [
        Message(role="system", content="You write unit tests."),
        Message(role="user", content="Test add(a, b)."),
    ]
    h1 = compute_prompt_hash(msgs)
    h2 = compute_prompt_hash(list(msgs))
    h3 = compute_prompt_hash([Message(role="user", content="Different prompt.")])
    assert len(h1) == 64
    assert h1 == h2
    assert h1 != h3


def test_jsonl_logger_roundtrip_and_summary(tmp_path: Path) -> None:
    run_id = "20261128-0905-unit"
    logger = LLMCallLogger(run_id=run_id, results_dir=tmp_path)
    assert logger.log_path == tmp_path / run_id / "llm_calls.jsonl"

    msgs = [Message(role="user", content="Write a pytest test for divide.")]
    slm_comp = Completion(
        text="def test_divide(): ...",
        prompt_tokens=100,
        completion_tokens=50,
        cost_usd=0.0,
        latency_s=0.4,
        model_id="qwen2.5-coder:7b-instruct",
        tier=Tier.SLM,
    )
    llm_comp = Completion(
        text="def test_divide_zero(): ...",
        prompt_tokens=200,
        completion_tokens=80,
        cost_usd=0.0013,
        latency_s=1.2,
        model_id="gpt-4o",
        tier=Tier.LLM,
    )

    rec1 = logger.log_call(task_id="task-1", messages=msgs, completion=slm_comp)
    rec2 = logger.log_call(task_id="task-1", messages=msgs, completion=llm_comp)

    records = logger.read_records()
    assert len(records) == 2
    assert records[0] == rec1
    assert records[1] == rec2
    assert records[0].tier == "slm"
    assert records[1].tier == "llm"
    assert records[0].prompt_hash == compute_prompt_hash(msgs)

    summary = logger.summarize()
    assert summary.total_calls == 2
    assert summary.slm_calls == 1
    assert summary.llm_calls == 1
    assert summary.total_prompt_tokens == 300
    assert summary.total_completion_tokens == 130
    assert summary.total_cost_usd == pytest.approx(0.0013)
    assert summary.total_latency_s == pytest.approx(1.6)


def test_read_missing_log_returns_empty(tmp_path: Path) -> None:
    logger = LLMCallLogger(run_id="empty-run", results_dir=tmp_path)
    assert read_llm_calls(logger.log_path) == []
    summary = logger.summarize()
    assert summary.total_calls == 0
    assert summary.total_cost_usd == 0.0
