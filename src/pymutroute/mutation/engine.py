"""Subprocess wrapper around ``mutmut`` with infrastructure-level coverage masking."""

from __future__ import annotations

import ast
import contextlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pymutroute.mutation.base import MutationRunResult
from pymutroute.runner.pytest_runner import _sanitize_env
from pymutroute.types import Mutant

logger = logging.getLogger(__name__)

_RESULT_LINE_RE = re.compile(r"^\s*(\S+):\s+([a-zA-Z0-9_ -]+?)\s*$")
_HUNK_HEADER_RE = re.compile(r"^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@")
_MUTANT_METHOD_ID_RE = re.compile(r"(?:^|\.)x\u01c1(.+?)\u01c1([^\u01c1.]+?)__mutmut_\d+$")
_MUTANT_FUNC_ID_RE = re.compile(r"(?:^|\.)x_(.+?)__mutmut_\d+$")
_TOOL_MUTMUT_SECTION_RE = re.compile(
    r"(?ms)^\[tool\.mutmut\]\s*\n.*?(?=^\[|\Z)",
)
_KILLED_STATUSES: frozenset[str] = frozenset({"killed", "timeout", "segfault"})
_IGNORE_COPY_NAMES: frozenset[str] = frozenset(
    {".git", ".venv", "__pycache__", ".pytest_cache", "mutants", "results", ".mypy_cache"}
)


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


def _parse_mutant_target_symbol(mutant_id: str) -> tuple[tuple[str, ...], str] | None:
    """Extract ``(class_chain, func_name)`` from a mutmut 3.x mutant identifier."""
    method_match = _MUTANT_METHOD_ID_RE.search(mutant_id)
    if method_match is not None:
        class_chain = tuple(p for p in method_match.group(1).split("\u01c1") if p)
        return class_chain, method_match.group(2)
    func_match = _MUTANT_FUNC_ID_RE.search(mutant_id)
    if func_match is not None:
        return (), func_match.group(1)
    return None


def _find_target_func_node(
    tree: ast.Module,
    class_chain: tuple[str, ...],
    func_name: str,
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """Locate the AST function/method definition matching ``(class_chain, func_name)``."""
    body: list[ast.stmt] = tree.body
    for cls_name in class_chain:
        matched_cls = next(
            (stmt for stmt in body if isinstance(stmt, ast.ClassDef) and stmt.name == cls_name),
            None,
        )
        if matched_cls is None:
            return None
        body = matched_cls.body

    for stmt in body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name == func_name:
            return stmt
    return None


def _resolve_file_lineno(
    file_path: Path,
    mutant_id: str,
    raw_lineno: int | None,
    original_lines: list[str],
) -> int:
    """Map mutmut 3.x function-relative diff line numbers to 1-indexed file line numbers."""
    fallback = raw_lineno if raw_lineno is not None else 1
    if not original_lines or not file_path.is_file():
        return fallback

    try:
        source = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return fallback

    file_lines = source.splitlines()
    first_orig = original_lines[0].strip()
    if not first_orig:
        return fallback

    # Already a valid file-level line number (e.g., file-level diff or function at line 1).
    if (
        raw_lineno is not None
        and 1 <= raw_lineno <= len(file_lines)
        and file_lines[raw_lineno - 1].strip() == first_orig
    ):
        return raw_lineno

    # mutmut 3.x `mutmut show` emits 1-indexed line numbers relative to `def ...`.
    parsed_target = _parse_mutant_target_symbol(mutant_id)
    if parsed_target is not None:
        class_chain, func_name = parsed_target
        try:
            tree = ast.parse(source, filename=str(file_path))
        except SyntaxError:
            tree = None
        if tree is not None:
            node = _find_target_func_node(tree, class_chain, func_name)
            if node is not None:
                func_start = node.lineno
                func_end = min(node.end_lineno or len(file_lines), len(file_lines))
                candidate = (func_start + raw_lineno - 1) if raw_lineno is not None else func_start
                if (
                    1 <= candidate <= len(file_lines)
                    and file_lines[candidate - 1].strip() == first_orig
                ):
                    return candidate
                matches = [
                    ln
                    for ln in range(func_start, func_end + 1)
                    if file_lines[ln - 1].strip() == first_orig
                ]
                if matches:
                    return min(matches, key=lambda ln: abs(ln - candidate))

    # Last-resort unique line match within the file.
    unique_matches = [idx + 1 for idx, text in enumerate(file_lines) if text.strip() == first_orig]
    if len(unique_matches) == 1:
        return unique_matches[0]
    return fallback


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
    lineno = _resolve_file_lineno(file_path, mutant_id, first_removed_lineno, original_lines)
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
    only_mutate_rel: str | None = None,
) -> str:
    """Render a ``[tool.mutmut]`` TOML section compatible with ``mutmut 3.8+``."""
    lines = [
        "[tool.mutmut]",
        f"source_paths = [{json.dumps(source_pkg)}]",
        f"also_copy = [{json.dumps(test_selection)}]",
        f"mutate_only_covered_lines = {'true' if covered_only else 'false'}",
        f"pytest_add_cli_args_test_selection = [{json.dumps(test_selection)}]",
    ]
    if only_mutate_rel:
        lines.append(f"only_mutate = [{json.dumps(only_mutate_rel)}]")
    return "\n".join(lines) + "\n"


