"""Reproducibility logging utilities for model calls (JSONL)."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from pymutroute.types import Completion, Message, Tier

_TAG_SAFE_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def generate_run_id(tag: str = "run", now: datetime | None = None) -> str:
    """Generate a deterministic-format run identifier: ``YYYYMMDD-HHMM-<tag>``."""
    ts = datetime.now(UTC) if now is None else now.astimezone(UTC)
    clean_tag = _TAG_SAFE_RE.sub("-", tag.strip()).strip("-") or "run"
    return f"{ts.strftime('%Y%m%d-%H%M')}-{clean_tag}"


def compute_prompt_hash(messages: Sequence[Message]) -> str:
    """Compute a stable SHA-256 hex digest of a chat message sequence."""
    payload = [{"role": m.role, "content": m.content} for m in messages]
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class LLMCallRecord:
    """Single JSONL log record for a language-model call."""

    run_id: str
    task_id: str
    tier: str
    model: str
    prompt_hash: str
    messages: list[dict[str, str]]
    response: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_s: float
    timestamp: str


@dataclass(frozen=True)
class UsageSummary:
    """Aggregated token, cost, and latency metrics across logged model calls."""

    total_calls: int
    slm_calls: int
    llm_calls: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_cost_usd: float
    total_latency_s: float


def read_llm_calls(log_path: Path | str) -> list[LLMCallRecord]:
    """Read all ``LLMCallRecord`` entries from a JSONL file."""
    path = Path(log_path)
    if not path.is_file():
        return []
    records: list[LLMCallRecord] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            data = json.loads(stripped)
            records.append(
                LLMCallRecord(
                    run_id=str(data["run_id"]),
                    task_id=str(data["task_id"]),
                    tier=str(data["tier"]),
                    model=str(data["model"]),
                    prompt_hash=str(data["prompt_hash"]),
                    messages=list(data["messages"]),
                    response=str(data["response"]),
                    prompt_tokens=int(data["prompt_tokens"]),
                    completion_tokens=int(data["completion_tokens"]),
                    cost_usd=float(data["cost_usd"]),
                    latency_s=float(data["latency_s"]),
                    timestamp=str(data["timestamp"]),
                )
            )
    return records


def summarize_llm_calls(records: Sequence[LLMCallRecord]) -> UsageSummary:
    """Aggregate call counts, tokens, cost, and latency from log records."""
    slm_calls = sum(1 for r in records if r.tier == Tier.SLM.value)
    llm_calls = sum(1 for r in records if r.tier == Tier.LLM.value)
    return UsageSummary(
        total_calls=len(records),
        slm_calls=slm_calls,
        llm_calls=llm_calls,
        total_prompt_tokens=sum(r.prompt_tokens for r in records),
        total_completion_tokens=sum(r.completion_tokens for r in records),
        total_cost_usd=round(sum(r.cost_usd for r in records), 10),
        total_latency_s=round(sum(r.latency_s for r in records), 6),
    )


class LLMCallLogger:
    """Append-only JSONL logger writing to ``<results_dir>/<run_id>/llm_calls.jsonl``."""

    def __init__(self, run_id: str, results_dir: Path | str = Path("results")) -> None:
        self.run_id = run_id
        self.results_dir = Path(results_dir)
        self.log_path = self.results_dir / run_id / "llm_calls.jsonl"
        self._lock = threading.Lock()

    def log_call(
        self,
        *,
        task_id: str,
        messages: Sequence[Message],
        completion: Completion,
        timestamp: datetime | None = None,
    ) -> LLMCallRecord:
        """Append a single model call record to the JSONL log file."""
        ts = datetime.now(UTC) if timestamp is None else timestamp.astimezone(UTC)
        record = LLMCallRecord(
            run_id=self.run_id,
            task_id=task_id,
            tier=completion.tier.value,
            model=completion.model_id,
            prompt_hash=compute_prompt_hash(messages),
            messages=[{"role": m.role, "content": m.content} for m in messages],
            response=completion.text,
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
            cost_usd=completion.cost_usd,
            latency_s=completion.latency_s,
            timestamp=ts.isoformat(),
        )
        with self._lock:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
                handle.flush()
        return record

    def read_records(self) -> list[LLMCallRecord]:
        """Read back all records written to this logger's JSONL file."""
        return read_llm_calls(self.log_path)

    def summarize(self) -> UsageSummary:
        """Compute aggregate usage statistics for this run."""
        return summarize_llm_calls(self.read_records())


__all__ = [
    "LLMCallLogger",
    "LLMCallRecord",
    "UsageSummary",
    "compute_prompt_hash",
    "generate_run_id",
    "read_llm_calls",
    "summarize_llm_calls",
]
