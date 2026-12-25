"""CLI tool for stratified mutant sampling, interactive labeling, and C2 evaluation (P4.5).

Workflow:
1. ``sample``   - Stratified sampling of 150-200 surviving mutants from ``results/`` to CSV.
2. ``label``    — Interactive resumable CLI to annotate ``equivalent``/``killable``/``unsure``.
3. ``evaluate`` — Compute C2 Precision/Recall/F1/Accuracy and optional Cohen's kappa.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import zipfile
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from experiments.analysis.stats import (
    ClassificationMetrics,
    CohenKappaResult,
    classification_metrics,
    cohens_kappa,
)

from pymutroute.mutation.stage2_slm import parse_slm_verdict_json

VALID_LABELS = frozenset({"equivalent", "killable", "unsure"})
CSV_FIELDNAMES: tuple[str, ...] = (
    "mutant_id",
    "project",
    "module",
    "line",
    "original",
    "mutated",
    "stage1_filtered",
    "stage2_filtered",
    "stage2_confidence",
    "predicted_equivalent",
    "label",
    "reason",
    "rater",
)


CONTEXT_CSV_FIELDNAMES: tuple[str, ...] = (
    *CSV_FIELDNAMES,
    "context_snippet",
    "slm_counterexample",
    "slm_reason",
)

BLIND_CSV_FIELDNAMES: tuple[str, ...] = (
    "mutant_id",
    "project",
    "module",
    "line",
    "original",
    "mutated",
    "context_snippet",
    "label",
    "reason",
    "rater",
)


@dataclass
class MutantSample:
    """Single surviving mutant record prepared for manual equivalent-mutant labeling."""

    mutant_id: str
    project: str
    module: str
    line: int
    original: str
    mutated: str
    stage1_filtered: bool = False
    stage2_filtered: bool = False
    stage2_confidence: float = 0.0
    predicted_equivalent: bool = False
    label: str = ""
    reason: str = ""
    rater: str = ""
    context_snippet: str = ""
    slm_counterexample: str = ""
    slm_reason: str = ""


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _record_to_sample(rec: dict[str, Any], default_project: str) -> MutantSample:
    stage1 = _parse_bool(rec.get("stage1_filtered", False))
    stage2 = _parse_bool(rec.get("stage2_filtered", False))
    pred_raw = rec.get("predicted_equivalent")
    predicted = _parse_bool(pred_raw) if pred_raw is not None else (stage1 or stage2)
    return MutantSample(
        mutant_id=str(rec.get("mutant_id", rec.get("id", ""))).strip(),
        project=str(rec.get("project", default_project)).strip(),
        module=str(rec.get("module", rec.get("file", ""))).strip(),
        line=int(float(str(rec.get("line", 0) or 0).strip() or 0)),
        original=str(rec.get("original", "")),
        mutated=str(rec.get("mutated", "")),
        stage1_filtered=stage1,
        stage2_filtered=stage2,
        stage2_confidence=float(rec.get("stage2_confidence", 0.0) or 0.0),
        predicted_equivalent=predicted,
        label=str(rec.get("label", "")).strip().lower(),
        reason=str(rec.get("reason", "")).strip(),
        rater=str(rec.get("rater", "")).strip(),
        context_snippet=str(rec.get("context_snippet", "")),
        slm_counterexample=str(rec.get("slm_counterexample", "")),
        slm_reason=str(rec.get("slm_reason", "")),
    )


_EQ_PROMPT_RE = re.compile(
    r"^File:\s*(?P<file>.+?)\s*\n"
    r"Line:\s*(?P<line>\d+)\s*\n"
    r"Original line:\s*(?P<orig>.*?)\n"
    r"Mutated line:\s*(?P<mut>.*?)(?:\n(?:Operator|Diff|Context|Return ONLY)|\Z)",
    re.DOTALL,
)
_EQ_CONTEXT_RE = re.compile(
    r"(?P<ctx>(?:Diff|Context\b).*?)(?:\n(?:Step 1:|Return ONLY)|\Z)",
    re.DOTALL,
)
_TMP_PREFIX_RE = re.compile(r"^/tmp/pmr_[^/]+/")
_CE_PREFIX = "counterexample_found: "


def _normalize_module_path(raw_file: str) -> str:
    """Strip ephemeral `/tmp/pmr_*/` container prefixes from recorded file paths."""
    cleaned = raw_file.strip().replace("\\", "/")
    return _TMP_PREFIX_RE.sub("", cleaned)


def _extract_context_snippet(user_prompt: str, *, max_chars: int = 2000) -> str:
    """Extract Diff + enclosing Context snippet from an ``eq_filter`` user prompt."""
    match = _EQ_CONTEXT_RE.search(user_prompt)
    if match is None:
        return ""
    snippet = match.group("ctx").strip()
    if len(snippet) > max_chars:
        snippet = snippet[:max_chars].rstrip() + "\n# ... [truncated]"
    return snippet


def _extract_slm_details(raw_response: str) -> tuple[str, str]:
    """Extract ``(counterexample, reason)`` strings from raw SLM JSON response."""
    stripped = raw_response.strip()
    candidates: list[str] = []
    fence_match = re.search(r"```(?:json)?\s*\n(.*?)```", stripped, re.DOTALL | re.IGNORECASE)
    if fence_match is not None:
        candidates.append(fence_match.group(1).strip())
    candidates.append(stripped)
    obj_match = re.search(r"\{.*\}", stripped, re.DOTALL)
    if obj_match is not None:
        candidates.append(obj_match.group(0).strip())

    for cand in candidates:
        try:
            obj = json.loads(cand)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue
        raw_ce = obj.get("counterexample")
        ce_text = "" if raw_ce is None or raw_ce is False else str(raw_ce).strip()
        if ce_text.lower() in {"", "none", "null", "n/a", "nil", "no"}:
            ce_text = ""
        raw_reason = obj.get("reason", "")
        reason_text = "" if raw_reason is None else str(raw_reason).strip()
        return ce_text, reason_text
    return "", ""


def _record_to_eq_filter_sample(
    rec: dict[str, Any],
    default_project: str,
    *,
    confidence_threshold: float = 0.70,
) -> MutantSample | None:
    """Convert an ``eq_filter:*`` log entry from ``llm_calls.jsonl`` into ``MutantSample``."""
    task_id = str(rec.get("task_id", "")).strip()
    if not task_id.startswith("eq_filter:"):
        return None
    mutant_id = task_id[len("eq_filter:") :].strip()
    if not mutant_id:
        return None

    user_prompt = ""
    messages = rec.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if isinstance(msg, dict) and str(msg.get("role", "")) == "user":
                user_prompt = str(msg.get("content", ""))
                break

    match = _EQ_PROMPT_RE.search(user_prompt)
    if match is None:
        return None

    module = _normalize_module_path(match.group("file"))
    line = int(match.group("line"))
    orig = match.group("orig").strip()
    mut = match.group("mut").strip()
    context_snippet = _extract_context_snippet(user_prompt)

    # Records logged under ``eq_filter:`` only reach Stage 2 after Stage 1 AST rules
    # returned non-equivalent on the full source context.
    stage1 = False

    raw_response = str(rec.get("response", ""))
    parsed = parse_slm_verdict_json(raw_response)
    slm_ce, slm_reason = _extract_slm_details(raw_response)
    if parsed is not None:
        eq_pred, conf, parsed_reason = parsed
        stage2 = bool(eq_pred and conf >= confidence_threshold)
        if not slm_reason:
            slm_reason = parsed_reason
        if not slm_ce and parsed_reason.startswith(_CE_PREFIX):
            slm_ce = parsed_reason[len(_CE_PREFIX) :]
    else:
        conf = 0.0
        stage2 = False

    return MutantSample(
        mutant_id=mutant_id,
        project=str(rec.get("project") or default_project),
        module=module,
        line=line,
        original=orig,
        mutated=mut,
        stage1_filtered=stage1,
        stage2_filtered=stage2,
        stage2_confidence=round(conf, 4),
        predicted_equivalent=(stage1 or stage2),
        context_snippet=context_snippet,
        slm_counterexample=slm_ce,
        slm_reason=slm_reason,
    )


def discover_mutants(
    results_dir: Path,
    *,
    confidence_threshold: float = 0.70,
) -> list[MutantSample]:
    """Scan ``results_dir`` for ``*mutants*.{jsonl,csv}`` and ``llm_calls.jsonl`` eq_filter logs."""
    if not results_dir.is_dir():
        raise FileNotFoundError(f"Results directory not found: {results_dir}")

    samples: list[MutantSample] = []
    seen_ids: set[str] = set()
    all_files = sorted(p for p in results_dir.rglob("*") if p.is_file())

    for path in all_files:
        name = path.name.lower()
        if "mutant" not in name:
            continue
        default_project = path.parent.name

        if path.suffix == ".jsonl":
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    continue
                if str(rec.get("status", "survived")).lower() == "killed":
                    continue
                sample = _record_to_sample(rec, default_project)
                if sample.mutant_id and sample.mutant_id not in seen_ids:
                    seen_ids.add(sample.mutant_id)
                    samples.append(sample)
        elif path.suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    if str(row.get("status", "survived")).lower() == "killed":
                        continue
                    sample = _record_to_sample(dict(row), default_project)
                    if sample.mutant_id and sample.mutant_id not in seen_ids:
                        seen_ids.add(sample.mutant_id)
                        samples.append(sample)

    for path in all_files:
        if path.name != "llm_calls.jsonl":
            continue
        default_project = path.parent.name
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            eq_sample = _record_to_eq_filter_sample(
                rec,
                default_project,
                confidence_threshold=confidence_threshold,
            )
            if (
                eq_sample is not None
                and eq_sample.mutant_id
                and eq_sample.mutant_id not in seen_ids
            ):
                seen_ids.add(eq_sample.mutant_id)
                samples.append(eq_sample)

    return samples


def stratified_sample_mutants(
    mutants: Sequence[MutantSample],
    *,
    sample_size: int = 180,
    seed: int = 42,
) -> list[MutantSample]:
    """Draw a deterministic stratified sample across ``(project, predicted_equivalent)`` strata."""
    if sample_size <= 0:
        raise ValueError("sample_size must be positive")
    if len(mutants) <= sample_size:
        return list(mutants)

    rng = random.Random(seed)
    strata: dict[tuple[str, bool], list[MutantSample]] = defaultdict(list)
    for item in mutants:
        strata[(item.project, item.predicted_equivalent)].append(item)

    sorted_keys = sorted(strata.keys())
    for key in sorted_keys:
        rng.shuffle(strata[key])

    total = len(mutants)
    quotas: dict[tuple[str, bool], int] = {}
    remainders: list[tuple[float, tuple[str, bool]]] = []

    for key in sorted_keys:
        exact = sample_size * (len(strata[key]) / total)
        if sample_size >= len(sorted_keys):
            base = min(len(strata[key]), max(1, int(exact)))
        else:
            base = int(exact)
        quotas[key] = base
        remainders.append((exact - int(exact), key))

    # Adjust to exact sample_size
    allocated = sum(quotas.values())
    if allocated < sample_size:
        for _, key in sorted(remainders, key=lambda pair: pair[0], reverse=True):
            if allocated >= sample_size:
                break
            if quotas[key] < len(strata[key]):
                quotas[key] += 1
                allocated += 1
    elif allocated > sample_size:
        for _, key in sorted(remainders, key=lambda pair: pair[0]):
            if allocated <= sample_size:
                break
            if quotas[key] > 1:
                quotas[key] -= 1
                allocated -= 1

    selected: list[MutantSample] = []
    for key in sorted_keys:
        selected.extend(strata[key][: quotas[key]])

    # Fill any remaining slots if caps constrained allocation
    if len(selected) < sample_size:
        selected_ids = {s.mutant_id for s in selected}
        leftovers = [m for m in mutants if m.mutant_id not in selected_ids]
        rng.shuffle(leftovers)
        selected.extend(leftovers[: sample_size - len(selected)])

    rng.shuffle(selected)
    return selected


def save_labels_csv(
    samples: Sequence[MutantSample],
    csv_path: Path,
    *,
    include_context: bool = False,
) -> Path:
    """Persist mutant samples and annotations to CSV."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = CONTEXT_CSV_FIELDNAMES if include_context else CSV_FIELDNAMES
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for item in samples:
            row: dict[str, Any] = {
                "mutant_id": item.mutant_id,
                "project": item.project,
                "module": item.module,
                "line": item.line,
                "original": item.original,
                "mutated": item.mutated,
                "stage1_filtered": str(item.stage1_filtered).lower(),
                "stage2_filtered": str(item.stage2_filtered).lower(),
                "stage2_confidence": f"{item.stage2_confidence:.4f}",
                "predicted_equivalent": str(item.predicted_equivalent).lower(),
                "label": item.label,
                "reason": item.reason,
                "rater": item.rater,
            }
            if include_context:
                row["context_snippet"] = item.context_snippet
                row["slm_counterexample"] = item.slm_counterexample
                row["slm_reason"] = item.slm_reason
            writer.writerow(row)
    return csv_path