def _merge_mutmut_pyproject(existing: str | None, mutmut_block: str) -> str:
    """Insert or replace ``[tool.mutmut]`` inside ``pyproject.toml`` content."""
    if not existing:
        return mutmut_block
    if _TOOL_MUTMUT_SECTION_RE.search(existing):
        return _TOOL_MUTMUT_SECTION_RE.sub(mutmut_block + "\n", existing, count=1)
    sep = "\n\n" if not existing.endswith("\n\n") else ""
    return f"{existing.rstrip()}\n{sep}{mutmut_block}"


def _build_conftest_shim(source_pkg: str) -> str:
    """Build a pytest conftest shim so mutmut resolves cwd (``mutants/``) and bare imports."""
    return (
        "import pathlib as _pmr_pathlib\n"
        "import sys as _pmr_sys\n"
        "_pmr_cwd = _pmr_pathlib.Path.cwd()\n"
        "if str(_pmr_cwd) not in _pmr_sys.path:\n"
        "    _pmr_sys.path.insert(0, str(_pmr_cwd))\n"
        f"_pmr_sub = _pmr_cwd / {source_pkg!r}\n"
        "if _pmr_sub.is_dir() and str(_pmr_sub) not in _pmr_sys.path:\n"
        "    _pmr_sys.path.append(str(_pmr_sub))\n"
    )


def _stage_tests_in_project(project_root: Path, test_dir: Path, source_pkg: str) -> Path:
    """Stage tests into a temporary directory inside ``project_root`` with a ``conftest.py`` shim.

    ``mutmut 3.8+`` copies project files into ``mutants/`` and runs pytest with ``cwd=mutants/``.
    Staging the tests inside ``project_root`` (as a relative directory) and injecting a
    ``conftest.py`` shim ensures:
    1. ``mutmut`` does not suffer false kills from out-of-tree absolute test paths;
    2. ``cwd`` (``mutants/``) takes precedence over installed packages (no package shadowing);
    3. Legacy bare imports inside ``source_pkg`` (e.g., ``fuzzywuzzy``) resolve cleanly.
    """
    staging_dir = Path(tempfile.mkdtemp(prefix="_pmr_mutmut_tests_", dir=project_root))
    resolved_test = (
        test_dir.resolve() if test_dir.is_absolute() else (project_root / test_dir).resolve()
    )
    if resolved_test.is_dir():
        for item in sorted(resolved_test.iterdir()):
            if item.name in {"__pycache__", ".pytest_cache"}:
                continue
            dest = staging_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            elif item.is_file():
                shutil.copy2(item, dest)
    elif resolved_test.is_file():
        shutil.copy2(resolved_test, staging_dir / resolved_test.name)

    shim = _build_conftest_shim(source_pkg)
    conftest_path = staging_dir / "conftest.py"
    if conftest_path.is_file():
        existing = conftest_path.read_text(encoding="utf-8")
        conftest_path.write_text(f"{shim}\n{existing}", encoding="utf-8")
    else:
        conftest_path.write_text(shim, encoding="utf-8")
    return staging_dir


