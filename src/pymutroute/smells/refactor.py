"""Safe test-smell refactoring with a strict non-regression gate (P4.9)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pymutroute.agent.code_extract import extract_python_code, validate_python_syntax
from pymutroute.models.base import ModelClient
from pymutroute.runner.base import TestRunner
from pymutroute.smells.detector import TestSmell, detect_smells_in_source
from pymutroute.types import Message

_REFACTOR_SYSTEM_PROMPT = (
    "You are an expert Python test engineer. Refactor the given pytest test file to eliminate "
    "the listed test smells (e.g., add informative assertion messages, extract magic numbers into "
    "named constants, split eager tests, replace conditional loops with @pytest.mark.parametrize, "
    "avoid str()/repr() comparisons, and use pytest fixtures such as tmp_path). "
    "Preserve 100% of test assertions' fault-detection strength and line/branch coverage. "
    "Return ONLY the complete refactored Python file inside a single ```python code block."
)


@dataclass(frozen=True)
class GateMetrics:
    """Execution, coverage, mutation, and smell metrics evaluated by ``RegressionGate``."""

    passed: bool
    tests_passed: int
    tests_failed: int
    tests_errored: int
    line_coverage_pct: float
    branch_coverage_pct: float
    mutation_score_pct: float | None = None
    smell_count: int = 0


@dataclass(frozen=True)
class GateVerdict:
    """Decision returned by ``RegressionGate.verify`` / ``evaluate_and_apply``."""

    accepted: bool
    reason: str
    baseline: GateMetrics
    candidate: GateMetrics


@dataclass(frozen=True)
class RefactorResult:
    """Outcome of refactoring a single test file with SLM + ``RegressionGate``."""

    file_path: str
    applied: bool
    smells_before: int
    smells_after: int
    model_calls: int
    cost_usd: float
    verdict: GateVerdict | None = None


class RegressionGate:
    """Strict non-regression gate ensuring refactored tests preserve pass/coverage/MS."""

    def verify(
        self,
        baseline: GateMetrics,
        candidate: GateMetrics,
        *,
        coverage_tolerance_pct: float = 0.0,
        require_smell_reduction: bool = True,
    ) -> GateVerdict:
        """Compare candidate metrics against baseline and decide whether to accept."""
        if (
            not candidate.passed
            or candidate.tests_passed <= 0
            or candidate.tests_failed > 0
            or candidate.tests_errored > 0
        ):
            return GateVerdict(
                accepted=False,
                reason=(
                    f"Test execution regression (passed={candidate.passed}, "
                    f"tests_passed={candidate.tests_passed}, failed={candidate.tests_failed}, "
                    f"errored={candidate.tests_errored})."
                ),
                baseline=baseline,
                candidate=candidate,
            )

        if candidate.line_coverage_pct + coverage_tolerance_pct < baseline.line_coverage_pct:
            return GateVerdict(
                accepted=False,
                reason=(
                    f"Line coverage regressed ({candidate.line_coverage_pct:.2f}% < "
                    f"baseline {baseline.line_coverage_pct:.2f}%)."
                ),
                baseline=baseline,
                candidate=candidate,
            )

        if candidate.branch_coverage_pct + coverage_tolerance_pct < baseline.branch_coverage_pct:
            return GateVerdict(
                accepted=False,
                reason=(
                    f"Branch coverage regressed ({candidate.branch_coverage_pct:.2f}% < "
                    f"baseline {baseline.branch_coverage_pct:.2f}%)."
                ),
                baseline=baseline,
                candidate=candidate,
            )

        if (
            baseline.mutation_score_pct is not None
            and candidate.mutation_score_pct is not None
            and candidate.mutation_score_pct + coverage_tolerance_pct < baseline.mutation_score_pct
        ):
            return GateVerdict(
                accepted=False,
                reason=(
                    f"Mutation score regressed ({candidate.mutation_score_pct:.2f}% < "
                    f"baseline {baseline.mutation_score_pct:.2f}%)."
                ),
                baseline=baseline,
                candidate=candidate,
            )

        if require_smell_reduction and candidate.smell_count >= baseline.smell_count:
            return GateVerdict(
                accepted=False,
                reason=(
                    f"Smells did not decrease ({candidate.smell_count} >= "
                    f"baseline {baseline.smell_count})."
                ),
                baseline=baseline,
                candidate=candidate,
            )

        return GateVerdict(
            accepted=True,
            reason=(
                f"Accepted: smells {baseline.smell_count} -> {candidate.smell_count} "
                f"with non-regressing pass/coverage/MS."
            ),
            baseline=baseline,
            candidate=candidate,
        )

    def evaluate_and_apply(
        self,
        project_dir: Path,
        test_file: Path,
        candidate_source: str,
        *,
        source_pkg: str,
        runner: TestRunner,
        timeout_s: float = 30.0,
        mutation_score_fn: Callable[[Path], float] | None = None,
        coverage_tolerance_pct: float = 0.0,
    ) -> GateVerdict:
        """Validate candidate on disk against baseline; automatically rolls back on rejection."""
        original_source = test_file.read_text(encoding="utf-8")
        base_smells = detect_smells_in_source(original_source, test_file).total_smells
        cand_smells = detect_smells_in_source(candidate_source, test_file).total_smells

        syntax_ok, syntax_err = validate_python_syntax(candidate_source)
        if not syntax_ok:
            empty = GateMetrics(
                passed=False,
                tests_passed=0,
                tests_failed=0,
                tests_errored=1,
                line_coverage_pct=0.0,
                branch_coverage_pct=0.0,
                smell_count=cand_smells,
            )
            base_placeholder = GateMetrics(
                passed=True,
                tests_passed=0,
                tests_failed=0,
                tests_errored=0,
                line_coverage_pct=0.0,
                branch_coverage_pct=0.0,
                smell_count=base_smells,
            )
            return GateVerdict(
                accepted=False,
                reason=f"Candidate rejected prior to execution: {syntax_err}",
                baseline=base_placeholder,
                candidate=empty,
            )

        if cand_smells >= base_smells:
            base_placeholder = GateMetrics(
                passed=True,
                tests_passed=0,
                tests_failed=0,
                tests_errored=0,
                line_coverage_pct=0.0,
                branch_coverage_pct=0.0,
                smell_count=base_smells,
            )
            cand_early = GateMetrics(
                passed=True,
                tests_passed=0,
                tests_failed=0,
                tests_errored=0,
                line_coverage_pct=0.0,
                branch_coverage_pct=0.0,
                smell_count=cand_smells,
            )
            return GateVerdict(
                accepted=False,
                reason=f"Smells did not decrease ({cand_smells} >= baseline {base_smells}).",
                baseline=base_placeholder,
                candidate=cand_early,
            )

        base_run = runner.run(project_dir, test_file, source_pkg=source_pkg, timeout_s=timeout_s)
        base_ms = mutation_score_fn(test_file) if mutation_score_fn is not None else None
        baseline = GateMetrics(
            passed=base_run.passed,
            tests_passed=base_run.tests_passed,
            tests_failed=base_run.tests_failed,
            tests_errored=base_run.tests_errored,
            line_coverage_pct=base_run.coverage.line_coverage_pct,
            branch_coverage_pct=base_run.coverage.branch_coverage_pct,
            mutation_score_pct=base_ms,
            smell_count=base_smells,
        )

        try:
            test_file.write_text(candidate_source, encoding="utf-8")
            cand_run = runner.run(
                project_dir, test_file, source_pkg=source_pkg, timeout_s=timeout_s
            )
            cand_ms = (
                mutation_score_fn(test_file)
                if mutation_score_fn is not None and cand_run.passed
                else None
            )
        except Exception:
            test_file.write_text(original_source, encoding="utf-8")
            raise

        candidate = GateMetrics(
            passed=cand_run.passed,
            tests_passed=cand_run.tests_passed,
            tests_failed=cand_run.tests_failed,
            tests_errored=cand_run.tests_errored,
            line_coverage_pct=cand_run.coverage.line_coverage_pct,
            branch_coverage_pct=cand_run.coverage.branch_coverage_pct,
            mutation_score_pct=cand_ms,
            smell_count=cand_smells,
        )

        verdict = self.verify(
            baseline,
            candidate,
            coverage_tolerance_pct=coverage_tolerance_pct,
            require_smell_reduction=True,
        )
        if not verdict.accepted:
            test_file.write_text(original_source, encoding="utf-8")
        return verdict


def _build_refactor_messages(source: str, smells: tuple[TestSmell, ...]) -> list[Message]:
    smell_lines = "\n".join(
        f"- Line {s.lineno} [{s.kind}] in {s.test_name}: {s.detail}" for s in smells
    )
    user_content = (
        f"Detected test smells:\n{smell_lines}\n\n"
        f"Original test file:\n```python\n{source}\n```"
    )
    return [
        Message(role="system", content=_REFACTOR_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


class TestSmellRefactorer:
    """Refactor detected test smells via local SLM guarded by ``RegressionGate``."""

    __test__ = False

    def __init__(
        self,
        client: ModelClient,
        runner: TestRunner,
        *,
        gate: RegressionGate | None = None,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        seed: int | None = 42,
    ) -> None:
        self._client = client
        self._runner = runner
        self._gate = gate or RegressionGate()
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._seed = seed

    def refactor_file(
        self,
        project_dir: Path,
        test_file: Path,
        *,
        source_pkg: str,
        timeout_s: float = 30.0,
        mutation_score_fn: Callable[[Path], float] | None = None,
    ) -> RefactorResult:
        """Refactor smells in ``test_file``; leaves file untouched when no improvement passes."""
        original = test_file.read_text(encoding="utf-8")
        report = detect_smells_in_source(original, test_file)
        if report.total_smells == 0:
            return RefactorResult(
                file_path=str(test_file).replace("\\", "/"),
                applied=False,
                smells_before=0,
                smells_after=0,
                model_calls=0,
                cost_usd=0.0,
                verdict=None,
            )

        completion = self._client.complete(
            _build_refactor_messages(original, report.smells),
            max_tokens=self._max_tokens,
            temperature=self._temperature,
            seed=self._seed,
            task_id=f"smell_refactor:{test_file.name}",
        )
        candidate = extract_python_code(completion.text)
        verdict = self._gate.evaluate_and_apply(
            project_dir,
            test_file,
            candidate,
            source_pkg=source_pkg,
            runner=self._runner,
            timeout_s=timeout_s,
            mutation_score_fn=mutation_score_fn,
        )
        smells_after = (
            verdict.candidate.smell_count if verdict.accepted else report.total_smells
        )
        return RefactorResult(
            file_path=str(test_file).replace("\\", "/"),
            applied=verdict.accepted,
            smells_before=report.total_smells,
            smells_after=smells_after,
            model_calls=1,
            cost_usd=completion.cost_usd,
            verdict=verdict,
        )


__all__ = [
    "GateMetrics",
    "GateVerdict",
    "RefactorResult",
    "RegressionGate",
    "TestSmellRefactorer",
]
