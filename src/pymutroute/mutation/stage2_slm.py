"""Stage 2 SLM-based semantic equivalent mutant classifier and two-stage filter (C2 Stage 2)."""

from __future__ import annotations

import json
import logging
import math
import re
from typing import Any

from pymutroute.config import EqFilterConfig
from pymutroute.models.base import ModelClient
from pymutroute.mutation.base import EquivalenceFilter
from pymutroute.mutation.stage1_rules import AstEquivalenceFilter, NoOpEquivalenceFilter
from pymutroute.types import CodeContext, FilterVerdict, Message, Mutant

logger = logging.getLogger(__name__)

_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)

_SYSTEM_PROMPT = (
    "You are a conservative Python mutation-testing analyst. "
    "Determine whether a code mutant is semantically equivalent to the original code "
    "for ALL possible valid inputs and observable side effects. "
    "When uncertain, always answer false (non-equivalent) so killable mutants are never discarded. "
    'Respond ONLY with a JSON object: {"equivalent": bool, "confidence": float, "reason": str}.'
)


def _build_stage2_messages(mutant: Mutant, context: CodeContext | None) -> list[Message]:
    """Build a concise prompt asking the SLM to judge semantic equivalence."""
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
        'Return ONLY JSON: {"equivalent": true|false, "confidence": 0.0-1.0, '
        '"reason": "short explanation"}'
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


def parse_slm_verdict_json(raw_text: str) -> tuple[bool, float, str] | None:
    """Safely parse ``{"equivalent": bool, "confidence": float, "reason": str}`` from text.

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
        return equivalent, confidence, reason

    return None


class SlmEquivalenceFilter:
    """Stage 2 SLM-based semantic equivalent mutant classifier (C2 Stage 2).

    Precision-first / conservative: returns ``is_equivalent=True`` ONLY when the SLM
    outputs valid JSON with ``equivalent is True`` AND ``confidence >= confidence_threshold``.
    Any malformed output or client error conservatively returns ``is_equivalent=False``.
    """

    def __init__(
        self,
        client: ModelClient,
        confidence_threshold: float = 0.85,
        *,
        max_tokens: int = 256,
        temperature: float = 0.0,
        seed: int | None = None,
    ) -> None:
        if not (0.0 <= confidence_threshold <= 1.0):
            raise ValueError(
                f"confidence_threshold must be within [0.0, 1.0], got {confidence_threshold}"
            )
        self._client = client
        self._confidence_threshold = confidence_threshold
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._seed = seed

    @property
    def confidence_threshold(self) -> float:
        return self._confidence_threshold

    def is_equivalent(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> FilterVerdict:
        """Query the SLM classifier and apply the conservative confidence threshold."""
        messages = _build_stage2_messages(mutant, context)
        try:
            completion = self._client.complete(
                messages,
                max_tokens=self._max_tokens,
                temperature=self._temperature,
                seed=self._seed,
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
            )

        def _make_verdict(
            *,
            is_equivalent: bool,
            confidence: float,
            reason: str,
        ) -> FilterVerdict:
            return FilterVerdict(
                is_equivalent=is_equivalent,
                stage="stage2_slm",
                confidence=confidence,
                reason=reason,
                slm_calls=1,
                prompt_tokens=completion.prompt_tokens,
                completion_tokens=completion.completion_tokens,
                cost_usd=completion.cost_usd,
            )

        parsed = parse_slm_verdict_json(completion.text)
        if parsed is None:
            return _make_verdict(
                is_equivalent=False,
                confidence=0.0,
                reason="invalid_json_conservative_false",
            )

        equivalent, confidence, reason = parsed
        if equivalent and confidence >= self._confidence_threshold:
            return _make_verdict(
                is_equivalent=True,
                confidence=confidence,
                reason=reason or "slm_equivalent",
            )

        if equivalent and confidence < self._confidence_threshold:
            suffix = f" ({reason})" if reason else ""
            return _make_verdict(
                is_equivalent=False,
                confidence=confidence,
                reason=(
                    f"below_confidence_threshold: {confidence:.2f} < "
                    f"{self._confidence_threshold:.2f}{suffix}"
                ),
            )

        return _make_verdict(
            is_equivalent=False,
            confidence=confidence,
            reason=reason or "slm_non_equivalent",
        )


class TwoStageEquivalenceFilter:
    """Two-stage equivalent mutant filter chaining Stage 1 AST rules and Stage 2 SLM (C2).

    Short-circuits immediately when Stage 1 returns ``is_equivalent=True``, avoiding
    unnecessary SLM calls and tokens.
    """

    def __init__(
        self,
        stage1: EquivalenceFilter | None = None,
        stage2: EquivalenceFilter | None = None,
    ) -> None:
        self._stage1 = stage1
        self._stage2 = stage2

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
        """Run Stage 1 first; invoke Stage 2 only when Stage 1 does not mark equivalent."""
        stage1_verdict: FilterVerdict | None = None
        if self._stage1 is not None:
            stage1_verdict = self._stage1.is_equivalent(mutant, context)
            if stage1_verdict.is_equivalent:
                return stage1_verdict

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
        )

    if stage1 is not None and stage2 is not None:
        return TwoStageEquivalenceFilter(stage1=stage1, stage2=stage2)
    if stage1 is not None:
        return stage1
    if stage2 is not None:
        return stage2
    return NoOpEquivalenceFilter()


__all__ = [
    "SlmEquivalenceFilter",
    "TwoStageEquivalenceFilter",
    "build_equivalence_filter",
    "parse_slm_verdict_json",
]