def _is_blind_csv(csv_path: Path) -> bool:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
    return "predicted_equivalent" not in header


def _save_blind_labels_csv(samples: Sequence[MutantSample], csv_path: Path) -> Path:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(BLIND_CSV_FIELDNAMES),
            lineterminator="\n",
        )
        writer.writeheader()
        for item in samples:
            writer.writerow(
                {
                    "mutant_id": item.mutant_id,
                    "project": item.project,
                    "module": item.module,
                    "line": item.line,
                    "original": item.original,
                    "mutated": item.mutated,
                    "context_snippet": item.context_snippet,
                    "label": item.label,
                    "reason": item.reason,
                    "rater": item.rater,
                }
            )
    return csv_path


def export_blind_csv(src_csv: Path, out_csv: Path) -> int:
    """Export an unlabeled blind CSV hiding model predictions and SLM rationale."""
    samples = load_labels_csv(src_csv)
    for item in samples:
        item.label = ""
        item.reason = ""
        item.rater = ""
    _save_blind_labels_csv(samples, out_csv)
    return len(samples)


def _col_ref_to_index(cell_ref: str) -> int:
    """Decode an Excel column reference (e.g. ``'I2'`` or ``'AA10'``) into a 0-based index."""
    col_idx = 0
    found = False
    for ch in cell_ref:
        if ch.isalpha():
            col_idx = col_idx * 26 + (ord(ch.upper()) - ord("A") + 1)
            found = True
        else:
            break
    return (col_idx - 1) if found else -1


