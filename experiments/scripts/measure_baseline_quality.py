#!/usr/bin/env python3
"""Measure test quality (pass rate, line/branch coverage, mutmut mutation score).

Supports:
- P1.4 pilot calibration: built-in smoke tests on `slugify`, `blackjack`, `fuzzywuzzy`,
  comparing `mutate_only_covered_lines = false` vs `true` in `mutmut==3.8.1`.
- P1.5+ baseline evaluation: evaluates external test suites (e.g., Pynguin) located
  under `--tests-root/<project>/`, computing raw pass rate, line/branch coverage
  via `pytest-cov`, and mutation score via `mutmut` (running only passing tests
  during mutation testing to prevent false kills).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

SMOKE_TESTS: dict[str, str] = {
    "slugify": """\
from slugify import slugify, smart_truncate


def test_slugify_basic():
    assert slugify("Hello World!") == "hello-world"
    assert slugify("Café & Crème", lowercase=True) == "cafe-creme"
    assert slugify("a_b_c", separator="_") == "a_b_c"
    assert slugify("hello world", stopwords=["world"]) == "hello"


def test_smart_truncate():
    res = smart_truncate("hello world test", max_length=10, word_boundary=True, save_order=True)
    assert res == "hello"
    assert smart_truncate("short", max_length=20) == "short"
""",
    "blackjack": """\
from blackjack.game import BlackjackGame
from blackjack.base import Card


def test_blackjack_game_flow():
    game = BlackjackGame(allow_step_back=False)
    game.configure({"game_num_players": 2, "game_num_decks": 1})
    state, player_id = game.init_game()
    assert player_id == 0
    assert "player0 hand" in state
    state, next_pid = game.step("stand")
    assert next_pid in (0, 1)
    assert game.get_num_actions() == 2


def test_card_repr():
    c = Card("S", "A")
    assert c.get_index() == "SA"
""",
    "fuzzywuzzy": """\
from fuzzywuzzy import fuzz
from fuzzywuzzy import process
from fuzzywuzzy import utils


def test_fuzz_ratios():
    assert fuzz.ratio("hello world", "hello world") == 100
    assert fuzz.partial_ratio("hello", "hello world") == 100
    assert fuzz.token_sort_ratio("world hello", "hello world") == 100
    assert fuzz.token_set_ratio("fuzzy was a bear", "fuzzy fuzzy was a bear") == 100
    assert fuzz.WRatio("hello world", "hello world!") >= 90


def test_process_and_utils():
    assert "hello" in utils.full_process("Hello, World!")
    best = process.extractOne("cowboys", ["Atlanta Falcons", "Dallas Cowboys", "New York Jets"])
    assert best is not None and best[0] == "Dallas Cowboys"
