"""Unit tests for C2 Stage 2 SLM equivalent mutant filter and TwoStageEquivalenceFilter."""

from __future__ import annotations

from pathlib import Path

import pytest

from pymutroute.config import EqFilterConfig
from pymutroute.models.fake import FakeModelClient
from pymutroute.mutation import (
    AstEquivalenceFilter,
    NoOpEquivalenceFilter,
    SlmEquivalenceFilter,
    TwoStageEquivalenceFilter,
    build_equivalence_filter,
    parse_slm_verdict_json,
)
from pymutroute.types import CodeContext, Message, Mutant, Symbol, Tier


def _sample_symbol() -> Symbol:
    return Symbol(
        name="clamp",
        qualname="clamp",
        module="mini_calc.ops",
        file_path=Path("mini_calc/ops.py"),
        lineno=18,
        end_lineno=26,
    )


def _sample_context() -> CodeContext:
    return CodeContext(
        target=_sample_symbol(),
        source=(
            "def clamp(value: float, low: float, high: float) -> float:\n"
            "    if value < low:\n"
            "        return low\n"
            "    return value\n"
        ),
    )


def _semantic_mutant() -> Mutant:
    return Mutant(
        mutant_id="m_sem_1",
        file_path=Path("mini_calc/ops.py"),
        lineno=19,
        original_line="    if value < low:",
        mutated_line="    if value <= low:",
        operator="CompareOp",
    )


def _docstring_mutant() -> Mutant:
    return Mutant(
        mutant_id="m_doc_1",
        file_path=Path("mini_calc/ops.py"),
        lineno=19,
        original_line='    """Clamp value."""',
        mutated_line='    """XXClamp value.XX"""',
        operator="StringLiteral",
    )


class TestParseSlmVerdictJson:
    def test_parses_plain_json(self) -> None:
        raw = '{"equivalent": true, "confidence": 0.92, "reason": "boundary returns low"}'
        assert parse_slm_verdict_json(raw) == (True, 0.92, "boundary returns low")

    def test_parses_markdown_fenced_json(self) -> None:
        raw = (
            "Here is my analysis:\n"
            "```json\n"
            '{"equivalent": true, "confidence": 0.9, "reason": "same return value"}\n'
            "```\n"
        )
        assert parse_slm_verdict_json(raw) == (True, 0.9, "same return value")

    def test_clamps_out_of_range_confidence(self) -> None:
        raw = '{"equivalent": true, "confidence": 1.5, "reason": "clamped"}'
        assert parse_slm_verdict_json(raw) == (True, 1.0, "clamped")

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "not json at all",
            '{"equivalent": "yes", "confidence": 0.9, "reason": "wrong type"}',
            '{"equivalent": true, "confidence": true, "reason": "bool confidence"}',
            '{"equivalent": true, "confidence": NaN, "reason": "nan confidence"}',
            '{"equivalent": true, "confidence": Infinity, "reason": "inf confidence"}',
            '{"equivalent": true, "confidence": -Infinity, "reason": "ninf confidence"}',
            '{"equivalent": true, "reason": "missing confidence"}',
            "[1, 2, 3]",
        ],
    )
    def test_rejects_malformed_or_invalid_schema(self, raw: str) -> None:
        assert parse_slm_verdict_json(raw) is None


