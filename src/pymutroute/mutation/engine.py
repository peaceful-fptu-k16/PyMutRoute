"""Subprocess wrapper around ``mutmut`` with infrastructure-level coverage masking."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pymutroute.mutation.base import MutationRunResult
from pymutroute.types import Mutant

logger = logging.getLogger(__name__)

_RESULT_LINE_RE = re.compile(r"^\s*(\S+):\s+([a-zA-Z0-9_ -]+?)\s*$")
_HUNK_HEADER_RE = re.compile(r"^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@")
_TOOL_MUTMUT_SECTION_RE = re.compile(
    r"(?ms)^\[tool\.mutmut\]\s*\n.*?(?=^\[|\Z)",
)
_SENSITIVE_ENV_SUFFIXES: tuple[str, ...] = ("_API_KEY", "_SECRET", "_TOKEN", "_PASSWORD")
_KILLED_STATUSES: frozenset[str] = frozenset({"killed", "timeout", "segfault"})


def _sanitize_env(env: dict[str, str]) -> dict[str, str]:
    """Strip sensitive credential environment variables before spawning a subprocess."""
    cleaned: dict[str, str] = {}
    for key, val in env.items():
        upper = key.upper()
        if upper.startswith("PMR_") or upper.endswith(_SENSITIVE_ENV_SUFFIXES):
            continue
        cleaned[key] = val
    return cleaned


def parse_mutmut_results_summary(output: str) -> tuple[int, int, list[str]]:
    """Parse ``mutmut results --all true`` into ``(total_mutants, killed_count, surviving_ids)``."""
    killed_count = 0
    surviving: list[str] = []
    for line in output.splitlines():
        match = _RESULT_LINE_RE.match(line)
        if match is None:
            continue
        mutant_id = match.group(1).strip()
        status = match.group(2).strip().lower()
        if status == "survived":
            surviving.append(mutant_id)
        elif status in _KILLED_STATUSES:
            killed_count += 1
    total_mutants = killed_count + len(surviving)
    return total_mutants, killed_count, surviving


def parse_mutmut_results(output: str) -> list[str]:
    """Extract surviving mutant IDs from ``mutmut results --all true`` output."""
    _, _, surviving = parse_mutmut_results_summary(output)
    return surviving


def _infer_operator(original_line: str, mutated_line: str) -> str:
    """Infer a coarse mutation operator label from original and mutated lines."""
    orig = original_line.strip()
    mut = mutated_line.strip()
    if not mut or mut == "pass":
        return "statement_deletion"
    if orig.startswith("return ") and mut.startswith("return "):
        return "return_mutation"
    if any(tok in orig for tok in ("==", "!=", "<=", ">=", "<", ">")) and any(
        tok in mut for tok in ("==", "!=", "<=", ">=", "<", ">")
    ):
        return "comparison_op"
    if any(tok in orig for tok in (" and ", " or ", "not ")) and any(
        tok in mut for tok in (" and ", " or ", "not ")
    ):
        return "boolean_op"
    if any(tok in orig for tok in (" + ", " - ", " * ", " / ", " // ", " % ")) and any(
        tok in mut for tok in (" + ", " - ", " * ", " / ", " // ", " % ")
    ):
        return "arithmetic_op"
    if ('"' in orig or "'" in orig) and ('"' in mut or "'" in mut):
        return "string_mutation"
    if re.search(r"\b\d+\b", orig) and re.search(r"\b\d+\b", mut):
        return "constant_mutation"
    return "unknown"


def _fallback_path_from_mutant_id(mutant_id: str) -> Path:
    """Derive a best-effort relative ``.py`` path from a mutmut 3.x mutant identifier."""
    # Example: "pkg.mod.x_func__mutmut_1" -> "pkg/mod.py"
    parts = mutant_id.split(".")
    if len(parts) >= 2:
        return Path(*parts[:-1]).with_suffix(".py")
    return Path(f"{mutant_id}.py")


def parse_mutmut_show(
    mutant_id: str,
    diff_output: str,
    *,
    project_dir: Path | None = None,
) -> Mutant:
    """Parse ``mutmut show <mutant_id>`` unified diff output into a ``Mutant``."""
    raw_path: str | None = None
    first_removed_lineno: int | None = None
    current_old_line: int | None = None
    original_lines: list[str] = []
    mutated_lines: list[str] = []

    for line in diff_output.splitlines():
        if line.startswith("--- "):
            candidate = line[4:].split("\t", 1)[0].strip()
            if candidate.startswith("a/"):
                candidate = candidate[2:]
            if candidate and candidate != "/dev/null":
                raw_path = candidate
            continue
        if line.startswith("+++ "):
            continue

        hunk = _HUNK_HEADER_RE.match(line)
        if hunk is not None:
            current_old_line = int(hunk.group(1))
            continue

        if current_old_line is None:
            continue

        if line.startswith("-"):
            if first_removed_lineno is None:
                first_removed_lineno = current_old_line
            original_lines.append(line[1:])
            current_old_line += 1
        elif line.startswith("+"):
            mutated_lines.append(line[1:])
        elif line.startswith(" "):
            current_old_line += 1

    rel_path = Path(raw_path) if raw_path is not None else _fallback_path_from_mutant_id(mutant_id)
    file_path = (
        (project_dir / rel_path).resolve()
        if project_dir is not None and not rel_path.is_absolute()
        else rel_path
    )
    lineno = first_removed_lineno if first_removed_lineno is not None else 1
    original_code = "\n".join(original_lines)
    mutated_code = "\n".join(mutated_lines)

    return Mutant(
        mutant_id=mutant_id,
        file_path=file_path,
        lineno=lineno,
        original_line=original_code,
        mutated_line=mutated_code,
        operator=_infer_operator(original_code, mutated_code),
        diff=diff_output.strip(),
    )


def _format_mutmut_toml_block(
    source_pkg: str,
    test_selection: str,
    *,
    covered_only: bool,
) -> str:
    """Render a ``[tool.mutmut]`` TOML section compatible with ``mutmut 3.8+``."""
    return (
        "[tool.mutmut]\n"
        f"source_paths = [{json.dumps(source_pkg)}]\n"
        f"mutate_only_covered_lines = {'true' if covered_only else 'false'}\n"
        f"pytest_add_cli_args_test_selection = [{json.dumps(test_selection)}]\n"
    )


def _merge_mutmut_pyproject(existing: str | None, mutmut_block: str) -> str:
    """Insert or replace ``[tool.mutmut]`` inside ``pyproject.toml`` content."""
    if not existing:
        return mutmut_block
    if _TOOL_MUTMUT_SECTION_RE.search(existing):
        return _TOOL_MUTMUT_SECTION_RE.sub(mutmut_block + "\n", existing, count=1)
    sep = "\n\n" if not existing.endswith("\n\n") else ""
    return f"{existing.rstrip()}\n{sep}{mutmut_block}"


class MutmutEngine:
    """Runs ``mutmut`` in an isolated subprocess and parses surviving mutants.

    Notes
    -----
    The ``covered_only`` parameter maps to ``mutmut``'s infrastructure-level
    ``mutate_only_covered_lines`` option. It is intentionally separated from
    PyMutRoute's scientific Contribution C2 Stage 1 AST equivalence rules in
    ``stage1_rules.py``.
    """

    def __init__(
        self,
        python_executable: str | Path | None = None,
        *,
        max_children: int = 2,
    ) -> None:
        self._python_executable = (
            str(python_executable) if python_executable is not None else sys.executable
        )
        self._max_children = max(1, int(max_children))

    @property
    def python_executable(self) -> str:
        return self._python_executable

    @property
    def max_children(self) -> int:
        return self._max_children

    def _mutmut_cmd(self, *args: str) -> list[str]:
        """Build the ``mutmut`` command bound to ``python_executable``'s environment."""
        sibling_mutmut = Path(self._python_executable).parent / "mutmut"
        if sibling_mutmut.is_file():
            return [str(sibling_mutmut), *args]
        return [self._python_executable, "-m", "mutmut", *args]

    def _build_env(self) -> dict[str, str]:
        """Build a clean, secret-free environment letting ``mutmut`` control ``sys.path``."""
        env = _sanitize_env(os.environ.copy())
        env.pop("PYTHONPATH", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return env

    def _resolve_test_selection(self, project_root: Path, test_dir: Path) -> str:
        resolved_test = (
            test_dir.resolve() if test_dir.is_absolute() else (project_root / test_dir).resolve()
        )
        try:
            return resolved_test.relative_to(project_root).as_posix()
        except ValueError:
            return str(resolved_test)

    def run(
        self,
        project_dir: Path,
        source_pkg: str,
        test_dir: Path,
        *,
        covered_only: bool = True,
        timeout_s: int = 120,
    ) -> MutationRunResult:
        """Execute ``mutmut`` on ``source_pkg`` and return ``MutationRunResult``."""
        project_root = Path(project_dir).resolve()
        mutants_dir = project_root / "mutants"
        mutants_dir_existed = mutants_dir.exists()
        if mutants_dir_existed:
            shutil.rmtree(mutants_dir)

        pyproject_path = project_root / "pyproject.toml"
        had_pyproject = pyproject_path.is_file()
        original_pyproject = pyproject_path.read_text(encoding="utf-8") if had_pyproject else None

        test_selection = self._resolve_test_selection(project_root, test_dir)
        mutmut_block = _format_mutmut_toml_block(
            source_pkg,
            test_selection,
            covered_only=covered_only,
        )
        env = self._build_env()

        try:
            pyproject_path.write_text(
                _merge_mutmut_pyproject(original_pyproject, mutmut_block),
                encoding="utf-8",
            )

            run_cmd = self._mutmut_cmd("run", "--max-children", str(self._max_children))
            try:
                subprocess.run(
                    run_cmd,
                    cwd=project_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                logger.warning(
                    "mutmut run timed out after %ds in %s; collecting partial results",
                    timeout_s,
                    project_root,
                )

            try:
                results_proc = subprocess.run(
                    self._mutmut_cmd("results", "--all", "true"),
                    cwd=project_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                results_stdout = results_proc.stdout or ""
            except subprocess.TimeoutExpired:
                logger.warning(
                    "mutmut results timed out in %s; returning empty summary", project_root
                )
                return MutationRunResult(total_mutants=0, killed_count=0, surviving_mutants=())

            total_mutants, killed_count, surviving_ids = parse_mutmut_results_summary(
                results_stdout
            )

            mutants: list[Mutant] = []
            for mutant_id in surviving_ids:
                try:
                    show_proc = subprocess.run(
                        self._mutmut_cmd("show", mutant_id),
                        cwd=project_root,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=15,
                        check=False,
                    )
                    show_stdout = show_proc.stdout or ""
                except subprocess.TimeoutExpired:
                    logger.warning(
                        "mutmut show timed out for %s in %s; skipping diff",
                        mutant_id,
                        project_root,
                    )
                    show_stdout = ""
                mutants.append(
                    parse_mutmut_show(
                        mutant_id,
                        show_stdout,
                        project_dir=project_root,
                    )
                )
            return MutationRunResult(
                total_mutants=total_mutants,
                killed_count=killed_count,
                surviving_mutants=tuple(mutants),
            )
        finally:
            if had_pyproject and original_pyproject is not None:
                pyproject_path.write_text(original_pyproject, encoding="utf-8")
            elif not had_pyproject and pyproject_path.exists():
                pyproject_path.unlink()
            if not mutants_dir_existed and mutants_dir.exists():
                shutil.rmtree(mutants_dir, ignore_errors=True)


__all__ = [
    "MutmutEngine",
    "parse_mutmut_results",
    "parse_mutmut_results_summary",
    "parse_mutmut_show",
]
