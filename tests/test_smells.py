"""Tests for AST test smell detector and regression-gated refactoring (P4.9)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pymutroute.models.fake import FakeModelClient
from pymutroute.smells import (
    ALL_SMELL_KINDS,
    SMELL_ASSERTION_ROULETTE,
    SMELL_CONDITIONAL_TEST_LOGIC,
    SMELL_DUPLICATE_ASSERT,
    SMELL_EAGER_TEST,
    SMELL_MAGIC_NUMBER,
    SMELL_MYSTERY_GUEST,
    SMELL_SENSITIVE_EQUALITY,
    GateMetrics,
    RegressionGate,
    TestSmellRefactorer,
    detect_smells_in_dir,
    detect_smells_in_source,
)
from pymutroute.types import CoverageReport, ErrorKind, RunResult, Tier


class _MappedRunner:
    """Deterministic fake TestRunner keyed by test file content substring."""

    def __init__(self, resolver: dict[str, RunResult]) -> None:
        self._resolver = resolver
        self.calls: list[Path] = []

    def run(
        self,
        project_dir: Path,
        test_file: Path,
        *,
        source_pkg: str,
        timeout_s: float = 30.0,
    ) -> RunResult:
        del project_dir, source_pkg, timeout_s
        self.calls.append(test_file)
        text = test_file.read_text(encoding="utf-8")
        for needle, result in self._resolver.items():
            if needle in text:
                return result
        return RunResult(
            passed=True,
            exit_code=0,
            error_kind=ErrorKind.NONE,
            tests_passed=1,
            coverage=CoverageReport(line_coverage_pct=80.0, branch_coverage_pct=70.0),
        )


def test_detects_all_seven_smell_kinds_and_clean_counterparts() -> None:
    smelly_src = """
from pathlib import Path
import os

def test_bad_stuff():
    x = compute_a(1)
    y = compute_b(x)
    z = compute_c(y)
    w = compute_d(z)
    assert x == 42
    assert x == 42
    if w > 0:
        assert str(y) == "ok"
    data = open("secret.txt").read()
    _ = os.environ.get("HOME")
    _ = Path("a.txt").read_text()
"""
    report = detect_smells_in_source(smelly_src, "test_sample.py")
    counts = report.counts_by_kind()
    assert report.test_functions == 1
    assert set(counts.keys()) == set(ALL_SMELL_KINDS)
    assert counts[SMELL_ASSERTION_ROULETTE] == 1
    assert counts[SMELL_EAGER_TEST] == 1
    assert counts[SMELL_MAGIC_NUMBER] == 2
    assert counts[SMELL_DUPLICATE_ASSERT] == 1
    assert counts[SMELL_CONDITIONAL_TEST_LOGIC] == 1
    assert counts[SMELL_SENSITIVE_EQUALITY] == 1
    assert counts[SMELL_MYSTERY_GUEST] == 1

    clean_src = """
EXPECTED = 42

