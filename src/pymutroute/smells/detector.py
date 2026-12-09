"""AST-based static test smell detector for Python unit test suites (P4.9)."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

SMELL_ASSERTION_ROULETTE: Final[str] = "assertion_roulette"
SMELL_EAGER_TEST: Final[str] = "eager_test"
SMELL_MAGIC_NUMBER: Final[str] = "magic_number"
SMELL_DUPLICATE_ASSERT: Final[str] = "duplicate_assert"
SMELL_CONDITIONAL_TEST_LOGIC: Final[str] = "conditional_test_logic"
SMELL_SENSITIVE_EQUALITY: Final[str] = "sensitive_equality"
SMELL_MYSTERY_GUEST: Final[str] = "mystery_guest"

ALL_SMELL_KINDS: Final[tuple[str, ...]] = (
    SMELL_ASSERTION_ROULETTE,
    SMELL_EAGER_TEST,
    SMELL_MAGIC_NUMBER,
    SMELL_DUPLICATE_ASSERT,
    SMELL_CONDITIONAL_TEST_LOGIC,
    SMELL_SENSITIVE_EQUALITY,
    SMELL_MYSTERY_GUEST,
)

_ALLOWED_LITERALS: Final[frozenset[int | float]] = frozenset({-1, 0, 1, 2})
_IGNORED_BUILTIN_CALLS: Final[frozenset[str]] = frozenset(
    {
        "abs",
        "all",
        "any",
        "bool",
        "bytes",
        "callable",
        "chr",
        "dict",
        "dir",
        "enumerate",
        "filter",
        "float",
        "frozenset",
        "getattr",
        "hasattr",
        "hash",
        "id",
        "int",
        "isinstance",
        "issubclass",
        "iter",
        "len",
        "list",
        "map",
        "max",
        "min",
        "next",
        "object",
        "ord",
        "pow",
        "print",
        "range",
        "repr",
        "reversed",
        "round",
        "set",
        "setattr",
        "slice",
        "sorted",
        "str",
        "sum",
        "super",
        "tuple",
        "type",
        "vars",
        "zip",
    }
)
_IGNORED_CALL_PREFIXES: Final[tuple[str, ...]] = ("pytest.", "mock.", "unittest.")
_EXTERNAL_IO_CALLS: Final[frozenset[str]] = frozenset(
    {
        "open",
        "os.getenv",
        "sqlite3.connect",
        "requests.get",
        "requests.post",
        "requests.put",
        "requests.delete",
        "requests.request",
        "urllib.request.urlopen",
    }
)
_EXTERNAL_PATH_METHODS: Final[frozenset[str]] = frozenset(
    {"read_text", "read_bytes", "write_text", "write_bytes", "open"}
)
_FIXTURE_ISOLATION_ARGS: Final[frozenset[str]] = frozenset(
    {"tmp_path", "tmpdir", "monkeypatch", "tmp_path_factory"}
)


@dataclass(frozen=True)
class TestSmell:
    """Single detected test smell occurrence inside a test function."""

    kind: str
    file_path: str
    test_name: str
    lineno: int
    detail: str


@dataclass(frozen=True)
class FileSmellReport:
    """Aggregated smell report for a single Python test file."""

    file_path: str
    test_functions: int
    smells: tuple[TestSmell, ...] = ()
    parse_error: str = ""

    @property
    def total_smells(self) -> int:
        """Total number of smell findings in this file."""
        return len(self.smells)

    def counts_by_kind(self) -> dict[str, int]:
        """Return counts keyed by all canonical smell kinds."""
        counter = Counter(smell.kind for smell in self.smells)
        return {kind: counter.get(kind, 0) for kind in ALL_SMELL_KINDS}


@dataclass(frozen=True)
class SuiteSmellReport:
    """Aggregated smell report across a directory of Python test files."""

    root: str
    file_reports: tuple[FileSmellReport, ...] = field(default_factory=tuple)

    @property
    def total_files(self) -> int:
        """Total number of scanned test files."""
        return len(self.file_reports)

    @property
    def total_test_functions(self) -> int:
        """Total number of ``test_*`` functions across all scanned files."""
        return sum(report.test_functions for report in self.file_reports)

    @property
    def total_smells(self) -> int:
        """Total number of smell findings across all scanned files."""
        return sum(report.total_smells for report in self.file_reports)

    @property
    def smells_per_test(self) -> float:
        """Mean smells per ``test_*`` function (0.0 when no test functions exist)."""
        if self.total_test_functions == 0:
            return 0.0
        return round(self.total_smells / self.total_test_functions, 4)

    def counts_by_kind(self) -> dict[str, int]:
        """Return summed counts keyed by all canonical smell kinds."""
        totals: dict[str, int] = {kind: 0 for kind in ALL_SMELL_KINDS}
        for report in self.file_reports:
            for kind, value in report.counts_by_kind().items():
                totals[kind] += value
        return totals


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _iter_test_body_nodes(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterable[ast.AST]:
    """Walk statements and expressions inside ``fn`` without descending into nested defs."""
    stack: list[ast.AST] = list(reversed(fn.body))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for child in reversed(list(ast.iter_child_nodes(node))):
            stack.append(child)


def _iter_expr_nodes(root: ast.AST) -> Iterable[ast.AST]:
    stack: list[ast.AST] = [root]
    while stack:
        node = stack.pop()
        yield node
        for child in reversed(list(ast.iter_child_nodes(node))):
            stack.append(child)


def _is_str_or_repr_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    name = _dotted_name(node.func)
    if name in {"str", "repr"}:
        return True
    return name.endswith((".__str__", ".__repr__"))


def _extract_numeric_literal(node: ast.AST) -> tuple[int, int | float] | None:
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        return node.lineno, node.value
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, (int, float))
        and not isinstance(node.operand.value, bool)
    ):
        return node.lineno, -node.operand.value
    return None


def _function_param_names(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names = {arg.arg for arg in fn.args.posonlyargs}
    names.update(arg.arg for arg in fn.args.args)
    names.update(arg.arg for arg in fn.args.kwonlyargs)
    if fn.args.vararg is not None:
        names.add(fn.args.vararg.arg)
    if fn.args.kwarg is not None:
        names.add(fn.args.kwarg.arg)
    return names


def _detect_function_smells(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    file_path: str,
    eager_threshold: int,
) -> list[TestSmell]:
    findings: list[TestSmell] = []
    param_names = _function_param_names(fn)
    has_isolation_fixture = bool(param_names & _FIXTURE_ISOLATION_ARGS)

    assert_stmts: list[ast.Assert] = []
    distinct_calls: set[str] = set()
    conditional_lines: list[int] = []
    mystery_hits: list[tuple[int, str]] = []
    magic_seen: set[tuple[int, int | float]] = set()
    sensitive_lines: set[int] = set()
    assert_dumps: Counter[str] = Counter()
    assert_first_line: dict[str, int] = {}

    for node in _iter_test_body_nodes(fn):
        if isinstance(node, ast.Assert):
            assert_stmts.append(node)
            expr_dump = ast.dump(node.test, include_attributes=False)
            assert_dumps[expr_dump] += 1
            assert_first_line.setdefault(expr_dump, node.lineno)

            for expr in _iter_expr_nodes(node.test):
                if (
                    isinstance(expr, ast.UnaryOp)
                    and isinstance(expr.op, ast.USub)
                    and isinstance(expr.operand, ast.Constant)
                ):
                    lit = _extract_numeric_literal(expr)
                    if lit is not None and lit[1] not in _ALLOWED_LITERALS:
                        magic_seen.add(lit)
                    continue
                if isinstance(expr, ast.Constant):
                    # Skip positive constant child already handled as part of UnaryOp USub
                    lit = _extract_numeric_literal(expr)
                    if (
                        lit is not None
                        and lit[1] not in _ALLOWED_LITERALS
                        and not any(ln == lit[0] and val == -lit[1] for ln, val in magic_seen)
                    ):
                        magic_seen.add(lit)
                if isinstance(expr, ast.Compare):
                    has_eq = any(isinstance(op, (ast.Eq, ast.NotEq)) for op in expr.ops)
                    if has_eq:
                        sides = [expr.left, *expr.comparators]
                        if any(_is_str_or_repr_call(side) for side in sides):
                            sensitive_lines.add(node.lineno)

        elif isinstance(
            node,
            (
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.IfExp,
                ast.ListComp,
                ast.SetComp,
                ast.DictComp,
                ast.GeneratorExp,
            ),
        ):
            conditional_lines.append(node.lineno)

        elif isinstance(node, ast.Call):
            cname = _dotted_name(node.func)
            if cname and (
                cname not in _IGNORED_BUILTIN_CALLS
                and not cname.startswith(_IGNORED_CALL_PREFIXES)
                and not cname.endswith(".assert_called_once")
            ):
                distinct_calls.add(cname)

            if not has_isolation_fixture and cname:
                last_attr = cname.rsplit(".", 1)[-1]
                is_path_io = last_attr in _EXTERNAL_PATH_METHODS and (
                    "Path(" in ast.unparse(node.func)
                    or any(hint in cname.lower() for hint in ("path", "file"))
                )
                if cname in _EXTERNAL_IO_CALLS or is_path_io:
                    mystery_hits.append((node.lineno, cname))

        elif isinstance(node, ast.Attribute) and not has_isolation_fixture:
            attr_name = _dotted_name(node)
            if attr_name == "os.environ":
                mystery_hits.append((node.lineno, attr_name))

    no_msg_asserts = [stmt for stmt in assert_stmts if stmt.msg is None]
    if len(no_msg_asserts) >= 2:
        findings.append(
            TestSmell(
                kind=SMELL_ASSERTION_ROULETTE,
                file_path=file_path,
                test_name=fn.name,
                lineno=no_msg_asserts[1].lineno,
                detail=f"{len(no_msg_asserts)} assertions without diagnostic messages.",
            )
        )

    if len(distinct_calls) >= eager_threshold:
        findings.append(
            TestSmell(
                kind=SMELL_EAGER_TEST,
                file_path=file_path,
                test_name=fn.name,
                lineno=fn.lineno,
                detail=(
                    f"{len(distinct_calls)} distinct calls in one test "
                    f"({', '.join(sorted(distinct_calls)[:4])}...)."
                ),
            )
        )

    for ln, val in sorted(magic_seen):
        findings.append(
            TestSmell(
                kind=SMELL_MAGIC_NUMBER,
                file_path=file_path,
                test_name=fn.name,
                lineno=ln,
                detail=f"Magic numeric literal {val!r} in assertion.",
            )
        )

    for expr_dump, count in assert_dumps.items():
        if count >= 2:
            findings.append(
                TestSmell(
                    kind=SMELL_DUPLICATE_ASSERT,
                    file_path=file_path,
                    test_name=fn.name,
                    lineno=assert_first_line[expr_dump],
                    detail=f"Assertion expression repeated {count} times.",
                )
            )

    if conditional_lines:
        findings.append(
            TestSmell(
                kind=SMELL_CONDITIONAL_TEST_LOGIC,
                file_path=file_path,
                test_name=fn.name,
                lineno=conditional_lines[0],
                detail=f"{len(conditional_lines)} conditional/loop construct(s) in test.",
            )
        )

    for ln in sorted(sensitive_lines):
        findings.append(
            TestSmell(
                kind=SMELL_SENSITIVE_EQUALITY,
                file_path=file_path,
                test_name=fn.name,
                lineno=ln,
                detail="Compares str()/repr() string output instead of structured attributes.",
            )
        )

    if mystery_hits:
        first_ln, first_api = mystery_hits[0]
        findings.append(
            TestSmell(
                kind=SMELL_MYSTERY_GUEST,
                file_path=file_path,
                test_name=fn.name,
                lineno=first_ln,
                detail=f"External I/O/env access ({first_api}) without isolation fixture.",
            )
        )

    return findings


def detect_smells_in_source(
    source: str,
    file_path: str | Path = "<memory>",
    *,
    eager_threshold: int = 4,
) -> FileSmellReport:
    """Detect Python test smells in ``source`` via static AST inspection."""
    file_str = str(file_path).replace("\\", "/")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return FileSmellReport(
            file_path=file_str,
            test_functions=0,
            smells=(),
            parse_error=f"SyntaxError: {exc.msg} (line {exc.lineno})",
        )

    test_fns = 0
    smells: list[TestSmell] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            "test"
        ):
            test_fns += 1
            smells.extend(
                _detect_function_smells(
                    node,
                    file_path=file_str,
                    eager_threshold=eager_threshold,
                )
            )

    smells.sort(key=lambda item: (item.lineno, item.kind))
    return FileSmellReport(
        file_path=file_str,
        test_functions=test_fns,
        smells=tuple(smells),
    )


def detect_smells_in_file(path: Path, *, eager_threshold: int = 4) -> FileSmellReport:
    """Read ``path`` and run AST test smell detection."""
    source = path.read_text(encoding="utf-8", errors="replace")
    return detect_smells_in_source(source, path, eager_threshold=eager_threshold)


def detect_smells_in_dir(
    root: Path,
    *,
    pattern: str = "test_*.py",
    eager_threshold: int = 4,
) -> SuiteSmellReport:
    """Recursively detect test smells across matching test files under ``root``."""
    if not root.is_dir():
        raise FileNotFoundError(f"Test directory not found: {root}")

    reports: list[FileSmellReport] = []
    for path in sorted(root.rglob(pattern)):
        if path.is_file():
            reports.append(detect_smells_in_file(path, eager_threshold=eager_threshold))

    return SuiteSmellReport(
        root=str(root).replace("\\", "/"),
        file_reports=tuple(reports),
    )


__all__ = [
    "ALL_SMELL_KINDS",
    "SMELL_ASSERTION_ROULETTE",
    "SMELL_CONDITIONAL_TEST_LOGIC",
    "SMELL_DUPLICATE_ASSERT",
    "SMELL_EAGER_TEST",
    "SMELL_MAGIC_NUMBER",
    "SMELL_MYSTERY_GUEST",
    "SMELL_SENSITIVE_EQUALITY",
    "FileSmellReport",
    "SuiteSmellReport",
    "TestSmell",
    "detect_smells_in_dir",
    "detect_smells_in_file",
    "detect_smells_in_source",
]