def _read_xlsx_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    strings: list[str] = []
    for si in root.findall(f"{ns}si"):
        parts = [t.text or "" for t in si.iter(f"{ns}t")]
        strings.append("".join(parts))
    return strings


def _resolve_xlsx_sheet_path(zf: zipfile.ZipFile) -> str:
    """Resolve the ``Mutants`` worksheet (or first sheet) path inside an ``.xlsx`` archive."""
    names = set(zf.namelist())
    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        main_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        rel_targets: dict[str, str] = {}
        for rel in rels_root:
            rid = rel.attrib.get("Id", "")
            target = rel.attrib.get("Target", "").lstrip("/")
            if rid and target:
                rel_targets[rid] = target if target.startswith("xl/") else f"xl/{target}"
        sheets = wb_root.findall(f".//{main_ns}sheet")
        chosen_rid = ""
        for sheet in sheets:
            if sheet.attrib.get("name") == "Mutants":
                chosen_rid = sheet.attrib.get(f"{{{rel_ns}}}id", "")
                break
        if not chosen_rid and sheets:
            chosen_rid = sheets[0].attrib.get(f"{{{rel_ns}}}id", "")
        if chosen_rid in rel_targets and rel_targets[chosen_rid] in names:
            return rel_targets[chosen_rid]
    if "xl/worksheets/sheet1.xml" in names:
        return "xl/worksheets/sheet1.xml"
    for name in sorted(names):
        if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
            return name
    raise ValueError("No worksheet XML found in .xlsx archive.")


