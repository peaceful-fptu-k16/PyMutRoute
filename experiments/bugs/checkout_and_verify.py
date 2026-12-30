#!/usr/bin/env python3
"""Checkout and verify BugsInPy (buggy, fixed) pairs listed in selected_bugs.csv.

Usage examples:
    # Verify all bugs in selected_bugs.csv and save structured JSON report
    python experiments/bugs/checkout_and_verify.py --all --json-out results/<run_id>/metrics.json

    # Verify a single bug
    python experiments/bugs/checkout_and_verify.py --bug tqdm:1

    # Checkout a clean (buggy, fixed) pair into a working directory for P4.2
    python experiments/bugs/checkout_and_verify.py --bug youtube-dl:4 \
        --checkout-only --workdir /tmp/bip_ytdl_4
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_CSV = REPO_ROOT / "experiments" / "bugs" / "selected_bugs.csv"
DEFAULT_BUGSINPY = REPO_ROOT / "third_party" / "BugsInPy"
DEFAULT_CACHE = DEFAULT_BUGSINPY / ".cache"

PROJECT_REPO_URLS: dict[str, str] = {
    "PySnooper": "https://github.com/cool-RR/PySnooper",
    "tqdm": "https://github.com/tqdm/tqdm",
    "youtube-dl": "https://github.com/ytdl-org/youtube-dl",
    "thefuck": "https://github.com/nvbn/thefuck",
    "httpie": "https://github.com/httpie/cli",
    "black": "https://github.com/psf/black",
}

PROJECT_ENVS: dict[str, tuple[str, list[str]]] = {
    "PySnooper": ("3.8", ["pytest==5.4.3", "python_toolbox", "decorator", "six"]),
    "tqdm": ("3.8", ["pytest==5.4.3", "six", "nose"]),
    "youtube-dl": ("3.11", ["pytest"]),
    "thefuck": (
        "3.8",
        [
            "setuptools<60",
            "pytest==5.4.3",
            "pytest-mock==3.1.0",
            "colorama",
            "decorator",
            "psutil",
            "six",
            "mock",
            "pyte",
        ],
    ),
    "httpie": (
        "3.8",
        [
            "setuptools<60",
            "pytest==3.2.1",
            "requests==2.23.0",
            "Pygments==2.6.1",
            "colorama==0.4.3",
            "pytest-httpbin==1.0.0",
            "httpbin==0.7.0",
            "Flask==1.1.2",
            "Werkzeug==1.0.1",
            "Jinja2==2.11.2",
            "MarkupSafe==1.1.1",
            "itsdangerous==1.1.0",
            "mock==4.0.2",
            "six",
            "urllib3==1.25.9",
        ],
    ),
    "black": (
        "3.8",
        [
            "click==7.1.2",
            "attrs==19.3.0",
            "toml==0.10.0",
            "appdirs==1.4.3",
            "pathspec==0.7.0",
            "regex==2020.2.20",
            "typed-ast==1.4.0",
            "typing-extensions==3.7.4.3",
            "pytest==5.4.3",
        ],
    ),
}


@dataclass(frozen=True)
class BugRecord:
    """Single row from selected_bugs.csv."""

    project: str
    bug_id: int
    buggy_commit: str
    fixed_commit: str
    python_version: str
    changed_files: str
    dev_test_cmd: str
    verified_fixed_pass: bool
    verified_buggy_fail: bool
    notes: str


@dataclass
class VerifyResult:
    """Verification outcome for one (buggy, fixed) pair."""

    project: str
    bug_id: int
    python_version: str
    fixed_pass: bool
    fixed_returncode: int
    buggy_fail: bool
    buggy_returncode: int
    reproduced: bool
    elapsed_s: float
    fixed_tail: str
    buggy_tail: str


def load_selected_bugs(csv_path: pathlib.Path) -> list[BugRecord]:
    """Load bug records from selected_bugs.csv."""
    records: list[BugRecord] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            records.append(
                BugRecord(
                    project=row["project"].strip(),
                    bug_id=int(row["bug_id"]),
                    buggy_commit=row["buggy_commit"].strip(),
                    fixed_commit=row["fixed_commit"].strip(),
                    python_version=row["python_version"].strip(),
                    changed_files=row["changed_files"].strip(),
                    dev_test_cmd=row["dev_test_cmd"].strip(),
                    verified_fixed_pass=row["verified_fixed_pass"].strip().lower() == "true",
                    verified_buggy_fail=row["verified_buggy_fail"].strip().lower() == "true",
                    notes=row["notes"].strip(),
                )
            )
    return records


def read_test_files(bugsinpy_dir: pathlib.Path, project: str, bug_id: int) -> list[str]:
    """Read test_file entries from BugsInPy bug.info for copying fixed tests onto buggy."""
    info_path = bugsinpy_dir / "projects" / project / "bugs" / str(bug_id) / "bug.info"
    if not info_path.exists():
        raise FileNotFoundError(f"Missing BugsInPy metadata: {info_path}")
    text = info_path.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        match = re.match(r'^test_file\s*=\s*"(.*)"$', line.strip())
        if match:
            return [part.strip() for part in match.group(1).split(";") if part.strip()]
    return []


def ensure_bare_repo(project: str, cache_dir: pathlib.Path) -> pathlib.Path:
    """Ensure a local bare clone exists for the project."""
    bare_dir = cache_dir / "repos" / f"{project}.git"
    if bare_dir.exists():
        return bare_dir
    url = PROJECT_REPO_URLS.get(project)
    if not url:
        raise ValueError(f"Unknown project repo URL for {project!r}")
    bare_dir.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "--bare", url, str(bare_dir)], check=True)
    return bare_dir


def ensure_venv(project: str, python_version: str, cache_dir: pathlib.Path) -> pathlib.Path:
    """Create or reuse a uv-managed virtual environment for the project."""
    _, deps = PROJECT_ENVS[project]
    venv_dir = cache_dir / "venvs" / f"{project}-py{python_version}"
    py_bin = venv_dir / "bin" / "python"
    if py_bin.exists():
        return venv_dir
    venv_dir.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["uv", "venv", "--python", python_version, str(venv_dir)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if deps:
        subprocess.run(
            ["uv", "pip", "install", "--python", str(py_bin), *deps],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    return venv_dir


def checkout_pair(
    bug: BugRecord,
    bugsinpy_dir: pathlib.Path,
    cache_dir: pathlib.Path,
    workdir: pathlib.Path,
) -> tuple[pathlib.Path, pathlib.Path]:
    """Checkout (fixed, buggy) working trees and copy fixed test_files onto buggy."""
    bare_dir = ensure_bare_repo(bug.project, cache_dir)
    workdir.mkdir(parents=True, exist_ok=True)
    fixed_dir = workdir / "fixed"
    buggy_dir = workdir / "buggy"

    for target, commit in [(fixed_dir, bug.fixed_commit), (buggy_dir, bug.buggy_commit)]:
        if target.exists():
            shutil.rmtree(target)
        subprocess.run(
            ["git", "clone", "--quiet", "--shared", str(bare_dir), str(target)],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(target), "checkout", "--quiet", "--force", commit],
            check=True,
        )

    for rel_test in read_test_files(bugsinpy_dir, bug.project, bug.bug_id):
        src = fixed_dir / rel_test
        dst = buggy_dir / rel_test
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    return fixed_dir, buggy_dir


def run_dev_test(
    repo_dir: pathlib.Path,
    venv_dir: pathlib.Path,
    cmd: str,
    timeout_s: int = 60,
) -> tuple[bool, int, str]:
    """Execute the developer regression test command inside the project venv."""
    env = os.environ.copy()
    env["PATH"] = f"{venv_dir / 'bin'}:{env.get('PATH', '')}"
    env["PYTHONPATH"] = f"{repo_dir}:{env.get('PYTHONPATH', '')}"
    try:
        proc = subprocess.run(
            ["bash", "-c", cmd],
            cwd=repo_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return False, -1, f"TIMEOUT after {timeout_s}s"
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    tail = "\n".join(lines[-3:]) if lines else ""
    return proc.returncode == 0, proc.returncode, tail


def verify_bug(
    bug: BugRecord,
    bugsinpy_dir: pathlib.Path,
    cache_dir: pathlib.Path,
    workdir: pathlib.Path | None,
    timeout_s: int,
) -> VerifyResult:
    """Checkout and verify that dev_test_cmd PASSES on fixed and FAILS on buggy."""
    t0 = time.monotonic()
    venv_dir = ensure_venv(bug.project, bug.python_version, cache_dir)
    if workdir is not None:
        fixed_dir, buggy_dir = checkout_pair(bug, bugsinpy_dir, cache_dir, workdir)
        fixed_pass, fixed_rc, fixed_tail = run_dev_test(
            fixed_dir, venv_dir, bug.dev_test_cmd, timeout_s=timeout_s
        )
        buggy_pass, buggy_rc, buggy_tail = run_dev_test(
            buggy_dir, venv_dir, bug.dev_test_cmd, timeout_s=timeout_s
        )
    else:
        with tempfile.TemporaryDirectory(prefix=f"bip_{bug.project}_{bug.bug_id}_") as tmp:
            fixed_dir, buggy_dir = checkout_pair(bug, bugsinpy_dir, cache_dir, pathlib.Path(tmp))
            fixed_pass, fixed_rc, fixed_tail = run_dev_test(
                fixed_dir, venv_dir, bug.dev_test_cmd, timeout_s=timeout_s
            )
            buggy_pass, buggy_rc, buggy_tail = run_dev_test(
                buggy_dir, venv_dir, bug.dev_test_cmd, timeout_s=timeout_s
            )
    elapsed_s = round(time.monotonic() - t0, 2)
    buggy_fail = not buggy_pass
    return VerifyResult(
        project=bug.project,
        bug_id=bug.bug_id,
        python_version=bug.python_version,
        fixed_pass=fixed_pass,
        fixed_returncode=fixed_rc,
        buggy_fail=buggy_fail,
        buggy_returncode=buggy_rc,
        reproduced=fixed_pass and buggy_fail,
        elapsed_s=elapsed_s,
        fixed_tail=fixed_tail,
        buggy_tail=buggy_tail,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Checkout and verify BugsInPy (buggy, fixed) pairs for PyMutRoute."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="Verify all bugs in selected_bugs.csv.")
    group.add_argument(
        "--bug",
        type=str,
        help="Single bug selector in the form <project>:<bug_id> (e.g., tqdm:1).",
    )
    parser.add_argument("--csv", type=pathlib.Path, default=DEFAULT_CSV)
    parser.add_argument("--bugsinpy-dir", type=pathlib.Path, default=DEFAULT_BUGSINPY)
    parser.add_argument("--cache-dir", type=pathlib.Path, default=DEFAULT_CACHE)
    parser.add_argument(
        "--workdir",
        type=pathlib.Path,
        default=None,
        help="Keep checked-out (fixed/, buggy/) trees in this directory.",
    )
    parser.add_argument(
        "--checkout-only",
        action="store_true",
        help="Only checkout (fixed/, buggy/) without running dev_test_cmd (requires --workdir).",
    )
    parser.add_argument("--timeout", type=int, default=60, help="Per-test timeout in seconds.")
    parser.add_argument("--json-out", type=pathlib.Path, default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    if args.checkout_only and args.workdir is None:
        print("ERROR: --checkout-only requires --workdir.", file=sys.stderr)
        return 2

    all_bugs = load_selected_bugs(args.csv)
    if args.all:
        targets = all_bugs
    else:
        if ":" not in args.bug:
            print("ERROR: --bug must be formatted as <project>:<bug_id>.", file=sys.stderr)
            return 2
        proj, bid_str = args.bug.split(":", 1)
        targets = [b for b in all_bugs if b.project == proj and b.bug_id == int(bid_str)]
        if not targets:
            print(f"ERROR: bug {args.bug!r} not found in {args.csv}.", file=sys.stderr)
            return 2

    if args.checkout_only:
        for bug in targets:
            dest = args.workdir / f"{bug.project}_{bug.bug_id}" if args.all else args.workdir
            fixed_dir, buggy_dir = checkout_pair(bug, args.bugsinpy_dir, args.cache_dir, dest)
            venv_dir = ensure_venv(bug.project, bug.python_version, args.cache_dir)
            print(f"Checked out {bug.project}#{bug.bug_id}:")
            print(f"  fixed : {fixed_dir}")
            print(f"  buggy : {buggy_dir}")
            print(f"  venv  : {venv_dir}")
        return 0

    results: list[VerifyResult] = []
    for bug in targets:
        dest = (
            (args.workdir / f"{bug.project}_{bug.bug_id}")
            if (args.workdir is not None and args.all)
            else args.workdir
        )
        res = verify_bug(bug, args.bugsinpy_dir, args.cache_dir, dest, timeout_s=args.timeout)
        results.append(res)
        status = "PASS_REPRO" if res.reproduced else "FAIL_REPRO"
        print(
            f"[{status}] {res.project:10s} #{res.bug_id:2d} "
            f"(py{res.python_version}, {res.elapsed_s:4.1f}s) "
            f"fixed_pass={res.fixed_pass} buggy_fail={res.buggy_fail}",
            flush=True,
        )

    reproduced_count = sum(1 for r in results if r.reproduced)
    by_project: dict[str, dict[str, int]] = {}
    for r in results:
        entry = by_project.setdefault(r.project, {"total": 0, "reproduced": 0})
        entry["total"] += 1
        if r.reproduced:
            entry["reproduced"] += 1

    print(f"\nVerified: {reproduced_count}/{len(results)} reproduced cleanly.")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "timestamp_utc": dt.datetime.now(dt.UTC).isoformat(),
            "bugsinpy_commit": "11c5f1eea954",
            "csv_path": str(args.csv.relative_to(REPO_ROOT)),
            "total_selected": len(results),
            "total_reproduced": reproduced_count,
            "reproduction_rate": round(reproduced_count / len(results), 4) if results else 0.0,
            "cost_usd": 0.0,
            "by_project": by_project,
            "results": [asdict(r) for r in results],
        }
        args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote report to {args.json_out}")

    return 0 if reproduced_count == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