""",
}


def _detect_qualified_package_imports(tests_dir: Path, project: str, proj_dir: Path) -> bool:
    """Return True if tests import ``<project>.<child>`` for a known module/subpackage."""
    children = {p.stem for p in proj_dir.glob("*.py") if p.name != "__init__.py"} | {
        p.name for p in proj_dir.iterdir() if p.is_dir() and (p / "__init__.py").is_file()
    }
    if not children:
        return False
    pattern = re.compile(
        rf"(?m)^\s*(?:from\s+{re.escape(project)}\.(\w+)|import\s+{re.escape(project)}\.(\w+))"
    )
    for tf in tests_dir.glob("test_*.py"):
        text = tf.read_text(encoding="utf-8", errors="replace")
        for m in pattern.finditer(text):
            child = m.group(1) or m.group(2)
            if child in children:
                return True
    return False


def _build_env(
    workdir: Path,
    project: str,
    for_mutmut: bool = False,
    include_proj_dir: bool = True,
) -> dict[str, str]:
    env = os.environ.copy()
    if for_mutmut:
        # Let mutmut control sys.path via cwd=mutants/ and tests/conftest.py
        env.pop("PYTHONPATH", None)
        return env
    proj_dir = workdir / project
    pythonpath_parts = [str(workdir), str(proj_dir)] if include_proj_dir else [str(workdir)]
    if env.get("PYTHONPATH"):
        pythonpath_parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
    return env


def _parse_pytest_summary(output: str) -> dict[str, int]:
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0, "xfailed": 0, "xpassed": 0}
    patterns = {
        "passed": r"(\d+)\s+passed",
        "failed": r"(\d+)\s+failed",
        "errors": r"(\d+)\s+errors?",
        "skipped": r"(\d+)\s+skipped",
        "xfailed": r"(\d+)\s+xfailed",
        "xpassed": r"(\d+)\s+xpassed",
    }
    # Use the final summary line(s)
    tail = "\n".join(output.splitlines()[-15:])
    for key, pat in patterns.items():
        m = re.search(pat, tail)
        if m:
            counts[key] = int(m.group(1))
    return counts


def _collect_passing_nodeids(
    workdir: Path, project: str, env: dict[str, str], timeout_s: int
) -> list[str]:
    """Run pytest with verbose output and extract passing test nodeids."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-v",
        "--tb=no",
        f"--timeout={timeout_s}",
        "tests",
    ]
    proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True)
    passing: list[str] = []
    for line in proc.stdout.splitlines():
        m = re.match(r"^(tests/\S+)\s+PASSED\b", line.strip())
        if m:
            nodeid = m.group(1)
            # Pytest 8 rejects explicit CLI nodeids with empty parametrize IDs ("[]")
            # with usage exit code 4, causing mutmut BadTestExecutionCommandsException.
            if nodeid.endswith("[]"):
                continue
            passing.append(nodeid)
    return passing


def _collect_failing_nodeids(
    workdir: Path, project: str, env: dict[str, str], timeout_s: int
) -> list[str]:
    """Run pytest and extract failing/errored test nodeids to deselect under mutmut."""
    _ = project
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=no",
        "--no-header",
        "-r",
        "fE",
        f"--timeout={timeout_s}",
        "tests",
    ]
    proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True)
    return _extract_failed_nodeids(proc.stdout + "\n" + proc.stderr)


def _run_pytest_cov(
    workdir: Path, project: str, env: dict[str, str], timeout_s: int
) -> dict[str, Any]:
    cov_json = workdir / "coverage.json"
    if cov_json.exists():
        cov_json.unlink()

    t0 = time.perf_counter()
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        f"--timeout={timeout_s}",
        f"--cov={project}",
        "--cov-branch",
        f"--cov-report=json:{cov_json}",
        "tests",
    ]
    proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True)
    elapsed = time.perf_counter() - t0

    counts = _parse_pytest_summary(proc.stdout + "\n" + proc.stderr)
    # Count total executed tests (including collection errors as 1 each if no tests ran)
    total_tests = (
        counts["passed"]
        + counts["failed"]
        + counts["errors"]
        + counts["skipped"]
        + counts["xfailed"]
        + counts["xpassed"]
    )
    pass_rate = (counts["passed"] / total_tests) if total_tests > 0 else 0.0

    line_cov = 0.0
    branch_cov = 0.0
    num_statements = 0
    covered_lines = 0
    num_branches = 0
    covered_branches = 0

    if cov_json.exists():
        data = json.loads(cov_json.read_text(encoding="utf-8"))
        totals = data.get("totals", {})
        num_statements = int(totals.get("num_statements", 0))
        covered_lines = int(totals.get("covered_lines", 0))
        num_branches = int(totals.get("num_branches", 0))
        covered_branches = int(totals.get("covered_branches", 0))
        line_cov = (100.0 * covered_lines / num_statements) if num_statements > 0 else 0.0
        branch_cov = (100.0 * covered_branches / num_branches) if num_branches > 0 else 0.0

    return {
        "returncode": proc.returncode,
        "elapsed_s": round(elapsed, 3),
        "tests_total": total_tests,
        "tests_passed": counts["passed"],
        "tests_failed": counts["failed"],
        "tests_errors": counts["errors"],
        "tests_skipped": counts["skipped"],
        "pass_rate_pct": round(100.0 * pass_rate, 2),
        "num_statements": num_statements,
        "covered_lines": covered_lines,
        "line_coverage_pct": round(line_cov, 2),
        "num_branches": num_branches,
        "covered_branches": covered_branches,
        "branch_coverage_pct": round(branch_cov, 2),
        "stdout_tail": "\n".join(proc.stdout.splitlines()[-10:]),
        "stderr_tail": "\n".join(proc.stderr.splitlines()[-10:]),
    }


