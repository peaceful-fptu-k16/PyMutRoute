"""AST-based cross-file call-graph context slicer (C1) and whole-file ablation slicer."""

from __future__ import annotations

import ast
import logging
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pymutroute.config import SlicingConfig
from pymutroute.slicer.base import ContextSlicer, estimate_tokens
from pymutroute.types import CodeContext, Symbol

logger = logging.getLogger(__name__)

_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".eggs",
        "build",
        "dist",
        "mutants",
        "node_modules",
    }
)

_TEST_DIR_NAMES: frozenset[str] = frozenset({"tests", "test"})

_MOCKABLE_STDLIB_MODULES: frozenset[str] = frozenset(
    {
        "asyncio",
        "concurrent",
        "csv",
        "ctypes",
        "datetime",
        "dbm",
        "email",
        "fcntl",
        "ftplib",
        "glob",
        "gzip",
        "http",
        "importlib",
        "io",
        "json",
        "logging",
        "mmap",
        "multiprocessing",
        "os",
        "pathlib",
        "pickle",
        "platform",
        "random",
        "sched",
        "secrets",
        "select",
        "selectors",
        "shelve",
        "shutil",
        "signal",
        "smtplib",
        "socket",
        "sqlite3",
        "ssl",
        "subprocess",
        "sys",
        "tarfile",
        "tempfile",
        "threading",
        "time",
        "urllib",
        "uuid",
        "webbrowser",
        "xml",
        "zipfile",
    }
)

_DEF_NODE_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
DefNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef

_TRUNCATION_MARKER = "\n# ... [truncated]"
_MAX_FULL_CALLEE_LINES = 12


@dataclass(frozen=True)
class _ImportBinding:
    """Single local name bound by an import statement."""

    local_name: str
    target_module: str
    imported_attr: str | None
    stmt_index: int
    top_level_pkg: str


@dataclass(frozen=True)
class _ModuleInfo:
    """Parsed AST and symbol/import metadata for a single Python module."""

    module: str
    file_path: Path
    is_package: bool
    source: str
    lines: tuple[str, ...]
    tree: ast.Module
    symbols: dict[str, Symbol]
    nodes: dict[str, DefNode]
    import_stmts: tuple[str, ...]
    import_stmt_nodes: tuple[ast.Import | ast.ImportFrom, ...]
    bindings: dict[str, _ImportBinding]
    star_imports: tuple[str, ...]


def _is_ignored_rel_path(rel_path: Path) -> bool:
    """Return True if any directory component of rel_path should be skipped."""
    for part in rel_path.parts[:-1]:
        if part in _IGNORED_DIRS or part.startswith(".") or part.endswith(".egg-info"):
            return True
    return False


def _is_test_rel_path(rel_path: Path) -> bool:
    """Return True if rel_path looks like a test directory or test module."""
    if any(part in _TEST_DIR_NAMES for part in rel_path.parts[:-1]):
        return True
    name = rel_path.name
    return name.startswith("test_") or name.endswith("_test.py")


def _path_to_module(file_path: Path, project_dir: Path) -> str:
    """Convert a Python file path relative to project_dir into a dotted module name."""
    rel = file_path.resolve().relative_to(project_dir.resolve())
    parts = rel.parts
    if (
        len(parts) > 1
        and parts[0] == "src"
        and not (project_dir.resolve() / "src" / "__init__.py").is_file()
    ):
        parts = parts[1:]

    module_parts = parts[:-1] if parts[-1] == "__init__.py" else (*parts[:-1], Path(parts[-1]).stem)

    return ".".join(module_parts) if module_parts else file_path.stem


def _resolve_relative_module(
    current_module: str,
    is_package: bool,
    level: int,
    node_module: str | None,
) -> str:
    """Resolve an ast.ImportFrom target module (absolute or relative)."""
    if level == 0:
        return node_module or ""

    pkg_parts = (
        current_module.split(".")
        if is_package and current_module
        else current_module.split(".")[:-1]
    )
    up_steps = level - 1
    if up_steps > len(pkg_parts):
        return ""
    base_parts = pkg_parts[: len(pkg_parts) - up_steps]
    if node_module:
        return ".".join([*base_parts, *node_module.split(".")])
    return ".".join(base_parts)


