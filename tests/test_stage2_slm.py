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


class TestC2V2Upgrades:
    def test_counterexample_overrides_contradictory_equivalent_true(self) -> None:
        raw = (
            '{"counterexample": "divide(1, 0)", "equivalent": true, '
            '"confidence": 0.95, "reason": "looks similar"}'
        )
        parsed = parse_slm_verdict_json(raw)
        assert parsed is not None
        eq, conf, reason = parsed
        assert eq is False
        assert conf == pytest.approx(0.95)
        assert "counterexample_found: divide(1, 0)" in reason

        null_ce = (
            '{"counterexample": null, "equivalent": true, '
            '"confidence": 0.92, "reason": "proved equivalent"}'
        )
        assert parse_slm_verdict_json(null_ce) == (True, 0.92, "proved equivalent")

    @pytest.mark.parametrize(
        ("orig_line", "mut_line", "expected_veto"),
        [
            (
                '    raise ValueError("bad input")',
                '    raise ValueError("XXbad inputXX")',
                "veto_raise_exception_observable",
            ),
            (
                "def foo(limit=5):",
                "def foo(limit=6):",
                "veto_default_param_literal",
            ),
            (
                "    return mapping['S']",
                "    return mapping['s']",
                "veto_key_or_string_literal",
            ),
            (
                "    target = None",
                '    target = ""',
                "veto_none_constant_swap",
            ),
        ],
    )
    def test_veto_guards_short_circuit_stage2_with_zero_slm_calls(
        self, orig_line: str, mut_line: str, expected_veto: str
    ) -> None:
        client = FakeModelClient(
            ['{"equivalent": true, "confidence": 0.99, "reason": "should not be called"}'],
            tier=Tier.SLM,
        )
        two_stage = TwoStageEquivalenceFilter(
            stage1=AstEquivalenceFilter(),
            stage2=SlmEquivalenceFilter(client, confidence_threshold=0.85),
            veto_guards_enabled=True,
        )
        mutant = Mutant(
            mutant_id="m_veto",
            file_path=Path("nonexistent_demo.py"),
            lineno=1,
            original_line=orig_line,
            mutated_line=mut_line,
        )
        verdict = two_stage.is_equivalent(mutant)
        assert verdict.is_equivalent is False
        assert verdict.stage == "stage1_ast"
        assert verdict.reason == expected_veto
        assert len(client.calls) == 0

    def test_clamp_boundary_not_vetoed_still_reaches_stage2(self) -> None:
        client = FakeModelClient(
            ['{"counterexample": null, "equivalent": true, "confidence": 0.93, "reason": "eq"}'],
            tier=Tier.SLM,
        )
        two_stage = TwoStageEquivalenceFilter(
            stage1=AstEquivalenceFilter(),
            stage2=SlmEquivalenceFilter(client, confidence_threshold=0.85),
            veto_guards_enabled=True,
        )
        verdict = two_stage.is_equivalent(_semantic_mutant(), _sample_context())
        assert verdict.is_equivalent is True
        assert verdict.stage == "stage2_slm"
        assert len(client.calls) == 1

    def test_bytecode_tce_detects_constant_folding(self) -> None:
        ast_filter = AstEquivalenceFilter()
        mutant = Mutant(
            mutant_id="m_tce",
            file_path=Path("nonexistent_tce.py"),
            lineno=1,
            original_line="SECONDS_PER_HOUR = 60 * 60",
            mutated_line="SECONDS_PER_HOUR = 3600",
        )
        verdict = ast_filter.is_equivalent(mutant)
        assert verdict.is_equivalent is True
        assert verdict.stage == "stage1_ast"
        assert "bytecode_tce" in verdict.reason

    def test_self_consistency_rejects_disagreement_on_pass2(self) -> None:
        client = FakeModelClient(
            [
                '{"equivalent": true, "confidence": 0.95, "reason": "pass1"}',
                '{"equivalent": false, "confidence": 0.80, "reason": "found edge case"}',
            ],
            tier=Tier.SLM,
        )
        flt = SlmEquivalenceFilter(
            client,
            confidence_threshold=0.85,
            seed=42,
            self_consistency_passes=2,
        )
        verdict = flt.is_equivalent(_semantic_mutant(), _sample_context())
        assert verdict.is_equivalent is False
        assert verdict.slm_calls == 2
        assert "self_consistency_disagree" in verdict.reason

    def test_cached_equivalence_filter_returns_zero_charge_on_hit(self) -> None:
        from pymutroute.mutation import CachedEquivalenceFilter

        client = FakeModelClient(
            ['{"equivalent": true, "confidence": 0.96, "reason": "eq"}'],
            tier=Tier.SLM,
        )
        cached = CachedEquivalenceFilter(SlmEquivalenceFilter(client, confidence_threshold=0.85))
        first = cached.is_equivalent(_semantic_mutant(), _sample_context())
        second = cached.is_equivalent(_semantic_mutant(), _sample_context())

        assert first.is_equivalent is True
        assert first.slm_calls == 1
        assert second.is_equivalent is True
        assert second.slm_calls == 0
        assert second.cost_usd == 0.0
        assert cached.cache_hits == 1
        assert len(client.calls) == 1

