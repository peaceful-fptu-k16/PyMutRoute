"""Unit tests for the mutation module (Stage 1 AST equivalence rules and MutmutEngine)."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pymutroute.mutation import (
    AstEquivalenceFilter,
    EquivalenceFilter,
    MutationEngine,
    MutationRunResult,
    MutmutEngine,
    NoOpEquivalenceFilter,
    parse_mutmut_results,
    parse_mutmut_results_summary,
    parse_mutmut_show,
)
from pymutroute.types import CodeContext, Mutant, Symbol


def _make_context(source: str, *, lineno: int = 1, file_path: Path | None = None) -> CodeContext:
    path = file_path or Path("pkg/sample.py")
    lines = source.splitlines()
    target = Symbol(
        name="sample",
        qualname="sample",
        module="pkg.sample",
        file_path=path,
        lineno=lineno,
        end_lineno=lineno + max(len(lines) - 1, 0),
        kind="function",
    )
    return CodeContext(target=target, source=source)


def _make_mutant(
    original_line: str,
    mutated_line: str,
    *,
    lineno: int = 1,
    file_path: Path | None = None,
    mutant_id: str = "pkg.sample.x_fn__mutmut_1",
) -> Mutant:
    return Mutant(
        mutant_id=mutant_id,
        file_path=file_path or Path("pkg/sample.py"),
        lineno=lineno,
        original_line=original_line,
        mutated_line=mutated_line,
    )


# ---------------------------------------------------------------------------
# Protocol conformance & NoOpEquivalenceFilter
# ---------------------------------------------------------------------------


def test_protocols_and_noop_filter() -> None:
    ast_filter = AstEquivalenceFilter()
    noop_filter = NoOpEquivalenceFilter()
    engine = MutmutEngine()

    assert isinstance(ast_filter, EquivalenceFilter)
    assert isinstance(noop_filter, EquivalenceFilter)
    assert isinstance(engine, MutationEngine)

    mutant = _make_mutant("return x + 0", "return x - 0")
    verdict = noop_filter.is_equivalent(mutant)
    assert verdict.is_equivalent is False
    assert verdict.stage == "none"
    assert verdict.confidence == 0.0
    assert verdict.reason == "stage1_disabled"


# ---------------------------------------------------------------------------
# Rule 1: docstring_or_comment_only
# ---------------------------------------------------------------------------


def test_rule1_docstring_mutation_is_equivalent() -> None:
    source = 'def add(a, b):\n    """Add two numbers."""\n    return a + b\n'
    ctx = _make_context(source)
    mutant = _make_mutant(
        '    """Add two numbers."""',
        '    """XXAdd two numbers.XX"""',
        lineno=2,
    )
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.stage == "stage1_ast"
    assert verdict.confidence == 1.0
    assert verdict.reason.startswith("docstring_or_comment_only:")


def test_rule1_comment_and_whitespace_only_is_equivalent() -> None:
    source = "def inc(x):\n    return x + 1  # increment\n"
    ctx = _make_context(source)
    mutant = _make_mutant(
        "    return x + 1  # increment",
        "    return  x + 1  # XXincrementXX",
        lineno=2,
    )
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("docstring_or_comment_only:")


def test_rule1_negative_string_return_not_equivalent() -> None:
    source = 'def greet():\n    return "hello"\n'
    ctx = _make_context(source)
    mutant = _make_mutant('    return "hello"', '    return "XXhelloXX"', lineno=2)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


def test_rule1_negative_string_assignment_not_equivalent() -> None:
    source = 'def f():\n    msg = "hello"\n    return msg\n'
    ctx = _make_context(source)
    mutant = _make_mutant('    msg = "hello"', '    msg = "XXhelloXX"', lineno=2)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


def test_rule1_negative_docstring_when_dunder_doc_used() -> None:
    source = 'def f():\n    """Important doc."""\n    return f.__doc__\n'
    ctx = _make_context(source)
    mutant = _make_mutant(
        '    """Important doc."""',
        '    """XXImportant doc.XX"""',
        lineno=2,
    )
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


# ---------------------------------------------------------------------------
# Rule 2: type_annotation_only
# ---------------------------------------------------------------------------


def test_rule2_param_and_return_annotation_is_equivalent() -> None:
    source = "def scale(x: int, factor: float) -> float:\n    return x * factor\n"
    ctx = _make_context(source)
    mutant = _make_mutant(
        "def scale(x: int, factor: float) -> float:",
        "def scale(x: str, factor: float) -> int:",
        lineno=1,
    )
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.confidence == 1.0
    assert verdict.reason.startswith("type_annotation_only:")


def test_rule2_annassign_annotation_only_is_equivalent() -> None:
    source = "def f() -> int:\n    total: int = 0\n    return total\n"
    ctx = _make_context(source)
    mutant = _make_mutant("    total: int = 0", "    total: str = 0", lineno=2)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("type_annotation_only:")


def test_rule2_header_snippet_without_context_is_equivalent() -> None:
    mutant = _make_mutant("def foo(x: int) -> str:", "def foo(x: float) -> bytes:")
    verdict = AstEquivalenceFilter().is_equivalent(mutant)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("type_annotation_only:")


def test_rule2_negative_default_value_changed_not_equivalent() -> None:
    source = "def scale(x: int = 1) -> int:\n    return x\n"
    ctx = _make_context(source)
    mutant = _make_mutant(
        "def scale(x: int = 1) -> int:",
        "def scale(x: int = 2) -> int:",
        lineno=1,
    )
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


def test_rule2_negative_annassign_value_changed_not_equivalent() -> None:
    source = "def f() -> int:\n    total: int = 1\n    return total\n"
    ctx = _make_context(source)
    mutant = _make_mutant("    total: int = 1", "    total: int = 2", lineno=2)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


def test_rule2_negative_runtime_isinstance_not_equivalent() -> None:
    mutant = _make_mutant("return isinstance(x, int)", "return isinstance(x, str)")
    verdict = AstEquivalenceFilter().is_equivalent(mutant)
    assert verdict.is_equivalent is False


def test_rule2_negative_get_type_hints_present() -> None:
    source = (
        "from typing import get_type_hints\n"
        "def f(x: int) -> int:\n"
        "    return len(get_type_hints(f))\n"
    )
    ctx = _make_context(source)
    mutant = _make_mutant("def f(x: int) -> int:", "def f(x: str) -> int:", lineno=2)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


# ---------------------------------------------------------------------------
# Rule 3: dead_code_branch
# ---------------------------------------------------------------------------


def test_rule3_inside_if_false_is_equivalent() -> None:
    source = "def compute(x):\n    if False:\n        x = x + 1\n    return x\n"
    ctx = _make_context(source)
    mutant = _make_mutant("        x = x + 1", "        x = x - 1", lineno=3)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.confidence == 1.0
    assert verdict.reason.startswith("dead_code_branch:")


def test_rule3_inside_if_type_checking_is_equivalent() -> None:
    source = "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    ALIAS = int\n"
    ctx = _make_context(source)
    mutant = _make_mutant("    ALIAS = int", "    ALIAS = str", lineno=3)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("dead_code_branch:")


def test_rule3_after_unconditional_return_is_equivalent() -> None:
    source = "def f(x):\n    return x * 2\n    y = x + 1\n"
    ctx = _make_context(source)
    mutant = _make_mutant("    y = x + 1", "    y = x - 1", lineno=3)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("dead_code_branch:")


def test_rule3_after_unconditional_raise_is_equivalent() -> None:
    source = "def fail():\n    raise ValueError('boom')\n    x = 1\n"
    ctx = _make_context(source)
    mutant = _make_mutant("    x = 1", "    x = 2", lineno=3)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("dead_code_branch:")


def test_rule3_negative_mutating_if_false_condition_not_equivalent() -> None:
    source = "def compute(x):\n    if False:\n        x = x + 1\n    return x\n"
    ctx = _make_context(source)
    mutant = _make_mutant("    if False:", "    if True:", lineno=2)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


def test_rule3_negative_statement_after_conditional_return_not_equivalent() -> None:
    source = "def f(x):\n    if x > 0:\n        return 1\n    return 2\n"
    ctx = _make_context(source)
    mutant = _make_mutant("    return 2", "    return 3", lineno=4)
    verdict = AstEquivalenceFilter().is_equivalent(mutant, ctx)
    assert verdict.is_equivalent is False


# ---------------------------------------------------------------------------
# Rule 4: logging_or_debug_string
# ---------------------------------------------------------------------------


def test_rule4_logger_debug_string_is_equivalent() -> None:
    mutant = _make_mutant('logger.debug("starting job")', 'logger.debug("XXstarting jobXX")')
    verdict = AstEquivalenceFilter().is_equivalent(mutant)
    assert verdict.is_equivalent is True
    assert verdict.confidence == 1.0
    assert verdict.reason.startswith("logging_or_debug_string:")


def test_rule4_logging_debug_fstring_static_text_is_equivalent() -> None:
    mutant = _make_mutant(
        'logging.debug(f"value={x}")',
        'logging.debug(f"XXvalue={x}")',
    )
    verdict = AstEquivalenceFilter().is_equivalent(mutant)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("logging_or_debug_string:")


def test_rule4_warnings_warn_opt_in_flag() -> None:
    mutant = _make_mutant('warnings.warn("deprecated")', 'warnings.warn("XXdeprecatedXX")')

    conservative = AstEquivalenceFilter(include_warnings=False)
    assert conservative.is_equivalent(mutant).is_equivalent is False

    permissive = AstEquivalenceFilter(include_warnings=True)
    verdict = permissive.is_equivalent(mutant)
    assert verdict.is_equivalent is True
    assert verdict.reason.startswith("logging_or_debug_string:")


def test_rule4_negative_logger_error_not_equivalent() -> None:
    mutant = _make_mutant('logger.error("failed")', 'logger.error("XXfailedXX")')
    verdict = AstEquivalenceFilter().is_equivalent(mutant)
    assert verdict.is_equivalent is False


def test_rule4_negative_debug_expression_arg_changed_not_equivalent() -> None:
    mutant = _make_mutant('logger.debug("x=%s", x + 1)', 'logger.debug("x=%s", x - 1)')
    verdict = AstEquivalenceFilter().is_equivalent(mutant)
    assert verdict.is_equivalent is False


def test_rule4_negative_debug_fstring_expr_changed_not_equivalent() -> None:
    mutant = _make_mutant(
        'logger.debug(f"v={compute(a + 1)}")',
        'logger.debug(f"v={compute(a - 1)}")',
    )
    verdict = AstEquivalenceFilter().is_equivalent(mutant)
    assert verdict.is_equivalent is False


# ---------------------------------------------------------------------------
# Rule 5: algebraic_identity (Python type-preserving only)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("orig", "mut"),
    [
        ("return x + 0", "return x - 0"),
        ("return a == b", "return b == a"),
        ("return a != b", "return b != a"),
        ("for i in range(0, n): pass", "for i in range(n): pass"),
        ("return not (not (a == b))", "return a == b"),
        ("return not (not x)", "return bool(x)"),
    ],
)
def test_rule5_python_type_safe_identities_are_equivalent(orig: str, mut: str) -> None:
    verdict = AstEquivalenceFilter().is_equivalent(_make_mutant(orig, mut))
    assert verdict.is_equivalent is True
    assert verdict.stage == "stage1_ast"
    assert verdict.confidence == 1.0
    assert verdict.reason.startswith("algebraic_identity:")


@pytest.mark.parametrize(
    ("orig", "mut"),
    [
        # int / 1 returns float in Python -> NOT type-preserving!
        ("return x * 1", "return x / 1"),
        # float // 1 truncates -> NOT equivalent!
        ("return x * 1", "return x // 1"),
        # 0 + x != 0 - x
        ("return 0 + x", "return 0 - x"),
        # not (not 5) is True (bool), not 5 (int)
        ("return not (not x)", "return x"),
        # Swapping side-effecting calls is NOT guaranteed equivalent
        ("return pop_a() == pop_b()", "return pop_b() == pop_a()"),
        # range(1, n) != range(n)
        ("for i in range(1, n): pass", "for i in range(n): pass"),
    ],
)
def test_rule5_negative_unsafe_or_non_equivalent_mutations(orig: str, mut: str) -> None:
    verdict = AstEquivalenceFilter().is_equivalent(_make_mutant(orig, mut))
    assert verdict.is_equivalent is False


# ---------------------------------------------------------------------------
# MutmutEngine parser and mocked subprocess tests
# ---------------------------------------------------------------------------


def test_parse_mutmut_results_extracts_only_survived() -> None:
    output = (
        "pkg.math_ops.x_add__mutmut_1: killed\n"
        "pkg.math_ops.x_add__mutmut_2: survived\n"
        "    pkg.math_ops.x_sub__mutmut_1: timeout\n"
        "pkg.math_ops.x_sub__mutmut_2: not checked\n"
        "pkg.math_ops.x_mul__mutmut_3: survived\n"
    )
    assert parse_mutmut_results(output) == [
        "pkg.math_ops.x_add__mutmut_2",
        "pkg.math_ops.x_mul__mutmut_3",
    ]
    total, killed, surviving = parse_mutmut_results_summary(output)
    assert total == 4
    assert killed == 2
    assert surviving == [
        "pkg.math_ops.x_add__mutmut_2",
        "pkg.math_ops.x_mul__mutmut_3",
    ]


def test_parse_mutmut_show_extracts_mutant_metadata(tmp_path: Path) -> None:
    diff_output = (
        "# pkg.math_ops.x_add__mutmut_2: survived\n"
        "--- pkg/math_ops.py\n"
        "+++ pkg/math_ops.py\n"
        "@@ -10,4 +10,4 @@\n"
        " def add(a, b):\n"
        "-    return a + b\n"
        "+    return a - b\n"
        " \n"
    )
    mutant = parse_mutmut_show(
        "pkg.math_ops.x_add__mutmut_2",
        diff_output,
        project_dir=tmp_path,
    )
    assert mutant.mutant_id == "pkg.math_ops.x_add__mutmut_2"
    assert mutant.file_path == (tmp_path / "pkg/math_ops.py").resolve()
    assert mutant.lineno == 11
    assert mutant.original_line == "    return a + b"
    assert mutant.mutated_line == "    return a - b"
    assert mutant.operator == "return_mutation"
    assert "--- pkg/math_ops.py" in mutant.diff


def test_mutmut_engine_run_mocked_subprocess_and_cleanup(tmp_path: Path) -> None:
    # Create stale mutants/ cache and an existing pyproject.toml that must be restored.
    stale_mutants = tmp_path / "mutants"
    stale_mutants.mkdir()
    (stale_mutants / "stale.txt").write_text("old", encoding="utf-8")

    original_toml = '[project]\nname = "demo"\n'
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(original_toml, encoding="utf-8")

    (tmp_path / "tests").mkdir()
    observed_toml_during_run: list[str] = []
    observed_cmds: list[list[str]] = []

    def fake_subprocess_run(
        cmd: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        capture_output: bool,
        text: bool,
        timeout: int,
        check: bool,
    ) -> MagicMock:
        observed_cmds.append(cmd)
        assert "PYTHONPATH" not in env
        assert env.get("PYTHONHASHSEED") == "0"
        proc = MagicMock()
        proc.returncode = 0
        if "run" in cmd:
            assert cwd != tmp_path.resolve()
            observed_toml_during_run.append((cwd / "pyproject.toml").read_text(encoding="utf-8"))
            assert stale_mutants.exists()  # original project mutants/ is never deleted
            assert not (cwd / "mutants").exists()
            proc.stdout = "Done"
        elif "results" in cmd:
            proc.stdout = "demo.calc.x_inc__mutmut_1: killed\ndemo.calc.x_inc__mutmut_2: survived\n"
        elif "show" in cmd:
            proc.stdout = (
                "--- demo/calc.py\n"
                "+++ demo/calc.py\n"
                "@@ -3,3 +3,3 @@\n"
                " def inc(x):\n"
                "-    return x + 1\n"
                "+    return x + 2\n"
            )
        else:
            proc.stdout = ""
        proc.stderr = ""
        return proc

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        assert kwargs.get("start_new_session") is True
        cwd_arg = kwargs["cwd"]
        env_arg = kwargs["env"]
        assert isinstance(cwd_arg, Path)
        assert isinstance(env_arg, dict)
        res = fake_subprocess_run(
            cmd,
            cwd=cwd_arg,
            env=env_arg,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        popen_proc = MagicMock()
        popen_proc.pid = 424242
        popen_proc.communicate.return_value = (res.stdout, res.stderr)
        return popen_proc

    engine = MutmutEngine(python_executable="/custom/venv/bin/python", max_children=4)
    assert engine.python_executable == "/custom/venv/bin/python"

    with (
        patch("pymutroute.mutation.engine.subprocess.Popen", side_effect=fake_popen),
        patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_subprocess_run),
    ):
        result = engine.run(
            tmp_path,
            source_pkg="demo",
            test_dir=Path("tests"),
            covered_only=True,
            timeout_s=60,
        )

    assert isinstance(result, MutationRunResult)
    assert result.aborted is False
    assert result.total_mutants == 2
    assert result.killed_count == 1
    mutants = result.surviving_mutants
    assert len(mutants) == 1
    assert mutants[0].mutant_id == "demo.calc.x_inc__mutmut_2"
    assert mutants[0].lineno == 4
    assert mutants[0].original_line == "    return x + 1"
    assert mutants[0].mutated_line == "    return x + 2"
    assert mutants[0].file_path == (tmp_path / "demo/calc.py").resolve()

    # Verify temp workspace received mutate_only_covered_lines and original repo stayed untouched.
    assert len(observed_toml_during_run) == 1
    assert "mutate_only_covered_lines = true" in observed_toml_during_run[0]
    assert 'source_paths = ["demo"]' in observed_toml_during_run[0]
    assert pyproject.read_text(encoding="utf-8") == original_toml
    assert stale_mutants.exists()

    # Verify configured python_executable was used.
    assert observed_cmds[0][:3] == ["/custom/venv/bin/python", "-m", "mutmut"]


def test_mutmut_engine_strips_secrets_and_cleans_created_mutants_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PMR_LLM_API_KEY", "sk-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    (tmp_path / "tests").mkdir()

    captured_workspaces: list[Path] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        env = kwargs.get("env")
        cwd = kwargs.get("cwd")
        assert isinstance(env, dict)
        assert isinstance(cwd, Path)
        captured_workspaces.append(cwd)
        for secret_key in (
            "PMR_LLM_API_KEY",
            "OPENAI_API_KEY",
            "GITHUB_TOKEN",
            "AWS_SECRET_ACCESS_KEY",
        ):
            assert secret_key not in env
        proc = MagicMock()
        proc.returncode = 0
        proc.stdout = "demo.x__mutmut_1: killed\n" if "results" in cmd else ""
        proc.stderr = ""
        return proc

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        res = fake_run(cmd, **kwargs)
        popen_proc = MagicMock()
        popen_proc.pid = 11111
        popen_proc.communicate.return_value = (res.stdout, res.stderr)
        return popen_proc

    engine = MutmutEngine()
    with (
        patch("pymutroute.mutation.engine.subprocess.Popen", side_effect=fake_popen),
        patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run),
    ):
        res = engine.run(tmp_path, "demo", Path("tests"))

    assert res.total_mutants == 1
    assert res.killed_count == 1
    assert res.surviving_mutants == ()
    assert res.aborted is False
    assert not (tmp_path / "mutants").exists()
    assert all(not ws.exists() for ws in captured_workspaces)


def test_mutmut_engine_handles_timeout_gracefully(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        assert kwargs.get("start_new_session") is True
        popen_proc = MagicMock()
        popen_proc.pid = 99999
        popen_proc.communicate.side_effect = [
            subprocess.TimeoutExpired(cmd=cmd, timeout=5),
            ("", ""),
        ]
        return popen_proc

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        _ = (cmd, kwargs)
        proc = MagicMock()
        proc.returncode = 0
        proc.stdout = ""
        proc.stderr = ""
        return proc

    engine = MutmutEngine()
    with (
        patch("pymutroute.mutation.engine.subprocess.Popen", side_effect=fake_popen),
        patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run),
        patch("pymutroute.mutation.engine.os.killpg") as mock_killpg,
    ):
        result = engine.run(tmp_path, "demo", Path("tests"), covered_only=False, timeout_s=5)

    mock_killpg.assert_called_once()
    assert result == MutationRunResult(
        total_mutants=0, killed_count=0, surviving_mutants=(), aborted=False
    )
    assert not (tmp_path / "pyproject.toml").exists()


def test_mutmut_engine_results_timeout_sets_aborted(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        _ = (cmd, kwargs)
        popen_proc = MagicMock()
        popen_proc.pid = 55555
        popen_proc.communicate.return_value = ("", "")
        return popen_proc

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        _ = kwargs
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=30)

    engine = MutmutEngine()
    with (
        patch("pymutroute.mutation.engine.subprocess.Popen", side_effect=fake_popen),
        patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run),
    ):
        result = engine.run(tmp_path, "demo", Path("tests"), covered_only=True, timeout_s=5)

    assert result == MutationRunResult(
        total_mutants=0, killed_count=0, surviving_mutants=(), aborted=True
    )


def test_mutmut_engine_fetch_diffs_false_skips_show_subprocesses(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    observed_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        _ = kwargs
        observed_cmds.append(cmd)
        proc = MagicMock()
        proc.returncode = 0
        if "results" in cmd:
            proc.stdout = (
                "demo.calc.x_inc__mutmut_1: killed\n"
                "demo.calc.x_inc__mutmut_2: survived\n"
                "demo.calc.x_inc__mutmut_3: survived\n"
            )
        elif "show" in cmd:
            raise AssertionError("mutmut show must not be called when fetch_diffs=False")
        else:
            proc.stdout = ""
        proc.stderr = ""
        return proc

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        res = fake_run(cmd, **kwargs)
        popen_proc = MagicMock()
        popen_proc.pid = 33333
        popen_proc.communicate.return_value = (res.stdout, res.stderr)
        return popen_proc

    engine = MutmutEngine(python_executable="/custom/venv/bin/python")
    with (
        patch("pymutroute.mutation.engine.subprocess.Popen", side_effect=fake_popen),
        patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run),
    ):
        result = engine.run(
            tmp_path,
            source_pkg="demo",
            test_dir=Path("tests"),
            covered_only=True,
            timeout_s=60,
            fetch_diffs=False,
        )

    assert result.total_mutants == 3
    assert result.killed_count == 1
    assert result.aborted is False
    assert len(result.surviving_mutants) == 2
    assert [m.mutant_id for m in result.surviving_mutants] == [
        "demo.calc.x_inc__mutmut_2",
        "demo.calc.x_inc__mutmut_3",
    ]
    expected_path = (tmp_path / "demo/calc.py").resolve()
    assert all(m.file_path == expected_path for m in result.surviving_mutants)
    assert all(m.lineno == 0 and m.diff == "" for m in result.surviving_mutants)
    assert len(observed_cmds) == 2  # only `mutmut run` and `mutmut results`
    assert not any("show" in cmd for cmd in observed_cmds)


_HAS_MUTMUT = shutil.which("mutmut") is not None or importlib.util.find_spec("mutmut") is not None


@pytest.mark.skipif(not _HAS_MUTMUT, reason="mutmut is not installed in the current environment")
def test_mutmut_engine_integration_smoke(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "tiny"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_tiny.py").write_text(
        "from tiny import add\n\ndef test_add() -> None:\n    assert add(0, 0) == 0\n",
        encoding="utf-8",
    )

    engine = MutmutEngine(max_children=1)
    result = engine.run(tmp_path, "tiny", tests_dir, covered_only=True, timeout_s=60)
    assert isinstance(result, MutationRunResult)


def test_parse_mutmut_show_maps_function_relative_lineno_to_file_lineno(tmp_path: Path) -> None:
    pkg = tmp_path / "demo"
    pkg.mkdir()
    src_file = pkg / "calc.py"
    src_file.write_text(
        "# line 1\n"
        "# line 2\n"
        "# line 3\n"
        "# line 4\n"
        "\n"
        "def helper(x: int) -> int:\n"
        "    return x + 1\n"
        "\n"
        "class Box:\n"
        "    def __init__(self, v: int) -> None:\n"
        "        self.v = v\n"
        "\n"
        "    def compute(self, y: int) -> int:\n"
        "        base = y + 0\n"
        "        return self.v + base\n",
        encoding="utf-8",
    )

    func_diff = (
        "# demo.calc.x_helper__mutmut_1: survived\n"
        "--- demo/calc.py\n"
        "+++ demo/calc.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def helper(x: int) -> int:\n"
        "-    return x + 1\n"
        "+    return x + 2\n"
    )
    m_func = parse_mutmut_show("demo.calc.x_helper__mutmut_1", func_diff, project_dir=tmp_path)
    assert m_func.lineno == 7

    method_diff = (
        "# demo.calc.x\u01c1Box\u01c1compute__mutmut_2: survived\n"
        "--- demo/calc.py\n"
        "+++ demo/calc.py\n"
        "@@ -1,3 +1,3 @@\n"
        " def compute(self, y: int) -> int:\n"
        "     base = y + 0\n"
        "-    return self.v + base\n"
        "+    return self.v - base\n"
    )
    m_method = parse_mutmut_show(
        "demo.calc.x\u01c1Box\u01c1compute__mutmut_2",
        method_diff,
        project_dir=tmp_path,
    )
    assert m_method.lineno == 15


@pytest.mark.skipif(not _HAS_MUTMUT, reason="mutmut is not installed in the current environment")
def test_mutmut_engine_real_eq_filter_and_symbol_matching(tmp_path: Path) -> None:
    """End-to-end regression test with real mutmut 3.8.1 on an external test dir.

    Verifies:
    1. Staging tests inside project_dir with conftest.py avoids false kills;
    2. parse_mutmut_show maps function-relative line numbers to true file lines;
    3. _mutant_belongs_to_symbol matches surviving mutants of a function starting below line 1;
    4. AstEquivalenceFilter filters >= 1 equivalent mutant (debug log / x + 0 -> x - 0)
       while retaining the killable mutant (base + y -> base - y).
    """
    from pymutroute.agent.loop import _mutant_belongs_to_symbol
    from pymutroute.slicer import CallGraphSlicer

    proj_dir = tmp_path / "proj"
    pkg_dir = proj_dir / "demo"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "sample.py").write_text(
        "import logging\n\n"
        "logger = logging.getLogger(__name__)\n\n\n"
        "def compute(x: int, y: int) -> int:\n"
        '    """Compute sum with debug log."""\n'
        '    logger.debug("computing sum")\n'
        "    base = x + 0\n"
        "    return base + y\n",
        encoding="utf-8",
    )

    # Place test directory OUTSIDE proj_dir (mirroring TestGenAgent's TemporaryDirectory).
    external_test_dir = tmp_path / "external_mut_tests"
    external_test_dir.mkdir()
    (external_test_dir / "test_compute.py").write_text(
        "from demo.sample import compute\n\n"
        "def test_compute_zero() -> None:\n"
        "    assert compute(0, 0) == 0\n",
        encoding="utf-8",
    )

    slicer = CallGraphSlicer(proj_dir)
    syms = slicer.discover_symbols(proj_dir)
    compute_sym = next(s for s in syms if s.qualname == "compute")
    ctx = slicer.slice(compute_sym, max_tokens=4096)

    engine = MutmutEngine(max_children=1)
    result = engine.run(proj_dir, "demo", external_test_dir, covered_only=True, timeout_s=60)

    # No leftover staging directories or mutants/ cache.
    assert not list(proj_dir.glob("_pmr_mutmut_tests_*"))
    assert not (proj_dir / "mutants").exists()

    assert result.total_mutants > 0
    assert len(result.surviving_mutants) > 0

    belongs = [m for m in result.surviving_mutants if _mutant_belongs_to_symbol(m, compute_sym)]
    assert len(belongs) == len(result.surviving_mutants)

    ast_filter = AstEquivalenceFilter()
    eq_filtered = 0
    actionable: list[Mutant] = []
    for m in belongs:
        verdict = ast_filter.is_equivalent(m, ctx)
        if verdict.is_equivalent:
            eq_filtered += 1
        else:
            actionable.append(m)

    assert eq_filtered >= 1
    assert any("return base - y" in m.mutated_line for m in actionable)


@pytest.mark.skipif(not _HAS_MUTMUT, reason="mutmut is not installed in the current environment")
def test_mutmut_engine_supports_bare_package_imports(tmp_path: Path) -> None:
    """Verify conftest.py shim resolves legacy bare imports (like fuzzywuzzy's `import utils`)."""
    proj_dir = tmp_path / "bare_proj"
    pkg_dir = proj_dir / "legacy"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "helper.py").write_text(
        "def inc(n: int) -> int:\n    return n + 1\n",
        encoding="utf-8",
    )
    (pkg_dir / "core.py").write_text(
        "import helper\n\ndef compute(n: int) -> int:\n    return helper.inc(n) + 0\n",
        encoding="utf-8",
    )

    ext_tests = tmp_path / "ext_tests"
    ext_tests.mkdir()
    (ext_tests / "test_core.py").write_text(
        "from legacy.core import compute\n\ndef test_c() -> None:\n    assert compute(1) == 2\n",
        encoding="utf-8",
    )

    engine = MutmutEngine(max_children=1)
    result = engine.run(proj_dir, "legacy", ext_tests, covered_only=True, timeout_s=60)
    assert result.total_mutants > 0
    assert len(result.surviving_mutants) >= 1