def _extract_source_slice(lines: tuple[str, ...], start: int, end: int) -> str:
    """Extract 1-indexed inclusive [start, end] lines from a tuple of source lines."""
    start_idx = max(0, start - 1)
    end_idx = min(len(lines), end)
    return "\n".join(lines[start_idx:end_idx])


def _node_start_line(node: DefNode) -> int:
    """Return the first line of a definition including any decorators."""
    if node.decorator_list:
        return min(d.lineno for d in node.decorator_list)
    return node.lineno


def _truncate_text_to_tokens(text: str, max_tokens: int) -> str:
    """Deterministically truncate text so estimate_tokens(result) <= max_tokens."""
    if max_tokens <= 0:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text

    max_chars = max_tokens * 4
    if max_chars <= len(_TRUNCATION_MARKER):
        return text[:max_chars]

    cutoff = max_chars - len(_TRUNCATION_MARKER)
    # Prefer cutting cleanly on a newline boundary when possible.
    nl_pos = text.rfind("\n", 0, cutoff)
    if nl_pos > cutoff // 2:
        cutoff = nl_pos
    return text[:cutoff].rstrip() + _TRUNCATION_MARKER


def _dotted_name(expr: ast.expr) -> list[str] | None:
    """Extract a simple dotted attribute chain like ['a', 'b', 'c'] from an AST expr."""
    parts: list[str] = []
    cur: ast.expr = expr
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        parts.reverse()
        return parts
    return None


def _collect_referenced_names(node: ast.AST) -> set[str]:
    """Collect all ast.Name identifiers referenced within an AST subtree."""
    names: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            names.add(sub.id)
    return names


def _collect_local_type_hints(node: DefNode) -> dict[str, str]:
    """Extract simple variable/parameter -> class name bindings from annotations & calls."""
    hints: dict[str, str] = {}

    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        all_args = [
            *node.args.posonlyargs,
            *node.args.args,
            *node.args.kwonlyargs,
        ]
        if node.args.vararg is not None:
            all_args.append(node.args.vararg)
        if node.args.kwarg is not None:
            all_args.append(node.args.kwarg)
        for arg in all_args:
            if isinstance(arg.annotation, ast.Name):
                hints[arg.arg] = arg.annotation.id

    for sub in ast.walk(node):
        if isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
            if isinstance(sub.annotation, ast.Name):
                hints[sub.target.id] = sub.annotation.id
        elif (
            isinstance(sub, ast.Assign)
            and len(sub.targets) == 1
            and isinstance(sub.targets[0], ast.Name)
            and isinstance(sub.value, ast.Call)
            and isinstance(sub.value.func, ast.Name)
        ):
            hints[sub.targets[0].id] = sub.value.func.id

    return hints


