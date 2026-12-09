"""Repository integrity checks for PyMutRoute project infrastructure.

Run with ``make verify``. Exits non-zero if any check fails.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "README.md",
    "AGENTS.md",
    ".gitignore",
    ".env.example",
    "pyproject.toml",
    "Makefile",
    ".agents/registry.yaml",
    ".agents/PLAYBOOK.md",
    "docs/proposal.md",
    "docs/ROADMAP.md",
    "docs/experiment_log.md",
    "docs/related_work.md",
    "docs/glossary.md",
    "docs/budget.md",
    "docs/risks.md",
    "docs/phases/README.md",
    *[f"docs/phases/P{i}.md" for i in range(6)],
    *[
        f".agents/templates/{name}.md"
        for name in (
            "task_brief",
            "adr",
            "review_report",
            "weekly_report",
            "paper_note",
            "experiment_run",
        )
    ],
    "src/pymutroute/__init__.py",
]

REQUIRED_SKILLS = [
    "pymutroute-context",
    "pymutroute-phase-workflow",
    "pymutroute-coding-standards",
    "pymutroute-experiment-protocol",
    "pymutroute-sota-check",
    "pymutroute-writing",
]

REQUIRED_DIRS = ["docs/decisions", "docs/reports", "experiments", "results", "paper", "thesis"]

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
TASK_RE = re.compile(r"^- \[( |~|x|!)\] (P\d\.\d+) ", re.MULTILINE)


def check_files(errors: list[str]) -> None:
    for rel in REQUIRED_FILES:
        if not (ROOT / rel).is_file():
            errors.append(f"missing file: {rel}")
    for rel in REQUIRED_DIRS:
        if not (ROOT / rel).is_dir():
            errors.append(f"missing dir: {rel}")


def check_skills(errors: list[str]) -> None:
    for name in REQUIRED_SKILLS:
        path = ROOT / ".agents/skills" / name / "SKILL.md"
        if not path.is_file():
            errors.append(f"missing skill: {name}")
            continue
        match = FRONTMATTER_RE.match(path.read_text(encoding="utf-8"))
        if not match:
            errors.append(f"skill {name}: missing YAML frontmatter")
            continue
        meta = yaml.safe_load(match.group(1)) or {}
        if meta.get("name") != name:
            errors.append(f"skill {name}: frontmatter name mismatch ({meta.get('name')!r})")
        if not meta.get("description"):
            errors.append(f"skill {name}: empty description")


def check_registry(errors: list[str]) -> None:
    registry = yaml.safe_load((ROOT / ".agents/registry.yaml").read_text(encoding="utf-8"))
    agents = registry.get("agents", [])
    if len(agents) < 5:
        errors.append(f"registry: expected >=5 agents, found {len(agents)}")
    for agent in agents:
        for key in ("name", "prompt", "write", "description"):
            if key not in agent:
                errors.append(f"registry agent {agent.get('name')}: missing '{key}'")
        prompt = ROOT / str(agent.get("prompt", ""))
        if not prompt.is_file():
            errors.append(f"registry agent {agent.get('name')}: prompt not found {prompt}")


def check_roadmap(errors: list[str]) -> None:
    text = (ROOT / "docs/ROADMAP.md").read_text(encoding="utf-8")
    ids = [m.group(2) for m in TASK_RE.finditer(text)]
    if not ids:
        errors.append("roadmap: no task lines found")
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        errors.append(f"roadmap: duplicate task ids {sorted(dupes)}")
    for phase in range(6):
        if not any(i.startswith(f"P{phase}.") for i in ids):
            errors.append(f"roadmap: no tasks for P{phase}")
        card = (ROOT / f"docs/phases/P{phase}.md").read_text(encoding="utf-8")
        for task_id in (i for i in ids if i.startswith(f"P{phase}.")):
            if f"### {task_id} " not in card:
                errors.append(f"roadmap task {task_id} has no card in docs/phases/P{phase}.md")


def main() -> int:
    errors: list[str] = []
    check_files(errors)
    check_skills(errors)
    check_registry(errors)
    check_roadmap(errors)
    if errors:
        print("VERIFY FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