def _read_xlsx_rows(xlsx_path: Path) -> list[dict[str, str]]:
    """Read rows from an ``.xlsx`` workbook using only Python stdlib ``zipfile``/``xml``."""
    main_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        shared_strings = _read_xlsx_shared_strings(zf)
        sheet_path = _resolve_xlsx_sheet_path(zf)
        root = ET.fromstring(zf.read(sheet_path))

    parsed_rows: list[list[str]] = []
    for row_el in root.findall(f".//{main_ns}sheetData/{main_ns}row"):
        cells_by_idx: dict[int, str] = {}
        next_idx = 0
        for cell in row_el.findall(f"{main_ns}c"):
            ref = cell.attrib.get("r", "")
            idx = _col_ref_to_index(ref) if ref else next_idx
            if idx < 0:
                idx = next_idx
            next_idx = idx + 1
            ctype = cell.attrib.get("t", "")
            val = ""
            if ctype == "s":
                v_el = cell.find(f"{main_ns}v")
                if v_el is not None and v_el.text is not None:
                    s_idx = int(v_el.text)
                    val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
            elif ctype == "inlineStr":
                is_el = cell.find(f"{main_ns}is")
                if is_el is not None:
                    val = "".join(t.text or "" for t in is_el.iter(f"{main_ns}t"))
            elif ctype == "b":
                v_el = cell.find(f"{main_ns}v")
                val = "true" if (v_el is not None and v_el.text == "1") else "false"
            else:
                v_el = cell.find(f"{main_ns}v")
                val = v_el.text if (v_el is not None and v_el.text is not None) else ""
            cells_by_idx[idx] = val
        if not cells_by_idx:
            continue
        width = max(cells_by_idx) + 1
        parsed_rows.append([cells_by_idx.get(i, "") for i in range(width)])

    if not parsed_rows:
        return []

    headers = [h.strip() for h in parsed_rows[0]]
    out: list[dict[str, str]] = []
    for raw_row in parsed_rows[1:]:
        if not any(cell.strip() for cell in raw_row):
            continue
        rec: dict[str, str] = {}
        for col_idx, header in enumerate(headers):
            if not header:
                continue
            rec[header] = raw_row[col_idx] if col_idx < len(raw_row) else ""
        out.append(rec)
    return out