class RepoSymbolIndex:
    """Repository-wide AST symbol and import index for Python projects."""

    def __init__(self, project_dir: Path) -> None:
        self.project_dir: Path = project_dir.resolve()
        self._modules: dict[str, _ModuleInfo] = {}
        self._path_to_mod: dict[Path, str] = {}
        self._internal_roots: set[str] = set()
        self._build_index()

    @property
    def internal_roots(self) -> frozenset[str]:
        """Top-level package/module names belonging to this repository."""
        return frozenset(self._internal_roots)

    @property
    def modules(self) -> tuple[str, ...]:
        """Sorted tuple of all indexed dotted module names."""
        return tuple(sorted(self._modules))

    def _build_index(self) -> None:
        if not self.project_dir.exists():
            return

        py_files = sorted(self.project_dir.rglob("*.py"))
        for file_path in py_files:
            resolved = file_path.resolve()
            rel_path = resolved.relative_to(self.project_dir)
            if _is_ignored_rel_path(rel_path):
                continue

            try:
                source = resolved.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                logger.warning("Skipping unreadable file %s: %s", resolved, exc)
                continue

            try:
                tree = ast.parse(source, filename=str(resolved))
            except SyntaxError as exc:
                logger.warning("Skipping file with syntax error %s: %s", resolved, exc)
                continue

            module_name = _path_to_module(resolved, self.project_dir)
            is_package = resolved.name == "__init__.py"
            lines = tuple(source.splitlines())
            info = self._index_module(module_name, resolved, is_package, source, lines, tree)
            self._modules[module_name] = info
            self._path_to_mod[resolved] = module_name
            root = module_name.split(".", 1)[0]
            if root:
                self._internal_roots.add(root)

    def _index_module(
        self,
        module_name: str,
        file_path: Path,
        is_package: bool,
        source: str,
        lines: tuple[str, ...],
        tree: ast.Module,
    ) -> _ModuleInfo:
        symbols: dict[str, Symbol] = {}
        nodes: dict[str, DefNode] = {}
        import_stmts: list[str] = []
        import_stmt_nodes: list[ast.Import | ast.ImportFrom] = []
        bindings: dict[str, _ImportBinding] = {}
        star_imports: list[str] = []

        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = _node_start_line(stmt)
                end = stmt.end_lineno or stmt.lineno
                sym = Symbol(
                    name=stmt.name,
                    qualname=stmt.name,
                    module=module_name,
                    file_path=file_path,
                    lineno=start,
                    end_lineno=end,
                    kind="function",
                )
                symbols[sym.qualname] = sym
                nodes[sym.qualname] = stmt
            elif isinstance(stmt, ast.ClassDef):
                start = _node_start_line(stmt)
                end = stmt.end_lineno or stmt.lineno
                cls_sym = Symbol(
                    name=stmt.name,
                    qualname=stmt.name,
                    module=module_name,
                    file_path=file_path,
                    lineno=start,
                    end_lineno=end,
                    kind="class",
                )
                symbols[cls_sym.qualname] = cls_sym
                nodes[cls_sym.qualname] = stmt

                for item in stmt.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        m_start = _node_start_line(item)
                        m_end = item.end_lineno or item.lineno
                        m_qual = f"{stmt.name}.{item.name}"
                        m_sym = Symbol(
                            name=item.name,
                            qualname=m_qual,
                            module=module_name,
                            file_path=file_path,
                            lineno=m_start,
                            end_lineno=m_end,
                            kind="method",
                        )
                        symbols[m_qual] = m_sym
                        nodes[m_qual] = item
            elif isinstance(stmt, ast.Import):
                stmt_idx = len(import_stmts)
                stmt_end = stmt.end_lineno or stmt.lineno
                import_stmts.append(_extract_source_slice(lines, stmt.lineno, stmt_end))
                import_stmt_nodes.append(stmt)
                for alias in stmt.names:
                    local_name = alias.asname or alias.name.split(".", 1)[0]
                    target_mod = alias.name if alias.asname else local_name
                    bindings[local_name] = _ImportBinding(
                        local_name=local_name,
                        target_module=target_mod,
                        imported_attr=None,
                        stmt_index=stmt_idx,
                        top_level_pkg=alias.name.split(".", 1)[0],
                    )
            elif isinstance(stmt, ast.ImportFrom):
                stmt_idx = len(import_stmts)
                stmt_end = stmt.end_lineno or stmt.lineno
                import_stmts.append(_extract_source_slice(lines, stmt.lineno, stmt_end))
                import_stmt_nodes.append(stmt)
                resolved_mod = _resolve_relative_module(
                    module_name, is_package, stmt.level, stmt.module
                )
                top_pkg = (
                    resolved_mod.split(".", 1)[0]
                    if resolved_mod
                    else (stmt.module.split(".", 1)[0] if stmt.module else "")
                )
                for alias in stmt.names:
                    if alias.name == "*":
                        if resolved_mod:
                            star_imports.append(resolved_mod)
                        continue
                    local_name = alias.asname or alias.name
                    bindings[local_name] = _ImportBinding(
                        local_name=local_name,
                        target_module=resolved_mod,
                        imported_attr=alias.name,
                        stmt_index=stmt_idx,
                        top_level_pkg=top_pkg,
                    )

        return _ModuleInfo(
            module=module_name,
            file_path=file_path,
            is_package=is_package,
            source=source,
            lines=lines,
            tree=tree,
            symbols=symbols,
            nodes=nodes,
            import_stmts=tuple(import_stmts),
            import_stmt_nodes=tuple(import_stmt_nodes),
            bindings=bindings,
            star_imports=tuple(star_imports),
        )

    def get_module(self, module_name: str) -> _ModuleInfo | None:
        """Look up indexed metadata for a dotted module name."""
        return self._modules.get(module_name)

    def get_module_by_path(self, file_path: Path) -> _ModuleInfo | None:
        """Look up indexed metadata by file path."""
        mod_name = self._path_to_mod.get(file_path.resolve())
        return self._modules.get(mod_name) if mod_name is not None else None

    def get_symbol(self, module_name: str, qualname: str) -> Symbol | None:
        """Return a directly defined Symbol by module and qualname."""
        mod = self._modules.get(module_name)
        return mod.symbols.get(qualname) if mod is not None else None

    def get_node(self, symbol: Symbol) -> tuple[_ModuleInfo, DefNode] | None:
        """Return the (_ModuleInfo, AST definition node) pair for a Symbol."""
        mod = self._modules.get(symbol.module) or self.get_module_by_path(symbol.file_path)
        if mod is None:
            return None
        node = mod.nodes.get(symbol.qualname)
        if node is None:
            return None
        return mod, node

    def discover_symbols(
        self,
        *,
        include_tests: bool = False,
        include_class_methods: bool = False,
    ) -> list[Symbol]:
        """Return indexed symbols in deterministic module + line order.

        By default, emits only top-level functions and classes (omitting methods
        nested inside an already-emitted class) so downstream test generation
        does not duplicate class-level and per-method targets. All methods
        remain indexed in ``self._modules`` for call-graph resolution.
        """
        result: list[Symbol] = []
        for mod_name in sorted(self._modules):
            mod = self._modules[mod_name]
            rel_path = mod.file_path.relative_to(self.project_dir)
            if not include_tests and _is_test_rel_path(rel_path):
                continue
            mod_symbols = sorted(mod.symbols.values(), key=lambda s: (s.lineno, s.qualname))
            if not include_class_methods:
                mod_symbols = [s for s in mod_symbols if s.kind != "method"]
            result.extend(mod_symbols)
        return result

    def is_internal_module(self, module_name: str) -> bool:
        """Return True if module_name belongs to this indexed repository."""
        if not module_name:
            return False
        if module_name in self._modules:
            return True
        root = module_name.split(".", 1)[0]
        return root in self._internal_roots

    def resolve_symbol(
        self,
        module_name: str,
        attr_name: str,
        _seen: set[tuple[str, str]] | None = None,
    ) -> Symbol | None:
        """Resolve (module_name, attr_name) following __init__.py and module re-exports."""
        if not module_name or not attr_name:
            return None
        seen = set() if _seen is None else _seen
        key = (module_name, attr_name)
        if key in seen:
            return None
        seen.add(key)

        mod = self._modules.get(module_name)
        if mod is None:
            return None

        # 1. Directly defined symbol in this module.
        direct = mod.symbols.get(attr_name)
        if direct is not None:
            return direct

        # 2. Re-exported via `from ... import attr_name` (including relative imports).
        binding = mod.bindings.get(attr_name)
        if binding is not None and binding.target_module and binding.imported_attr is not None:
            # Could be a symbol in target_module, or a submodule re-export.
            resolved = self.resolve_symbol(binding.target_module, binding.imported_attr, seen)
            if resolved is not None:
                return resolved

        # 3. Re-exported via `from ... import *`.
        for star_mod in mod.star_imports:
            resolved = self.resolve_symbol(star_mod, attr_name, seen)
            if resolved is not None:
                return resolved

        return None

    def resolve_module_binding(self, mod: _ModuleInfo, local_name: str) -> str | None:
        """If local_name in mod refers to an internal module, return its dotted module name."""
        binding = mod.bindings.get(local_name)
        if binding is None:
            return None
        if binding.imported_attr is None:
            return binding.target_module if binding.target_module in self._modules else None
        candidate = (
            f"{binding.target_module}.{binding.imported_attr}"
            if binding.target_module
            else binding.imported_attr
        )
        if candidate in self._modules:
            return candidate
        return None