def test_mutation_session_reuses_workspace_caches_diffs_and_skips_uncovered(
    tmp_path: Path,
) -> None:
    src_pkg = tmp_path / "demo"
    src_pkg.mkdir()
    (src_pkg / "calc.py").write_text(
        "def inc(x):\n    return x + 1\n\ndef dec(x):\n    return x - 1\n",
        encoding="utf-8",
    )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_calc.py").write_text("def test_a(): pass\n", encoding="utf-8")

    show_calls: list[str] = []
    run_calls: list[list[str]] = []
    workspaces: list[Path] = []

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        cwd = kwargs["cwd"]
        assert isinstance(cwd, Path)
        workspaces.append(cwd)
        run_calls.append(list(cmd))
        proc = MagicMock()
        proc.pid = 77777
        proc.communicate.return_value = ("", "")
        return proc

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        _ = kwargs
        proc = MagicMock()
        proc.returncode = 0
        proc.stderr = ""
        if "results" in cmd:
            if len(run_calls) == 1:
                proc.stdout = (
                    "demo.calc.x_inc__mutmut_1: survived\ndemo.calc.x_dec__mutmut_2: survived\n"
                )
            else:
                proc.stdout = "demo.calc.x_inc__mutmut_1: killed\n"
        elif "show" in cmd:
            mid = cmd[-1]
            show_calls.append(mid)
            if "inc" in mid:
                proc.stdout = (
                    "--- demo/calc.py\n+++ demo/calc.py\n@@ -1,2 +1,2 @@\n"
                    " def inc(x):\n-    return x + 1\n+    return x + 2\n"
                )
            else:
                proc.stdout = (
                    "--- demo/calc.py\n+++ demo/calc.py\n@@ -1,2 +1,2 @@\n"
                    " def dec(x):\n-    return x - 1\n+    return x - 2\n"
                )
        else:
            proc.stdout = ""
        return proc

    engine = MutmutEngine(max_children=2)
    with (
        patch("pymutroute.mutation.engine.subprocess.Popen", side_effect=fake_popen),
        patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run),
    ):
        with engine.open_session(tmp_path, "demo", incremental=True) as session:
            first = session.run_scan(tests_dir, covered_only=True, timeout_s=30)
            assert len(first.surviving_mutants) == 2
            assert session.diff_cache_size == 2
            assert len(show_calls) == 2
            ws = session.workspace
            assert ws is not None and ws.is_dir()

            # Incremental verify where only line 2 (inc) is covered; line 5 (dec) must be skipped.
            second = session.verify_mutants(
                "def test_inc(): assert True\n",
                "test_calc.py",
                ["demo.calc.x_inc__mutmut_1", "demo.calc.x_dec__mutmut_2"],
                covered_lines={1, 2},
                timeout_s=30,
            )
            assert second.aborted is False
            assert [m.mutant_id for m in second.surviving_mutants] == ["demo.calc.x_dec__mutmut_2"]
            # Only inc mutant was re-executed; dec was statically kept surviving.
            assert "demo.calc.x_inc__mutmut_1" in run_calls[1]
            assert "demo.calc.x_dec__mutmut_2" not in run_calls[1]
            assert len(set(workspaces)) == 1
            assert len(show_calls) == 2  # diff cache prevented any repeat `mutmut show`
        assert not ws.exists()