def load_labels_csv(csv_path: Path) -> list[MutantSample]:
    """Load mutant samples and annotations from CSV or ``.xlsx`` workbook."""
    if csv_path.suffix.lower() == ".xlsx":
        return [_record_to_sample(row, default_project="") for row in _read_xlsx_rows(csv_path)]
    samples: list[MutantSample] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            samples.append(_record_to_sample(dict(row), default_project=""))
    return samples


def interactive_label(
    csv_path: Path,
    *,
    rater: str = "rater1",
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> int:
    """Interactive resumable CLI labeling session; returns number of newly labeled mutants."""
    is_blind = _is_blind_csv(csv_path)
    samples = load_labels_csv(csv_path)
    has_context = any(
        bool(s.context_snippet or s.slm_counterexample or s.slm_reason) for s in samples
    )
    total = len(samples)
    already_done = sum(1 for s in samples if s.label in VALID_LABELS)
    output_fn(f"Loaded {total} mutants ({already_done} already labeled). Rater: {rater}")

    def _persist() -> None:
        if is_blind:
            _save_blind_labels_csv(samples, csv_path)
        else:
            save_labels_csv(samples, csv_path, include_context=has_context)

    newly_labeled = 0
    shortcut_map = {
        "e": "equivalent",
        "equivalent": "equivalent",
        "k": "killable",
        "killable": "killable",
        "u": "unsure",
        "unsure": "unsure",
    }

    for idx, item in enumerate(samples, start=1):
        if item.label in VALID_LABELS:
            continue

        output_fn(
            f"\n[{idx}/{total}] {item.mutant_id} | {item.project} :: {item.module}:{item.line}"
        )
        output_fn(f"  - original: {item.original}")
        output_fn(f"  + mutated : {item.mutated}")
        if item.context_snippet:
            output_fn("  [context]:")
            output_fn(item.context_snippet)

        while True:
            raw = input_fn("Label ([e]quivalent / [k]illable / [u]nsure / [s]kip / [q]uit): ")
            choice = raw.strip().lower()
            if choice in {"q", "quit"}:
                _persist()
                output_fn(f"Saved progress ({newly_labeled} newly labeled). Exiting.")
                return newly_labeled
            if choice in {"s", "skip", ""}:
                break
            if choice in shortcut_map:
                item.label = shortcut_map[choice]
                item.reason = input_fn("Reason (short note): ").strip()
                item.rater = rater
                newly_labeled += 1
                _persist()
                break
            output_fn("Invalid choice. Enter e, k, u, s, or q.")

    _persist()
    output_fn(f"Session complete: {newly_labeled} newly labeled mutants saved to {csv_path}.")
    return newly_labeled


@dataclass(frozen=True)
class LabelEvaluation:
    """Evaluation summary for C2 equivalent mutant filter and optional dual-rater kappa."""

    n_total: int
    n_evaluated: int
    n_unsure: int
    n_unlabeled: int
    c2_metrics: ClassificationMetrics
    kappa: CohenKappaResult | None = None


def evaluate_labels(
    primary_csv: Path,
    *,
    secondary_csv: Path | None = None,
    predictions_csv: Path | None = None,
    out_csv: Path | None = None,
) -> LabelEvaluation:
    """Compute C2 filter Precision/Recall/F1 against human labels and optional Cohen's kappa."""
    primary = load_labels_csv(primary_csv)
    pred_map: dict[str, bool] | None = None
    if predictions_csv is not None:
        pred_map = {s.mutant_id: s.predicted_equivalent for s in load_labels_csv(predictions_csv)}

    n_total = len(primary)
    n_unsure = sum(1 for s in primary if s.label == "unsure")
    n_unlabeled = sum(1 for s in primary if s.label not in VALID_LABELS)

    definitive = [s for s in primary if s.label in {"equivalent", "killable"}]
    if not definitive:
        raise ValueError("No definitive ('equivalent' or 'killable') labels found in primary CSV.")

    y_true = [s.label for s in definitive]
    if pred_map is not None:
        missing = [s.mutant_id for s in definitive if s.mutant_id not in pred_map]
        if missing:
            raise ValueError(
                f"Missing {len(missing)} mutant_id(s) in predictions CSV (e.g. {missing[0]})."
            )
        y_pred = ["equivalent" if pred_map[s.mutant_id] else "killable" for s in definitive]
    else:
        y_pred = ["equivalent" if s.predicted_equivalent else "killable" for s in definitive]
    metrics = classification_metrics(y_true, y_pred, positive_label="equivalent")

    kappa_result: CohenKappaResult | None = None
    if secondary_csv is not None:
        secondary_map = {s.mutant_id: s.label for s in load_labels_csv(secondary_csv)}
        r1: list[str] = []
        r2: list[str] = []
        for s in primary:
            other_label = secondary_map.get(s.mutant_id, "")
            if s.label in VALID_LABELS and other_label in VALID_LABELS:
                r1.append(s.label)
                r2.append(other_label)
        if not r1:
            raise ValueError(
                "No overlapping labeled mutant_ids between primary and secondary CSVs."
            )
        kappa_result = cohens_kappa(r1, r2)

    evaluation = LabelEvaluation(
        n_total=n_total,
        n_evaluated=len(definitive),
        n_unsure=n_unsure,
        n_unlabeled=n_unlabeled,
        c2_metrics=metrics,
        kappa=kappa_result,
    )

    if out_csv is not None:
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        with out_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "n_evaluated",
                    "tp",
                    "fp",
                    "tn",
                    "fn",
                    "precision",
                    "recall",
                    "f1",
                    "accuracy",
                    "cohens_kappa",
                    "kappa_interpretation",
                ],
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerow(
                {
                    "n_evaluated": evaluation.n_evaluated,
                    "tp": metrics.tp,
                    "fp": metrics.fp,
                    "tn": metrics.tn,
                    "fn": metrics.fn,
                    "precision": f"{metrics.precision:.4f}",
                    "recall": f"{metrics.recall:.4f}",
                    "f1": f"{metrics.f1:.4f}",
                    "accuracy": f"{metrics.accuracy:.4f}",
                    "cohens_kappa": f"{kappa_result.kappa:.4f}" if kappa_result else "",
                    "kappa_interpretation": kappa_result.interpretation if kappa_result else "",
                }
            )

    return evaluation


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for sampling, labeling, and evaluating surviving mutants."""
    parser = argparse.ArgumentParser(description="PyMutRoute P4.5 equivalent mutant labeling CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_sample = subparsers.add_parser(
        "sample",
        help="Stratified sample surviving mutants from results/.",
    )
    p_sample.add_argument("--results-dir", type=Path, default=Path("results"))
    p_sample.add_argument(
        "--out",
        type=Path,
        default=Path("experiments/labels/mutants_labeled.csv"),
    )
    p_sample.add_argument("--size", type=int, default=180)
    p_sample.add_argument("--seed", type=int, default=42)
    p_sample.add_argument(
        "--confidence-threshold",
        type=float,
        default=0.70,
        help="Stage 2 confidence threshold for predicted_equivalent (default: 0.70).",
    )
    p_sample.add_argument(
        "--include-context",
        action="store_true",
        help="Include context_snippet, slm_counterexample, and slm_reason columns in output CSV.",
    )

    p_blind = subparsers.add_parser(
        "export-blind",
        help="Export an unlabeled blind CSV hiding model predictions and SLM rationale.",
    )
    p_blind.add_argument("--src", type=Path, required=True)
    p_blind.add_argument("--out", type=Path, required=True)

    p_import_xlsx = subparsers.add_parser(
        "import-xlsx",
        help="Convert a completed blind .xlsx workbook back to blind CSV.",
    )
    p_import_xlsx.add_argument("--xlsx", type=Path, required=True)
    p_import_xlsx.add_argument("--out", type=Path, required=True)

    p_label = subparsers.add_parser("label", help="Interactively label mutants (resumable).")
    p_label.add_argument("csv_path", type=Path)
    p_label.add_argument("--rater", default="rater1")

    p_eval = subparsers.add_parser("evaluate", help="Compute P/R/F1 and optional Cohen's kappa.")
    p_eval.add_argument("primary_csv", type=Path)
    p_eval.add_argument("--secondary-csv", type=Path, default=None)
    p_eval.add_argument(
        "--predictions-csv",
        type=Path,
        default=None,
        help="Ground prediction sheet (used when primary_csv is a blind rater CSV/.xlsx).",
    )
    p_eval.add_argument("--out-csv", type=Path, default=None)

    args = parser.parse_args(argv)

    if args.command == "sample":
        all_mutants = discover_mutants(
            args.results_dir,
            confidence_threshold=args.confidence_threshold,
        )
        sampled = stratified_sample_mutants(all_mutants, sample_size=args.size, seed=args.seed)
        save_labels_csv(sampled, args.out, include_context=args.include_context)
        print(f"Sampled {len(sampled)}/{len(all_mutants)} mutants -> {args.out}")
        return 0

    if args.command == "export-blind":
        count = export_blind_csv(args.src, args.out)
        print(f"Exported {count} unlabeled blind mutants -> {args.out}")
        return 0

    if args.command == "import-xlsx":
        samples = load_labels_csv(args.xlsx)
        _save_blind_labels_csv(samples, args.out)
        print(f"Imported {len(samples)} rows from {args.xlsx} -> {args.out}")
        return 0

    if args.command == "label":
        interactive_label(args.csv_path, rater=args.rater)
        return 0

    evaluation = evaluate_labels(
        args.primary_csv,
        secondary_csv=args.secondary_csv,
        predictions_csv=args.predictions_csv,
        out_csv=args.out_csv,
    )
    m = evaluation.c2_metrics
    print(
        f"Evaluated {evaluation.n_evaluated}/{evaluation.n_total} mutants: "
        f"P={m.precision:.4f} R={m.recall:.4f} F1={m.f1:.4f} Acc={m.accuracy:.4f}"
    )
    if evaluation.kappa is not None:
        print(
            f"Inter-rater Cohen's kappa = {evaluation.kappa.kappa:.4f} "
            f"({evaluation.kappa.interpretation}, n={evaluation.kappa.n_items})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

__all__ = [
    "BLIND_CSV_FIELDNAMES",
    "CONTEXT_CSV_FIELDNAMES",
    "CSV_FIELDNAMES",
    "VALID_LABELS",
    "LabelEvaluation",
    "MutantSample",
    "discover_mutants",
    "evaluate_labels",
    "export_blind_csv",
    "interactive_label",
    "load_labels_csv",
    "main",
    "save_labels_csv",
    "stratified_sample_mutants",
]
