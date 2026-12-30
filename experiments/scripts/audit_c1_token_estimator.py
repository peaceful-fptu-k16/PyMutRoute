"""Audit C1's heuristic token estimator (``max(1, len(x) // 4)``) against real tokenization.

Measures per-project and overall estimation error, characters-per-token ratio,
premature truncation rate (truncated even though true tokens < budget), and
budget overflow rate (estimate <= budget even though true tokens > budget).

Usage on Colab L4 (exact Qwen2.5-Coder BPE across all 20 MultiFileTest repos):
    python3 experiments/scripts/audit_c1_token_estimator.py \
        --dataset-root third_party/ProjectTest/dataset/Python \
        --tokenizer Qwen/Qwen2.5-Coder-7B-Instruct \
        --backend hf \
        --budget 4096 \
        --out-csv results/summary/v3_c1_token_audit.csv \
        --per-symbol-csv results/summary/v3_c1_token_audit_per_symbol.csv

Offline self-check (no HuggingFace / pydantic required):
    python3 experiments/scripts/audit_c1_token_estimator.py \
        --scan-dir src/pymutroute \
        --backend lexical-proxy \
        --out-csv /tmp/v3_c1_selfcheck.csv
"""

from __future__ import annotations

import argparse
import ast
import csv
import io
import math
import re
import tokenize
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SUMMARY_FIELDNAMES: tuple[str, ...] = (
    "scope",
    "project",
    "n_symbols",
    "budget_tokens",
    "tokenizer_backend",
    "slicer_mode",
    "mean_chars",
    "mean_est_tokens",
    "mean_true_tokens",
    "mean_chars_per_token",
    "mean_rel_error_pct",
    "median_rel_error_pct",
    "p95_rel_error_pct",
    "mean_signed_bias_pct",
    "truncated_count",
    "premature_truncation_count",
    "premature_truncation_pct",
    "budget_overflow_count",
    "budget_overflow_pct",
)

PER_SYMBOL_FIELDNAMES: tuple[str, ...] = (
    "project",
    "module",
    "symbol",
    "kind",
    "tokenizer_backend",
    "slicer_mode",
    "chars",
    "est_tokens",
    "true_tokens",
    "abs_error",
    "rel_error_pct",
    "signed_bias_pct",
    "chars_per_token",
    "was_truncated",
    "premature_truncation",
    "budget_overflow",
)

_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "build",
        "dist",
        "mutants",
    }
)
_CAMEL_SPLIT_RE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\d|\b)|[0-9]+|[^A-Za-z0-9]")