class TestSlmEquivalenceFilter:
    def test_returns_true_when_equivalent_and_above_threshold(self) -> None:
        client = FakeModelClient(
            ['{"equivalent": true, "confidence": 0.91, "reason": "value == low returns low"}'],
            tier=Tier.SLM,
        )
        flt = SlmEquivalenceFilter(client, confidence_threshold=0.85)
        verdict = flt.is_equivalent(_semantic_mutant(), _sample_context())

        assert verdict.is_equivalent is True
        assert verdict.stage == "stage2_slm"
        assert verdict.confidence == pytest.approx(0.91)
        assert len(client.calls) == 1
        assert "clamp" in client.calls[0][1].content

    def test_conservative_false_when_confidence_below_threshold(self) -> None:
        client = FakeModelClient(
            ['{"equivalent": true, "confidence": 0.72, "reason": "uncertain"}'],
            tier=Tier.SLM,
        )
        flt = SlmEquivalenceFilter(client, confidence_threshold=0.85)
        verdict = flt.is_equivalent(_semantic_mutant())

        assert verdict.is_equivalent is False
        assert verdict.stage == "stage2_slm"
        assert verdict.confidence == pytest.approx(0.72)
        assert "below_confidence_threshold" in verdict.reason

    def test_conservative_false_on_malformed_json(self) -> None:
        client = FakeModelClient(["Sorry, I cannot determine this."], tier=Tier.SLM)
        flt = SlmEquivalenceFilter(client, confidence_threshold=0.85)
        verdict = flt.is_equivalent(_semantic_mutant())

        assert verdict.is_equivalent is False
        assert verdict.stage == "stage2_slm"
        assert verdict.confidence == 0.0
        assert verdict.reason == "invalid_json_conservative_false"

    def test_conservative_false_on_client_exception(self) -> None:
        def _boom(_messages: list[Message]) -> str:
            raise RuntimeError("endpoint timeout")

        client = FakeModelClient(_boom, tier=Tier.SLM)
        flt = SlmEquivalenceFilter(client, confidence_threshold=0.85)
        verdict = flt.is_equivalent(_semantic_mutant())

        assert verdict.is_equivalent is False
        assert verdict.stage == "stage2_slm"
        assert verdict.confidence == 0.0
        assert "slm_client_error" in verdict.reason

    def test_rejects_invalid_threshold(self) -> None:
        client = FakeModelClient(["{}"], tier=Tier.SLM)
        with pytest.raises(ValueError, match="confidence_threshold"):
            SlmEquivalenceFilter(client, confidence_threshold=1.2)


class TestTwoStageEquivalenceFilter:
    def test_short_circuits_stage1_without_calling_slm(self) -> None:
        client = FakeModelClient(
            ['{"equivalent": false, "confidence": 0.99, "reason": "should not be called"}'],
            tier=Tier.SLM,
        )
        two_stage = TwoStageEquivalenceFilter(
            stage1=AstEquivalenceFilter(),
            stage2=SlmEquivalenceFilter(client, confidence_threshold=0.85),
        )
        verdict = two_stage.is_equivalent(_docstring_mutant())

        assert verdict.is_equivalent is True
        assert verdict.stage == "stage1_ast"
        assert len(client.calls) == 0

    def test_falls_through_to_stage2_when_stage1_returns_false(self) -> None:
        client = FakeModelClient(
            ['```json\n{"equivalent": true, "confidence": 0.95, "reason": "semantic eq"}\n```'],
            tier=Tier.SLM,
        )
        two_stage = TwoStageEquivalenceFilter(
            stage1=AstEquivalenceFilter(),
            stage2=SlmEquivalenceFilter(client, confidence_threshold=0.85),
        )
        verdict = two_stage.is_equivalent(_semantic_mutant(), _sample_context())

        assert verdict.is_equivalent is True
        assert verdict.stage == "stage2_slm"
        assert len(client.calls) == 1

    def test_both_stages_none_returns_disabled_verdict(self) -> None:
        two_stage = TwoStageEquivalenceFilter(stage1=None, stage2=None)
        verdict = two_stage.is_equivalent(_semantic_mutant())
        assert verdict.is_equivalent is False
        assert verdict.stage == "none"


class TestBuildEquivalenceFilter:
    def test_all_four_ablation_combinations(self) -> None:
        client = FakeModelClient(["{}"], tier=Tier.SLM)

        both = build_equivalence_filter(
            EqFilterConfig(stage1_enabled=True, stage2_enabled=True, confidence_threshold=0.85),
            slm_client=client,
        )
        assert isinstance(both, TwoStageEquivalenceFilter)
        assert isinstance(both.stage1, AstEquivalenceFilter)
        assert isinstance(both.stage2, SlmEquivalenceFilter)

        stage1_only = build_equivalence_filter(
            EqFilterConfig(stage1_enabled=True, stage2_enabled=False),
            slm_client=None,
        )
        assert isinstance(stage1_only, AstEquivalenceFilter)

        stage2_only = build_equivalence_filter(
            EqFilterConfig(stage1_enabled=False, stage2_enabled=True, confidence_threshold=0.8),
            slm_client=client,
        )
        assert isinstance(stage2_only, SlmEquivalenceFilter)
        assert stage2_only.confidence_threshold == pytest.approx(0.8)

        noop = build_equivalence_filter(
            EqFilterConfig(stage1_enabled=False, stage2_enabled=False),
            slm_client=None,
        )
        assert isinstance(noop, NoOpEquivalenceFilter)

    def test_stage2_enabled_without_client_raises(self) -> None:
        with pytest.raises(ValueError, match="slm_client is required"):
            build_equivalence_filter(
                EqFilterConfig(stage1_enabled=True, stage2_enabled=True),
                slm_client=None,
            )