def _extract_failed_nodeids(output: str) -> list[str]:
    """Extract deduplicated pytest nodeids from ``FAILED``/``ERROR`` summary lines."""
    nodeids: list[str] = []
    seen: set[str] = set()
    for line in output.splitlines():
        m = re.match(r"^\s*(?:FAILED|ERROR)\s+(\S+?)(?:\s+-\s+.*|\s*)$", line)
        if not m:
            continue
        nodeid = m.group(1).strip()
        if ("::" not in nodeid and ".py" not in nodeid) or nodeid in seen:
            continue
        seen.add(nodeid)
        nodeids.append(nodeid)
    return nodeids


def _probe_trampoline_incompatible_tests(
    workdir: Path,
    env: dict[str, str],
    test_selection: list[str],
    deselected: list[str],
    timeout_s: int = 60,
    mutant_under_test: str | None = "stats",
) -> list[str]:
    """Probe ``workdir/mutants`` in stats or clean mode to find all failing tests in one pass."""
    mutants_dir = workdir / "mutants"
    if not mutants_dir.is_dir():
        return []
    probe_env = dict(env)
    workdir_str = str(workdir.resolve())
    existing_pp = [
        p
        for p in probe_env.get("PYTHONPATH", "").split(os.pathsep)
        if p and str(Path(p).resolve()) != workdir_str
    ]
    probe_env["PYTHONPATH"] = os.pathsep.join([str(mutants_dir.resolve()), *existing_pp])
    if mutant_under_test:
        probe_env["MUTANT_UNDER_TEST"] = mutant_under_test
    else:
        probe_env.pop("MUTANT_UNDER_TEST", None)
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=no",
        "--no-header",
        "-r",
        "fE",
        *[f"--deselect={n}" for n in deselected],
        *test_selection,
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=mutants_dir,
            env=probe_env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return []
    return _extract_failed_nodeids(proc.stdout + "\n" + proc.stderr)


