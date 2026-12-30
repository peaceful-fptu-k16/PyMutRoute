#!/usr/bin/env python3
"""Resumable & checkpointed P4.2 RQ1 Real-Bug Detection runner (BugsInPy).

Evaluates ``PyMutRoute-full`` vs ``CoverUp`` (same Tier 2 LLM ``deepseek-v4-pro``)
on the 26 verified BugsInPy bugs in ``experiments/bugs/selected_bugs.csv`` under
the Regression Testing protocol:
  1. Generate tests on ``fixed/`` targeting the modified files/symbols.
  2. Filter to tests that PASS cleanly on ``fixed/`` using the bug's verified venv.
  3. Execute those exact passing tests on ``buggy/`` using the same venv.
  4. Record ``detected = (fixed_tests_passed > 0 and buggy_tests_failed > 0)``.

Never logs or prints API keys. Checkpoints every (method, project, bug_id) to
``results/p4_2/<method>/<project>_<bug_id>/result.json`` and rebuilds
``results/summary/rq1_bugs.csv``.
"""

from __future__ import annotations

import argparse
import ast
import csv
import difflib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pymutroute.agent.loop import AgentResult, TestGenAgent, _safe_test_filename  # noqa: E402
from pymutroute.config import load_config  # noqa: E402
from pymutroute.logging_utils import LLMCallLogger  # noqa: E402
from pymutroute.models.base import ModelClient  # noqa: E402
from pymutroute.models.openai_compat import ModelClientError, OpenAICompatClient  # noqa: E402
from pymutroute.mutation.base import MutationEngine, MutationRunResult  # noqa: E402
from pymutroute.mutation.engine import MutmutEngine  # noqa: E402
from pymutroute.mutation.stage2_slm import build_equivalence_filter  # noqa: E402
from pymutroute.router.policies import build_router  # noqa: E402
from pymutroute.runner.pytest_runner import (  # noqa: E402
    PytestSandboxRunner,
    _decode_output,
    _extract_error_message,
    _parse_pytest_counts,
    classify_error,
)
from pymutroute.slicer.ast_slicer import build_slicer  # noqa: E402
from pymutroute.types import (  # noqa: E402
    Completion,
    CoverageReport,
    ErrorKind,
    Message,
    RunResult,
    Symbol,
    Tier,
)

DEFAULT_CSV = REPO_ROOT / "experiments" / "bugs" / "selected_bugs.csv"
CHECKOUT_SCRIPT = REPO_ROOT / "experiments" / "bugs" / "checkout_and_verify.py"
DEFAULT_CONFIG = REPO_ROOT / "experiments" / "configs" / "full.yaml"
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "results" / "p4_2"
DEFAULT_SUMMARY_CSV = REPO_ROOT / "results" / "summary" / "rq1_bugs.csv"
DEFAULT_IMAGE = "pymutroute-bench:py311"

VALID_METHODS: tuple[str, ...] = ("full", "coverup")

SUMMARY_CSV_COLUMNS: list[str] = [
    "project",
    "bug_id",
    "method",
    "target_symbols",
    "fixed_tests_passed",
    "buggy_tests_failed",
    "detected",
    "slm_calls",
    "llm_calls",
    "escalations",
    "eq_filtered",
    "cost_usd",
    "elapsed_s",
    "notes",
]

SLM_TUNNEL_ERROR_MARKERS: tuple[str, ...] = (
    "http transport error",
    "connection refused",
    "connection reset",
    "connecterror",
    "readtimeout",
    "remoteprotocolerror",
    "name or service not known",
    "temporary failure in name resolution",
    "http 502",
    "http 503",
    "http 504",
    "http 524",
    "http 530",
    "cloudflare",
    "bad gateway",
    "service unavailable",
    "gateway timeout",
)

_HUNK_PLUS_RE = re.compile(r"^@@\s+-\d+(?:,\d+)?\s+\+(\d+)(?:,(\d+))?\s+@@")
_PYTEST_NODE_STATUS_RE = re.compile(
    r"^(\S*::\S+)\s+(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b",
    re.MULTILINE,
)

_PYTEST_ROOTDIR_CACHE: dict[str, bool] = {}
_MUTMUT_AVAIL_CACHE: dict[str, bool] = {}


class SLMTunnelDownError(RuntimeError):
    """Raised when consecutive SLM transport errors exceed the circuit-breaker threshold."""


class TotalBudgetExhaustedError(RuntimeError):
    """Raised when the run-wide hard API budget cap is reached."""


class LLMQuotaOrRateLimitError(RuntimeError):
    """Raised when the Tier 2 LLM API hits HTTP 401/402/429 quota or rate limits."""


_LLM_QUOTA_MARKERS: tuple[str, ...] = (
    "http 401",
    "http 402",
    "http 429",
    "cost_limit_exceeded",
    "rate_limit_exceeded",
    "insufficient_quota",
    "quota",
    "credit balance",
)


def _is_llm_quota_or_rate_limit(exc: BaseException) -> bool:
    """Return True when an exception indicates Tier 2 API auth/quota/rate-limit exhaustion."""
    msg = str(exc).lower()
    return any(marker in msg for marker in _LLM_QUOTA_MARKERS)


@dataclass(frozen=True)
class BugEntry:
    """Single verified BugsInPy bug from ``selected_bugs.csv``."""

    project: str
    bug_id: int
    buggy_commit: str
    fixed_commit: str
    python_version: str
    changed_files: tuple[str, ...]
    dev_test_cmd: str
    notes: str

    @property
    def key(self) -> str:
        return f"{self.project}:{self.bug_id}"

    @property
    def slug(self) -> str:
        return f"{self.project}_{self.bug_id}"