def _format_callee_snippet(
    symbol: Symbol,
    mod: _ModuleInfo,
    node: DefNode,
    project_dir: Path,
    *,
    compact: bool = False,
) -> str:
    """Format a callee symbol as a full snippet (if short) or signature + docstring."""
    try:
        rel_path = symbol.file_path.resolve().relative_to(project_dir.resolve())
    except ValueError:
        rel_path = symbol.file_path

    header = f"# from {symbol.module} ({rel_path}:{symbol.lineno})"
    start = _node_start_line(node)
    end = node.end_lineno or node.lineno
    total_lines = end - start + 1

    if not compact and total_lines <= _MAX_FULL_CALLEE_LINES:
        body = _extract_source_slice(mod.lines, start, end)
        return f"{header}\n{body}"

    # Compact representation: decorators + signature header + optional docstring + ellipsis.
    first_body_line = node.body[0].lineno if node.body else end + 1
    sig_end = max(start, first_body_line - 1)
    sig_text = _extract_source_slice(mod.lines, start, sig_end)

    docstring = ast.get_docstring(node, clean=False)
    indent = " " * (node.col_offset + 4)
    if docstring:
        doc_lines = docstring.strip().splitlines()
        first_doc_line = doc_lines[0].replace('"""', r"\"\"\"")
        return f'{header}\n{sig_text}\n{indent}"""{first_doc_line}"""\n{indent}...'
    return f"{header}\n{sig_text}\n{indent}..."


