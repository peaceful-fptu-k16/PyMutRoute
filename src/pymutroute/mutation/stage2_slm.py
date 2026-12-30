"""Stage 2 SLM-based semantic equivalent mutant classifier and two-stage filter (C2 Stage 2)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
from typing import Any

from pymutroute.config import EqFilterConfig
from pymutroute.models.base import ModelClient
from pymutroute.mutation.base import EquivalenceFilter
from pymutroute.mutation.stage1_rules import AstEquivalenceFilter, NoOpEquivalenceFilter
from pymutroute.types import CodeContext, FilterVerdict, Message, Mutant

logger = logging.getLogger(__name__)

_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)
_NULL_COUNTEREXAMPLES: frozenset[str] = frozenset({"", "none", "null", "n/a", "nil", "no"})

_SYSTEM_PROMPT = (
    "You are a conservative Python mutation-testing analyst. "
    "First try to construct a concrete Python input, call, or assertion that distinguishes the "
    "original code from the mutant (remember: exception message strings ARE observable via "
    "`pytest.raises(..., match=...)`, and default parameter values or dict keys ARE observable). "
    "If ANY distinguishing counterexample exists, answer equivalent=false. "
    "When uncertain, always answer false (non-equivalent) so killable mutants are never discarded. "
    "Respond ONLY with a JSON object: "
    '{"counterexample": "<python input or null>", "equivalent": bool, '
    '"confidence": float, "reason": str}.'
)


def _build_stage2_messages(mutant: Mutant, context: CodeContext | None) -> list[Message]:
    """Build a counterexample-first prompt asking the SLM to judge semantic equivalence."""
    parts: list[str] = [
        f"File: {mutant.file_path}",
        f"Line: {mutant.lineno}",
        f"Original line: {mutant.original_line.strip()}",
        f"Mutated line:  {mutant.mutated_line.strip()}",
    ]
    if mutant.operator:
        parts.append(f"Operator: {mutant.operator}")
    if mutant.diff:
        parts.append(f"Diff:\n{mutant.diff.strip()}")
    if context is not None and context.source.strip():
        snippet = context.source.strip()
        if len(snippet) > 1500:
            snippet = snippet[:1500] + "\n# ... [truncated]"
        parts.append(f"Context ({context.target.qualname}):\n```python\n{snippet}\n```")

    parts.append(
        "Step 1: Try to find a concrete input/call/exception check showing different behavior "
        "(including `pytest.raises(..., match=...)` on exception messages). "
        "Step 2: Return ONLY JSON: "
        '{"counterexample": "<call/input or null>", "equivalent": true|false, '
        '"confidence": 0.0-1.0, "reason": "short explanation"}'
    )
    return [
        Message(role="system", content=_SYSTEM_PROMPT),
        Message(role="user", content="\n".join(parts)),
    ]


def _extract_json_candidates(raw_text: str) -> list[str]:
    """Return candidate JSON strings from raw SLM output, handling markdown fences."""
    stripped = raw_text.strip()
    if not stripped:
        return []

    candidates: list[str] = []
    for match in _FENCED_JSON_RE.finditer(stripped):
        block = match.group(1).strip()
        if block:
            candidates.append(block)

    candidates.append(stripped)

    obj_match = _JSON_OBJECT_RE.search(stripped)
    if obj_match is not None:
        obj_str = obj_match.group(0).strip()
        if obj_str not in candidates:
            candidates.append(obj_str)

    return candidates


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant rejected: {token!r}")


def _has_real_counterexample(raw_ce: Any) -> bool:
    if raw_ce is None or raw_ce is False:
        return False
    if isinstance(raw_ce, str):
        return raw_ce.strip().lower() not in _NULL_COUNTEREXAMPLES
    return True


def parse_slm_verdict_json(raw_text: str) -> tuple[bool, float, str] | None:
    """Safely parse ``{"equivalent": bool, "confidence": float, "reason": str}`` from text.

    Supports optional ``"counterexample"`` field: when a non-empty counterexample is present,
    forces ``equivalent = False`` even if the model contradicted itself.
    Returns ``None`` if the response cannot be parsed, contains non-finite numbers
    (``NaN``/``Infinity``), or fails strict schema validation.
    """
    for candidate in _extract_json_candidates(raw_text):
        try:
            parsed: Any = json.loads(candidate, parse_constant=_reject_json_constant)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(parsed, dict):
            continue

        equivalent = parsed.get("equivalent")
        confidence_raw = parsed.get("confidence")
        reason_raw = parsed.get("reason", "")

        if not isinstance(equivalent, bool):
            continue
        if isinstance(confidence_raw, bool) or not isinstance(confidence_raw, (int, float)):
            continue
        confidence_float = float(confidence_raw)
        if not math.isfinite(confidence_float):
            continue

        confidence = max(0.0, min(1.0, confidence_float))
        reason = str(reason_raw).strip() if reason_raw is not None else ""
        if "counterexample" in parsed and _has_real_counterexample(parsed.get("counterexample")):
            ce_text = str(parsed.get("counterexample")).strip()
            suffix = f" ({reason})" if reason else ""
            return False, confidence, f"counterexample_found: {ce_text}{suffix}"
        return equivalent, confidence, reason

    return None


class SlmEquivalenceFilter:
    """Stage 2 SLM-based semantic equivalent mutant classifier (C2 Stage 2).

    Precision-first / conservative: returns ``is_equivalent=True`` ONLY when ALL
    configured ``self_consistency_passes`` output valid JSON with ``equivalent is True``,
    no counterexample, AND ``confidence >= confidence_threshold``.
    """

    def __init__(
        self,
        client: ModelClient,
        confidence_threshold: float = 0.85,
        *,
        max_tokens: int = 256,
        temperature: float = 0.0,
        seed: int | None = None,
        self_consistency_passes: int = 1,
    ) -> None:
        if not (0.0 <= confidence_threshold <= 1.0):
            raise ValueError(
                f"confidence_threshold must be within [0.0, 1.0], got {confidence_threshold}"
            )
        if self_consistency_passes < 1:
            raise ValueError(f"self_consistency_passes must be >= 1, got {self_consistency_passes}")
        self._client = client
        self._confidence_threshold = confidence_threshold
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._seed = seed
        self._self_consistency_passes = self_consistency_passes

    @property
    def confidence_threshold(self) -> float:
        return self._confidence_threshold

    @property
    def self_consistency_passes(self) -> int:
        return self._self_consistency_passes

    def is_equivalent(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> FilterVerdict:
        """Query the SLM classifier and apply conservative threshold + self-consistency."""
        messages = _build_stage2_messages(mutant, context)
        total_calls = 0
        total_prompt = 0
        total_comp = 0
        total_cost = 0.0
        confidences: list[float] = []
        last_reason = "slm_equivalent"

        for pass_idx in range(self._self_consistency_passes):
            pass_temp = self._temperature if pass_idx == 0 else max(self._temperature, 0.1)
            pass_seed = (self._seed + pass_idx) if self._seed is not None else None
            try:
                completion = self._client.complete(
                    messages,
                    max_tokens=self._max_tokens,
                    temperature=pass_temp,
                    seed=pass_seed,
                    task_id=f"eq_filter:{mutant.mutant_id}",
                )
            except Exception as exc:
                logger.warning(
                    "Stage 2 SLM filter call failed for mutant %s: %s",
                    mutant.mutant_id,
                    exc,
                )
                return FilterVerdict(
                    is_equivalent=False,
                    stage="stage2_slm",
                    confidence=0.0,
                    reason=f"slm_client_error: {exc}",
                    slm_calls=total_calls,
                    prompt_tokens=total_prompt,
                    completion_tokens=total_comp,
                    cost_usd=total_cost,
                )

            total_calls += 1
            total_prompt += completion.prompt_tokens
            total_comp += completion.completion_tokens
            total_cost += completion.cost_usd

            parsed = parse_slm_verdict_json(completion.text)
            if parsed is None:
                return FilterVerdict(
                    is_equivalent=False,
                    stage="stage2_slm",
                    confidence=0.0,
                    reason="invalid_json_conservative_false",
                    slm_calls=total_calls,
                    prompt_tokens=total_prompt,
                    completion_tokens=total_comp,
                    cost_usd=total_cost,
                )

            equivalent, confidence, reason = parsed
            confidences.append(confidence)
            if not equivalent:
                return FilterVerdict(
                    is_equivalent=False,
                    stage="stage2_slm",
                    confidence=confidence,
                    reason=(
                        f"self_consistency_disagree: {reason or 'slm_non_equivalent'}"
                        if pass_idx > 0
                        else (reason or "slm_non_equivalent")
                    ),
                    slm_calls=total_calls,
                    prompt_tokens=total_prompt,
                    completion_tokens=total_comp,
                    cost_usd=total_cost,
                )
            if confidence < self._confidence_threshold:
                suffix = f" ({reason})" if reason else ""
                return FilterVerdict(
                    is_equivalent=False,
                    stage="stage2_slm",
                    confidence=confidence,
                    reason=(
                        f"below_confidence_threshold: {confidence:.2f} < "
                        f"{self._confidence_threshold:.2f}{suffix}"
                    ),
                    slm_calls=total_calls,
                    prompt_tokens=total_prompt,
                    completion_tokens=total_comp,
                    cost_usd=total_cost,
                )
            last_reason = reason or "slm_equivalent"

        min_conf = min(confidences) if confidences else 0.0
        return FilterVerdict(
            is_equivalent=True,
            stage="stage2_slm",
            confidence=min_conf,
            reason=last_reason,
            slm_calls=total_calls,
            prompt_tokens=total_prompt,
            completion_tokens=total_comp,
            cost_usd=total_cost,
        )


class CachedEquivalenceFilter:
    """Thread-safe memoizing wrapper around any ``EquivalenceFilter``.

    Caches verdicts by ``(file_sha256, mutant_key)``. On a cache hit, returns the cached
    decision with zero SLM call/token/cost charges so cost accounting stays exact.
    """

    def __init__(self, inner: EquivalenceFilter) -> None:
        self._inner = inner
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str, str, str], FilterVerdict] = {}
        self._file_sha_cache: dict[tuple[str, int, int], str] = {}
        self.cache_hits = 0

    @property
    def cache_size(self) -> int:
        with self._lock:
            return len(self._cache)

    def _cache_key(self, mutant: Mutant, context: CodeContext | None) -> tuple[str, str, str, str]:
        file_sha = ""
        if mutant.file_path.is_file():
            try:
                resolved = str(mutant.file_path.resolve())
                st = mutant.file_path.stat()
                stat_key = (resolved, st.st_mtime_ns, st.st_size)
                with self._lock:
                    cached_sha = self._file_sha_cache.get(stat_key)
                if cached_sha is not None:
                    file_sha = cached_sha
                else:
                    file_sha = hashlib.sha256(mutant.file_path.read_bytes()).hexdigest()
                    with self._lock:
                        self._file_sha_cache[stat_key] = file_sha
            except OSError:
                file_sha = hashlib.sha256(b"").hexdigest()
        elif context is not None:
            file_sha = hashlib.sha256(context.source.encode("utf-8")).hexdigest()
        else:
            file_sha = hashlib.sha256(b"").hexdigest()
        return (file_sha, mutant.diff, mutant.original_line, mutant.mutated_line)

    def is_equivalent(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> FilterVerdict:
        """Return cached verdict if present, else delegate to inner filter and store."""
        key = self._cache_key(mutant, context)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self.cache_hits += 1
                return FilterVerdict(
                    is_equivalent=cached.is_equivalent,
                    stage=cached.stage,
                    confidence=cached.confidence,
                    reason=cached.reason,
                    slm_calls=0,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                )

        verdict = self._inner.is_equivalent(mutant, context)
        with self._lock:
            self._cache[key] = verdict
        return verdict


class TwoStageEquivalenceFilter:
    """Two-stage equivalent mutant filter chaining Stage 1 AST rules and Stage 2 SLM (C2).

    Short-circuits immediately when Stage 1 returns ``is_equivalent=True`` or when a
    precision-safe non-equivalent veto guard fires (saving SLM calls and preventing FPs).
    """

    def __init__(
        self,
        stage1: EquivalenceFilter | None = None,
        stage2: EquivalenceFilter | None = None,
        *,
        veto_guards_enabled: bool = True,
    ) -> None:
        self._stage1 = stage1
        self._stage2 = stage2
        self._veto_guards_enabled = veto_guards_enabled

    @property
    def stage1(self) -> EquivalenceFilter | None:
        return self._stage1

    @property
    def stage2(self) -> EquivalenceFilter | None:
        return self._stage2

    def is_equivalent(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> FilterVerdict:
        """Run Stage 1 equivalence rules, veto guards, then Stage 2 SLM classifier."""
        stage1_verdict: FilterVerdict | None = None
        if self._stage1 is not None:
            stage1_verdict = self._stage1.is_equivalent(mutant, context)
            if stage1_verdict.is_equivalent:
                return stage1_verdict
            if self._veto_guards_enabled:
                veto_fn = getattr(self._stage1, "check_non_equivalent_veto", None)
                if callable(veto_fn):
                    veto_reason = veto_fn(mutant, context)
                    if veto_reason:
                        return FilterVerdict(
                            is_equivalent=False,
                            stage="stage1_ast",
                            confidence=1.0,
                            reason=str(veto_reason),
                        )

        if self._stage2 is not None:
            return self._stage2.is_equivalent(mutant, context)

        if stage1_verdict is not None:
            return stage1_verdict

        return FilterVerdict(
            is_equivalent=False,
            stage="none",
            confidence=0.0,
            reason="filter_disabled",
        )


def build_equivalence_filter(
    cfg: EqFilterConfig,
    slm_client: ModelClient | None = None,
    *,
    seed: int | None = None,
) -> EquivalenceFilter:
    """Factory building any of the 4 C2 ablation combinations from ``EqFilterConfig``.

    Combinations:
    - ``stage1=True,  stage2=True``  -> ``TwoStageEquivalenceFilter(Ast, Slm)``
    - ``stage1=True,  stage2=False`` -> ``AstEquivalenceFilter()``
    - ``stage1=False, stage2=True``  -> ``SlmEquivalenceFilter(slm_client, ...)``
    - ``stage1=False, stage2=False`` -> ``NoOpEquivalenceFilter()``
    """
    stage1: EquivalenceFilter | None = AstEquivalenceFilter() if cfg.stage1_enabled else None
    stage2: EquivalenceFilter | None = None
    if cfg.stage2_enabled:
        if slm_client is None:
            raise ValueError("slm_client is required when eq_filter.stage2_enabled is True")
        stage2 = SlmEquivalenceFilter(
            client=slm_client,
            confidence_threshold=cfg.confidence_threshold,
            seed=seed,
            self_consistency_passes=cfg.self_consistency_passes,
        )

    if stage1 is not None and stage2 is not None:
        return TwoStageEquivalenceFilter(
            stage1=stage1,
            stage2=stage2,
            veto_guards_enabled=cfg.veto_guards_enabled,
        )
    if stage1 is not None:
        return stage1
    if stage2 is not None:
        return stage2
    return NoOpEquivalenceFilter()


__all__ = [
    "CachedEquivalenceFilter",
    "SlmEquivalenceFilter",
    "TwoStageEquivalenceFilter",
    "build_equivalence_filter",
    "parse_slm_verdict_json",
]