def test_mutation_session_verify_direct_env_fast_path(tmp_path: Path) -> None:
    """When mutmut 3.x trampoline layout exists, verify_mutants runs pytest directly."""
    import sys

    src_pkg = tmp_path / "demo"
    src_pkg.mkdir()
    (src_pkg / "__init__.py").write_text("", encoding="utf-8")
    (src_pkg / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    engine = MutmutEngine(python_executable=sys.executable, max_children=2)
    with engine.open_session(tmp_path, "demo", incremental=True) as session:
        ws = session._ensure_workspace()
        staging = Path(ws) / "_pmr_mutmut_tests_demo"
        staging.mkdir(parents=True)
        (staging / "conftest.py").write_text(
            "import pathlib, sys\n"
            "cwd = pathlib.Path.cwd()\n"
            "if str(cwd) not in sys.path:\n"
            "    sys.path.insert(0, str(cwd))\n",
            encoding="utf-8",
        )
        session._staging_dir = staging

        # Simulate mutmut 3.x trampoline inside workspace/mutants/
        mut_pkg = ws / "mutants" / "demo"
        mut_pkg.mkdir(parents=True)
        (mut_pkg / "__init__.py").write_text("", encoding="utf-8")
        (mut_pkg / "calc.py").write_text(
            "import os\n"
            "def add(a, b):\n"
            "    m = os.environ.get('MUTANT_UNDER_TEST')\n"
            "    if m == 'demo.calc.x_add__mutmut_1':\n"
            "        return a - b\n"
            "    return a + b\n",
            encoding="utf-8",
        )
        (ws / "mutants" / staging.name).mkdir(parents=True)

        new_test = "from demo.calc import add\n\ndef test_kill_sub():\n    assert add(3, 2) == 5\n"
        with patch.object(session, "_execute_mutmut") as mock_exec:
            res = session.verify_mutants(
                new_test,
                "test_calc_new.py",
                ["demo.calc.x_add__mutmut_1", "demo.calc.x_add__mutmut_2"],
                timeout_s=30,
            )
            mock_exec.assert_not_called()

        assert res.aborted is False
        assert res.total_mutants == 2
        assert res.killed_count == 1
        assert [m.mutant_id for m in res.surviving_mutants] == ["demo.calc.x_add__mutmut_2"]

        # Exit code 5 (no tests collected) falls back instead of fabricating kills.
        with patch.object(
            session,
            "_execute_mutmut",
            return_value=(2, 0, ["demo.calc.x_add__mutmut_1", "demo.calc.x_add__mutmut_2"], False),
        ) as mock_fallback:
            fb = session.verify_mutants(
                "# no tests collected\n",
                "test_empty.py",
                ["demo.calc.x_add__mutmut_1", "demo.calc.x_add__mutmut_2"],
                timeout_s=30,
            )
            mock_fallback.assert_called_once()
        assert fb.killed_count == 0
        assert len(fb.surviving_mutants) == 2


def test_mutmut_parallel_show_preserves_order_and_populates_show_s(tmp_path: Path) -> None:
    import time as _time

    src_pkg = tmp_path / "demo"
    src_pkg.mkdir()
    (src_pkg / "calc.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_calc.py").write_text("def test_f(): assert True\n", encoding="utf-8")

    ids = [f"demo.calc.x_f__mutmut_{i}" for i in range(1, 5)]

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        _ = (cmd, kwargs)
        proc = MagicMock()
        proc.pid = 88888
        proc.communicate.return_value = ("", "")
        return proc

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        _ = kwargs
        proc = MagicMock()
        proc.returncode = 0
        proc.stderr = ""
        if "results" in cmd:
            proc.stdout = "\n".join(f"{mid}: survived" for mid in ids)
        elif "show" in cmd:
            _time.sleep(0.03)
            mid = cmd[-1]
            idx = mid.split("_")[-1]
            proc.stdout = (
                "--- demo/calc.py\n+++ demo/calc.py\n@@ -1,2 +1,2 @@\n"
                f" def f(x):\n-    return x + 1\n+    return x + {idx}\n"
            )
        else:
            proc.stdout = ""
        return proc

    engine = MutmutEngine(max_children=2)
    with (
        patch("pymutroute.mutation.engine.subprocess.Popen", side_effect=fake_popen),
        patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run),
    ):
        res = engine.run(tmp_path, "demo", tests_dir, covered_only=True, timeout_s=30)

    assert [m.mutant_id for m in res.surviving_mutants] == ids
    assert res.show_s > 0.0


