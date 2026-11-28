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
        proc = MagicMock()
        proc.returncode = 0
        if "run" in cmd:
            observed_toml_during_run.append(pyproject.read_text(encoding="utf-8"))
            assert not stale_mutants.exists()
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

    engine = MutmutEngine(python_executable="/custom/venv/bin/python", max_children=4)
    assert engine.python_executable == "/custom/venv/bin/python"

    with patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_subprocess_run):
        result = engine.run(
            tmp_path,
            source_pkg="demo",
            test_dir=Path("tests"),
            covered_only=True,
            timeout_s=60,
        )

    assert isinstance(result, MutationRunResult)
    assert result.total_mutants == 2
    assert result.killed_count == 1
    mutants = result.surviving_mutants
    assert len(mutants) == 1
    assert mutants[0].mutant_id == "demo.calc.x_inc__mutmut_2"
    assert mutants[0].lineno == 4
    assert mutants[0].original_line == "    return x + 1"
    assert mutants[0].mutated_line == "    return x + 2"
    assert mutants[0].file_path == (tmp_path / "demo/calc.py").resolve()

    # Verify mutate_only_covered_lines was written during run and original pyproject restored.
    assert len(observed_toml_during_run) == 1
    assert "mutate_only_covered_lines = true" in observed_toml_during_run[0]
    assert 'source_paths = ["demo"]' in observed_toml_during_run[0]
    assert pyproject.read_text(encoding="utf-8") == original_toml

    # Verify configured python_executable was used.
    assert observed_cmds[0][:3] == ["/custom/venv/bin/python", "-m", "mutmut"]


def test_mutmut_engine_strips_secrets_and_cleans_created_mutants_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PMR_LLM_API_KEY", "sk-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-secret")
    (tmp_path / "tests").mkdir()

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        env = kwargs.get("env")
        assert isinstance(env, dict)
        assert "PMR_LLM_API_KEY" not in env
        assert "OPENAI_API_KEY" not in env
        assert "GITHUB_TOKEN" not in env
        if "run" in cmd:
            (tmp_path / "mutants").mkdir(exist_ok=True)
            (tmp_path / "mutants" / "m.py").write_text("x = 1\n", encoding="utf-8")
        proc = MagicMock()
        proc.returncode = 0
        proc.stdout = "demo.x__mutmut_1: killed\n" if "results" in cmd else ""
        proc.stderr = ""
        return proc

    engine = MutmutEngine()
    with patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run):
        res = engine.run(tmp_path, "demo", Path("tests"))

    assert res.total_mutants == 1
    assert res.killed_count == 1
    assert res.surviving_mutants == ()
    assert not (tmp_path / "mutants").exists()


def test_mutmut_engine_handles_timeout_gracefully(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()

    def fake_run(
        cmd: list[str],
        **kwargs: object,
    ) -> MagicMock:
        if "run" in cmd:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=5)
        proc = MagicMock()
        proc.returncode = 0
        proc.stdout = ""
        proc.stderr = ""
        return proc

    engine = MutmutEngine()
    with patch("pymutroute.mutation.engine.subprocess.run", side_effect=fake_run):
        result = engine.run(tmp_path, "demo", Path("tests"), covered_only=False, timeout_s=5)

    assert result == MutationRunResult(total_mutants=0, killed_count=0, surviving_mutants=())
    assert not (tmp_path / "pyproject.toml").exists()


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
