"""Prompt builders for the 4 phases of the PyMutRoute test-generation agent loop."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from pymutroute.types import CodeContext, CoverageReport, Message, Mutant, RunResult

_AGENT_SYSTEM_PROMPT = (
    "You are an expert Python test engineer writing clean, self-contained pytest unit tests. "
    "Return ONLY valid Python test code inside a single ```python ... ``` fenced block. "
    "Do not include explanations outside the code block. "
    "Use standard pytest conventions (`import pytest`, `def test_...():`) and import the target "
    "symbol from its exact module path."
)


def _format_context(context: CodeContext) -> str:
    """Render a ``CodeContext`` into a compact, deterministic prompt section."""
    target = context.target
    sections: list[str] = [
        f"Target symbol: `{target.qualname}` ({target.kind})",
        f"Module: `{target.module}`",
        f"File: `{target.file_path}` (lines {target.lineno}-{target.end_lineno})",
    ]
    if context.imports:
        imports_block = "\n".join(context.imports)
        sections.append(f"Relevant imports:\n```python\n{imports_block}\n```")

    sections.append(f"Target source:\n```python\n{context.source.strip()}\n```")

    if context.callee_sources:
        callee_chunks: list[str] = []
        for idx, callee_src in enumerate(context.callee_sources):
            header = (
                f"# Callee: {context.callees[idx].module}.{context.callees[idx].qualname}"
                if idx < len(context.callees)
                else f"# Callee {idx + 1}"
            )
            callee_chunks.append(f"{header}\n{callee_src.strip()}")
        joined_callees = "\n\n".join(callee_chunks)
        sections.append(f"Referenced callees:\n```python\n{joined_callees}\n```")

    return "\n\n".join(sections)


def build_initial_test_prompt(context: CodeContext) -> list[Message]:
    """Phase (a): Build prompt to generate an initial pytest suite for ``context``."""
    user_content = (
        "Generate a comprehensive pytest unit test suite for the target Python symbol below.\n"
        "Cover normal cases, boundary values, and error/exception paths.\n\n"
        f"{_format_context(context)}"
    )
    return [
        Message(role="system", content=_AGENT_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


def build_repair_prompt(
    context: CodeContext,
    test_code: str,
    run_result: RunResult,
) -> list[Message]:
    """Phase (b): Build prompt to repair a failing test suite using execution feedback."""
    error_detail = run_result.error_message.strip() or run_result.stderr.strip()
    if not error_detail:
        error_detail = run_result.stdout.strip()[-1000:]
    user_content = (
        "The previous pytest suite failed. Fix the tests so that all tests pass against "
        "the target implementation.\n\n"
        f"Failure kind: `{run_result.error_kind.value}` (exit_code={run_result.exit_code})\n"
        f"Error diagnostics:\n```\n{error_detail}\n```\n\n"
        f"Previous test code:\n```python\n{test_code.strip()}\n```\n\n"
        f"{_format_context(context)}"
    )
    return [
        Message(role="system", content=_AGENT_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


def _symbol_scoped_coverage(
    context: CodeContext,
    coverage_report: CoverageReport,
) -> tuple[float, tuple[int, ...], tuple[tuple[int, int], ...]]:
    """Scope line coverage and missed items to ``context.target`` when file data matches."""
    target = context.target
    target_resolved = target.file_path.resolve()
    target_posix = target_resolved.as_posix()

    for file_cov in coverage_report.file_reports:
        cov_posix = Path(file_cov.file_path).as_posix()
        if (
            cov_posix == target_posix
            or target_posix.endswith(f"/{cov_posix}")
            or cov_posix.endswith(f"/{target.file_path.name}")
        ):
            if target.end_lineno >= target.lineno > 0:
                covered = [
                    ln for ln in file_cov.covered_lines if target.lineno <= ln <= target.end_lineno
                ]
                missed = tuple(
                    ln for ln in file_cov.missed_lines if target.lineno <= ln <= target.end_lineno
                )
                missed_br = tuple(
                    (src, dst)
                    for src, dst in file_cov.missed_branches
                    if target.lineno <= src <= target.end_lineno
                )
            else:
                covered = list(file_cov.covered_lines)
                missed = file_cov.missed_lines
                missed_br = file_cov.missed_branches
            total = len(covered) + len(missed)
            line_pct = (
                round(100.0 * len(covered) / total, 2)
                if total > 0
                else coverage_report.line_coverage_pct
            )
            return line_pct, missed, missed_br
    return (
        coverage_report.line_coverage_pct,
        coverage_report.missed_lines,
        coverage_report.missed_branches,
    )


def build_coverage_prompt(
    context: CodeContext,
    test_code: str,
    coverage_report: CoverageReport,
) -> list[Message]:
    """Phase (c): Build prompt to expand a passing test suite to cover missed lines/branches."""
    sym_line_pct, sym_missed_lines, sym_missed_branches = _symbol_scoped_coverage(
        context, coverage_report
    )
    missed_lines = ", ".join(str(ln) for ln in sym_missed_lines) or "none"
    missed_branches = ", ".join(f"{src}->{dst}" for src, dst in sym_missed_branches) or "none"
    cov_line = (
        f"Current line coverage: {sym_line_pct:.1f}% "
        f"(package: {coverage_report.line_coverage_pct:.1f}%)"
        if abs(sym_line_pct - coverage_report.line_coverage_pct) > 1e-6
        else f"Current line coverage: {sym_line_pct:.1f}%"
    )
    user_content = (
        "The current pytest suite passes, but coverage is incomplete. "
        "Return an updated complete pytest file keeping all existing passing tests and adding "
        "new tests targeting the uncovered lines and branches.\n\n"
        f"{cov_line}\n"
        f"Current branch coverage: {coverage_report.branch_coverage_pct:.1f}%\n"
        f"Missed lines: {missed_lines}\n"
        f"Missed branches: {missed_branches}\n\n"
        f"Current passing test code:\n```python\n{test_code.strip()}\n```\n\n"
        f"{_format_context(context)}"
    )
    return [
        Message(role="system", content=_AGENT_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


def build_mutant_kill_prompt(
    context: CodeContext,
    test_code: str,
    mutant: Mutant,
) -> list[Message]:
    """Phase (d): Build prompt to strengthen a passing test suite to kill a surviving mutant."""
    mutant_info = [
        f"Mutant ID: `{mutant.mutant_id}`",
        f"File: `{mutant.file_path}` (line {mutant.lineno})",
        f"Original line: `{mutant.original_line.strip()}`",
        f"Mutated line:  `{mutant.mutated_line.strip()}`",
    ]
    if mutant.operator:
        mutant_info.append(f"Operator: `{mutant.operator}`")
    if mutant.diff:
        mutant_info.append(f"Diff:\n```diff\n{mutant.diff.strip()}\n```")

    user_content = (
        "The current pytest suite passes on the original code, but the following mutant survived. "
        "Return an updated complete pytest file that STILL PASSES on the original code AND FAILS "
        "when the mutated line is active (killing the mutant).\n\n"
        + "\n".join(mutant_info)
        + f"\n\nCurrent passing test code:\n```python\n{test_code.strip()}\n```\n\n"
        f"{_format_context(context)}"
    )
    return [
        Message(role="system", content=_AGENT_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


def build_batch_mutant_kill_prompt(
    context: CodeContext,
    test_code: str,
    mutants: Sequence[Mutant],
) -> list[Message]:
    """Phase (d) batch: Build prompt to kill a group of related surviving mutants in one call."""
    if len(mutants) == 1:
        return build_mutant_kill_prompt(context, test_code, mutants[0])

    entries: list[str] = []
    for idx, mutant in enumerate(mutants, start=1):
        lines = [
            f"### M{idx}: `{mutant.mutant_id}` (line {mutant.lineno})",
            f"- Original: `{mutant.original_line.strip()}`",
            f"- Mutated:  `{mutant.mutated_line.strip()}`",
        ]
        if mutant.operator:
            lines.append(f"- Operator: `{mutant.operator}`")
        if mutant.diff:
            lines.append(f"```diff\n{mutant.diff.strip()}\n```")
        entries.append("\n".join(lines))

    joined = "\n\n".join(entries)
    user_content = (
        f"The current pytest suite passes on the original code, but the following {len(mutants)} "
        "mutants survived. Return an updated complete pytest file that KEEPS all existing passing "
        "tests and adds targeted assertions to kill ALL listed mutants simultaneously "
        "(passing on original, failing on each mutated line).\n\n"
        f"{joined}\n\n"
        f"Current passing test code:\n```python\n{test_code.strip()}\n```\n\n"
        f"{_format_context(context)}"
    )
    return [
        Message(role="system", content=_AGENT_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


__all__ = [
    "build_batch_mutant_kill_prompt",
    "build_coverage_prompt",
    "build_initial_test_prompt",
    "build_mutant_kill_prompt",
    "build_repair_prompt",
]
