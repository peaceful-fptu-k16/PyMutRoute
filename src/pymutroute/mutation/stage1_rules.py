"""Stage 1 Python-specific static AST equivalent mutant filter (Contribution C2 Stage 1).

This module implements conservative, precision-first AST rules to detect trivial
equivalent mutants in Python without relying on compiler bytecode optimization
(TCE). It is strictly distinct from the infrastructure-level
``mutate_only_covered_lines`` option in ``mutmut``.
"""

from __future__ import annotations

import ast
import copy
import dis
import textwrap
import types
from collections.abc import Callable

from pymutroute.types import CodeContext, FilterVerdict, Mutant

_DEBUG_LOGGER_NAMES: frozenset[str] = frozenset({"logging", "logger", "log", "_logger", "_log"})


def _replace_line_in_source(
    source: str,
    target_lineno: int,
    original_line: str,
    mutated_line: str,
    *,
    base_lineno: int = 1,
) -> tuple[str, str] | None:
    """Replace the target line in ``source`` if it matches ``original_line``."""
    lines = source.splitlines(keepends=True)
    idx = target_lineno - base_lineno
    if not (0 <= idx < len(lines)):
        return None

    existing = lines[idx]
    existing_no_nl = existing.rstrip("\r\n")
    nl = existing[len(existing_no_nl) :]

    orig_no_nl = original_line.rstrip("\r\n")
    mut_no_nl = mutated_line.rstrip("\r\n")

    if existing_no_nl == orig_no_nl:
        replacement = mut_no_nl + nl
    elif existing_no_nl.strip() == orig_no_nl.strip():
        leading_ws = existing_no_nl[: len(existing_no_nl) - len(existing_no_nl.lstrip())]
        replacement = leading_ws + mut_no_nl.lstrip() + nl
    else:
        return None

    mutated_lines = list(lines)
    mutated_lines[idx] = replacement
    return source, "".join(mutated_lines)


def _extract_source_pair(
    mutant: Mutant,
    context: CodeContext | None,
) -> tuple[str, str]:
    """Build ``(original_source, mutated_source)`` from context, file on disk, or line snippet."""
    if context is not None and context.source:
        pair = _replace_line_in_source(
            context.source,
            mutant.lineno,
            mutant.original_line,
            mutant.mutated_line,
            base_lineno=context.target.lineno,
        )
        if pair is not None:
            return pair
        if context.target.lineno != 1:
            pair = _replace_line_in_source(
                context.source,
                mutant.lineno,
                mutant.original_line,
                mutant.mutated_line,
                base_lineno=1,
            )
            if pair is not None:
                return pair

    if mutant.file_path.is_file():
        try:
            file_source = mutant.file_path.read_text(encoding="utf-8")
        except OSError:
            file_source = ""
        if file_source:
            pair = _replace_line_in_source(
                file_source,
                mutant.lineno,
                mutant.original_line,
                mutant.mutated_line,
                base_lineno=1,
            )
            if pair is not None:
                return pair

    return textwrap.dedent(mutant.original_line), textwrap.dedent(mutant.mutated_line)


def _parse_python(source: str) -> ast.Module | None:
    """Parse Python source, tolerating standalone block headers in snippet mode."""
    try:
        return ast.parse(source)
    except SyntaxError:
        stripped = source.strip()
        if stripped.endswith(":"):
            try:
                return ast.parse(f"{source}\n    pass\n")
            except SyntaxError:
                return None
        return None


def _ast_equal(left: ast.AST, right: ast.AST) -> bool:
    """Compare two ASTs structurally, ignoring line numbers and column offsets."""
    return ast.dump(left, include_attributes=False) == ast.dump(right, include_attributes=False)


# ---------------------------------------------------------------------------
# Rule 1: docstring_or_comment_only
# ---------------------------------------------------------------------------