class CallGraphSlicer:
    """Cross-file AST & call-graph context slicer (C1) with token-budget enforcement."""

    def __init__(
        self,
        project_dir: Path,
        *,
        max_hops: int = 2,
        default_max_tokens: int = 4096,
    ) -> None:
        if max_hops < 0:
            raise ValueError(f"max_hops must be >= 0, got {max_hops}")
        if default_max_tokens <= 0:
            raise ValueError(f"default_max_tokens must be > 0, got {default_max_tokens}")
        self.project_dir: Path = project_dir.resolve()
        self.max_hops: int = max_hops
        self.default_max_tokens: int = default_max_tokens
        self._index: RepoSymbolIndex = RepoSymbolIndex(self.project_dir)

    @property
    def index(self) -> RepoSymbolIndex:
        """Expose the underlying repository symbol index."""
        return self._index

    def discover_symbols(
        self,
        project_dir: Path,
        *,
        include_class_methods: bool = False,
    ) -> list[Symbol]:
        """Discover non-test Python symbols (top-level functions/classes by default)."""
        resolved = project_dir.resolve()
        idx = self._index if resolved == self.project_dir else RepoSymbolIndex(resolved)
        return idx.discover_symbols(
            include_tests=False,
            include_class_methods=include_class_methods,
        )

    def slice(self, target: Symbol, *, max_tokens: int | None = None) -> CodeContext:
        """Build a minimal, token-budgeted cross-file CodeContext for target."""
        budget = self.default_max_tokens if max_tokens is None else max_tokens
        if budget <= 0:
            raise ValueError(f"max_tokens must be > 0, got {budget}")

        located = self._index.get_node(target)
        if located is None:
            # Fallback if target was constructed outside this index.
            raw_source = target.file_path.read_text(encoding="utf-8")
            lines = tuple(raw_source.splitlines())
            target_src = _extract_source_slice(lines, target.lineno, target.end_lineno)
            truncated = _truncate_text_to_tokens(target_src, budget)
            return CodeContext(
                target=target,
                source=truncated,
                imports=(),
                callees=(),
                callee_sources=(),
                token_estimate=estimate_tokens(truncated),
                cross_file_complexity=0,
                mode="sliced",
            )

        target_mod, target_node = located
        start = _node_start_line(target_node)
        end = target_node.end_lineno or target_node.lineno
        raw_target_source = _extract_source_slice(target_mod.lines, start, end)

        # 1. Multi-hop call-graph traversal (BFS up to self.max_hops).
        discovered_callees = self._traverse_callees(target)

        # 2. Relevant imports and external/mockable dependencies for target.
        relevant_imports, external_deps = self._collect_target_imports(target_mod, target_node)

        # 3. Structural cross-file complexity (computed BEFORE token truncation for C3).
        target_path_resolved = target.file_path.resolve()
        cross_file_callees = {
            (c.module, c.qualname)
            for c in discovered_callees
            if c.file_path.resolve() != target_path_resolved
        }
        cross_file_complexity = len(cross_file_callees) + len(external_deps)

        # 4. Token-budgeted assembly: target source -> imports -> callee snippets.
        target_source = _truncate_text_to_tokens(raw_target_source, budget)
        used_tokens = estimate_tokens(target_source)

        selected_imports: list[str] = []
        for imp_stmt in relevant_imports:
            imp_tokens = estimate_tokens(imp_stmt)
            if used_tokens + imp_tokens <= budget:
                selected_imports.append(imp_stmt)
                used_tokens += imp_tokens

        selected_callees: list[Symbol] = []
        selected_snippets: list[str] = []
        for callee in discovered_callees:
            callee_loc = self._index.get_node(callee)
            if callee_loc is None:
                continue
            c_mod, c_node = callee_loc
            snippet = _format_callee_snippet(callee, c_mod, c_node, self.project_dir, compact=False)
            snip_tokens = estimate_tokens(snippet)
            if used_tokens + snip_tokens <= budget:
                selected_callees.append(callee)
                selected_snippets.append(snippet)
                used_tokens += snip_tokens
                continue

            compact_snippet = _format_callee_snippet(
                callee, c_mod, c_node, self.project_dir, compact=True
            )
            compact_tokens = estimate_tokens(compact_snippet)
            if used_tokens + compact_tokens <= budget:
                selected_callees.append(callee)
                selected_snippets.append(compact_snippet)
                used_tokens += compact_tokens

        return CodeContext(
            target=target,
            source=target_source,
            imports=tuple(selected_imports),
            callees=tuple(selected_callees),
            callee_sources=tuple(selected_snippets),
            token_estimate=used_tokens,
            cross_file_complexity=cross_file_complexity,
            mode="sliced",
        )

    def _traverse_callees(self, target: Symbol) -> list[Symbol]:
        """BFS over the static call-graph up to self.max_hops."""
        if self.max_hops == 0:
            return []

        visited: set[tuple[str, str]] = {(target.module, target.qualname)}
        ordered: list[Symbol] = []
        queue: deque[tuple[Symbol, int]] = deque([(target, 0)])

        while queue:
            current, hop = queue.popleft()
            if hop >= self.max_hops:
                continue
            for callee in self._direct_callees(current):
                key = (callee.module, callee.qualname)
                if key in visited:
                    continue
                visited.add(key)
                ordered.append(callee)
                queue.append((callee, hop + 1))

        return ordered

    def _direct_callees(self, symbol: Symbol) -> list[Symbol]:
        """Resolve direct static callees, decorators, and base classes of symbol."""
        located = self._index.get_node(symbol)
        if located is None:
            return []
        mod, node = located
        type_hints = _collect_local_type_hints(node)
        enclosing_class: str | None = (
            symbol.qualname.split(".", 1)[0]
            if symbol.kind == "method" and "." in symbol.qualname
            else (symbol.name if symbol.kind == "class" else None)
        )

        callees: list[Symbol] = []
        seen: set[tuple[str, str]] = {(symbol.module, symbol.qualname)}

        def _add(sym: Symbol | None) -> None:
            if sym is None:
                return
            key = (sym.module, sym.qualname)
            if key not in seen:
                seen.add(key)
                callees.append(sym)

        # Base classes for ClassDef.
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                _add(self._resolve_expr(base, mod, enclosing_class, type_hints))

        # Decorators.
        for dec in node.decorator_list:
            dec_expr = dec.func if isinstance(dec, ast.Call) else dec
            _add(self._resolve_expr(dec_expr, mod, enclosing_class, type_hints))

        # Walk calls in deterministic AST order.
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                _add(self._resolve_expr(sub.func, mod, enclosing_class, type_hints))

        return callees

    def _resolve_expr(
        self,
        expr: ast.expr,
        mod: _ModuleInfo,
        enclosing_class: str | None,
        type_hints: dict[str, str],
    ) -> Symbol | None:
        """Resolve an AST call target expression to an indexed Symbol if possible."""
        if isinstance(expr, ast.Name):
            return self._resolve_name(expr.id, mod)

        if isinstance(expr, ast.Attribute):
            chain = _dotted_name(expr)
            if chain is None or len(chain) < 2:
                return None

            # self.method() or cls.method() inside a class/method.
            if chain[0] in {"self", "cls"} and enclosing_class is not None and len(chain) == 2:
                return mod.symbols.get(f"{enclosing_class}.{chain[1]}")

            # Direct ClassName.method() or local variable with simple type hint.
            if len(chain) == 2:
                receiver_name = type_hints.get(chain[0], chain[0])
                receiver_sym = self._resolve_name(receiver_name, mod)
                if receiver_sym is not None and receiver_sym.kind == "class":
                    method_sym = self._index.get_symbol(
                        receiver_sym.module, f"{receiver_sym.qualname}.{chain[1]}"
                    )
                    if method_sym is not None:
                        return method_sym

            # Module attribute access: e.g. ops.add() or mini_calc.ops.add().
            first_mod = self._index.resolve_module_binding(mod, chain[0])
            if first_mod is not None:
                if len(chain) == 2:
                    return self._index.resolve_symbol(first_mod, chain[1])
                sub_mod = ".".join([first_mod, *chain[1:-1]])
                sym = self._index.resolve_symbol(sub_mod, chain[-1])
                if sym is not None:
                    return sym

            # Full dotted module path: e.g. import mini_calc.ops; mini_calc.ops.add().
            full_mod = ".".join(chain[:-1])
            if self._index.get_module(full_mod) is not None:
                return self._index.resolve_symbol(full_mod, chain[-1])

        return None

    def _resolve_name(self, name: str, mod: _ModuleInfo) -> Symbol | None:
        """Resolve an unqualified identifier in mod to an indexed Symbol."""
        local = mod.symbols.get(name)
        if local is not None:
            return local
        return self._index.resolve_symbol(mod.module, name)

    def _collect_target_imports(
        self,
        mod: _ModuleInfo,
        node: DefNode,
    ) -> tuple[list[str], set[str]]:
        """Collect relevant import statements and external/mockable dependencies for node."""
        referenced = _collect_referenced_names(node)
        selected_indices: set[int] = set()
        external_deps: set[str] = set()

        # Always keep `from __future__ import ...`.
        for idx, stmt_node in enumerate(mod.import_stmt_nodes):
            if isinstance(stmt_node, ast.ImportFrom) and stmt_node.module == "__future__":
                selected_indices.add(idx)

        for local_name, binding in mod.bindings.items():
            if local_name not in referenced:
                continue
            selected_indices.add(binding.stmt_index)

            top_pkg = binding.top_level_pkg
            if not top_pkg or top_pkg == "__future__":
                continue
            if self._index.is_internal_module(binding.target_module or top_pkg):
                continue

            is_stdlib = top_pkg in sys.stdlib_module_names
            if (not is_stdlib) or (top_pkg in _MOCKABLE_STDLIB_MODULES):
                dep_id = (
                    f"{binding.target_module}.{binding.imported_attr}"
                    if binding.imported_attr
                    else binding.target_module or top_pkg
                )
                external_deps.add(dep_id)

        imports = [mod.import_stmts[i] for i in sorted(selected_indices)]
        return imports, external_deps


