"""Generate and verify SHA-256 checksum manifest for PyMutRoute replication artifacts (P5.3)."""

from __future__ import annotations

import argparse
import hashlib
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / "results" / "MANIFEST.sha256"

ARTIFACT_PATTERNS: tuple[str, ...] = (
    "experiments/benchmarks.lock",
    "experiments/bugs/selected_bugs.csv",
    "experiments/labels/mutants_sample_180.csv",
    "experiments/labels/mutants_labeled_rater1.csv",
    "experiments/labels/mutants_rater2.csv",
    "results/summary/*.csv",
    "results/summary/rq4_failures.md",
    "results/models/predictive_router.json",
    "results/models/symbol_features.json",
    "paper/figures/pareto.svg",
    "paper/figures/rq3_sensitivity_heatmap.svg",
    "paper/tables/*.tex",
)


def collect_artifact_paths(root: Path = ROOT) -> list[Path]:
    """Collect sorted relative paths for all tracked replication artifacts."""
    seen: set[Path] = set()
    for pattern in ARTIFACT_PATTERNS:
        for path in sorted(root.glob(pattern)):
            if path.is_file():
                seen.add(path.relative_to(root))
    return sorted(seen, key=lambda p: p.as_posix())


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generate_manifest(
    root: Path = ROOT,
    manifest_path: Path = DEFAULT_MANIFEST,
) -> tuple[Path, int]:
    """Write ``MANIFEST.sha256`` with deterministic sorted entries."""
    rel_paths = collect_artifact_paths(root)
    lines = [f"{sha256_file(root / rel)}  {rel.as_posix()}" for rel in rel_paths]
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return manifest_path, len(lines)


def verify_manifest(
    root: Path = ROOT,
    manifest_path: Path = DEFAULT_MANIFEST,
) -> tuple[bool, list[str]]:
    """Verify every SHA-256 entry in ``manifest_path`` against disk."""
    if not manifest_path.is_file():
        return False, [f"Manifest not found: {manifest_path}"]
    errors: list[str] = []
    count = 0
    for idx, line in enumerate(manifest_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        parts = line.split("  ", maxsplit=1)
        if len(parts) != 2:
            errors.append(f"Malformed manifest line {idx}: {line!r}")
            continue
        expected_hash, rel_str = parts
        target = root / rel_str
        if not target.is_file():
            errors.append(f"Missing artifact: {rel_str}")
            continue
        actual_hash = sha256_file(target)
        if actual_hash != expected_hash:
            errors.append(
                f"Checksum mismatch for {rel_str}: expected {expected_hash}, got {actual_hash}"
            )
        count += 1
    if count == 0 and not errors:
        errors.append("Manifest contains zero entries")
    return len(errors) == 0, errors


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for building or verifying replication SHA-256 checksums."""
    parser = argparse.ArgumentParser(description="Build/verify PyMutRoute replication SHA-256.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--generate", action="store_true", help="Write results/MANIFEST.sha256")
    group.add_argument(
        "--verify", action="store_true", help="Verify against results/MANIFEST.sha256"
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)

    if args.generate:
        out_path, count = generate_manifest(ROOT, args.manifest)
        print(f"[manifest] Generated {out_path} ({count} artifacts).")
        return 0

    ok, errors = verify_manifest(ROOT, args.manifest)
    if ok:
        entries = len(
            [ln for ln in args.manifest.read_text(encoding="utf-8").splitlines() if ln.strip()]
        )
        print(f"[manifest] VERIFIED {entries} artifacts cleanly.")
        return 0
    for err in errors:
        print(f"[manifest] ERROR: {err}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