def _is_docstring_stmt(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


class _DocstringStripper(ast.NodeTransformer):
    """Remove module, class, and function docstrings from an AST."""

    def _strip_body(self, body: list[ast.stmt]) -> list[ast.stmt]:
        if body and _is_docstring_stmt(body[0]):
            return body[1:]
        return body

    def visit_Module(self, node: ast.Module) -> ast.AST:
        self.generic_visit(node)
        node.body = self._strip_body(node.body)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        self.generic_visit(node)
        node.body = self._strip_body(node.body)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        self.generic_visit(node)
        node.body = self._strip_body(node.body)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        self.generic_visit(node)
        node.body = self._strip_body(node.body)
        return node


def _check_docstring_or_comment_only(
    orig_source: str,
    orig_tree: ast.Module,
    mut_tree: ast.Module,
) -> str | None:
    if _ast_equal(orig_tree, mut_tree):
        return "docstring_or_comment_only: AST identical (comment or whitespace change only)"

    # Be conservative if the source inspects __doc__ at runtime.
    if "__doc__" in orig_source:
        return None

    orig_stripped = _DocstringStripper().visit(copy.deepcopy(orig_tree))
    mut_stripped = _DocstringStripper().visit(copy.deepcopy(mut_tree))
    if _ast_equal(orig_stripped, mut_stripped):
        return "docstring_or_comment_only: mutation only alters a docstring literal"
    return None


# ---------------------------------------------------------------------------
# Rule 2: type_annotation_only
# ---------------------------------------------------------------------------


class _AnnotationStripper(ast.NodeTransformer):
    """Remove parameter, return, and variable type annotations from an AST."""

    def visit_arg(self, node: ast.arg) -> ast.AST:
        self.generic_visit(node)
        node.annotation = None
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        self.generic_visit(node)
        node.returns = None
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        self.generic_visit(node)
        node.returns = None
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        self.generic_visit(node)
        node.annotation = ast.Constant(value=None)
        return node


def _check_type_annotation_only(
    orig_source: str,
    orig_tree: ast.Module,
    mut_tree: ast.Module,
) -> str | None:
    # Be conservative if runtime type hint introspection is present.
    if "get_type_hints" in orig_source or "__annotations__" in orig_source:
        return None

    orig_stripped = _AnnotationStripper().visit(copy.deepcopy(orig_tree))
    mut_stripped = _AnnotationStripper().visit(copy.deepcopy(mut_tree))
    if _ast_equal(orig_stripped, mut_stripped):
        return "type_annotation_only: mutation only alters type annotations"
    return None


# ---------------------------------------------------------------------------
# Rule 3: dead_code_branch
# ---------------------------------------------------------------------------


def _is_static_false_test(test: ast.expr) -> bool:
    """Return True for statically unreachable ``if`` conditions."""
    if isinstance(test, ast.Constant) and test.value is False:
        return True
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return (
        isinstance(test, ast.Attribute)
        and test.attr == "TYPE_CHECKING"
        and isinstance(test.value, ast.Name)
        and test.value.id == "typing"
    )


def _is_static_true_test(test: ast.expr) -> bool:
    return isinstance(test, ast.Constant) and test.value is True


def _truncate_after_terminator(stmts: list[ast.stmt]) -> list[ast.stmt]:
    """Drop statements following an unconditional ``return`` or ``raise`` in the same block."""
    kept: list[ast.stmt] = []
    for stmt in stmts:
        kept.append(stmt)
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
    return kept


class _DeadCodePruner(ast.NodeTransformer):
    """Prune statically unreachable branches and post-return/post-raise dead statements."""

    def _prune_block(self, stmts: list[ast.stmt]) -> list[ast.stmt]:
        truncated = _truncate_after_terminator(stmts)
        result: list[ast.stmt] = []
        for stmt in truncated:
            visited = self.visit(stmt)
            if isinstance(visited, ast.stmt):
                result.append(visited)
        return result

    def visit_Module(self, node: ast.Module) -> ast.AST:
        node.body = self._prune_block(node.body)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.body = self._prune_block(node.body)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        node.body = self._prune_block(node.body)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        node.body = self._prune_block(node.body)
        return node

    def visit_If(self, node: ast.If) -> ast.AST:
        if _is_static_false_test(node.test):
            node.body = []
            node.orelse = self._prune_block(node.orelse)
        elif _is_static_true_test(node.test):
            node.body = self._prune_block(node.body)
            node.orelse = []
        else:
            node.body = self._prune_block(node.body)
            node.orelse = self._prune_block(node.orelse)
        return node

    def visit_For(self, node: ast.For) -> ast.AST:
        node.body = self._prune_block(node.body)
        node.orelse = self._prune_block(node.orelse)
        return node

    def visit_AsyncFor(self, node: ast.AsyncFor) -> ast.AST:
        node.body = self._prune_block(node.body)
        node.orelse = self._prune_block(node.orelse)
        return node

    def visit_While(self, node: ast.While) -> ast.AST:
        node.body = self._prune_block(node.body)
        node.orelse = self._prune_block(node.orelse)
        return node

    def visit_With(self, node: ast.With) -> ast.AST:
        node.body = self._prune_block(node.body)
        return node

    def visit_AsyncWith(self, node: ast.AsyncWith) -> ast.AST:
        node.body = self._prune_block(node.body)
        return node

    def visit_Try(self, node: ast.Try) -> ast.AST:
        node.body = self._prune_block(node.body)
        for handler in node.handlers:
            handler.body = self._prune_block(handler.body)
        node.orelse = self._prune_block(node.orelse)
        node.finalbody = self._prune_block(node.finalbody)
        return node


def _check_dead_code_branch(
    _orig_source: str,
    orig_tree: ast.Module,
    mut_tree: ast.Module,
) -> str | None:
    orig_pruned = _DeadCodePruner().visit(copy.deepcopy(orig_tree))
    mut_pruned = _DeadCodePruner().visit(copy.deepcopy(mut_tree))
    if _ast_equal(orig_pruned, mut_pruned):
        return (
            "dead_code_branch: mutation lies inside a statically unreachable branch "
            "or after an unconditional return/raise"
        )
    return None


# ---------------------------------------------------------------------------
# Rule 4: logging_or_debug_string
# ---------------------------------------------------------------------------


def _is_debug_log_call(node: ast.Call, *, include_warnings: bool) -> bool:
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False

    if func.attr == "debug":
        receiver = func.value
        if isinstance(receiver, ast.Name) and receiver.id in _DEBUG_LOGGER_NAMES:
            return True
        return isinstance(receiver, ast.Attribute) and receiver.attr in _DEBUG_LOGGER_NAMES

    return (
        include_warnings
        and func.attr == "warn"
        and isinstance(func.value, ast.Name)
        and func.value.id == "warnings"
    )


def _mask_message_expr(expr: ast.expr) -> ast.expr:
    """Replace static string literal portions of a log message while keeping expressions intact."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return ast.Constant(value="<DEBUG_LOG_MSG>")
    if isinstance(expr, ast.JoinedStr):
        masked_values: list[ast.expr] = [
            ast.Constant(value="<DEBUG_LOG_MSG>")
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
            else part
            for part in expr.values
        ]
        return ast.JoinedStr(values=masked_values)
    return expr


class _DebugLogStringNormalizer(ast.NodeTransformer):
    """Mask static message string literals inside debug logging calls."""

    def __init__(self, *, include_warnings: bool = False) -> None:
        self._include_warnings = include_warnings

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        if _is_debug_log_call(node, include_warnings=self._include_warnings):
            if node.args:
                node.args[0] = _mask_message_expr(node.args[0])
            for kw in node.keywords:
                if kw.arg in {"msg", "message"}:
                    kw.value = _mask_message_expr(kw.value)
        return node


def _check_logging_or_debug_string(
    orig_tree: ast.Module,
    mut_tree: ast.Module,
    *,
    include_warnings: bool,
) -> str | None:
    orig_norm = _DebugLogStringNormalizer(include_warnings=include_warnings).visit(
        copy.deepcopy(orig_tree)
    )
    mut_norm = _DebugLogStringNormalizer(include_warnings=include_warnings).visit(
        copy.deepcopy(mut_tree)
    )
    if _ast_equal(orig_norm, mut_norm):
        return "logging_or_debug_string: mutation only alters a debug logging message string"
    return None


# ---------------------------------------------------------------------------
# Rule 5: algebraic_identity (Python type-preserving only)
# ---------------------------------------------------------------------------


def _is_int_zero(node: ast.expr) -> bool:
    """Return True strictly for the integer literal ``0`` (excluding ``False`` and ``0.0``)."""
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value == 0


def _is_pure_expr(node: ast.expr) -> bool:
    """Return True if evaluating ``node`` cannot trigger observable side effects."""
    if isinstance(node, (ast.Name, ast.Constant)):
        return True
    if isinstance(node, ast.UnaryOp):
        return _is_pure_expr(node.operand)
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(_is_pure_expr(elt) for elt in node.elts)
    return False


def _is_guaranteed_bool(node: ast.expr) -> bool:
    """Return True if ``node`` is guaranteed to evaluate to a Python ``bool``."""
    if isinstance(node, ast.Constant) and type(node.value) is bool:
        return True
    if isinstance(node, ast.Compare):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "bool"
        and len(node.args) == 1
        and not node.keywords
    )


class _AlgebraicNormalizer(ast.NodeTransformer):
    """Canonicalize strictly Python-type-preserving algebraic and logical identities."""

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        # x - 0 <-> x + 0 (exact same result and type in Python; note: 0 - x != 0 + x)
        # Explicitly excludes x * 1 <-> x / 1 because int / 1 yields float in Python.
        if isinstance(node.op, ast.Sub) and _is_int_zero(node.right):
            return ast.BinOp(left=node.left, op=ast.Add(), right=node.right)
        return node

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        # Commutative a == b <-> b == a and a != b <-> b != a for pure operands.
        if (
            len(node.ops) == 1
            and len(node.comparators) == 1
            and isinstance(node.ops[0], (ast.Eq, ast.NotEq))
        ):
            left = node.left
            right = node.comparators[0]
            if _is_pure_expr(left) and _is_pure_expr(right):
                left_dump = ast.dump(left, include_attributes=False)
                right_dump = ast.dump(right, include_attributes=False)
                if right_dump < left_dump:
                    return ast.Compare(left=right, ops=node.ops, comparators=[left])
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        # range(0, n) <-> range(n)
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "range"
            and not node.keywords
            and len(node.args) == 2
            and _is_int_zero(node.args[0])
        ):
            return ast.Call(func=node.func, args=[node.args[1]], keywords=[])

        # bool(bool_expr) <-> bool_expr when inner expression is guaranteed bool
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "bool"
            and not node.keywords
            and len(node.args) == 1
            and _is_guaranteed_bool(node.args[0])
        ):
            return node.args[0]
        return node

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self.generic_visit(node)
        # not (not expr) -> expr if guaranteed bool, else bool(expr)
        if (
            isinstance(node.op, ast.Not)
            and isinstance(node.operand, ast.UnaryOp)
            and isinstance(node.operand.op, ast.Not)
        ):
            inner = node.operand.operand
            if _is_guaranteed_bool(inner):
                return inner
            return ast.Call(
                func=ast.Name(id="bool", ctx=ast.Load()),
                args=[inner],
                keywords=[],
            )
        return node


def _check_algebraic_identity(
    _orig_source: str,
    orig_tree: ast.Module,
    mut_tree: ast.Module,
) -> str | None:
    orig_norm = _AlgebraicNormalizer().visit(copy.deepcopy(orig_tree))
    mut_norm = _AlgebraicNormalizer().visit(copy.deepcopy(mut_tree))
    if _ast_equal(orig_norm, mut_norm):
        return "algebraic_identity: Python type-preserving algebraic or logical identity"
    return None


def _normalize_code_object(code: types.CodeType) -> tuple[object, ...]:
    """Serialize a compiled Python code object ignoring line numbers and filenames."""
    instructions: list[tuple[str, object]] = []
    for inst in dis.get_instructions(code):
        argval = inst.argval
        if isinstance(argval, types.CodeType):
            norm_arg: object = _normalize_code_object(argval)
        elif isinstance(argval, (int, float, str, bytes, bool, type(None))):
            norm_arg = argval
        else:
            norm_arg = repr(argval)
        # Skip metadata-only opcodes and jump target offsets (represented structurally via order)
        if inst.opname in {"CACHE", "RESUME", "NOP"}:
            continue
        instructions.append((inst.opname, norm_arg))
    return (
        code.co_argcount,
        code.co_posonlyargcount,
        code.co_kwonlyargcount,
        code.co_varnames,
        code.co_names,
        tuple(instructions),
    )


def _check_bytecode_tce(
    orig_source: str,
    mut_source: str,
) -> str | None:
    """Rule 6: Compare compiled Python bytecode (ignoring line numbers and filenames)."""
    if (
        "__doc__" in orig_source
        or "__annotations__" in orig_source
        or "get_type_hints" in orig_source
    ):
        return None
    try:
        orig_code = compile(orig_source, "<pmr>", "exec")
        mut_code = compile(mut_source, "<pmr>", "exec")
    except (SyntaxError, ValueError, TypeError):
        return None
    if _normalize_code_object(orig_code) == _normalize_code_object(mut_code):
        return "bytecode_tce: identical compiled Python bytecode"
    return None


def _collect_raise_dumps(tree: ast.AST) -> list[str]:
    return [
        ast.dump(n, include_attributes=False)
        for n in ast.walk(tree)
        if isinstance(n, ast.Raise)
    ]


def _collect_default_dumps(tree: ast.AST) -> list[str]:
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(
                ast.dump(
                    ast.Tuple(
                        elts=[
                            *node.args.defaults,
                            *[d for d in node.args.kw_defaults if d is not None],
                        ],
                        ctx=ast.Load(),
                    ),
                    include_attributes=False,
                )
            )
    return out


def _collect_key_and_eq_str_dumps(tree: ast.AST) -> list[str]:
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            out.append(f"sub:{ast.dump(node.slice, include_attributes=False)}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"get", "pop", "setdefault"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            out.append(f"dict.{node.func.attr}:{ast.dump(node.args[0], include_attributes=False)}")
        elif (
            isinstance(node, ast.Compare)
            and len(node.ops) == 1
            and isinstance(node.ops[0], (ast.Eq, ast.NotEq))
        ):
            if isinstance(node.left, ast.Constant) and isinstance(node.left.value, str):
                out.append(f"eqL:{node.left.value!r}")
            for comp in node.comparators:
                if isinstance(comp, ast.Constant) and isinstance(comp.value, str):
                    out.append(f"eqR:{comp.value!r}")
    return out


def _count_none_constants(tree: ast.AST) -> int:
    return sum(
        1 for node in ast.walk(tree) if isinstance(node, ast.Constant) and node.value is None
    )


def _check_non_equivalent_veto_trees(orig_tree: ast.Module, mut_tree: ast.Module) -> str | None:
    """Detect 100%-observable mutations that must NOT be discarded as equivalent.

    Intentionally excludes ``<``<->``<=`` and ``>``<->``>=`` because boundary clamps
    (e.g., ``if value < low: return low``) can be genuinely semantically equivalent.
    """
    if _collect_raise_dumps(orig_tree) != _collect_raise_dumps(mut_tree):
        return "veto_raise_exception_observable"
    if _collect_default_dumps(orig_tree) != _collect_default_dumps(mut_tree):
        return "veto_default_param_literal"
    if _collect_key_and_eq_str_dumps(orig_tree) != _collect_key_and_eq_str_dumps(mut_tree):
        return "veto_key_or_string_literal"
    if _count_none_constants(orig_tree) != _count_none_constants(mut_tree):
        return "veto_none_constant_swap"
    return None


def check_non_equivalent_veto(
    mutant: Mutant,
    context: CodeContext | None = None,
) -> str | None:
    """Return a veto reason if ``mutant`` alters an always-observable Python construct."""
    orig_source, mut_source = _extract_source_pair(mutant, context)
    orig_tree = _parse_python(orig_source)
    mut_tree = _parse_python(mut_source)
    if orig_tree is None or mut_tree is None:
        return None
    return _check_non_equivalent_veto_trees(orig_tree, mut_tree)


# ---------------------------------------------------------------------------
# Public filter implementations
# ---------------------------------------------------------------------------


class AstEquivalenceFilter:
    """Stage 1 equivalent mutant filter using conservative Python AST + bytecode rules (C2 S1).

    Parameters
    ----------
    include_warnings:
        When ``True``, Rule 4 (``logging_or_debug_string``) also treats string-only
        changes inside ``warnings.warn(...)`` as equivalent. Defaults to ``False``
        (conservative: only ``logger.debug`` / ``logging.debug``).
    """

    def __init__(self, *, include_warnings: bool = False) -> None:
        self._include_warnings = include_warnings

    @property
    def include_warnings(self) -> bool:
        return self._include_warnings

    def check_non_equivalent_veto(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> str | None:
        """Check precision-safe hard non-equivalent veto guards before invoking Stage 2 SLM."""
        return check_non_equivalent_veto(mutant, context)

    def is_equivalent(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> FilterVerdict:
        """Apply the 5 conservative Python AST rules plus Rule 6 bytecode TCE in order."""
        orig_source, mut_source = _extract_source_pair(mutant, context)
        orig_tree = _parse_python(orig_source)
        mut_tree = _parse_python(mut_source)
        if orig_tree is None or mut_tree is None:
            return FilterVerdict(
                is_equivalent=False,
                stage="stage1_ast",
                confidence=0.0,
                reason="unparseable_source",
            )

        checks: tuple[Callable[[], str | None], ...] = (
            lambda: _check_docstring_or_comment_only(orig_source, orig_tree, mut_tree),
            lambda: _check_type_annotation_only(orig_source, orig_tree, mut_tree),
            lambda: _check_dead_code_branch(orig_source, orig_tree, mut_tree),
            lambda: _check_logging_or_debug_string(
                orig_tree,
                mut_tree,
                include_warnings=self._include_warnings,
            ),
            lambda: _check_algebraic_identity(orig_source, orig_tree, mut_tree),
            lambda: _check_bytecode_tce(orig_source, mut_source),
        )

        for check in checks:
            reason = check()
            if reason is not None:
                return FilterVerdict(
                    is_equivalent=True,
                    stage="stage1_ast",
                    confidence=1.0,
                    reason=reason,
                )

        return FilterVerdict(
            is_equivalent=False,
            stage="stage1_ast",
            confidence=0.0,
            reason="no_stage1_rule_matched",
        )


class NoOpEquivalenceFilter:
    """Ablation no-op filter used when ``eq_filter.stage1_enabled`` is ``False``."""

    def is_equivalent(
        self,
        mutant: Mutant,
        context: CodeContext | None = None,
    ) -> FilterVerdict:
        """Always classify mutants as non-equivalent (filter disabled)."""
        return FilterVerdict(
            is_equivalent=False,
            stage="none",
            confidence=0.0,
            reason="stage1_disabled",
        )


__all__ = ["AstEquivalenceFilter", "NoOpEquivalenceFilter", "check_non_equivalent_veto"]