def _run_mutmut(
    workdir: Path,
    project: str,
    env: dict[str, str],
    mutate_only_covered: bool,
    test_selection: list[str],
    max_children: int,
    mutmut_timeout_s: int,
    initial_deselected: list[str] | None = None,
) -> dict[str, Any]:
    mutants_dir = workdir / "mutants"
    if mutants_dir.exists():
        shutil.rmtree(mutants_dir)

    if not test_selection:
        return {
            "mutate_only_covered_lines": mutate_only_covered,
            "elapsed_s": 0.0,
            "returncode": -1,
            "timed_out": False,
            "total_mutants": 0,
            "checked_mutants": 0,
            "killed": 0,
            "survived": 0,
            "timeout": 0,
            "suspicious": 0,
            "not_checked": 0,
            "other_statuses": {},
            "mutation_score_pct": 0.0,
            "mutation_score_checked_pct": 0.0,
            "trampoline_deselected_tests": [],
            "note": "No passing tests available for mutation testing",
        }

    sel_toml = ", ".join(json.dumps(s) for s in test_selection)
    base_deselected = list(initial_deselected or [])
    trampoline_deselected: list[str] = []
    max_attempts = 8
    total_elapsed = 0.0

    rc = -1
    timed_out = False
    stdout_tail = ""
    stderr_tail = ""
    total = 0
    checked = 0
    killed = 0
    survived = 0
    timeout_cnt = 0
    suspicious = 0
    not_checked = 0
    other: dict[str, int] = {}

    for attempt in range(1, max_attempts + 1):
        all_deselected = [*base_deselected, *trampoline_deselected]
        extra_args_line = ""
        if all_deselected:
            deselect_toml = ", ".join(
                json.dumps(f"--deselect={nodeid}") for nodeid in all_deselected
            )
            extra_args_line = f"pytest_add_cli_args = [{deselect_toml}]\n"
        pyproject = (
            "[tool.mutmut]\n"
            f'source_paths = ["{project}"]\n'
            f"mutate_only_covered_lines = {'true' if mutate_only_covered else 'false'}\n"
            f"pytest_add_cli_args_test_selection = [{sel_toml}]\n"
            f"{extra_args_line}"
        )
        (workdir / "pyproject.toml").write_text(pyproject, encoding="utf-8")

        t0 = time.perf_counter()
        timed_out = False
        full_stdout = ""
        full_stderr = ""
        try:
            proc = subprocess.run(
                ["mutmut", "run", "--max-children", str(max_children)],
                cwd=workdir,
                env=env,
                capture_output=True,
                text=True,
                timeout=mutmut_timeout_s,
            )
            rc = proc.returncode
            full_stdout = proc.stdout or ""
            full_stderr = proc.stderr or ""
            stdout_tail = "\n".join(full_stdout.splitlines()[-10:])
            stderr_tail = "\n".join(full_stderr.splitlines()[-10:])
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            rc = 124
            full_stdout = (
                exc.stdout.decode(errors="ignore")
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or "")
            )
            full_stderr = f"mutmut run timed out after {mutmut_timeout_s}s"
            stdout_tail = full_stdout[-500:]
            stderr_tail = full_stderr
        total_elapsed += time.perf_counter() - t0

        res_proc = subprocess.run(
            ["mutmut", "results", "--all", "true"],
            cwd=workdir,
            env=env,
            capture_output=True,
            text=True,
        )
        status_counts: Counter[str] = Counter()
        for line in res_proc.stdout.splitlines():
            m = re.match(r"^\s*\S+:\s+([a-zA-Z0-9_ -]+?)\s*$", line)
            if m:
                status_counts[m.group(1).strip().lower()] += 1

        total = sum(status_counts.values())
        killed = status_counts.get("killed", 0)
        survived = status_counts.get("survived", 0)
        timeout_cnt = status_counts.get("timeout", 0)
        suspicious = status_counts.get("suspicious", 0)
        not_checked = status_counts.get("not checked", 0) + status_counts.get("not_checked", 0)
        known = {"killed", "survived", "timeout", "suspicious", "not checked", "not_checked"}
        other = {k: v for k, v in status_counts.items() if k not in known}
        checked = total - not_checked

        combined_output = f"{full_stdout}\n{full_stderr}"
        low_output = combined_output.lower()
        if (
            not timed_out
            and rc != 0
            and total > 0
            and checked == 0
            and any(
                marker in low_output
                for marker in ("failed to collect stats", "failed to run clean test")
            )
            and attempt < max_attempts
        ):
            probe_mode = "stats" if "failed to collect stats" in low_output else None
            candidates = _extract_failed_nodeids(combined_output)
            for nodeid in _probe_trampoline_incompatible_tests(
                workdir,
                env,
                test_selection,
                all_deselected,
                mutant_under_test=probe_mode,
            ):
                if nodeid not in candidates:
                    candidates.append(nodeid)
            new_bad = [n for n in candidates if n not in all_deselected]
            if not new_bad or len(trampoline_deselected) + len(new_bad) > 10:
                break
            trampoline_deselected.extend(new_bad)
            print(
                "[measure][mutmut] Deselecting trampoline-incompatible test(s): "
                + ", ".join(new_bad),
                flush=True,
            )
            if mutants_dir.exists():
                shutil.rmtree(mutants_dir)
            continue
        break

    # Standard mutation score over all generated mutants (killed / total)
    # Also compute checked-only mutation score (killed / (killed + survived + timeout + suspicious))
    mut_score = (100.0 * killed / total) if total > 0 else 0.0
    checked_score = (100.0 * killed / checked) if checked > 0 else 0.0

    return {
        "mutate_only_covered_lines": mutate_only_covered,
        "elapsed_s": round(total_elapsed, 3),
        "returncode": rc,
        "timed_out": timed_out,
        "total_mutants": total,
        "checked_mutants": checked,
        "killed": killed,
        "survived": survived,
        "timeout": timeout_cnt,
        "suspicious": suspicious,
        "not_checked": not_checked,
        "other_statuses": other,
        "mutation_score_pct": round(mut_score, 2),
        "mutation_score_checked_pct": round(checked_score, 2),
        "trampoline_deselected_tests": list(trampoline_deselected),
        "stdout_tail": stdout_tail,
        "stderr_tail": stderr_tail,
    }