def test_cached_equivalence_filter_memoizes_file_sha_by_stat(tmp_path: Path) -> None:
    from pymutroute.mutation.stage2_slm import CachedEquivalenceFilter
    from pymutroute.types import FilterVerdict

    src = tmp_path / "mod.py"
    src.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    class _Inner:
        def is_equivalent(self, mutant: Mutant, context: object = None) -> FilterVerdict:
            _ = (mutant, context)
            return FilterVerdict(is_equivalent=False, stage=1, confidence=1.0, reason="diff")

    flt = CachedEquivalenceFilter(_Inner())
    m1 = Mutant("m1", src, 2, "return a + b", "return a - b", diff="d1")
    m2 = Mutant("m2", src, 2, "return a + b", "return a * b", diff="d2")

    read_count = 0
    orig_read_bytes = Path.read_bytes

    def _counting_read(self: Path) -> bytes:
        nonlocal read_count
        if self == src:
            read_count += 1
        return orig_read_bytes(self)

    with patch.object(Path, "read_bytes", _counting_read):
        flt.is_equivalent(m1)
        flt.is_equivalent(m2)
    assert read_count == 1

    # Modifying file invalidates stat key and forces a fresh hash read.
    src.write_text("def add(a, b):\n    return a + b + 0\n", encoding="utf-8")
    with patch.object(Path, "read_bytes", _counting_read):
        flt.is_equivalent(m1)
    assert read_count == 2