class WholeFileSlicer:
    """Ablation slicer (`slicing.enabled = False`) returning the entire target file.

    Still computes true ``cross_file_complexity`` via ``CallGraphSlicer`` so disabling C1
    only changes prompt context to whole-file without silently disabling C3 Trigger 3 (T).
    """

    def __init__(
        self,
        project_dir: Path,
        *,
        max_hops: int = 2,
        default_max_tokens: int = 4096,
    ) -> None:
        if default_max_tokens <= 0:
            raise ValueError(f"default_max_tokens must be > 0, got {default_max_tokens}")
        self.project_dir: Path = project_dir.resolve()
        self.max_hops: int = max_hops
        self.default_max_tokens: int = default_max_tokens
        self._complexity_slicer: CallGraphSlicer = CallGraphSlicer(
            self.project_dir,
            max_hops=max_hops,
            default_max_tokens=default_max_tokens,
        )
        self._index: RepoSymbolIndex = self._complexity_slicer._index

    def discover_symbols(
        self,
        project_dir: Path,
        *,
        include_class_methods: bool = False,
    ) -> list[Symbol]:
        """Discover non-test Python symbols (top-level functions/classes by default)."""
        resolved = project_dir.resolve()
        idx = self._index if resolved == self.project_dir else RepoSymbolIndex(resolved)
        return idx.discover_symbols(
            include_tests=False,
            include_class_methods=include_class_methods,
        )

    def _compute_cross_file_complexity(self, target: Symbol) -> int:
        """Compute structural cross-file complexity using the same logic as CallGraphSlicer."""
        located = self._index.get_node(target)
        if located is None:
            return 0
        target_mod, target_node = located
        discovered_callees = self._complexity_slicer._traverse_callees(target)
        _, external_deps = self._complexity_slicer._collect_target_imports(target_mod, target_node)
        target_path_resolved = target.file_path.resolve()
        cross_file_callees = {
            (c.module, c.qualname)
            for c in discovered_callees
            if c.file_path.resolve() != target_path_resolved
        }
        return len(cross_file_callees) + len(external_deps)

    def slice(self, target: Symbol, *, max_tokens: int | None = None) -> CodeContext:
        """Return the entire source file containing target, truncated to max_tokens."""
        budget = self.default_max_tokens if max_tokens is None else max_tokens
        if budget <= 0:
            raise ValueError(f"max_tokens must be > 0, got {budget}")

        full_source = target.file_path.read_text(encoding="utf-8")
        truncated = _truncate_text_to_tokens(full_source, budget)
        mode: Literal["sliced", "whole_file"] = "whole_file"
        return CodeContext(
            target=target,
            source=truncated,
            imports=(),
            callees=(),
            callee_sources=(),
            token_estimate=estimate_tokens(truncated),
            cross_file_complexity=self._compute_cross_file_complexity(target),
            mode=mode,
        )


def build_slicer(project_dir: Path, cfg: SlicingConfig) -> ContextSlicer:
    """Factory constructing CallGraphSlicer or WholeFileSlicer based on SlicingConfig."""
    if cfg.enabled:
        return CallGraphSlicer(
            project_dir,
            max_hops=cfg.max_hops,
            default_max_tokens=cfg.max_context_tokens,
        )
    return WholeFileSlicer(
        project_dir,
        max_hops=cfg.max_hops,
        default_max_tokens=cfg.max_context_tokens,
    )


__all__ = [
    "CallGraphSlicer",
    "RepoSymbolIndex",
    "WholeFileSlicer",
    "build_slicer",
]