def evaluate_project(
    project: str,
    dataset_dir: Path,
    tests_root: Path | None,
    compare_covered_only: bool,
    mutate_only_covered: bool,
    max_children: int,
    pytest_timeout_s: int,
    mutmut_timeout_s: int,
) -> dict[str, Any]:
    src_dir = dataset_dir / project
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Project directory not found: {src_dir}")

    with tempfile.TemporaryDirectory(prefix=f"pmr_{project}_") as tmp:
        workdir = Path(tmp)
        proj_dir = workdir / project
        shutil.copytree(src_dir, proj_dir)
        tests_dir = workdir / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)

        test_source = "built-in-smoke"
        if tests_root is not None:
            proj_tests = tests_root / project
            test_source = str(proj_tests)
            if proj_tests.is_dir():
                for tf in sorted(proj_tests.glob("test_*.py")):
                    shutil.copy2(tf, tests_dir / tf.name)
        else:
            if project not in SMOKE_TESTS:
                raise ValueError(f"No built-in smoke test for project {project!r}")
            (tests_dir / f"test_smoke_{project}.py").write_text(
                SMOKE_TESTS[project], encoding="utf-8"
            )

        self_shadowing = not (proj_dir / "__init__.py").is_file() and (
            (proj_dir / f"{project}.py").is_file() or (proj_dir / project / "__init__.py").is_file()
        )
        uses_qualified = _detect_qualified_package_imports(tests_dir, project, proj_dir)
        avoid_sub_path = self_shadowing and uses_qualified

        if avoid_sub_path:
            (tests_dir / "conftest.py").write_text(
                "import pathlib, sys\n"
                "_cwd = pathlib.Path.cwd()\n"
                "if str(_cwd) not in sys.path:\n"
                "    sys.path.insert(0, str(_cwd))\n",
                encoding="utf-8",
            )
            if not (proj_dir / project / "__init__.py").is_file():
                (proj_dir / "__init__.py").write_text(
                    "import pathlib as _pmr_pathlib, sys as _pmr_sys\n"
                    "_pmr_pkg_dir = str(_pmr_pathlib.Path(__file__).resolve().parent)\n"
                    "if _pmr_pkg_dir not in _pmr_sys.path:\n"
                    "    _pmr_sys.path.append(_pmr_pkg_dir)\n",
                    encoding="utf-8",
                )
        else:
            (tests_dir / "conftest.py").write_text(
                "import pathlib, sys\n"
                "_cwd = pathlib.Path.cwd()\n"
                "if str(_cwd) not in sys.path:\n"
                "    sys.path.insert(0, str(_cwd))\n"
                f"_sub = _cwd / {project!r}\n"
                "if _sub.is_dir() and str(_sub) not in sys.path:\n"
                "    sys.path.append(str(_sub))\n",
                encoding="utf-8",
            )

        test_files = sorted(f.name for f in tests_dir.glob("test_*.py"))
        env = _build_env(workdir, project, include_proj_dir=not avoid_sub_path)
        cov_res = _run_pytest_cov(workdir, project, env, pytest_timeout_s)

        # Determine clean passing test selection for mutmut
        initial_deselected: list[str] = []
        if cov_res["tests_passed"] == 0:
            test_selection: list[str] = []
        elif cov_res["tests_failed"] == 0 and cov_res["tests_errors"] == 0:
            test_selection = ["tests"]
        elif cov_res["tests_errors"] == 0:
            failing_nodeids = _collect_failing_nodeids(workdir, project, env, pytest_timeout_s)
            if failing_nodeids:
                test_selection = ["tests"]
                initial_deselected = failing_nodeids
            else:
                test_selection = _collect_passing_nodeids(workdir, project, env, pytest_timeout_s)
        else:
            test_selection = _collect_passing_nodeids(workdir, project, env, pytest_timeout_s)

        result: dict[str, Any] = {
            "project": project,
            "test_source": test_source,
            "test_files": test_files,
            "pytest_cov": cov_res,
            "mutmut_test_selection_count": len(test_selection),
        }

        mutmut_env = _build_env(workdir, project, for_mutmut=True)
        if compare_covered_only:
            result["mutmut_all_lines"] = _run_mutmut(
                workdir,
                project,
                mutmut_env,
                False,
                test_selection,
                max_children,
                mutmut_timeout_s,
                initial_deselected=initial_deselected,
            )
            result["mutmut_covered_only"] = _run_mutmut(
                workdir,
                project,
                mutmut_env,
                True,
                test_selection,
                max_children,
                mutmut_timeout_s,
                initial_deselected=initial_deselected,
            )
        else:
            result["mutmut"] = _run_mutmut(
                workdir,
                project,
                mutmut_env,
                mutate_only_covered,
                test_selection,
                max_children,
                mutmut_timeout_s,
                initial_deselected=initial_deselected,
            )

        return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure pytest-cov and mutmut quality metrics.")
    parser.add_argument(
        "--projects",
        nargs="+",
        default=["slugify", "blackjack", "fuzzywuzzy"],
        help="ProjectTest Python project names to evaluate.",
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path("third_party/ProjectTest/dataset/Python"),
        help="Path to ProjectTest dataset/Python directory.",
    )
    parser.add_argument(
        "--tests-root",
        type=Path,
        default=None,
        help=(
            "Optional directory containing <project>/test_*.py suites. "
            "Uses built-in smoke tests if omitted."
        ),
    )
    parser.add_argument(
        "--compare-covered-only",
        action="store_true",
        help="Run mutmut twice per project: mutate_only_covered_lines=false and true.",
    )
    parser.add_argument(
        "--mutate-only-covered-lines",
        action="store_true",
        help="Enable mutate_only_covered_lines=true when not comparing both.",
    )
    parser.add_argument("--max-children", type=int, default=2, help="mutmut --max-children.")
    parser.add_argument(
        "--pytest-timeout", type=int, default=30, help="Per-test pytest timeout (s)."
    )
    parser.add_argument(
        "--mutmut-timeout", type=int, default=600, help="Per-project mutmut timeout (s)."
    )
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="Output directory for metrics."
    )
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    all_results: list[dict[str, Any]] = []

    for proj in args.projects:
        print(f"[measure] Evaluating {proj}...", flush=True)
        res = evaluate_project(
            project=proj,
            dataset_dir=args.dataset_dir,
            tests_root=args.tests_root,
            compare_covered_only=args.compare_covered_only,
            mutate_only_covered=args.mutate_only_covered_lines,
            max_children=args.max_children,
            pytest_timeout_s=args.pytest_timeout,
            mutmut_timeout_s=args.mutmut_timeout,
        )
        all_results.append(res)
        cov = res["pytest_cov"]
        print(
            f"  -> tests: {cov['tests_passed']}/{cov['tests_total']} ({cov['pass_rate_pct']}%) | "
            f"line_cov={cov['line_coverage_pct']}% | branch_cov={cov['branch_coverage_pct']}%",
            flush=True,
        )
        if args.compare_covered_only:
            m_all = res["mutmut_all_lines"]
            m_cov = res["mutmut_covered_only"]
            print(
                f"  -> mutmut(all): total={m_all['total_mutants']}, killed={m_all['killed']}, "
                f"survived={m_all['survived']}, not_checked={m_all['not_checked']}, "
                f"score={m_all['mutation_score_pct']}%, time={m_all['elapsed_s']}s",
                flush=True,
            )
            print(
                f"  -> mutmut(covered_only): total={m_cov['total_mutants']}, "
                f"killed={m_cov['killed']}, survived={m_cov['survived']}, "
                f"not_checked={m_cov['not_checked']}, "
                f"score={m_cov['mutation_score_pct']}%, time={m_cov['elapsed_s']}s",
                flush=True,
            )
        else:
            m = res["mutmut"]
            print(
                f"  -> mutmut(covered_only={m['mutate_only_covered_lines']}): "
                f"total={m['total_mutants']}, killed={m['killed']}, survived={m['survived']}, "
                f"not_checked={m['not_checked']}, "
                f"score={m['mutation_score_pct']}%, time={m['elapsed_s']}s",
                flush=True,
            )

    summary = {
        "projects": args.projects,
        "compare_covered_only": args.compare_covered_only,
        "results": all_results,
    }
    (args.output_dir / "metrics.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # Write per_project.csv
    csv_path = args.output_dir / "per_project.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        if args.compare_covered_only:
            fieldnames = [
                "project",
                "tests_passed",
                "tests_total",
                "pass_rate_pct",
                "line_coverage_pct",
                "branch_coverage_pct",
                "all_total_mutants",
                "all_checked_mutants",
                "all_killed",
                "all_survived",
                "all_not_checked",
                "all_mutation_score_pct",
                "all_elapsed_s",
                "cov_total_mutants",
                "cov_checked_mutants",
                "cov_killed",
                "cov_survived",
                "cov_not_checked",
                "cov_mutation_score_pct",
                "cov_elapsed_s",
            ]
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for r in all_results:
                c = r["pytest_cov"]
                ma = r["mutmut_all_lines"]
                mc = r["mutmut_covered_only"]
                writer.writerow(
                    {
                        "project": r["project"],
                        "tests_passed": c["tests_passed"],
                        "tests_total": c["tests_total"],
                        "pass_rate_pct": c["pass_rate_pct"],
                        "line_coverage_pct": c["line_coverage_pct"],
                        "branch_coverage_pct": c["branch_coverage_pct"],
                        "all_total_mutants": ma["total_mutants"],
                        "all_checked_mutants": ma["checked_mutants"],
                        "all_killed": ma["killed"],
                        "all_survived": ma["survived"],
                        "all_not_checked": ma["not_checked"],
                        "all_mutation_score_pct": ma["mutation_score_pct"],
                        "all_elapsed_s": ma["elapsed_s"],
                        "cov_total_mutants": mc["total_mutants"],
                        "cov_checked_mutants": mc["checked_mutants"],
                        "cov_killed": mc["killed"],
                        "cov_survived": mc["survived"],
                        "cov_not_checked": mc["not_checked"],
                        "cov_mutation_score_pct": mc["mutation_score_pct"],
                        "cov_elapsed_s": mc["elapsed_s"],
                    }
                )
        else:
            fieldnames = [
                "project",
                "tests_passed",
                "tests_total",
                "pass_rate_pct",
                "line_coverage_pct",
                "branch_coverage_pct",
                "mutate_only_covered_lines",
                "total_mutants",
                "checked_mutants",
                "killed",
                "survived",
                "timeout",
                "not_checked",
                "mutation_score_pct",
                "mutation_score_checked_pct",
                "mutmut_elapsed_s",
            ]
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for r in all_results:
                c = r["pytest_cov"]
                m = r["mutmut"]
                writer.writerow(
                    {
                        "project": r["project"],
                        "tests_passed": c["tests_passed"],
                        "tests_total": c["tests_total"],
                        "pass_rate_pct": c["pass_rate_pct"],
                        "line_coverage_pct": c["line_coverage_pct"],
                        "branch_coverage_pct": c["branch_coverage_pct"],
                        "mutate_only_covered_lines": m["mutate_only_covered_lines"],
                        "total_mutants": m["total_mutants"],
                        "checked_mutants": m["checked_mutants"],
                        "killed": m["killed"],
                        "survived": m["survived"],
                        "timeout": m["timeout"],
                        "not_checked": m["not_checked"],
                        "mutation_score_pct": m["mutation_score_pct"],
                        "mutation_score_checked_pct": m["mutation_score_checked_pct"],
                        "mutmut_elapsed_s": m["elapsed_s"],
                    }
                )

    print(f"[measure] Wrote {args.output_dir / 'metrics.json'} and {csv_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