def _estimate_tokens_heuristic(text: str) -> int:
    """Match ``pymutroute.slicer.base.estimate_tokens`` exactly."""
    if not text:
        return 0
    return max(1, len(text) // 4)


@dataclass(frozen=True)
class SymbolSnippet:
    """Extracted symbol snippet and truncation flag for token-estimator auditing."""

    project: str
    module: str
    symbol: str
    kind: str
    source: str
    raw_chars: int
    was_truncated: bool
    slicer_mode: str


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    frac = rank - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def _lexical_proxy_count(text: str) -> int:
    """Deterministic Python lexical subword proxy (NOT Qwen BPE; always labeled separately)."""
    if not text:
        return 0
    count = 0
    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        for tok_type, tok_str, _, _, _ in tokens:
            if tok_type in (tokenize.ENDMARKER, tokenize.NL, tokenize.ENCODING):
                continue
            if tok_type == tokenize.INDENT or tok_type == tokenize.DEDENT:
                continue
            if tok_type == tokenize.NAME:
                # Split snake_case and camelCase identifiers similarly to BPE.
                parts = [p for p in tok_str.split("_") if p]
                for part in parts:
                    subparts = _CAMEL_SPLIT_RE.findall(part)
                    count += max(1, sum(max(1, math.ceil(len(sp) / 4)) for sp in subparts))
            elif tok_type in (tokenize.STRING, tokenize.COMMENT):
                pieces = tok_str.split()
                count += max(1, sum(max(1, math.ceil(len(p) / 4)) for p in pieces))
            else:
                count += max(1, math.ceil(len(tok_str) / 3))
    except (tokenize.TokenError, IndentationError):
        pieces = re.findall(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]", text)
        count = sum(max(1, math.ceil(len(p) / 4)) for p in pieces)
    return max(1, count)


def build_token_counter(
    tokenizer_name: str,
    backend: str,
) -> tuple[Callable[[str], int], str]:
    """Return ``(count_fn, backend_label)`` for exact BPE or explicitly tagged fallback."""
    if backend not in {"auto", "hf", "tiktoken", "lexical-proxy"}:
        raise ValueError(f"Unsupported backend: {backend}")

    if backend in {"auto", "hf"}:
        try:
            from transformers import AutoTokenizer  # type: ignore[import-not-found]

            tok = AutoTokenizer.from_pretrained(tokenizer_name, trust_remote_code=False)

            def _hf_count(text: str) -> int:
                return len(tok.encode(text, add_special_tokens=False)) if text else 0

            return _hf_count, f"hf:{tokenizer_name}"
        except Exception as exc:
            if backend == "hf":
                raise RuntimeError(
                    f"Failed to load HuggingFace tokenizer {tokenizer_name!r}: {exc}"
                ) from exc

    if backend in {"auto", "tiktoken"}:
        try:
            import tiktoken  # type: ignore[import-not-found]

            enc = tiktoken.get_encoding("cl100k_base")

            def _tik_count(text: str) -> int:
                return len(enc.encode(text)) if text else 0

            return _tik_count, "tiktoken:cl100k_base"
        except Exception as exc:
            if backend == "tiktoken":
                raise RuntimeError(f"Failed to load tiktoken cl100k_base: {exc}") from exc

    return _lexical_proxy_count, "lexical-proxy:python-tokenize-subword"


def _extract_full_file_snippets(
    project_dir: Path, project_name: str, budget: int
) -> list[SymbolSnippet]:
    """Pure-stdlib AST symbol extractor mirroring ``estimate_tokens`` budget truncation."""
    snippets: list[SymbolSnippet] = []
    max_chars = budget * 4
    for py_path in sorted(project_dir.rglob("*.py")):
        if any(part in _IGNORED_DIRS for part in py_path.parts):
            continue
        rel = py_path.relative_to(project_dir)
        if any(p in {"tests", "test"} for p in rel.parts) or py_path.name.startswith("test_"):
            continue
        try:
            raw_text = py_path.read_text(encoding="utf-8")
            tree = ast.parse(raw_text, filename=str(py_path))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        lines = raw_text.splitlines()
        mod_name = ".".join(rel.with_suffix("").parts)
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            start = node.lineno
            if getattr(node, "decorator_list", None):
                start = min(start, min(d.lineno for d in node.decorator_list))
            end = node.end_lineno or node.lineno
            raw_src = "\n".join(lines[max(0, start - 1) : end])
            was_truncated = _estimate_tokens_heuristic(raw_src) > budget
            sliced_src = raw_src[:max_chars] if was_truncated else raw_src
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            snippets.append(
                SymbolSnippet(
                    project=project_name,
                    module=mod_name,
                    symbol=node.name,
                    kind=kind,
                    source=sliced_src,
                    raw_chars=len(raw_src),
                    was_truncated=was_truncated,
                    slicer_mode="ast-stdlib-fallback",
                )
            )
    return snippets


def extract_project_snippets(
    project_dir: Path,
    project_name: str,
    *,
    budget: int,
    use_callgraph_slicer: str = "auto",
) -> list[SymbolSnippet]:
    """Extract sliced snippets via ``CallGraphSlicer`` when available, else stdlib AST."""
    if use_callgraph_slicer in {"auto", "callgraph"}:
        try:
            from pymutroute.slicer.ast_slicer import CallGraphSlicer

            slicer = CallGraphSlicer(project_dir)
            out: list[SymbolSnippet] = []
            for sym in slicer.discover_symbols(project_dir):
                try:
                    raw_text = sym.file_path.read_text(encoding="utf-8")
                    lines = raw_text.splitlines()
                    raw_src = "\n".join(lines[max(0, sym.lineno - 1) : sym.end_lineno])
                except OSError:
                    raw_src = ""
                ctx = slicer.slice(sym, max_tokens=budget)
                # Compare pre-truncation target text against final ctx.source length.
                was_truncated = bool(raw_src) and len(ctx.source) < len(raw_src)
                combined_parts = [ctx.source, *ctx.imports, *ctx.callee_sources]
                combined_text = "\n\n".join(p for p in combined_parts if p)
                out.append(
                    SymbolSnippet(
                        project=project_name,
                        module=sym.module,
                        symbol=sym.qualname,
                        kind=sym.kind,
                        source=combined_text,
                        raw_chars=len(raw_src),
                        was_truncated=was_truncated,
                        slicer_mode="callgraph_slicer",
                    )
                )
            return out
        except ImportError:
            if use_callgraph_slicer == "callgraph":
                raise
    return _extract_full_file_snippets(project_dir, project_name, budget)


def audit_snippets(
    snippets: list[SymbolSnippet],
    count_tokens: Callable[[str], int],
    *,
    tokenizer_backend: str,
    budget: int,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Evaluate heuristic token estimate errors across extracted snippets."""
    per_symbol_rows: list[dict[str, object]] = []
    by_project: dict[str, list[dict[str, object]]] = {}

    for item in snippets:
        chars = len(item.source)
        est = _estimate_tokens_heuristic(item.source)
        true_tok = max(1, count_tokens(item.source)) if item.source else 0
        abs_err = abs(est - true_tok)
        rel_err_pct = (abs_err / true_tok * 100.0) if true_tok > 0 else 0.0
        signed_bias_pct = ((est - true_tok) / true_tok * 100.0) if true_tok > 0 else 0.0
        chars_per_tok = (chars / true_tok) if true_tok > 0 else 0.0
        premature = bool(item.was_truncated and true_tok < budget)
        overflow = bool(est <= budget and true_tok > budget)

        row: dict[str, object] = {
            "project": item.project,
            "module": item.module,
            "symbol": item.symbol,
            "kind": item.kind,
            "tokenizer_backend": tokenizer_backend,
            "slicer_mode": item.slicer_mode,
            "chars": chars,
            "est_tokens": est,
            "true_tokens": true_tok,
            "abs_error": abs_err,
            "rel_error_pct": round(rel_err_pct, 2),
            "signed_bias_pct": round(signed_bias_pct, 2),
            "chars_per_token": round(chars_per_tok, 3),
            "was_truncated": int(item.was_truncated),
            "premature_truncation": int(premature),
            "budget_overflow": int(overflow),
        }
        per_symbol_rows.append(row)
        by_project.setdefault(item.project, []).append(row)

    def _summarize(scope: str, project: str, rows: list[dict[str, object]]) -> dict[str, object]:
        n = len(rows)
        if n == 0:
            return {k: 0 for k in SUMMARY_FIELDNAMES} | {
                "scope": scope,
                "project": project,
                "budget_tokens": budget,
                "tokenizer_backend": tokenizer_backend,
                "slicer_mode": "none",
            }
        rel_errs = sorted(float(str(r["rel_error_pct"])) for r in rows)
        med = _percentile(rel_errs, 50.0)
        p95 = _percentile(rel_errs, 95.0)
        trunc_n = sum(int(str(r["was_truncated"])) for r in rows)
        prem_n = sum(int(str(r["premature_truncation"])) for r in rows)
        over_n = sum(int(str(r["budget_overflow"])) for r in rows)
        modes = sorted({str(r["slicer_mode"]) for r in rows})
        return {
            "scope": scope,
            "project": project,
            "n_symbols": n,
            "budget_tokens": budget,
            "tokenizer_backend": tokenizer_backend,
            "slicer_mode": ",".join(modes),
            "mean_chars": round(sum(float(str(r["chars"])) for r in rows) / n, 1),
            "mean_est_tokens": round(sum(float(str(r["est_tokens"])) for r in rows) / n, 1),
            "mean_true_tokens": round(sum(float(str(r["true_tokens"])) for r in rows) / n, 1),
            "mean_chars_per_token": round(
                sum(float(str(r["chars_per_token"])) for r in rows) / n, 3
            ),
            "mean_rel_error_pct": round(sum(rel_errs) / n, 2),
            "median_rel_error_pct": round(med, 2),
            "p95_rel_error_pct": round(p95, 2),
            "mean_signed_bias_pct": round(
                sum(float(str(r["signed_bias_pct"])) for r in rows) / n, 2
            ),
            "truncated_count": trunc_n,
            "premature_truncation_count": prem_n,
            "premature_truncation_pct": round(prem_n / n * 100.0, 2),
            "budget_overflow_count": over_n,
            "budget_overflow_pct": round(over_n / n * 100.0, 2),
        }

    summary_rows = [
        _summarize("project", proj, proj_rows) for proj, proj_rows in sorted(by_project.items())
    ]
    summary_rows.append(_summarize("overall", "ALL", per_symbol_rows))
    return summary_rows, per_symbol_rows


def _write_csv(path: Path, fieldnames: tuple[str, ...], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit C1 heuristic token estimator (len//4) vs real tokenization."
    )
    parser.add_argument(
        "--dataset-root",
        type=Path,
        default=Path("third_party/ProjectTest/dataset/Python"),
        help="MultiFileTest Python dataset root containing per-project subdirectories.",
    )
    parser.add_argument(
        "--scan-dir",
        type=Path,
        default=None,
        help="Optional single repository/package directory to audit instead of --dataset-root.",
    )
    parser.add_argument(
        "--tokenizer",
        type=str,
        default="Qwen/Qwen2.5-Coder-7B-Instruct",
        help="HuggingFace tokenizer ID when --backend is auto or hf.",
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "hf", "tiktoken", "lexical-proxy"),
        default="auto",
        help="Tokenization backend; lexical-proxy is explicitly labeled as an approximation.",
    )
    parser.add_argument(
        "--slicer-mode",
        choices=("auto", "callgraph", "stdlib-ast"),
        default="auto",
        help="Snippet extraction mode (callgraph matches C1 exactly inside Colab/.venv).",
    )
    parser.add_argument(
        "--budget",
        type=int,
        default=4096,
        help="Token budget threshold used to measure premature truncation & overflow.",
    )
    parser.add_argument(
        "--out-csv",
        type=Path,
        default=Path("results/summary/v3_c1_token_audit.csv"),
    )
    parser.add_argument(
        "--per-symbol-csv",
        type=Path,
        default=None,
        help="Optional path to write per-symbol detailed token error CSV.",
    )
    args = parser.parse_args(argv)

    count_fn, backend_label = build_token_counter(args.tokenizer, args.backend)
    snippets: list[SymbolSnippet] = []
    if args.scan_dir is not None:
        if not args.scan_dir.is_dir():
            raise FileNotFoundError(f"--scan-dir does not exist: {args.scan_dir}")
        snippets = extract_project_snippets(
            args.scan_dir,
            args.scan_dir.name,
            budget=args.budget,
            use_callgraph_slicer="stdlib-ast"
            if args.slicer_mode == "stdlib-ast"
            else args.slicer_mode,
        )
    else:
        if not args.dataset_root.is_dir():
            raise FileNotFoundError(f"--dataset-root does not exist: {args.dataset_root}")
        for proj_dir in sorted(p for p in args.dataset_root.iterdir() if p.is_dir()):
            snippets.extend(
                extract_project_snippets(
                    proj_dir,
                    proj_dir.name,
                    budget=args.budget,
                    use_callgraph_slicer=(
                        "stdlib-ast" if args.slicer_mode == "stdlib-ast" else args.slicer_mode
                    ),
                )
            )

    summary_rows, per_symbol_rows = audit_snippets(
        snippets,
        count_fn,
        tokenizer_backend=backend_label,
        budget=args.budget,
    )
    _write_csv(args.out_csv, SUMMARY_FIELDNAMES, summary_rows)
    if args.per_symbol_csv is not None:
        _write_csv(args.per_symbol_csv, PER_SYMBOL_FIELDNAMES, per_symbol_rows)

    overall = summary_rows[-1]
    print(
        f"[audit_c1] backend={backend_label} slicer={overall['slicer_mode']} "
        f"n_symbols={overall['n_symbols']} mean_chars/tok={overall['mean_chars_per_token']} "
        f"mean_rel_err={overall['mean_rel_error_pct']}% "
        f"(median={overall['median_rel_error_pct']}%, p95={overall['p95_rel_error_pct']}%) "
        f"signed_bias={overall['mean_signed_bias_pct']}% "
        f"truncated={overall['truncated_count']} "
        f"premature={overall['premature_truncation_count']} "
        f"overflow={overall['budget_overflow_count']}"
    )
    print(f"[audit_c1] Wrote {args.out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