def _load_dotenv_safe(env_path: Path) -> None:
    """Load key=value pairs from ``.env`` into ``os.environ`` without logging secrets."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        if key and key not in os.environ:
            os.environ[key] = val


def _load_bugs(csv_path: Path) -> list[BugEntry]:
    """Load all verified bugs from ``selected_bugs.csv``."""
    bugs: list[BugEntry] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            changed = tuple(
                part.strip() for part in row["changed_files"].split(";") if part.strip()
            )
            bugs.append(
                BugEntry(
                    project=row["project"].strip(),
                    bug_id=int(row["bug_id"]),
                    buggy_commit=row["buggy_commit"].strip(),
                    fixed_commit=row["fixed_commit"].strip(),
                    python_version=row["python_version"].strip(),
                    changed_files=changed,
                    dev_test_cmd=row["dev_test_cmd"].strip(),
                    notes=row["notes"].strip(),
                )
            )
    return bugs


def _supports_pytest_rootdir(python_executable: str) -> bool:
    """Return True if the venv's pytest supports ``--rootdir`` (pytest >= 4.0)."""
    cached = _PYTEST_ROOTDIR_CACHE.get(python_executable)
    if cached is not None:
        return cached
    try:
        proc = subprocess.run(
            [python_executable, "-m", "pytest", "--help"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=15,
            check=False,
        )
        supported = "--rootdir" in proc.stdout
    except (OSError, subprocess.SubprocessError):
        supported = False
    _PYTEST_ROOTDIR_CACHE[python_executable] = supported
    return supported


def _has_mutmut(python_executable: str) -> bool:
    """Return True if ``mutmut`` is importable/runnable inside ``python_executable``."""
    cached = _MUTMUT_AVAIL_CACHE.get(python_executable)
    if cached is not None:
        return cached
    try:
        proc = subprocess.run(
            [python_executable, "-m", "mutmut", "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=15,
            check=False,
        )
        avail = proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        avail = False
    _MUTMUT_AVAIL_CACHE[python_executable] = avail
    return avail


class _CompatPytestRunner(PytestSandboxRunner):
    """PytestSandboxRunner subclass compatible with legacy pytest 3.2.1 (e.g. httpie)."""

    def run(
        self,
        project_dir: Path,
        test_file: Path,
        *,
        source_pkg: str,
        timeout_s: float = 30.0,
    ) -> RunResult:
        if _supports_pytest_rootdir(self._python_executable):
            return super().run(project_dir, test_file, source_pkg=source_pkg, timeout_s=timeout_s)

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
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    proc.kill()
                try:
                    stdout_raw, stderr_raw = proc.communicate(timeout=5.0)
                except subprocess.TimeoutExpired:
                    stdout_raw, stderr_raw = "", ""
                return RunResult(
                    passed=False,
                    exit_code=-1,
                    error_kind=ErrorKind.TIMEOUT,
                    stdout=_decode_output(stdout_raw),
                    stderr=_decode_output(stderr_raw),
                    error_message=f"Test execution timed out after {timeout_s:.1f}s",
                    duration_s=round(time.perf_counter() - start, 6),
                )
            duration_s = round(time.perf_counter() - start, 6)
            stdout = _decode_output(stdout_raw)
            stderr = _decode_output(stderr_raw)
            returncode = proc.returncode if proc.returncode is not None else -1
            error_kind = classify_error(returncode, stdout, stderr)
            passed_cnt, failed_cnt, errored_cnt = _parse_pytest_counts(f"{stdout}\n{stderr}")
            coverage = self._export_coverage(project_root, env, cov_file, cov_json)
            error_msg = "" if returncode == 0 else _extract_error_message(stdout, stderr)
            return RunResult(
                passed=(returncode == 0),
                exit_code=returncode,
                error_kind=error_kind,
                stdout=stdout,
                stderr=stderr,
                error_message=error_msg,
                coverage=coverage,
                tests_passed=passed_cnt,
                tests_failed=failed_cnt,
                tests_errored=errored_cnt,
                duration_s=duration_s,
            )


class _BoundedMutmutEngine(MutmutEngine):
    """MutmutEngine subclass with a bounded per-run timeout for large files (e.g. youtube-dl)."""

    def __init__(
        self,
        python_executable: str | Path | None = None,
        *,
        max_children: int = 2,
        run_timeout_s: int = 60,
    ) -> None:
        super().__init__(python_executable=python_executable, max_children=max_children)
        self._run_timeout_s = run_timeout_s

    def run(
        self,
        project_dir: Path,
        source_pkg: str,
        test_dir: Path,
        *,
        covered_only: bool = True,
        timeout_s: int = 300,
        fetch_diffs: bool = True,
        target_file: Path | None = None,
    ) -> MutationRunResult:
        return super().run(
            project_dir,
            source_pkg,
            test_dir,
            covered_only=covered_only,
            timeout_s=min(timeout_s, self._run_timeout_s),
            fetch_diffs=fetch_diffs,
            target_file=target_file,
        )


class _SLMCircuitBreakerProxy:
    """ModelClient wrapper that trips ``SLMTunnelDownError`` after consecutive transport errors."""

    def __init__(self, inner: ModelClient, max_consecutive_errors: int = 3) -> None:
        self._inner = inner
        self._max_errors = max(1, max_consecutive_errors)
        self.consecutive_errors = 0

    @property
    def tier(self) -> Tier:
        return self._inner.tier

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    @property
    def _call_logger(self) -> Any:
        return getattr(self._inner, "_call_logger", None)

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        seed: int | None = None,
        task_id: str = "",
    ) -> Completion:
        try:
            comp = self._inner.complete(
                messages,
                max_tokens=max_tokens,
                temperature=temperature,
                seed=seed,
                task_id=task_id,
            )
            self.consecutive_errors = 0
            return comp
        except ModelClientError as exc:
            lower = str(exc).lower()
            if any(marker in lower for marker in SLM_TUNNEL_ERROR_MARKERS):
                self.consecutive_errors += 1
                if self.consecutive_errors >= self._max_errors:
                    raise SLMTunnelDownError(
                        f"SLM circuit breaker tripped after {self.consecutive_errors} "
                        f"consecutive transport errors: {exc}"
                    ) from exc
            raise


def checkout_bug_pair(bug: BugEntry, workdir: Path) -> tuple[Path, Path, Path]:
    """Call ``checkout_and_verify.py --checkout-only`` to obtain (fixed, buggy, venv_python)."""
    proc = subprocess.run(
        [
            sys.executable,
            str(CHECKOUT_SCRIPT),
            "--bug",
            bug.key,
            "--checkout-only",
            "--workdir",
            str(workdir),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    fixed_dir = workdir / "fixed"
    buggy_dir = workdir / "buggy"
    venv_dir: Path | None = None
    for line in proc.stdout.splitlines():
        if line.strip().startswith("venv"):
            _, _, val = line.partition(":")
            venv_dir = Path(val.strip())
    if venv_dir is None:
        raise RuntimeError(f"Could not parse venv path from checkout output:\n{proc.stdout}")
    venv_python = venv_dir / "bin" / "python"
    if not venv_python.exists():
        raise FileNotFoundError(f"Missing venv python: {venv_python}")
    return fixed_dir, buggy_dir, venv_python


def _changed_lines_in_fixed(buggy_file: Path, fixed_file: Path) -> set[int]:
    """Compute 1-based modified/inserted line numbers in ``fixed_file`` vs ``buggy_file``."""
    buggy_lines = (
        buggy_file.read_text(encoding="utf-8", errors="replace").splitlines()
        if buggy_file.is_file()
        else []
    )
    fixed_lines = (
        fixed_file.read_text(encoding="utf-8", errors="replace").splitlines()
        if fixed_file.is_file()
        else []
    )
    diff = difflib.unified_diff(buggy_lines, fixed_lines, n=0)
    changed: set[int] = set()
    for line in diff:
        match = _HUNK_PLUS_RE.match(line)
        if not match:
            continue
        start = int(match.group(1))
        count = int(match.group(2)) if match.group(2) is not None else 1
        if count == 0:
            # Pure deletion at line `start` in fixed: anchor to neighboring lines.
            changed.add(max(1, start))
            if start + 1 <= len(fixed_lines):
                changed.add(start + 1)
        else:
            for ln in range(start, start + count):
                changed.add(ln)
    return changed


def _module_name_from_rel_path(rel_path: str) -> str:
    """Convert relative ``.py`` path to dotted Python module name."""
    p = Path(rel_path)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _source_pkg_for_file(rel_path: str) -> str:
    """Return top-level package or module name for coverage ``--source``."""
    first = Path(rel_path).parts[0]
    return first[:-3] if first.endswith(".py") else first


def _collect_ast_symbols(
    tree: ast.AST,
    mod_name: str,
    fixed_file: Path,
) -> list[Symbol]:
    """Collect all class/function/method ``Symbol`` definitions from an AST."""
    candidates: list[Symbol] = []

    def _walk(node: ast.AST, class_stack: tuple[str, ...]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                start = child.lineno
                end = getattr(child, "end_lineno", start) or start
                candidates.append(
                    Symbol(
                        name=child.name,
                        qualname=".".join((*class_stack, child.name)),
                        module=mod_name,
                        file_path=fixed_file,
                        lineno=start,
                        end_lineno=end,
                        kind="class",
                    )
                )
                _walk(child, (*class_stack, child.name))
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = child.lineno
                end = getattr(child, "end_lineno", start) or start
                kind: Literal["function", "method", "class"] = (
                    "method" if class_stack else "function"
                )
                candidates.append(
                    Symbol(
                        name=child.name,
                        qualname=".".join((*class_stack, child.name)),
                        module=mod_name,
                        file_path=fixed_file,
                        lineno=start,
                        end_lineno=end,
                        kind=kind,
                    )
                )

    _walk(tree, ())
    return candidates


def extract_modified_symbols(
    buggy_dir: Path,
    fixed_dir: Path,
    changed_files: Sequence[str],
    discovered_symbols: Sequence[Symbol],
) -> list[Symbol]:
    """Map diff hunks in ``changed_files`` to exact AST/slicer ``Symbol`` targets on ``fixed/``."""
    selected: list[Symbol] = []
    seen_keys: set[tuple[str, str]] = set()

    for rel_file in changed_files:
        fixed_file = (fixed_dir / rel_file).resolve()
        buggy_file = (buggy_dir / rel_file).resolve()
        if not fixed_file.is_file() or fixed_file.suffix != ".py":
            continue

        changed_lines = _changed_lines_in_fixed(buggy_file, fixed_file)
        if not changed_lines:
            continue

        file_symbols = [s for s in discovered_symbols if s.file_path.resolve() == fixed_file]
        file_matched: list[Symbol] = []

        # 1. Match each changed line to the innermost discovered symbol.
        for ln in sorted(changed_lines):
            covering = [s for s in file_symbols if s.lineno <= ln <= s.end_lineno]
            if covering:
                innermost = min(covering, key=lambda s: (s.end_lineno - s.lineno, s.lineno))
                key = (innermost.module, innermost.qualname)
                if key not in seen_keys:
                    seen_keys.add(key)
                    file_matched.append(innermost)

        # 2. Fallback via direct AST walk if a changed line is inside a nested/private def
        #    or class body omitted by discover_symbols.
        if not file_matched:
            source = fixed_file.read_text(encoding="utf-8", errors="replace")
            try:
                tree = ast.parse(source, filename=str(fixed_file))
            except SyntaxError:
                tree = None
            if tree is not None:
                mod_name = _module_name_from_rel_path(rel_file)
                ast_candidates = _collect_ast_symbols(tree, mod_name, fixed_file)
                for ln in sorted(changed_lines):
                    covering = [s for s in ast_candidates if s.lineno <= ln <= s.end_lineno]
                    if covering:
                        innermost = min(covering, key=lambda s: (s.end_lineno - s.lineno, s.lineno))
                        key = (innermost.module, innermost.qualname)
                        if key not in seen_keys:
                            seen_keys.add(key)
                            file_matched.append(innermost)

        # 3. Last resort (e.g., module-level constant change): pick up to 3 discovered symbols.
        if not file_matched and file_symbols:
            for sym in file_symbols[:3]:
                key = (sym.module, sym.qualname)
                if key not in seen_keys:
                    seen_keys.add(key)
                    file_matched.append(sym)

        selected.extend(file_matched)

    return selected


def _build_eval_env(repo_dir: Path) -> dict[str, str]:
    """Construct a secret-free environment with ``PYTHONPATH`` pointing to ``repo_dir``."""
    env: dict[str, str] = {}
    for key, val in os.environ.items():
        upper = key.upper()
        if upper.startswith("PMR_") or upper.endswith(
            ("_API_KEY", "_SECRET", "_TOKEN", "_PASSWORD")
        ):
            continue
        env[key] = val
    entries = [str(repo_dir.resolve())]
    src_sub = repo_dir / "src"
    if src_sub.is_dir():
        entries.insert(0, str(src_sub.resolve()))
    env["PYTHONPATH"] = os.pathsep.join(entries)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_pytest_collect_statuses(
    venv_python: Path,
    repo_dir: Path,
    targets: Sequence[str],
    *,
    timeout_s: float = 60.0,
) -> tuple[dict[str, str], int, str]:
    """Run pytest ``-v`` on ``targets`` inside ``repo_dir`` and return ``{nodeid: STATUS}``."""
    if not targets:
        return {}, 0, ""
    cmd = [
        str(venv_python),
        "-m",
        "pytest",
        "-v",
        "--tb=short",
    ]
    if _supports_pytest_rootdir(str(venv_python)):
        cmd.extend(["-o", "addopts=", f"--rootdir={repo_dir.resolve()}"])
    cmd.extend(targets)

    env = _build_eval_env(repo_dir)
    proc = subprocess.Popen(
        cmd,
        cwd=repo_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout_raw, stderr_raw = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            proc.kill()
        try:
            stdout_raw, stderr_raw = proc.communicate(timeout=5.0)
        except subprocess.TimeoutExpired:
            stdout_raw, stderr_raw = "", ""
        return {}, -1, f"TIMEOUT after {timeout_s:.0f}s"

    combined = f"{_decode_output(stdout_raw)}\n{_decode_output(stderr_raw)}"
    statuses: dict[str, str] = {}
    for match in _PYTEST_NODE_STATUS_RE.finditer(combined):
        statuses[match.group(1)] = match.group(2)
    return statuses, proc.returncode if proc.returncode is not None else -1, combined


def evaluate_regression_tests(
    venv_python: Path,
    fixed_dir: Path,
    buggy_dir: Path,
    test_files: Sequence[Path],
    *,
    timeout_s: float = 60.0,
) -> tuple[int, int, bool, list[str], list[str]]:
    """Run ``test_files`` on ``fixed/``, keep passing node IDs, then run those on ``buggy/``.

    Returns ``(fixed_passed_count, buggy_failed_count, detected, passing_nodes, failing_on_buggy)``.
    """
    valid_files = [p.resolve() for p in test_files if p.is_file() and p.stat().st_size > 0]
    if not valid_files:
        return 0, 0, False, [], []

    passing_by_file: dict[Path, list[str]] = {}
    passing_nodes: list[str] = []
    # Run per test file on fixed/ so an import error in one file doesn't mask others.
    for tf in valid_files:
        statuses, _rc, _out = _run_pytest_collect_statuses(
            venv_python,
            fixed_dir,
            [str(tf)],
            timeout_s=timeout_s,
        )
        for node_id, status in statuses.items():
            if status == "PASSED":
                suffix = node_id.partition("::")[2] if "::" in node_id else node_id
                full_node = f"{tf}::{suffix}"
                passing_nodes.append(full_node)
                passing_by_file.setdefault(tf, []).append(full_node)

    if not passing_nodes:
        return 0, 0, False, [], []

    failing_on_buggy: list[str] = []
    for _tf, file_nodes in passing_by_file.items():
        buggy_statuses, buggy_rc, _buggy_out = _run_pytest_collect_statuses(
            venv_python,
            buggy_dir,
            file_nodes,
            timeout_s=timeout_s,
        )
        if buggy_rc == -1:
            failing_on_buggy.extend(file_nodes)
            continue
        for node in file_nodes:
            suffix = node.partition("::")[2]
            matched_status: str | None = None
            for bnode, bstat in buggy_statuses.items():
                if bnode == node or bnode == f"::{suffix}" or bnode.endswith(f"::{suffix}"):
                    matched_status = bstat
                    break
            if matched_status != "PASSED":
                failing_on_buggy.append(node)

    fixed_passed = len(passing_nodes)
    buggy_failed = len(failing_on_buggy)
    detected = fixed_passed > 0 and buggy_failed > 0
    return fixed_passed, buggy_failed, detected, passing_nodes, failing_on_buggy


def run_pymutroute_on_bug(
    bug: BugEntry,
    fixed_dir: Path,
    buggy_dir: Path,
    venv_python: Path,
    target_symbols: Sequence[Symbol],
    *,
    out_dir: Path,
    config_path: Path,
    max_budget_per_bug: float,
    max_consecutive_slm_errors: int,
) -> dict[str, Any]:
    """Run ``PyMutRoute-full`` on ``target_symbols`` of ``fixed/`` and verify on ``buggy/``."""
    t0 = time.perf_counter()
    gen_dir = out_dir / "generated_tests"
    if gen_dir.exists():
        shutil.rmtree(gen_dir)
    gen_dir.mkdir(parents=True, exist_ok=True)

    config = load_config(config_path)
    config.budget.max_cost_usd = max_budget_per_bug
    config.runner.python_executable = str(venv_python)
    config.runner.use_docker = False

    call_logger = LLMCallLogger(run_id=out_dir.name, results_dir=out_dir.parent)
    slm_cfg = config.models.slm
    llm_cfg = config.models.llm

    raw_slm = OpenAICompatClient(
        base_url=slm_cfg.base_url,
        model_id=slm_cfg.model,
        tier=Tier.SLM,
        api_key=slm_cfg.api_key,
        timeout_s=slm_cfg.timeout_s,
        max_retries=slm_cfg.max_retries,
        call_logger=call_logger,
    )
    slm_client = _SLMCircuitBreakerProxy(
        raw_slm,
        max_consecutive_errors=max_consecutive_slm_errors,
    )
    llm_client = OpenAICompatClient(
        base_url=llm_cfg.base_url,
        model_id=llm_cfg.model,
        tier=Tier.LLM,
        api_key=llm_cfg.api_key,
        timeout_s=llm_cfg.timeout_s,
        max_retries=llm_cfg.max_retries,
        call_logger=call_logger,
    )

    notes_parts: list[str] = []
    use_mutmut = _has_mutmut(str(venv_python))
    max_file_lines = max(
        (
            len((fixed_dir / rf).read_text(encoding="utf-8", errors="replace").splitlines())
            for rf in bug.changed_files
            if (fixed_dir / rf).is_file()
        ),
        default=0,
    )
    mutation_engine: MutationEngine | None
    if use_mutmut and max_file_lines <= 1500:
        mutation_engine = _BoundedMutmutEngine(
            python_executable=str(venv_python),
            run_timeout_s=60,
        )
        config.budget.max_mutants_per_symbol = min(config.budget.max_mutants_per_symbol, 2)
        notes_parts.append("phase_a+b (mutmut 3.8.1, timeout=60s)")
    elif use_mutmut:
        mutation_engine = None
        notes_parts.append(
            f"phase_a_only (monolith {max_file_lines} LOC exceeds mutmut file-level scan budget)"
        )
    else:
        mutation_engine = None
        notes_parts.append(
            f"phase_a_only (py{bug.python_version}: mutmut 3.8.1 requires Python >=3.10)"
        )

    slicer = build_slicer(fixed_dir, config.slicing)
    router = build_router(config.routing, config.budget)
    eq_filter = build_equivalence_filter(
        config.eq_filter,
        slm_client=slm_client,
        seed=slm_cfg.seed,
    )
    runner = _CompatPytestRunner(python_executable=str(venv_python))
    agent = TestGenAgent(
        slm_client=slm_client,
        llm_client=llm_client,
        router=router,
        runner=runner,
        eq_filter=eq_filter,
        config=config,
        mutation_engine=mutation_engine,
    )

    agent_results: list[AgentResult] = []
    generated_files: list[Path] = []
    cumulative_cost = 0.0

    try:
        for sym in target_symbols:
            if cumulative_cost >= max_budget_per_bug:
                notes_parts.append(f"budget_cap_hit(${cumulative_cost:.4f})")
                break
            rel_path = sym.file_path.resolve().relative_to(fixed_dir.resolve()).as_posix()
            source_pkg = _source_pkg_for_file(rel_path)
            context = slicer.slice(sym, max_tokens=config.slicing.max_context_tokens)
            sym_start = time.perf_counter()
            try:
                res = agent.run(
                    sym,
                    context,
                    project_dir=fixed_dir,
                    source_pkg=source_pkg,
                    task_id=f"{bug.slug}:{sym.module}.{sym.qualname}",
                    initial_cost_usd=cumulative_cost,
                )
                err_reasons = [
                    r for r in res.escalation_reasons if r.startswith("model_client_error:")
                ]
                for err_reason in err_reasons:
                    if _is_llm_quota_or_rate_limit(ModelClientError(err_reason)):
                        raise LLMQuotaOrRateLimitError(
                            f"LLM API quota/rate-limit error on {bug.key} ({sym.qualname}): "
                            f"{err_reason}"
                        )
            except (SLMTunnelDownError, LLMQuotaOrRateLimitError):
                raise
            except ModelClientError as exc:
                if _is_llm_quota_or_rate_limit(exc):
                    raise LLMQuotaOrRateLimitError(
                        f"LLM API quota/rate-limit error on {bug.key} ({sym.qualname}): {exc}"
                    ) from exc
                notes_parts.append(f"model_error({sym.qualname}): {exc}")
                res = AgentResult(
                    symbol=sym,
                    best_test_code="",
                    passed=False,
                    coverage=CoverageReport(),
                    total_mutants=0,
                    killed_mutants=0,
                    filtered_equivalent_mutants=0,
                    surviving_mutants=0,
                    slm_calls=0,
                    llm_calls=0,
                    escalations=0,
                    escalation_reasons=(f"model_client_error: {exc}",),
                    total_cost_usd=0.0,
                    total_tokens=0,
                    elapsed_s=round(time.perf_counter() - sym_start, 3),
                )
            agent_results.append(res)
            cumulative_cost += res.total_cost_usd
            if res.best_test_code.strip():
                tf = gen_dir / _safe_test_filename(sym)
                tf.write_text(res.best_test_code, encoding="utf-8")
                generated_files.append(tf)
    finally:
        raw_slm.close()
        llm_client.close()

    fixed_passed, buggy_failed, detected, passing_nodes, failing_nodes = evaluate_regression_tests(
        venv_python, fixed_dir, buggy_dir, generated_files
    )

    elapsed_s = round(time.perf_counter() - t0, 3)
    slm_calls = sum(r.slm_calls for r in agent_results)
    llm_calls = sum(r.llm_calls for r in agent_results)
    escalations = sum(r.escalations for r in agent_results)
    eq_filtered = sum(r.filtered_equivalent_mutants for r in agent_results)
    total_mutants = sum(r.total_mutants for r in agent_results)
    killed_mutants = sum(r.killed_mutants for r in agent_results)
    cost_usd = round(sum(r.total_cost_usd for r in agent_results), 6)

    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "project": bug.project,
        "bug_id": bug.bug_id,
        "method": "full",
        "python_version": bug.python_version,
        "changed_files": list(bug.changed_files),
        "target_symbols": [f"{s.module}.{s.qualname}" for s in target_symbols],
        "fixed_tests_passed": fixed_passed,
        "buggy_tests_failed": buggy_failed,
        "detected": detected,
        "slm_calls": slm_calls,
        "llm_calls": llm_calls,
        "escalations": escalations,
        "eq_filtered": eq_filtered,
        "total_mutants": total_mutants,
        "killed_mutants": killed_mutants,
        "cost_usd": cost_usd,
        "elapsed_s": elapsed_s,
        "generated_test_files": [p.name for p in generated_files],
        "passing_nodes_on_fixed": [n.partition("::")[2] for n in passing_nodes],
        "failing_nodes_on_buggy": [n.partition("::")[2] for n in failing_nodes],
        "notes": "; ".join(notes_parts),
    }


def _coverup_container_script() -> str:
    """Return the Python script executed inside ``pymutroute-bench:py311`` or a local venv."""
    return r"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import coverup
import litellm

fixed_dir = Path(os.environ.get("FIXED_DIR", "/work/fixed"))
out_dir = Path(os.environ.get("OUT_DIR", "/out"))
gen_dir = out_dir / "generated_tests"
gen_dir.mkdir(parents=True, exist_ok=True)
usage_path = out_dir / "coverup_usage.json"
out_log_path = out_dir / "coverup.log"

changed_files = [x for x in os.environ["CHANGED_FILES"].split(";") if x.strip()]
model = os.environ["MODEL"]
temperature = os.environ["TEMPERATURE"]
max_attempts = os.environ["MAX_ATTEMPTS"]
max_concurrency = os.environ["MAX_CONCURRENCY"]
max_budget_usd = float(os.environ["MAX_BUDGET_USD"])
input_price_per_m = float(os.environ["INPUT_PRICE_PER_M"])
output_price_per_m = float(os.environ["OUTPUT_PRICE_PER_M"])
host_mode = os.environ.get("HOST_MODE", "docker")

litellm.register_model({
    model: {
        "max_tokens": 8192,
        "max_input_tokens": 128000,
        "max_output_tokens": 8192,
        "input_cost_per_token": input_price_per_m / 1_000_000.0,
        "output_cost_per_token": output_price_per_m / 1_000_000.0,
        "litellm_provider": "anthropic",
        "mode": "chat",
        "supports_function_calling": True,
    }
})


def _custom_completion_cost(completion_response=None, *args, **kwargs):
    usage = getattr(completion_response, "usage", None) if completion_response is not None else None
    if usage is not None:
        pt = int(getattr(usage, "prompt_tokens", 0) or 0)
        ct = int(getattr(usage, "completion_tokens", 0) or 0)
        return pt * (input_price_per_m / 1_000_000.0) + ct * (output_price_per_m / 1_000_000.0)
    return 0.0


litellm.completion_cost = _custom_completion_cost

tracker = {
    "model": model,
    "host_mode": host_mode,
    "coverup_concurrency": int(max_concurrency),
    "n_calls": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
    "cost_usd": 0.0,
    "elapsed_s": 0.0,
    "status": "running",
    "test_files_generated": 0,
}

orig_acreate = litellm.acreate


async def tracked_acreate(*args, **kwargs):
    if tracker["cost_usd"] >= max_budget_usd:
        raise RuntimeError(
            f"Per-bug API budget cap reached (${tracker['cost_usd']:.4f} >= ${max_budget_usd:.4f})"
        )
    resp = await orig_acreate(*args, **kwargs)
    usage = getattr(resp, "usage", None)
    pt = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
    ct = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
    call_cost = pt * (input_price_per_m / 1_000_000.0) + ct * (output_price_per_m / 1_000_000.0)
    tracker["n_calls"] += 1
    tracker["prompt_tokens"] += pt
    tracker["completion_tokens"] += ct
    tracker["total_tokens"] += pt + ct
    tracker["cost_usd"] = round(tracker["cost_usd"] + call_cost, 6)
    try:
        usage_path.write_text(json.dumps(tracker, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
    return resp


litellm.acreate = tracked_acreate

t0 = time.perf_counter()
with tempfile.TemporaryDirectory(prefix="pmr_coverup_bug_") as tmp:
    tmp_path = Path(tmp)
    work = tmp_path / "repo"
    work_tests = tmp_path / "generated_tests"
    tmp_log = tmp_path / "coverup.log"
    shutil.copytree(fixed_dir, work, symlinks=True, ignore_dangling_symlinks=True)
    work_tests.mkdir(parents=True, exist_ok=True)
    conftest_path = work_tests / "conftest.py"
    conftest_path.write_text(
        f"import sys\nif {str(work)!r} not in sys.path:\n    sys.path.insert(0, {str(work)!r})\n",
        encoding="utf-8",
    )

    first_rel = Path(changed_files[0])
    if len(first_rel.parts) > 1 and (work / first_rel.parts[0]).is_dir():
        pkg_dir = work / first_rel.parts[0]
    else:
        pkg_dir = work

    target_paths = [str(work / rel) for rel in changed_files if (work / rel).is_file()]
    old_cwd = os.getcwd()
    old_argv = sys.argv[:]
    try:
        os.chdir(work)
        sys.argv = [
            "coverup",
            "--package-dir", str(pkg_dir),
            "--tests-dir", str(work_tests),
            "--model", model,
            "--model-temperature", str(temperature),
            "--max-attempts", str(max_attempts),
            "--max-concurrency", str(max_concurrency),
            "--pytest-args", "-o addopts=",
            "--no-checkpoint",
            "--log-file", str(tmp_log),
            *target_paths,
        ]
        coverup.main()
        tracker["status"] = "ok"
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 0
        tracker["status"] = "ok" if code == 0 else f"exit_{code}"
    except Exception as exc:
        tracker["status"] = f"error: {type(exc).__name__}: {exc}"
    finally:
        os.chdir(old_cwd)
        sys.argv = old_argv
        if conftest_path.exists():
            conftest_path.unlink()
        if tmp_log.is_file():
            try:
                shutil.copy2(tmp_log, out_log_path)
            except OSError:
                pass
        for tf in sorted(work_tests.glob("test_*.py")):
            try:
                shutil.copy2(tf, gen_dir / tf.name)
            except OSError:
                pass

    tracker["test_files_generated"] = len(list(gen_dir.glob("test_*.py")))

tracker["elapsed_s"] = round(time.perf_counter() - t0, 3)
usage_path.write_text(json.dumps(tracker, indent=2) + "\n", encoding="utf-8")
"""


def run_coverup_on_bug(
    bug: BugEntry,
    fixed_dir: Path,
    buggy_dir: Path,
    venv_python: Path,
    target_symbols: Sequence[Symbol],
    *,
    out_dir: Path,
    image: str,
    max_budget_per_bug: float,
    container_timeout_s: float = 900.0,
    coverup_concurrency: int = 4,
    coverup_local_python: Path | None = None,
) -> dict[str, Any]:
    """Run ``CoverUp`` (``deepseek-v4-pro``) on ``changed_files`` of ``fixed/`` and verify."""
    t0 = time.perf_counter()
    gen_dir = out_dir / "generated_tests"
    if gen_dir.exists():
        shutil.rmtree(gen_dir, ignore_errors=True)
    gen_dir.mkdir(parents=True, exist_ok=True)
    # Ensure container UID mounts can write generated artifacts cleanly.
    import contextlib

    for _dir in (out_dir, gen_dir):
        with contextlib.suppress(OSError):
            os.chmod(_dir, 0o777)

    api_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("PMR_LLM_API_KEY") or ""
    if not api_key:
        raise RuntimeError("Neither ANTHROPIC_API_KEY nor PMR_LLM_API_KEY is set for CoverUp.")
    api_base = os.environ.get("ANTHROPIC_API_BASE", "https://1gw.gwai.cloud")
    model = os.environ.get("COVERUP_MODEL", "anthropic/deepseek-v4-pro")

    notes_parts: list[str] = [
        f"timeout={container_timeout_s:.0f}s",
        f"concurrency={coverup_concurrency}",
    ]
    run_env: dict[str, str] | None = None
    if coverup_local_python is not None:
        notes_parts.append("coverup_local_py311")
        if bug.python_version != "3.11":
            notes_parts.append(
                f"coverup_ran_in_local_py311_venv (bug_env=py{bug.python_version}; "
                "tests_verified_in_bug_venv)"
            )
        cmd = [str(coverup_local_python), "-"]
        run_env = {
            **os.environ,
            "ANTHROPIC_API_KEY": api_key,
            "ANTHROPIC_API_BASE": api_base,
            "FIXED_DIR": str(fixed_dir.resolve()),
            "OUT_DIR": str(out_dir.resolve()),
            "CHANGED_FILES": ";".join(bug.changed_files),
            "MODEL": model,
            "TEMPERATURE": "0",
            "MAX_ATTEMPTS": "3",
            "MAX_CONCURRENCY": str(coverup_concurrency),
            "MAX_BUDGET_USD": f"{max_budget_per_bug:.4f}",
            "INPUT_PRICE_PER_M": "0.27",
            "OUTPUT_PRICE_PER_M": "1.10",
            "HOST_MODE": "local_venv",
            "PYTHONUNBUFFERED": "1",
        }
    else:
        if bug.python_version != "3.11":
            notes_parts.append(
                f"coverup_ran_in_py311_container (bug_env=py{bug.python_version}; "
                "tests_verified_in_bug_venv)"
            )
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "-u",
            f"{os.getuid()}:{os.getgid()}",
            "-e",
            "HOME=/tmp",
            "-e",
            f"ANTHROPIC_API_KEY={api_key}",
            "-e",
            f"ANTHROPIC_API_BASE={api_base}",
            "-e",
            "FIXED_DIR=/work/fixed",
            "-e",
            "OUT_DIR=/out",
            "-e",
            f"CHANGED_FILES={';'.join(bug.changed_files)}",
            "-e",
            f"MODEL={model}",
            "-e",
            "TEMPERATURE=0",
            "-e",
            "MAX_ATTEMPTS=3",
            "-e",
            f"MAX_CONCURRENCY={coverup_concurrency}",
            "-e",
            f"MAX_BUDGET_USD={max_budget_per_bug:.4f}",
            "-e",
            "INPUT_PRICE_PER_M=0.27",
            "-e",
            "OUTPUT_PRICE_PER_M=1.10",
            "-e",
            "HOST_MODE=docker",
            "-v",
            f"{fixed_dir.resolve()}:/work/fixed:ro",
            "-v",
            f"{out_dir.resolve()}:/out",
            image,
            "python",
            "-",
        ]

    timed_out = False
    try:
        proc = subprocess.run(
            cmd,
            input=_coverup_container_script(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=container_timeout_s,
            env=run_env,
            check=False,
        )
        (out_dir / "coverup_stdout.log").write_text(proc.stdout, encoding="utf-8")
        if proc.returncode != 0:
            notes_parts.append(f"container_rc={proc.returncode}")
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        partial = _decode_output(exc.stdout)
        (out_dir / "coverup_stdout.log").write_text(partial, encoding="utf-8")
        notes_parts.append(f"container_timeout={container_timeout_s:.0f}s")

    usage_path = out_dir / "coverup_usage.json"
    usage: dict[str, Any] = {}
    if usage_path.is_file():
        try:
            usage = json.loads(usage_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            usage = {}

    status = str(usage.get("status", "timeout" if timed_out else "unknown"))
    if status != "ok":
        notes_parts.append(f"coverup_status={status}")

    conftest_leftover = gen_dir / "conftest.py"
    if conftest_leftover.exists():
        conftest_leftover.unlink()

    generated_files = sorted(gen_dir.glob("test_*.py"))
    fixed_passed, buggy_failed, detected, passing_nodes, failing_nodes = evaluate_regression_tests(
        venv_python, fixed_dir, buggy_dir, generated_files
    )

    elapsed_s = round(time.perf_counter() - t0, 3)
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "project": bug.project,
        "bug_id": bug.bug_id,
        "method": "coverup",
        "python_version": bug.python_version,
        "changed_files": list(bug.changed_files),
        "target_symbols": [f"{s.module}.{s.qualname}" for s in target_symbols],
        "fixed_tests_passed": fixed_passed,
        "buggy_tests_failed": buggy_failed,
        "detected": detected,
        "slm_calls": 0,
        "llm_calls": int(usage.get("n_calls", 0)),
        "escalations": 0,
        "eq_filtered": 0,
        "cost_usd": round(float(usage.get("cost_usd", 0.0)), 6),
        "elapsed_s": elapsed_s,
        "generated_test_files": [p.name for p in generated_files],
        "passing_nodes_on_fixed": [n.partition("::")[2] for n in passing_nodes],
        "failing_nodes_on_buggy": [n.partition("::")[2] for n in failing_nodes],
        "notes": "; ".join(notes_parts),
    }


def _is_valid_result(path: Path) -> bool:
    """Return True if ``result.json`` exists and contains the required fields."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not (isinstance(data, dict) and {"project", "bug_id", "method", "detected"}.issubset(data)):
        return False
    notes = str(data.get("notes", ""))
    return "model_error(" not in notes


def rebuild_summary_csv(
    output_root: Path,
    summary_csv: Path,
    bugs: Sequence[BugEntry],
    methods: Sequence[str],
) -> float:
    """Scan all saved ``result.json`` checkpoints, write ``rq1_bugs.csv``, return total USD."""
    rows: list[dict[str, Any]] = []
    total_cost = 0.0
    for method in methods:
        for bug in bugs:
            res_path = output_root / method / bug.slug / "result.json"
            if not _is_valid_result(res_path):
                continue
            data = json.loads(res_path.read_text(encoding="utf-8"))
            cost = float(data.get("cost_usd", 0.0))
            total_cost += cost
            syms = data.get("target_symbols", [])
            rows.append(
                {
                    "project": data["project"],
                    "bug_id": data["bug_id"],
                    "method": data["method"],
                    "target_symbols": ";".join(syms) if isinstance(syms, list) else str(syms),
                    "fixed_tests_passed": int(data.get("fixed_tests_passed", 0)),
                    "buggy_tests_failed": int(data.get("buggy_tests_failed", 0)),
                    "detected": bool(data.get("detected", False)),
                    "slm_calls": int(data.get("slm_calls", 0)),
                    "llm_calls": int(data.get("llm_calls", 0)),
                    "escalations": int(data.get("escalations", 0)),
                    "eq_filtered": int(data.get("eq_filtered", 0)),
                    "cost_usd": f"{cost:.6f}",
                    "elapsed_s": f"{float(data.get('elapsed_s', 0.0)):.3f}",
                    "notes": str(data.get("notes", "")),
                }
            )

    summary_csv.parent.mkdir(parents=True, exist_ok=True)
    with summary_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=SUMMARY_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return round(total_cost, 6)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="P4.2 RQ1 Real-Bug Detection runner on BugsInPy (PyMutRoute-full vs CoverUp)."
    )
    parser.add_argument(
        "--bugs",
        nargs="+",
        default=None,
        help="Subset of bugs as <project>:<bug_id> (default: all 26 in selected_bugs.csv).",
    )
    parser.add_argument(
        "--methods",
        nargs="+",
        choices=VALID_METHODS,
        default=list(VALID_METHODS),
        help="Methods to execute (default: full coverup).",
    )
    parser.add_argument(
        "--max-budget-per-bug",
        type=float,
        default=0.05,
        help="Hard per-bug per-method API budget cap in USD (default: 0.05).",
    )
    parser.add_argument(
        "--total-budget-cap",
        type=float,
        default=2.00,
        help="Hard total API budget cap in USD across the run (default: 2.00).",
    )
    parser.add_argument(
        "--max-consecutive-slm-errors",
        type=int,
        default=3,
        help="Circuit-breaker threshold for consecutive SLM transport errors (default: 3).",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip (method, project, bug_id) pairs that already have a valid result.json.",
    )
    parser.add_argument(
        "--re-eval",
        action="store_true",
        help="Re-evaluate existing generated_tests/ on fixed/ and buggy/ without calling models.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only checkout bugs and print extracted modified symbols without calling models.",
    )
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--summary-csv", type=Path, default=DEFAULT_SUMMARY_CSV)
    parser.add_argument("--image", type=str, default=DEFAULT_IMAGE)
    parser.add_argument(
        "--coverup-timeout",
        type=float,
        default=900.0,
        help="Per-bug wall-clock timeout in seconds for CoverUp (default: 900.0).",
    )
    parser.add_argument(
        "--coverup-concurrency",
        type=int,
        default=4,
        help="CoverUp --max-concurrency setting for BugsInPy (default: 4).",
    )
    parser.add_argument(
        "--coverup-local-python",
        type=Path,
        default=None,
        help=(
            "Optional Python executable in an isolated local venv with coverup==0.6.3 installed "
            "(runs CoverUp natively without Docker, e.g., on Google Colab L4)."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    _load_dotenv_safe(REPO_ROOT / ".env")
    args = parse_args(argv)

    all_bugs = _load_bugs(args.csv)
    if args.bugs:
        wanted = set(args.bugs)
        bugs = [b for b in all_bugs if b.key in wanted]
        missing = wanted - {b.key for b in bugs}
        if missing:
            print(f"ERROR: Unknown bug selector(s): {sorted(missing)}", file=sys.stderr)
            return 2
    else:
        bugs = all_bugs

    if args.dry_run:
        slicer_cfg = load_config(args.config).slicing
        for bug in bugs:
            with tempfile.TemporaryDirectory(prefix=f"p42_dry_{bug.slug}_") as tmp:
                fixed_dir, buggy_dir, venv_py = checkout_bug_pair(bug, Path(tmp))
                slicer = build_slicer(fixed_dir, slicer_cfg)
                discovered = slicer.discover_symbols(fixed_dir)
                syms = extract_modified_symbols(buggy_dir, fixed_dir, bug.changed_files, discovered)
                sym_str = ", ".join(f"{s.module}.{s.qualname}" for s in syms) or "<NONE>"
                print(
                    f"[DRY] {bug.key:14s} py{bug.python_version} "
                    f"mutmut={_has_mutmut(str(venv_py))} "
                    f"rootdir={_supports_pytest_rootdir(str(venv_py))} "
                    f"symbols({len(syms)}): {sym_str}",
                    flush=True,
                )
        return 0

    cumulative_cost = rebuild_summary_csv(
        args.output_root, args.summary_csv, all_bugs, VALID_METHODS
    )
    print(
        f"[p4.2] Starting run: {len(bugs)} bugs x methods={args.methods} "
        f"(cap/bug=${args.max_budget_per_bug:.2f}, total_cap=${args.total_budget_cap:.2f}, "
        f"already_spent=${cumulative_cost:.4f})",
        flush=True,
    )

    slicer_cfg = load_config(args.config).slicing

    try:
        for method in args.methods:
            for idx, bug in enumerate(bugs, start=1):
                out_dir = args.output_root / method / bug.slug
                res_path = out_dir / "result.json"
                if args.re_eval:
                    if not _is_valid_result(res_path):
                        continue
                    prev = json.loads(res_path.read_text(encoding="utf-8"))
                    gen_files = sorted((out_dir / "generated_tests").glob("test_*.py"))
                    with tempfile.TemporaryDirectory(prefix=f"p42_reeval_{bug.slug}_") as tmp:
                        fixed_dir, buggy_dir, venv_py = checkout_bug_pair(bug, Path(tmp))
                        fp, bf, det, pnodes, fnodes = evaluate_regression_tests(
                            venv_py, fixed_dir, buggy_dir, gen_files
                        )
                    prev["fixed_tests_passed"] = fp
                    prev["buggy_tests_failed"] = bf
                    prev["detected"] = det
                    prev["passing_nodes_on_fixed"] = [n.partition("::")[2] for n in pnodes]
                    prev["failing_nodes_on_buggy"] = [n.partition("::")[2] for n in fnodes]
                    res_path.write_text(
                        json.dumps(prev, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8",
                    )
                    cumulative_cost = rebuild_summary_csv(
                        args.output_root, args.summary_csv, all_bugs, VALID_METHODS
                    )
                    status_tag = "DETECTED" if det else "MISSED  "
                    print(
                        f"[reeval  {idx:2d}/{len(bugs)}] {bug.key:14s} {status_tag} "
                        f"fixed_pass={fp:2d} buggy_fail={bf:2d}",
                        flush=True,
                    )
                    continue

                if args.resume and _is_valid_result(res_path):
                    prev = json.loads(res_path.read_text(encoding="utf-8"))
                    print(
                        f"[{method:7s} {idx:2d}/{len(bugs)}] {bug.key:14s} SKIP (cached, "
                        f"detected={prev.get('detected')}, cost=${prev.get('cost_usd', 0):.4f})",
                        flush=True,
                    )
                    continue

                if cumulative_cost >= args.total_budget_cap:
                    raise TotalBudgetExhaustedError(
                        f"Total budget cap reached (${cumulative_cost:.4f} >= "
                        f"${args.total_budget_cap:.4f})"
                    )

                out_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix=f"p42_{method}_{bug.slug}_") as tmp:
                    fixed_dir, buggy_dir, venv_py = checkout_bug_pair(bug, Path(tmp))
                    slicer = build_slicer(fixed_dir, slicer_cfg)
                    discovered = slicer.discover_symbols(fixed_dir)
                    target_symbols = extract_modified_symbols(
                        buggy_dir, fixed_dir, bug.changed_files, discovered
                    )

                    if method == "full":
                        result = run_pymutroute_on_bug(
                            bug,
                            fixed_dir,
                            buggy_dir,
                            venv_py,
                            target_symbols,
                            out_dir=out_dir,
                            config_path=args.config,
                            max_budget_per_bug=args.max_budget_per_bug,
                            max_consecutive_slm_errors=args.max_consecutive_slm_errors,
                        )
                    else:
                        result = run_coverup_on_bug(
                            bug,
                            fixed_dir,
                            buggy_dir,
                            venv_py,
                            target_symbols,
                            out_dir=out_dir,
                            image=args.image,
                            max_budget_per_bug=args.max_budget_per_bug,
                            container_timeout_s=args.coverup_timeout,
                            coverup_concurrency=args.coverup_concurrency,
                            coverup_local_python=args.coverup_local_python,
                        )

                res_path.write_text(
                    json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                cumulative_cost = rebuild_summary_csv(
                    args.output_root, args.summary_csv, all_bugs, VALID_METHODS
                )
                status_tag = "DETECTED" if result["detected"] else "MISSED  "
                print(
                    f"[{method:7s} {idx:2d}/{len(bugs)}] {bug.key:14s} {status_tag} "
                    f"fixed_pass={result['fixed_tests_passed']:2d} "
                    f"buggy_fail={result['buggy_tests_failed']:2d} "
                    f"slm={result['slm_calls']:2d} llm={result['llm_calls']:2d} "
                    f"esc={result['escalations']:2d} eq={result['eq_filtered']:2d} "
                    f"cost=${result['cost_usd']:.4f} (cum=${cumulative_cost:.4f}) "
                    f"t={result['elapsed_s']:.1f}s",
                    flush=True,
                )
    except SLMTunnelDownError as exc:
        rebuild_summary_csv(args.output_root, args.summary_csv, all_bugs, VALID_METHODS)
        print(f"[p4.2] CIRCUIT BREAKER TRIPPED: {exc}", file=sys.stderr, flush=True)
        return 3
    except TotalBudgetExhaustedError as exc:
        rebuild_summary_csv(args.output_root, args.summary_csv, all_bugs, VALID_METHODS)
        print(f"[p4.2] BUDGET CAP REACHED: {exc}", file=sys.stderr, flush=True)
        return 4
    except LLMQuotaOrRateLimitError as exc:
        rebuild_summary_csv(args.output_root, args.summary_csv, all_bugs, VALID_METHODS)
        print(f"[p4.2] QUOTA/RATE-LIMIT TRIPPED: {exc}", file=sys.stderr, flush=True)
        return 5

    final_cost = rebuild_summary_csv(args.output_root, args.summary_csv, all_bugs, VALID_METHODS)
    print(
        f"[p4.2] Completed. Summary saved to {args.summary_csv} (total_cost=${final_cost:.4f})",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
