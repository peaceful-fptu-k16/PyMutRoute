"""Unit tests for the sandboxed pytest + coverage runner."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from pymutroute.runner import (
    PytestSandboxRunner,
    classify_error,
    parse_coverage_json,
)
from pymutroute.runner import TestRunner as RunnerProtocol
from pymutroute.types import ErrorKind

MINI_CALC_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "sample_projects" / "mini_calc"


def _copy_mini_calc(tmp_path: Path) -> Path:
    dest = tmp_path / "mini_calc_proj"
    shutil.copytree(MINI_CALC_FIXTURE, dest)
    return dest


def test_runner_pass_and_branch_coverage(tmp_path: Path) -> None:
    proj = _copy_mini_calc(tmp_path)
    test_file = proj / "test_pass.py"
    test_file.write_text(
        "from mini_calc.ops import clamp\n"
        "from mini_calc.stats import summarize\n\n"
        "def test_summarize_basic():\n"
        "    res = summarize([10.0, 20.0, 30.0])\n"
        "    assert res['mean'] == 20.0\n"
        "    assert res['clamped_mean'] == 20.0\n\n"
        "def test_clamp_low():\n"
        "    assert clamp(-5.0, 0.0, 10.0) == 0.0\n",
        encoding="utf-8",
    )

    runner = PytestSandboxRunner(python_executable=sys.executable)
    assert isinstance(runner, RunnerProtocol)
    result = runner.run(proj, test_file, source_pkg="mini_calc", timeout_s=20.0)

    assert result.passed is True
    assert result.exit_code == 0
    assert result.error_kind == ErrorKind.NONE
    assert result.tests_passed == 2
    assert result.tests_failed == 0
    assert result.coverage.line_coverage_pct > 0.0
    assert result.coverage.branch_coverage_pct > 0.0
    assert len(result.coverage.covered_lines) > 0
    assert len(result.coverage.missed_lines) > 0
    assert len(result.coverage.file_reports) >= 2
    # Runner must not leave .coverage behind inside the target project directory
    assert not (proj / ".coverage").exists()


def test_runner_assertion_failure(tmp_path: Path) -> None:
    proj = _copy_mini_calc(tmp_path)
    test_file = proj / "test_fail.py"
    test_file.write_text(
        "from mini_calc.ops import add\n\ndef test_wrong_sum():\n    assert add(2, 2) == 5\n",
        encoding="utf-8",
    )

    runner = PytestSandboxRunner()
    result = runner.run(proj, test_file, source_pkg="mini_calc", timeout_s=20.0)
    assert result.passed is False
    assert result.error_kind == ErrorKind.ASSERTION
    assert result.tests_failed == 1
    assert result.error_message != ""


def test_runner_import_error(tmp_path: Path) -> None:
    proj = _copy_mini_calc(tmp_path)
    test_file = proj / "test_import_err.py"
    test_file.write_text(
        "import nonexistent_pkg_xyz_12345\n\ndef test_never_runs():\n    assert True\n",
        encoding="utf-8",
    )

    runner = PytestSandboxRunner()
    result = runner.run(proj, test_file, source_pkg="mini_calc", timeout_s=20.0)
    assert result.passed is False
    assert result.error_kind == ErrorKind.IMPORT


def test_runner_syntax_error(tmp_path: Path) -> None:
    proj = _copy_mini_calc(tmp_path)
    test_file = proj / "test_syntax_err.py"
    test_file.write_text("def test_broken(:\n    pass\n", encoding="utf-8")

    runner = PytestSandboxRunner()
    result = runner.run(proj, test_file, source_pkg="mini_calc", timeout_s=20.0)
    assert result.passed is False
    assert result.error_kind == ErrorKind.SYNTAX


def test_runner_runtime_error(tmp_path: Path) -> None:
    proj = _copy_mini_calc(tmp_path)
    test_file = proj / "test_runtime_err.py"
    test_file.write_text(
        "from mini_calc.ops import divide\n\n"
        "def test_unhandled_value_error():\n"
        "    divide(1.0, 0.0)\n",
        encoding="utf-8",
    )

    runner = PytestSandboxRunner()
    result = runner.run(proj, test_file, source_pkg="mini_calc", timeout_s=20.0)
    assert result.passed is False
    assert result.error_kind == ErrorKind.RUNTIME


def test_runner_timeout(tmp_path: Path) -> None:
    proj = _copy_mini_calc(tmp_path)
    test_file = proj / "test_timeout.py"
    test_file.write_text(
        "import time\n\ndef test_hangs():\n    time.sleep(5.0)\n",
        encoding="utf-8",
    )

    runner = PytestSandboxRunner()
    result = runner.run(proj, test_file, source_pkg="mini_calc", timeout_s=0.5)
    assert result.passed is False
    assert result.exit_code == -1
    assert result.error_kind == ErrorKind.TIMEOUT
    assert "timed out" in result.error_message


def test_classify_error_and_parse_coverage_edge_cases() -> None:
    assert classify_error(0, "1 passed", "") == ErrorKind.NONE
    assert classify_error(1, "SyntaxError: invalid syntax", "") == ErrorKind.SYNTAX
    assert classify_error(2, "", "ModuleNotFoundError: No module named 'foo'") == ErrorKind.IMPORT
    assert classify_error(1, "E       assert 1 == 2", "") == ErrorKind.ASSERTION
    assert classify_error(1, "ZeroDivisionError: division by zero", "") == ErrorKind.RUNTIME

    empty_cov = parse_coverage_json({})
    assert empty_cov.line_coverage_pct == 0.0
    assert empty_cov.branch_coverage_pct == 0.0

    parsed = parse_coverage_json(
        {
            "totals": {
                "num_statements": 10,
                "covered_lines": 8,
                "num_branches": 4,
                "covered_branches": 2,
            },
            "files": {
                "pkg/a.py": {
                    "executed_lines": [1, 2, 3],
                    "missing_lines": [4],
                    "missing_branches": [[3, 4]],
                }
            },
        }
    )
    assert parsed.line_coverage_pct == pytest.approx(80.0)
    assert parsed.branch_coverage_pct == pytest.approx(50.0)
    assert parsed.covered_lines == (1, 2, 3)
    assert parsed.missed_lines == (4,)
    assert parsed.missed_branches == ((3, 4),)


def test_sandbox_runner_strips_sensitive_env_vars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PMR_LLM_API_KEY", "sk-leak-test")
    monkeypatch.setenv("MY_SECRET", "s3cr3t")
    monkeypatch.setenv("AUTH_TOKEN", "tok")
    monkeypatch.setenv("DB_PASSWORD", "pw")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/tmp/creds.json")
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host/db")

    runner = PytestSandboxRunner()
    env = runner._build_env(tmp_path, tmp_path / ".coverage")
    for key in (
        "PMR_LLM_API_KEY",
        "MY_SECRET",
        "AUTH_TOKEN",
        "DB_PASSWORD",
        "AWS_SECRET_ACCESS_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "DATABASE_URL",
    ):
        assert key not in env


def test_runner_skips_coverage_export_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proj = _copy_mini_calc(tmp_path)
    fail_file = proj / "test_fail_cov.py"
    fail_file.write_text("def test_boom():\n    assert 1 == 2\n", encoding="utf-8")
    pass_file = proj / "test_pass_cov.py"
    pass_file.write_text(
        "from mini_calc.ops import add\ndef test_ok():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )

    calls = 0
    runner = PytestSandboxRunner(python_executable=sys.executable)
    orig_export = runner._export_coverage

    def _counting_export(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        return orig_export(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(runner, "_export_coverage", _counting_export)

    fail_res = runner.run(proj, fail_file, source_pkg="mini_calc", timeout_s=20.0)
    assert fail_res.passed is False
    assert calls == 0

    pass_res = runner.run(proj, pass_file, source_pkg="mini_calc", timeout_s=20.0)
    assert pass_res.passed is True
    assert calls == 1
