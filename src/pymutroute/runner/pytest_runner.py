"""Subprocess sandbox runner executing pytest with coverage.py branch measurement."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from pymutroute.types import CoverageReport, ErrorKind, FileCoverage, RunResult

_SENSITIVE_ENV_PREFIXES: tuple[str, ...] = ("PMR_", "AWS_", "GOOGLE_", "AZURE_", "GCP_")
_SENSITIVE_ENV_NAMES: frozenset[str] = frozenset(
    {
        "DATABASE_URL",
        "REDIS_URL",
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "GOOGLE_APPLICATION_CREDENTIALS",
    }
)
_SENSITIVE_ENV_SUBSTRINGS: tuple[str, ...] = (
    "_API_KEY",
    "_SECRET",
    "_TOKEN",
    "_PASSWORD",
    "_CREDENTIAL",
    "_PRIVATE_KEY",
)


def _sanitize_env(env: dict[str, str]) -> dict[str, str]:
    """Strip sensitive credential environment variables before spawning a sandboxed subprocess."""
    cleaned: dict[str, str] = {}
    for key, val in env.items():
        upper = key.upper()
        if (
            upper in _SENSITIVE_ENV_NAMES
            or upper.startswith(_SENSITIVE_ENV_PREFIXES)
            or any(sub in upper for sub in _SENSITIVE_ENV_SUBSTRINGS)
            or upper.endswith("_KEY")
        ):
            continue
        cleaned[key] = val
    return cleaned


_PASSED_RE = re.compile(r"(\d+)\s+passed\b")
_FAILED_RE = re.compile(r"(\d+)\s+failed\b")
_ERROR_RE = re.compile(r"(\d+)\s+errors?\b")

_SYNTAX_MARKERS = ("SyntaxError:", "IndentationError:", "TabError:")
_IMPORT_MARKERS = ("ModuleNotFoundError:", "ImportError:")
_ASSERTION_LINE_RE = re.compile(r"(^E\s+assert\b|AssertionError)", re.MULTILINE)


def classify_error(exit_code: int, stdout: str, stderr: str) -> ErrorKind:
    """Classify a pytest subprocess failure into a coarse ``ErrorKind``."""
    if exit_code == 0:
        return ErrorKind.NONE

    combined = f"{stdout}\n{stderr}"
    if any(marker in combined for marker in _SYNTAX_MARKERS):
        return ErrorKind.SYNTAX
    if any(marker in combined for marker in _IMPORT_MARKERS):
        return ErrorKind.IMPORT
    if _ASSERTION_LINE_RE.search(combined):
        return ErrorKind.ASSERTION
    return ErrorKind.RUNTIME


def _parse_pytest_counts(output: str) -> tuple[int, int, int]:
    """Extract (passed, failed, errored) test counts from pytest summary output."""
    passed = int(m.group(1)) if (m := _PASSED_RE.search(output)) else 0
    failed = int(m.group(1)) if (m := _FAILED_RE.search(output)) else 0
    errored = int(m.group(1)) if (m := _ERROR_RE.search(output)) else 0
    return passed, failed, errored


def _extract_error_message(stdout: str, stderr: str) -> str:
    """Extract a concise diagnostic message from pytest stdout/stderr."""
    lines = [line.strip() for line in f"{stdout}\n{stderr}".splitlines() if line.strip()]
    error_lines = [
        line
        for line in lines
        if line.startswith("E ")
        or "Error:" in line
        or line.startswith("FAILED ")
        or line.startswith("ERROR ")
    ]
    if error_lines:
        return "\n".join(error_lines[:8])
    return "\n".join(lines[-5:]) if lines else ""


def parse_coverage_json(data: dict[str, Any]) -> CoverageReport:
    """Parse ``coverage json`` dictionary output into a ``CoverageReport``."""
    totals = data.get("totals")
    if not isinstance(totals, dict):
        return CoverageReport()

    num_statements = int(totals.get("num_statements", 0))
    covered_lines_count = int(totals.get("covered_lines", 0))
    num_branches = int(totals.get("num_branches", 0))
    covered_branches = int(totals.get("covered_branches", 0))

    line_pct = round(100.0 * covered_lines_count / num_statements, 2) if num_statements > 0 else 0.0
    branch_pct = round(100.0 * covered_branches / num_branches, 2) if num_branches > 0 else 0.0

    all_covered: list[int] = []
    all_missed: list[int] = []
    all_missed_branches: list[tuple[int, int]] = []
    file_reports: list[FileCoverage] = []

    files = data.get("files")
    if isinstance(files, dict):
        for rel_path in sorted(files):
            info = files[rel_path]
            if not isinstance(info, dict):
                continue
            exec_lines = tuple(int(x) for x in info.get("executed_lines", ()))
            miss_lines = tuple(int(x) for x in info.get("missing_lines", ()))
            raw_branches = info.get("missing_branches", ())
            miss_branches = tuple(
                (int(pair[0]), int(pair[1]))
                for pair in raw_branches
                if isinstance(pair, (list, tuple)) and len(pair) == 2
            )
            file_reports.append(
                FileCoverage(
                    file_path=str(rel_path),
                    covered_lines=exec_lines,
                    missed_lines=miss_lines,
                    missed_branches=miss_branches,
                )
            )
            all_covered.extend(exec_lines)
            all_missed.extend(miss_lines)
            all_missed_branches.extend(miss_branches)

    return CoverageReport(
        line_coverage_pct=line_pct,
        branch_coverage_pct=branch_pct,
        covered_lines=tuple(sorted(set(all_covered))),
        missed_lines=tuple(sorted(set(all_missed))),
        missed_branches=tuple(sorted(set(all_missed_branches))),
        file_reports=tuple(file_reports),
    )


def _decode_output(raw: str | bytes | None) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return raw


class PytestSandboxRunner:
    """Runs pytest + coverage.py in an isolated subprocess with configurable Python executable."""

    def __init__(self, python_executable: str | Path | None = None) -> None:
        self._python_executable = (
            str(python_executable) if python_executable is not None else sys.executable
        )

    @property
    def python_executable(self) -> str:
        return self._python_executable

    def _build_env(self, project_dir: Path, coverage_file: Path) -> dict[str, str]:
        """Construct a secret-free environment with sandboxed PYTHONPATH and COVERAGE_FILE."""
        env = _sanitize_env(os.environ.copy())
        pythonpath_entries: list[str] = []
        src_dir = project_dir / "src"
        if src_dir.is_dir():
            pythonpath_entries.append(str(src_dir))
        pythonpath_entries.append(str(project_dir))
        env["PYTHONPATH"] = os.pathsep.join(pythonpath_entries)
        env["COVERAGE_FILE"] = str(coverage_file)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return env

    def run(
        self,
        project_dir: Path,
        test_file: Path,
        *,
        source_pkg: str,
        timeout_s: float = 30.0,
    ) -> RunResult:
        """Run ``test_file`` inside ``project_dir`` and collect line/branch coverage."""
        project_root = Path(project_dir).resolve()
        resolved_test = (
            Path(test_file).resolve()
            if Path(test_file).is_absolute()
            else (project_root / test_file).resolve()
        )

        with tempfile.TemporaryDirectory(prefix="pmr_cov_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            cov_file = tmp_dir / ".coverage"
            cov_json = tmp_dir / "coverage.json"
            env = self._build_env(project_root, cov_file)

            cmd = [
                self._python_executable,
                "-m",
                "coverage",
                "run",
                "--branch",
                f"--source={source_pkg}",
                "-m",
                "pytest",
                f"--rootdir={project_root}",
                "-o",
                "addopts=",
                "-p",
                "no:cacheprovider",
                "--tb=short",
                "-q",
                str(resolved_test),
            ]

            start = time.perf_counter()
            proc = subprocess.Popen(
                cmd,
                cwd=project_root,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            try:
                stdout_raw, stderr_raw = proc.communicate(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                if sys.platform != "win32":
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except (ProcessLookupError, PermissionError, OSError):
                        proc.kill()
                else:
                    proc.kill()
                try:
                    stdout_raw, stderr_raw = proc.communicate(timeout=5.0)
                except subprocess.TimeoutExpired:
                    stdout_raw, stderr_raw = "", ""
                duration_s = round(time.perf_counter() - start, 6)
                return RunResult(
                    passed=False,
                    exit_code=-1,
                    error_kind=ErrorKind.TIMEOUT,
                    stdout=_decode_output(stdout_raw),
                    stderr=_decode_output(stderr_raw),
                    error_message=f"Test execution timed out after {timeout_s:.1f}s",
                    duration_s=duration_s,
                )

            duration_s = round(time.perf_counter() - start, 6)
            stdout = _decode_output(stdout_raw)
            stderr = _decode_output(stderr_raw)
            returncode = proc.returncode if proc.returncode is not None else -1
            error_kind = classify_error(returncode, stdout, stderr)
            passed_cnt, failed_cnt, errored_cnt = _parse_pytest_counts(f"{stdout}\n{stderr}")
            coverage = (
                self._export_coverage(project_root, env, cov_file, cov_json)
                if returncode == 0
                else CoverageReport()
            )

            error_msg = "" if returncode == 0 else _extract_error_message(stdout, stderr)
            return RunResult(
                passed=(returncode == 0),
                exit_code=returncode,
                error_kind=error_kind,
                stdout=stdout,
                stderr=stderr,
                error_message=error_msg,
                duration_s=duration_s,
                tests_passed=passed_cnt,
                tests_failed=failed_cnt,
                tests_errored=errored_cnt,
                coverage=coverage,
            )

    def _export_coverage(
        self,
        project_root: Path,
        env: dict[str, str],
        cov_file: Path,
        cov_json: Path,
    ) -> CoverageReport:
        """Convert the temporary .coverage data file into a parsed ``CoverageReport``."""
        if not cov_file.is_file():
            return CoverageReport()
        export_cmd = [
            self._python_executable,
            "-m",
            "coverage",
            "json",
            "-o",
            str(cov_json),
        ]
        try:
            export_proc = subprocess.run(
                export_cmd,
                cwd=project_root,
                env=env,
                capture_output=True,
                text=True,
                timeout=15.0,
                check=False,
            )
            if export_proc.returncode != 0 or not cov_json.is_file():
                return CoverageReport()
            data = json.loads(cov_json.read_text(encoding="utf-8"))
        except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
            return CoverageReport()
        if not isinstance(data, dict):
            return CoverageReport()
        return parse_coverage_json(data)


__all__ = ["PytestSandboxRunner", "classify_error", "parse_coverage_json"]