def _copy_project_workspace(project_root: Path) -> Path:
    """Copy target project into an isolated temp directory so repo files are never mutated."""
    workspace = Path(tempfile.mkdtemp(prefix="pmr_mut_work_"))

    def _ignore(_dir: str, names: list[str]) -> set[str]:
        return {n for n in names if n in _IGNORE_COPY_NAMES or n.startswith("_pmr_mutmut_tests_")}

    shutil.copytree(project_root, workspace, dirs_exist_ok=True, ignore=_ignore)
    return workspace


def _run_mutmut_with_killpg(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout_s: int,
) -> None:
    """Run ``mutmut run`` in its own process group and SIGKILL all workers on timeout."""
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        try:
            proc.communicate(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            proc.kill()
        raise


def _resolve_only_mutate_rel(
    workspace: Path,
    project_root: Path,
    target_file: Path | None,
) -> str | None:
    if target_file is None:
        return None
    resolved_target = Path(target_file).resolve()
    try:
        rel_target = resolved_target.relative_to(project_root).as_posix()
    except ValueError:
        return None
    if (workspace / rel_target).is_file():
        return rel_target
    return None


class MutmutEngine:
    """Runs ``mutmut`` in an isolated temporary workspace and parses surviving mutants.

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
        """Build a clean, secret-free, deterministic environment for ``mutmut``."""
        env = _sanitize_env(os.environ.copy())
        env.pop("PYTHONPATH", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONHASHSEED"] = "0"
        return env

    def run(
        self,
        project_dir: Path,
        source_pkg: str,
        test_dir: Path,
        *,
        covered_only: bool = True,
        timeout_s: int = 120,
        fetch_diffs: bool = True,
        target_file: Path | None = None,
        mutant_id_filter: Callable[[str], bool] | None = None,
        max_diffs: int | None = None,
        only_mutant_ids: Sequence[str] | None = None,
    ) -> MutationRunResult:
        """Execute ``mutmut`` on ``source_pkg`` in an isolated workspace copy."""
        project_root = Path(project_dir).resolve()
        workspace = _copy_project_workspace(project_root)

        pyproject_path = workspace / "pyproject.toml"
        original_pyproject = (
            pyproject_path.read_text(encoding="utf-8") if pyproject_path.is_file() else None
        )

        staging_dir = _stage_tests_in_project(workspace, test_dir, source_pkg)
        test_selection = staging_dir.relative_to(workspace).as_posix()
        only_mutate_rel = _resolve_only_mutate_rel(workspace, project_root, target_file)
        mutmut_block = _format_mutmut_toml_block(
            source_pkg,
            test_selection,
            covered_only=covered_only,
            only_mutate_rel=only_mutate_rel,
        )
        env = self._build_env()

        try:
            pyproject_path.write_text(
                _merge_mutmut_pyproject(original_pyproject, mutmut_block),
                encoding="utf-8",
            )

            target_ids = tuple(only_mutant_ids) if only_mutant_ids else ()
            run_cmd = self._mutmut_cmd(
                "run",
                "--max-children",
                str(self._max_children),
                *target_ids,
            )
            try:
                _run_mutmut_with_killpg(run_cmd, cwd=workspace, env=env, timeout_s=timeout_s)
            except subprocess.TimeoutExpired:
                logger.warning(
                    "mutmut run timed out after %ds in %s; collecting partial results",
                    timeout_s,
                    workspace,
                )

            try:
                results_proc = subprocess.run(
                    self._mutmut_cmd("results", "--all", "true"),
                    cwd=workspace,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                results_stdout = results_proc.stdout or ""
            except subprocess.TimeoutExpired:
                logger.warning(
                    "mutmut results timed out in %s; returning aborted summary", workspace
                )
                return MutationRunResult(
                    total_mutants=0,
                    killed_count=0,
                    surviving_mutants=(),
                    aborted=True,
                )

            total_mutants, killed_count, surviving_ids = parse_mutmut_results_summary(
                results_stdout
            )
            if target_ids:
                target_id_set = set(target_ids)
                surviving_ids = [mid for mid in surviving_ids if mid in target_id_set]

            def _stub_mutant(mutant_id: str) -> Mutant:
                rel_path = _fallback_path_from_mutant_id(mutant_id)
                file_path = (
                    (project_root / rel_path).resolve() if not rel_path.is_absolute() else rel_path
                )
                return Mutant(
                    mutant_id=mutant_id,
                    file_path=file_path,
                    lineno=0,
                    original_line="",
                    mutated_line="",
                    operator="",
                    diff="",
                )

            mutants: list[Mutant] = []
            show_s = 0.0
            if not fetch_diffs:
                for mutant_id in surviving_ids:
                    mutants.append(_stub_mutant(mutant_id))
            else:
                ids_to_fetch: list[str] = []
                want_set: set[str] = set()
                for mutant_id in surviving_ids:
                    want_diff = (mutant_id_filter is None or mutant_id_filter(mutant_id)) and (
                        max_diffs is None or len(ids_to_fetch) < max_diffs
                    )
                    if want_diff:
                        ids_to_fetch.append(mutant_id)
                        want_set.add(mutant_id)

                def _fetch_one(mid: str) -> Mutant:
                    try:
                        show_proc = subprocess.run(
                            self._mutmut_cmd("show", mid),
                            cwd=workspace,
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
                            mid,
                            workspace,
                        )
                        show_stdout = ""
                    return parse_mutmut_show(mid, show_stdout, project_dir=project_root)

                fetched_by_id: dict[str, Mutant] = {}
                if ids_to_fetch:
                    t_show = time.perf_counter()
                    if len(ids_to_fetch) > 1:
                        with ThreadPoolExecutor(max_workers=min(4, len(ids_to_fetch))) as pool:
                            for mid, parsed in zip(
                                ids_to_fetch, pool.map(_fetch_one, ids_to_fetch), strict=True
                            ):
                                fetched_by_id[mid] = parsed
                    else:
                        mid = ids_to_fetch[0]
                        fetched_by_id[mid] = _fetch_one(mid)
                    show_s = round(time.perf_counter() - t_show, 6)

                for mutant_id in surviving_ids:
                    if mutant_id in want_set:
                        mutants.append(fetched_by_id[mutant_id])
                    else:
                        mutants.append(_stub_mutant(mutant_id))
            return MutationRunResult(
                total_mutants=total_mutants,
                killed_count=killed_count,
                surviving_mutants=tuple(mutants),
                aborted=False,
                show_s=show_s,
            )
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

    def open_session(
        self,
        project_dir: Path,
        source_pkg: str,
        *,
        target_file: Path | None = None,
        incremental: bool = True,
    ) -> MutationSession:
        """Open a persistent isolated mutation workspace reusable across verification rounds."""
        return MutationSession(
            engine=self,
            project_dir=project_dir,
            source_pkg=source_pkg,
            target_file=target_file,
            incremental=incremental,
        )


class MutationSession:
    """Persistent isolated ``mutmut`` workspace reusing ``mutants/`` and cached diffs.

    Copies the target repository once on context entry, caches ``mutmut show`` diffs per
    mutant ID, and updates only the modified test file during incremental verification rounds.
    """

    def __init__(
        self,
        *,
        engine: MutmutEngine,
        project_dir: Path,
        source_pkg: str,
        target_file: Path | None = None,
        incremental: bool = True,
    ) -> None:
        self._engine = engine
        self._project_root = Path(project_dir).resolve()
        self._source_pkg = source_pkg
        self._target_file = target_file
        self._incremental = incremental
        self._workspace: Path | None = None
        self._staging_dir: Path | None = None
        self._diff_cache: dict[str, Mutant] = {}
        self._diff_lock = threading.Lock()
        self._env = engine._build_env()

    @property
    def workspace(self) -> Path | None:
        return self._workspace

    @property
    def diff_cache_size(self) -> int:
        with self._diff_lock:
            return len(self._diff_cache)

    def __enter__(self) -> MutationSession:
        self._workspace = _copy_project_workspace(self._project_root)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: object,
    ) -> None:
        _ = (exc_type, exc, tb)
        if self._workspace is not None:
            shutil.rmtree(self._workspace, ignore_errors=True)
            self._workspace = None
            self._staging_dir = None

    def _ensure_workspace(self) -> Path:
        if self._workspace is None:
            self._workspace = _copy_project_workspace(self._project_root)
        return self._workspace

    def _stub_mutant(self, mutant_id: str) -> Mutant:
        rel_path = _fallback_path_from_mutant_id(mutant_id)
        file_path = (
            (self._project_root / rel_path).resolve() if not rel_path.is_absolute() else rel_path
        )
        return Mutant(
            mutant_id=mutant_id,
            file_path=file_path,
            lineno=0,
            original_line="",
            mutated_line="",
            operator="",
            diff="",
        )

    def _fetch_mutant_cached(self, workspace: Path, mutant_id: str) -> Mutant:
        with self._diff_lock:
            cached = self._diff_cache.get(mutant_id)
        if cached is not None:
            return cached
        try:
            show_proc = subprocess.run(
                self._engine._mutmut_cmd("show", mutant_id),
                cwd=workspace,
                env=self._env,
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
                workspace,
            )
            show_stdout = ""
        mutant = parse_mutmut_show(mutant_id, show_stdout, project_dir=self._project_root)
        with self._diff_lock:
            self._diff_cache[mutant_id] = mutant
        return mutant

    def _execute_mutmut(
        self,
        workspace: Path,
        *,
        target_ids: tuple[str, ...],
        timeout_s: int,
    ) -> tuple[int, int, list[str], bool]:
        run_cmd = self._engine._mutmut_cmd(
            "run",
            "--max-children",
            str(self._engine.max_children),
            *target_ids,
        )
        try:
            _run_mutmut_with_killpg(run_cmd, cwd=workspace, env=self._env, timeout_s=timeout_s)
        except subprocess.TimeoutExpired:
            logger.warning(
                "mutmut run timed out after %ds in %s; collecting partial results",
                timeout_s,
                workspace,
            )

        try:
            results_proc = subprocess.run(
                self._engine._mutmut_cmd("results", "--all", "true"),
                cwd=workspace,
                env=self._env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            results_stdout = results_proc.stdout or ""
        except subprocess.TimeoutExpired:
            logger.warning("mutmut results timed out in %s; returning aborted summary", workspace)
            return 0, 0, [], True

        total_mutants, killed_count, surviving_ids = parse_mutmut_results_summary(results_stdout)
        return total_mutants, killed_count, surviving_ids, False

    def _verify_via_env_fast_path(
        self,
        mutants_dir: Path,
        test_rel_path: str,
        ids_to_run: list[str],
        *,
        timeout_s: int,
    ) -> tuple[list[str], int, bool]:
        """Directly verify mutants via ``MUTANT_UNDER_TEST`` inside ``mutants/`` trampoline.

        Bypasses ``mutmut 3.8.1``'s stale ``mutmut-stats.json`` / ``.meta`` cache so newly
        added test functions always execute, and avoids ``mutmut`` CLI startup overhead.
        """
        deadline = time.perf_counter() + max(1.0, float(timeout_s))
        per_mutant_cap = max(5.0, min(30.0, float(timeout_s)))

        def _check_one(mutant_id: str) -> str:
            remaining = deadline - time.perf_counter()
            if remaining <= 0.0:
                return "killed"
            env = self._env.copy()
            env["MUTANT_UNDER_TEST"] = mutant_id
            existing_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = (
                f"{mutants_dir}{os.pathsep}{existing_pp}" if existing_pp else str(mutants_dir)
            )
            cmd = [
                self._engine.python_executable,
                "-m",
                "pytest",
                "-x",
                "-q",
                "-p",
                "no:cacheprovider",
                test_rel_path,
            ]
            proc = subprocess.Popen(
                cmd,
                cwd=mutants_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            try:
                proc.communicate(timeout=min(per_mutant_cap, remaining))
            except subprocess.TimeoutExpired:
                if sys.platform != "win32":
                    with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                else:
                    proc.kill()
                try:
                    proc.communicate(timeout=5.0)
                except (subprocess.TimeoutExpired, OSError):
                    proc.kill()
                return "killed"
            returncode = proc.returncode if proc.returncode is not None else 1
            if returncode == 0:
                return "survived"
            if returncode in {4, 5}:
                return "aborted"
            return "killed"

        if len(ids_to_run) > 1 and self._engine.max_children > 1:
            workers = max(1, min(self._engine.max_children, len(ids_to_run)))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                statuses = list(pool.map(_check_one, ids_to_run))
        else:
            statuses = [_check_one(mid) for mid in ids_to_run]

        if any(status == "aborted" for status in statuses):
            return [], 0, True
        still_surviving = [
            mid for mid, status in zip(ids_to_run, statuses, strict=True) if status == "survived"
        ]
        killed_count = sum(1 for status in statuses if status == "killed")
        return still_surviving, killed_count, False

    def run_scan(
        self,
        test_dir: Path,
        *,
        covered_only: bool = True,
        timeout_s: int = 120,
        fetch_diffs: bool = True,
        mutant_id_filter: Callable[[str], bool] | None = None,
        max_diffs: int | None = None,
    ) -> MutationRunResult:
        """Execute initial mutation scan inside the persistent workspace and cache diffs."""
        workspace = self._ensure_workspace()
        if self._staging_dir is not None and self._staging_dir.exists():
            shutil.rmtree(self._staging_dir, ignore_errors=True)
        self._staging_dir = _stage_tests_in_project(workspace, test_dir, self._source_pkg)
        test_selection = self._staging_dir.relative_to(workspace).as_posix()
        only_mutate_rel = _resolve_only_mutate_rel(workspace, self._project_root, self._target_file)
        pyproject_path = workspace / "pyproject.toml"
        original_pyproject = (
            pyproject_path.read_text(encoding="utf-8") if pyproject_path.is_file() else None
        )
        mutmut_block = _format_mutmut_toml_block(
            self._source_pkg,
            test_selection,
            covered_only=covered_only,
            only_mutate_rel=only_mutate_rel,
        )
        pyproject_path.write_text(
            _merge_mutmut_pyproject(original_pyproject, mutmut_block),
            encoding="utf-8",
        )

        total_mutants, killed_count, surviving_ids, aborted = self._execute_mutmut(
            workspace, target_ids=(), timeout_s=timeout_s
        )
        if aborted:
            return MutationRunResult(
                total_mutants=0,
                killed_count=0,
                surviving_mutants=(),
                aborted=True,
            )

        mutants: list[Mutant] = []
        show_s = 0.0
        if not fetch_diffs:
            mutants = [self._stub_mutant(mid) for mid in surviving_ids]
        else:
            ids_to_fetch: list[str] = []
            want_set: set[str] = set()
            for mid in surviving_ids:
                want_diff = (mutant_id_filter is None or mutant_id_filter(mid)) and (
                    max_diffs is None or len(ids_to_fetch) < max_diffs
                )
                if want_diff:
                    ids_to_fetch.append(mid)
                    want_set.add(mid)

            fetched_by_id: dict[str, Mutant] = {}
            if ids_to_fetch:
                t_show = time.perf_counter()
                if len(ids_to_fetch) > 1:
                    with ThreadPoolExecutor(max_workers=min(4, len(ids_to_fetch))) as pool:
                        for mid, parsed in zip(
                            ids_to_fetch,
                            pool.map(
                                lambda m: self._fetch_mutant_cached(workspace, m), ids_to_fetch
                            ),
                            strict=True,
                        ):
                            fetched_by_id[mid] = parsed
                else:
                    mid = ids_to_fetch[0]
                    fetched_by_id[mid] = self._fetch_mutant_cached(workspace, mid)
                show_s = round(time.perf_counter() - t_show, 6)

            for mid in surviving_ids:
                if mid in want_set:
                    mutants.append(fetched_by_id[mid])
                else:
                    with self._diff_lock:
                        cached = self._diff_cache.get(mid)
                    mutants.append(cached or self._stub_mutant(mid))

        return MutationRunResult(
            total_mutants=total_mutants,
            killed_count=killed_count,
            surviving_mutants=tuple(mutants),
            aborted=False,
            show_s=show_s,
        )

    def verify_mutants(
        self,
        test_code: str,
        test_filename: str,
        candidate_ids: Sequence[str],
        *,
        covered_lines: set[int] | None = None,
        timeout_s: int = 120,
    ) -> MutationRunResult:
        """Incrementally re-test only surviving ``candidate_ids`` after updating one test file."""
        workspace = self._ensure_workspace()
        if self._staging_dir is None:
            self._staging_dir = Path(tempfile.mkdtemp(prefix="_pmr_mutmut_tests_", dir=workspace))
            conftest_path = self._staging_dir / "conftest.py"
            conftest_path.write_text(_build_conftest_shim(self._source_pkg), encoding="utf-8")

        (self._staging_dir / test_filename).write_text(test_code, encoding="utf-8")

        ids_to_run: list[str] = []
        skipped_uncovered: list[str] = []
        for mid in candidate_ids:
            if self._incremental and covered_lines is not None:
                with self._diff_lock:
                    cached = self._diff_cache.get(mid)
                if cached is not None and cached.lineno > 0 and cached.lineno not in covered_lines:
                    skipped_uncovered.append(mid)
                    continue
            ids_to_run.append(mid)

        if not ids_to_run:
            with self._diff_lock:
                kept = tuple(
                    self._diff_cache.get(mid) or self._stub_mutant(mid) for mid in candidate_ids
                )
            return MutationRunResult(
                total_mutants=len(candidate_ids),
                killed_count=0,
                surviving_mutants=kept,
                aborted=False,
            )

        mutants_dir = workspace / "mutants"
        staged_mutants_dir = mutants_dir / self._staging_dir.name
        can_direct_verify = (
            mutants_dir.is_dir()
            and staged_mutants_dir.is_dir()
            and (mutants_dir / self._source_pkg).exists()
        )
        if can_direct_verify:
            (staged_mutants_dir / test_filename).write_text(test_code, encoding="utf-8")
            src_conftest = self._staging_dir / "conftest.py"
            dst_conftest = staged_mutants_dir / "conftest.py"
            if src_conftest.is_file() and not dst_conftest.is_file():
                shutil.copy2(src_conftest, dst_conftest)
            test_rel_path = f"{self._staging_dir.name}/{test_filename}"
            still_surviving, killed_now, fast_aborted = self._verify_via_env_fast_path(
                mutants_dir,
                test_rel_path,
                ids_to_run,
                timeout_s=timeout_s,
            )
            if not fast_aborted:
                combined_surviving = still_surviving + skipped_uncovered
                with self._diff_lock:
                    mutants = tuple(
                        self._diff_cache.get(mid) or self._stub_mutant(mid)
                        for mid in combined_surviving
                    )
                return MutationRunResult(
                    total_mutants=len(candidate_ids),
                    killed_count=killed_now,
                    surviving_mutants=mutants,
                    aborted=False,
                )
            logger.warning(
                "Direct MUTANT_UNDER_TEST verify aborted for %s; falling back to mutmut CLI",
                test_rel_path,
            )

        stats_path = mutants_dir / "mutmut-stats.json"
        if stats_path.is_file():
            with contextlib.suppress(OSError):
                stats_path.unlink()

        total_mutants, killed_count, surviving_ids, aborted = self._execute_mutmut(
            workspace,
            target_ids=tuple(ids_to_run),
            timeout_s=timeout_s,
        )
        if aborted:
            return MutationRunResult(
                total_mutants=0,
                killed_count=0,
                surviving_mutants=(),
                aborted=True,
            )

        ids_to_run_set = set(ids_to_run)
        still_surviving = [mid for mid in surviving_ids if mid in ids_to_run_set]
        combined_surviving = still_surviving + skipped_uncovered
        with self._diff_lock:
            mutants = tuple(
                self._diff_cache.get(mid) or self._stub_mutant(mid) for mid in combined_surviving
            )
        return MutationRunResult(
            total_mutants=total_mutants,
            killed_count=killed_count,
            surviving_mutants=mutants,
            aborted=False,
        )


__all__ = [
    "MutationSession",
    "MutmutEngine",
    "parse_mutmut_results",
    "parse_mutmut_results_summary",
    "parse_mutmut_show",
]