def test_clean_with_fixture(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("ok")
    res = compute_a(1)
    assert res == EXPECTED, f"Expected {EXPECTED}, got {res}"
"""
    clean_report = detect_smells_in_source(clean_src, "test_clean.py")
    assert clean_report.test_functions == 1
    assert clean_report.total_smells == 0


def test_detect_smells_in_dir_and_syntax_error_handling(tmp_path: Path) -> None:
    (tmp_path / "test_a.py").write_text("def test_x():\n    assert f() == 99\n", encoding="utf-8")
    (tmp_path / "test_bad.py").write_text("def test_broken(:\n    pass\n", encoding="utf-8")

    suite = detect_smells_in_dir(tmp_path)
    assert suite.total_files == 2
    assert suite.total_test_functions == 1
    assert suite.total_smells == 1
    assert suite.smells_per_test == 1.0
    assert suite.counts_by_kind()[SMELL_MAGIC_NUMBER] == 1
    assert any(r.parse_error.startswith("SyntaxError") for r in suite.file_reports)

    with pytest.raises(FileNotFoundError):
        detect_smells_in_dir(tmp_path / "missing")


def test_regression_gate_verify_rules() -> None:
    gate = RegressionGate()
    base = GateMetrics(
        passed=True,
        tests_passed=4,
        tests_failed=0,
        tests_errored=0,
        line_coverage_pct=85.0,
        branch_coverage_pct=75.0,
        mutation_score_pct=80.0,
        smell_count=3,
    )

    ok = GateMetrics(
        passed=True,
        tests_passed=4,
        tests_failed=0,
        tests_errored=0,
        line_coverage_pct=85.0,
        branch_coverage_pct=76.0,
        mutation_score_pct=80.0,
        smell_count=1,
    )
    assert gate.verify(base, ok).accepted is True

    failing = GateMetrics(
        passed=False,
        tests_passed=3,
        tests_failed=1,
        tests_errored=0,
        line_coverage_pct=90.0,
        branch_coverage_pct=80.0,
        mutation_score_pct=85.0,
        smell_count=0,
    )
    assert gate.verify(base, failing).accepted is False

    cov_drop = GateMetrics(
        passed=True,
        tests_passed=4,
        tests_failed=0,
        tests_errored=0,
        line_coverage_pct=80.0,
        branch_coverage_pct=75.0,
        mutation_score_pct=80.0,
        smell_count=0,
    )
    assert "Line coverage regressed" in gate.verify(base, cov_drop).reason

    ms_drop = GateMetrics(
        passed=True,
        tests_passed=4,
        tests_failed=0,
        tests_errored=0,
        line_coverage_pct=85.0,
        branch_coverage_pct=75.0,
        mutation_score_pct=72.0,
        smell_count=0,
    )
    assert "Mutation score regressed" in gate.verify(base, ms_drop).reason

    no_smell_drop = GateMetrics(
        passed=True,
        tests_passed=4,
        tests_failed=0,
        tests_errored=0,
        line_coverage_pct=85.0,
        branch_coverage_pct=75.0,
        mutation_score_pct=80.0,
        smell_count=3,
    )
    assert gate.verify(base, no_smell_drop).accepted is False


def test_refactorer_applies_improvement_and_rolls_back_on_regression(tmp_path: Path) -> None:
    test_file = tmp_path / "test_demo.py"
    original = (
        "def test_calc():\n"
        "    assert 1 + 2 == 4\n"
        "    assert 2 + 2 == 6\n"
    )
    test_file.write_text(original, encoding="utf-8")

    # Case 1: SLM proposes a clean version that preserves coverage & reduces smells
    refactored_clean = (
        "```python\n"
        "FOUR = 1 + 2 + 1\n"
        "def test_calc():\n"
        '    assert 2 + 2 == FOUR, "sum mismatch"\n'
        "```"
    )
    runner = _MappedRunner(
        {
            "FOUR = 1 + 2 + 1": RunResult(
                passed=True,
                exit_code=0,
                error_kind=ErrorKind.NONE,
                tests_passed=1,
                coverage=CoverageReport(line_coverage_pct=90.0, branch_coverage_pct=80.0),
            ),
            "assert 1 + 2 == 4": RunResult(
                passed=True,
                exit_code=0,
                error_kind=ErrorKind.NONE,
                tests_passed=1,
                coverage=CoverageReport(line_coverage_pct=90.0, branch_coverage_pct=80.0),
            ),
        }
    )
    client_ok = FakeModelClient(tier=Tier.SLM, responses=[refactored_clean])
    refactorer = TestSmellRefactorer(client_ok, runner)
    res_ok = refactorer.refactor_file(tmp_path, test_file, source_pkg="pkg")
    assert res_ok.applied is True
    assert res_ok.smells_before == 3  # 1 roulette + 2 magic numbers (4, 6)
    assert res_ok.smells_after == 0
    assert "FOUR = 1 + 2 + 1" in test_file.read_text(encoding="utf-8")

    # Case 2: Coverage drops -> must roll back original test file
    test_file.write_text(original, encoding="utf-8")
    regressed_clean = (
        "```python\n"
        "def test_calc():\n"
        '    assert True, "weakened"\n'
        "```"
    )
    runner_drop = _MappedRunner(
        {
            "weakened": RunResult(
                passed=True,
                exit_code=0,
                error_kind=ErrorKind.NONE,
                tests_passed=1,
                coverage=CoverageReport(line_coverage_pct=40.0, branch_coverage_pct=30.0),
            ),
            "assert 1 + 2 == 4": RunResult(
                passed=True,
                exit_code=0,
                error_kind=ErrorKind.NONE,
                tests_passed=1,
                coverage=CoverageReport(line_coverage_pct=90.0, branch_coverage_pct=80.0),
            ),
        }
    )
    client_bad = FakeModelClient(tier=Tier.SLM, responses=[regressed_clean])
    res_bad = TestSmellRefactorer(client_bad, runner_drop).refactor_file(
        tmp_path, test_file, source_pkg="pkg"
    )
    assert res_bad.applied is False
    assert test_file.read_text(encoding="utf-8") == original


def test_regression_gate_skips_baseline_when_smells_do_not_drop(tmp_path: Path) -> None:
    test_file = tmp_path / "test_same.py"
    original = "def test_x():\n    assert 1 + 2 == 4\n"
    test_file.write_text(original, encoding="utf-8")
    candidate = "def test_x():\n    assert 1 + 2 == 5\n"

    runner = _MappedRunner({})
    gate = RegressionGate()
    verdict = gate.evaluate_and_apply(
        tmp_path,
        test_file,
        candidate,
        source_pkg="pkg",
        runner=runner,
    )
    assert verdict.accepted is False
    assert "Smells did not decrease" in verdict.reason
    assert runner.calls == []
    assert test_file.read_text(encoding="utf-8") == original


def test_regression_gate_restores_original_on_candidate_exception(tmp_path: Path) -> None:
    test_file = tmp_path / "test_err.py"
    original = "def test_x():\n    assert 1 + 2 == 4\n"
    test_file.write_text(original, encoding="utf-8")
    candidate = 'FOUR = 4\ndef test_x():\n    assert 1 + 2 == FOUR, "msg"\n'

    class _BoomOnCandidateRunner:
        def __init__(self) -> None:
            self.calls = 0

        def run(
            self,
            project_dir: Path,
            test_file: Path,
            *,
            source_pkg: str,
            timeout_s: float = 30.0,
        ) -> RunResult:
            del project_dir, test_file, source_pkg, timeout_s
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("candidate sandbox crash")
            return RunResult(
                passed=True,
                exit_code=0,
                error_kind=ErrorKind.NONE,
                tests_passed=1,
                coverage=CoverageReport(line_coverage_pct=90.0, branch_coverage_pct=80.0),
            )

    gate = RegressionGate()
    with pytest.raises(RuntimeError, match="candidate sandbox crash"):
        gate.evaluate_and_apply(
            tmp_path,
            test_file,
            candidate,
            source_pkg="pkg",
            runner=_BoomOnCandidateRunner(),
        )
    assert test_file.read_text(encoding="utf-8") == original
