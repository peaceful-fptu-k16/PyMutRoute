"""Export blind dual-rater C2 v2.0 annotation sheets to formatted Excel (``.xlsx``).

Uses ``openpyxl`` imported dynamically at runtime (for example via ``/usr/bin/python3``
where ``python3-openpyxl`` is installed) so importing this module in environments without
``openpyxl`` does not fail.
"""

from __future__ import annotations

import argparse
import csv
import importlib
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

HEADER_COLUMNS: tuple[str, ...] = (
    "STT",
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

COLUMN_WIDTHS: dict[str, int] = {
    "A": 6,
    "B": 34,
    "C": 18,
    "D": 24,
    "E": 7,
    "F": 36,
    "G": 36,
    "H": 68,
    "I": 15,
    "J": 38,
    "K": 10,
}

FORBIDDEN_BLIND_COLUMNS: frozenset[str] = frozenset(
    {
        "stage1_filtered",
        "stage2_filtered",
        "stage2_confidence",
        "predicted_equivalent",
        "slm_counterexample",
        "slm_reason",
    }
)


def _estimate_row_height(original: str, mutated: str, context: str) -> float:
    def _wrapped_lines(text: str, chars_per_line: int) -> int:
        if not text:
            return 1
        total = 0
        for line in text.splitlines() or [""]:
            total += max(1, math.ceil(len(line) / chars_per_line))
        return total

    max_lines = max(
        _wrapped_lines(original, 34),
        _wrapped_lines(mutated, 34),
        _wrapped_lines(context, 66),
    )
    return float(max(28, min(260, max_lines * 14 + 8)))


def _read_blind_rows(src_csv: Path) -> list[dict[str, str]]:
    with src_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [dict(row) for row in reader]


def _set_text_cell(cell: Any, value: str) -> None:
    cell.value = value
    cell.data_type = "s"
    cell.number_format = "@"


def export_blind_xlsx(src_csv: Path, out_xlsx: Path, *, rater: str = "rater1") -> int:
    """Create a blind, formatted Excel workbook with dropdown validation and live counters."""
    openpyxl: Any = importlib.import_module("openpyxl")
    styles: Any = importlib.import_module("openpyxl.styles")
    dataval: Any = importlib.import_module("openpyxl.worksheet.datavalidation")
    formatting: Any = importlib.import_module("openpyxl.formatting.rule")

    rows = _read_blind_rows(src_csv)
    n_rows = len(rows)
    last_row = max(2, n_rows + 1)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Mutants"

    thin_side = styles.Side(border_style="thin", color="D9D9D9")
    border = styles.Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    header_fill = styles.PatternFill("solid", fgColor="1F4E78")
    header_font = styles.Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = styles.Font(name="Calibri", size=10, color="1F1F1F")
    code_font = styles.Font(name="Consolas", size=10, color="1F1F1F")
    edit_fill = styles.PatternFill("solid", fgColor="FFF8E7")
    rater_fill = styles.PatternFill("solid", fgColor="F2F7F2")

    ws.append(list(HEADER_COLUMNS))
    ws.row_dimensions[1].height = 24
    for col_idx in range(1, len(HEADER_COLUMNS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = styles.Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border

    for row_offset, rec in enumerate(rows, start=1):
        excel_row = row_offset + 1
        line_raw = str(rec.get("line", "0")).strip()
        line_val = int(line_raw) if line_raw.isdigit() else 0
        original = str(rec.get("original", ""))
        mutated = str(rec.get("mutated", ""))
        context = str(rec.get("context_snippet", ""))

        c_stt = ws.cell(row=excel_row, column=1, value=row_offset)
        c_stt.font = body_font
        c_stt.alignment = styles.Alignment(horizontal="center", vertical="top")
        c_stt.border = border

        for col_idx, key in (
            (2, "mutant_id"),
            (3, "project"),
            (4, "module"),
        ):
            cell = ws.cell(row=excel_row, column=col_idx)
            _set_text_cell(cell, str(rec.get(key, "")))
            cell.font = body_font
            cell.alignment = styles.Alignment(horizontal="left", vertical="top", wrap_text=True)
            cell.border = border

        c_line = ws.cell(row=excel_row, column=5, value=line_val)
        c_line.font = body_font
        c_line.alignment = styles.Alignment(horizontal="right", vertical="top")
        c_line.border = border

        for col_idx, text in ((6, original), (7, mutated), (8, context)):
            cell = ws.cell(row=excel_row, column=col_idx)
            _set_text_cell(cell, text)
            cell.font = code_font
            cell.alignment = styles.Alignment(horizontal="left", vertical="top", wrap_text=True)
            cell.border = border

        # Keep label and reason strictly blank so no human labels are fabricated.
        c_label = ws.cell(row=excel_row, column=9)
        _set_text_cell(c_label, "")
        c_label.font = styles.Font(name="Calibri", size=10, bold=True)
        c_label.fill = edit_fill
        c_label.alignment = styles.Alignment(horizontal="center", vertical="top")
        c_label.border = border

        c_reason = ws.cell(row=excel_row, column=10)
        _set_text_cell(c_reason, "")
        c_reason.font = body_font
        c_reason.fill = edit_fill
        c_reason.alignment = styles.Alignment(horizontal="left", vertical="top", wrap_text=True)
        c_reason.border = border

        c_rater = ws.cell(row=excel_row, column=11)
        _set_text_cell(c_rater, rater)
        c_rater.font = body_font
        c_rater.fill = rater_fill
        c_rater.alignment = styles.Alignment(horizontal="center", vertical="top")
        c_rater.border = border

        ws.row_dimensions[excel_row].height = _estimate_row_height(original, mutated, context)

    for col_letter, width in COLUMN_WIDTHS.items():
        ws.column_dimensions[col_letter].width = width

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:K{last_row}"

    label_range = f"I2:I{last_row}"
    dv = dataval.DataValidation(
        type="list",
        formula1='"equivalent,killable,unsure"',
        allow_blank=True,
    )
    dv.promptTitle = "Nhãn đột biến"
    dv.prompt = "Chọn 1 trong 3 nhãn: equivalent, killable, unsure"
    dv.errorTitle = "Giá trị không hợp lệ"
    dv.error = "Vui lòng chọn đúng 1 trong 3 nhãn: equivalent, killable, unsure"
    ws.add_data_validation(dv)
    dv.add(label_range)

    cf_specs = (
        ("killable", "E2EFDA", "274E13"),
        ("equivalent", "FCE4D6", "833C0C"),
        ("unsure", "FFF2CC", "7F6000"),
    )
    for token, bg_hex, fg_hex in cf_specs:
        rule = formatting.CellIsRule(
            operator="equal",
            formula=[f'"{token}"'],
            fill=styles.PatternFill("solid", fgColor=bg_hex),
            font=styles.Font(name="Calibri", size=10, bold=True, color=fg_hex),
        )
        ws.conditional_formatting.add(label_range, rule)

    # Sheet 2: Vietnamese instructions + live Excel progress formulas.
    ws_guide = wb.create_sheet(title="Huong_dan")
    title_font = styles.Font(name="Calibri", size=14, bold=True, color="1F4E78")
    sec_font = styles.Font(name="Calibri", size=11, bold=True, color="1F4E78")

    ws_guide["A1"] = f"HƯỚNG DẪN CHẤM KÉP MÙ C2 v2.0 ({rater.upper()})"
    ws_guide["A1"].font = title_font
    ws_guide.merge_cells("A1:C1")

    ws_guide["A3"] = "Nguyên tắc độc lập (Bắt buộc)"
    ws_guide["A3"].font = sec_font
    rules = (
        "1. Chỉ làm việc trên tab Mutants; điền 2 cột màu vàng: label (chọn dropdown) và "
        "reason (ghi chú ngắn).",
        "2. Cột rater đã điền sẵn tên người chấm; không xóa hoặc sửa cột mutant_id.",
        "3. Không mở tệp v2_mutants_sample_164_context.csv và không trao đổi với người chấm "
        "còn lại cho tới khi khóa file.",
        "4. Lưu lại đúng định dạng .xlsx (không cần xuất CSV); sau khi chấm xong gửi lại "
        "file cho hệ thống chấm Cohen's kappa.",
    )
    for idx, line in enumerate(rules, start=4):
        ws_guide[f"A{idx}"] = line
        ws_guide[f"A{idx}"].font = body_font
        ws_guide.merge_cells(f"A{idx}:C{idx}")
        ws_guide[f"A{idx}"].alignment = styles.Alignment(wrap_text=True, vertical="top")
        ws_guide.row_dimensions[idx].height = 22

    ws_guide["A9"] = "Quy ước 3 nhãn"
    ws_guide["A9"].font = sec_font
    rubric_headers = ("Nhãn (label)", "Ý nghĩa", "Khi nào chọn")
    for col_i, h_text in enumerate(rubric_headers, start=1):
        c = ws_guide.cell(row=10, column=col_i, value=h_text)
        c.fill = header_fill
        c.font = header_font
        c.alignment = styles.Alignment(horizontal="center", vertical="center")
        c.border = border

    rubric_rows = (
        (
            "equivalent",
            "Đột biến tương đương",
            "Không tồn tại đầu vào hợp lệ nào làm thay đổi hành vi quan sát được "
            "(giá trị trả về, trạng thái, ngoại lệ, logger nghiệp vụ).",
        ),
        (
            "killable",
            "Có thể giết được",
            "Tồn tại ít nhất 1 đầu vào/trạng thái tạo khác biệt hành vi quan sát được "
            "(kể cả khi bộ test hiện tại chưa chạm tới).",
        ),
        (
            "unsure",
            "Chưa chắc chắn",
            "Ngữ cảnh context_snippet chưa đủ để kết luận chắc chắn.",
        ),
    )
    for offset, (lbl, meaning, when) in enumerate(rubric_rows, start=11):
        for col_i, text in enumerate((lbl, meaning, when), start=1):
            c = ws_guide.cell(row=offset, column=col_i, value=text)
            c.font = styles.Font(name="Calibri", size=10, bold=(col_i == 1))
            c.alignment = styles.Alignment(wrap_text=True, vertical="top")
            c.border = border
        ws_guide.row_dimensions[offset].height = 34

    ws_guide["A15"] = "4 mẫu Hard Non-Equivalent Veto Guards (kiểm tra nhanh — thường là killable)"
    ws_guide["A15"].font = sec_font
    ws_guide.merge_cells("A15:C15")
    veto_notes = (
        "• Đổi None hoặc hằng số trả về/so sánh (None ↔ ''/0/False, == ↔ !=, < ↔ <=).",
        "• Thay đổi loại hoặc thông điệp ngoại lệ raise ...Error('...').",
        "• Thay đổi khóa dict hoặc chuỗi literal nghiệp vụ / tên cờ trạng thái.",
        "• Thay đổi giá trị mặc định của tham số hàm/phương thức (def f(x=1) → def f(x=2)).",
    )
    for idx, line in enumerate(veto_notes, start=16):
        ws_guide[f"A{idx}"] = line
        ws_guide[f"A{idx}"].font = body_font
        ws_guide.merge_cells(f"A{idx}:C{idx}")
        ws_guide[f"A{idx}"].alignment = styles.Alignment(wrap_text=True, vertical="top")
        ws_guide.row_dimensions[idx].height = 20

    ws_guide["A21"] = "Tiến độ chấm trực tiếp (tự cập nhật)"
    ws_guide["A21"].font = sec_font
    ws_guide.merge_cells("A21:B21")

    for col_i, h_text in enumerate(("Chỉ số", "Số lượng"), start=1):
        c = ws_guide.cell(row=22, column=col_i, value=h_text)
        c.fill = header_fill
        c.font = header_font
        c.alignment = styles.Alignment(horizontal="center", vertical="center")
        c.border = border

    formulas = (
        ("Tổng số mẫu", f"=COUNTA(Mutants!B2:B{last_row})"),
        ("Đã chấm", f"=COUNTA(Mutants!I2:I{last_row})"),
        ("Còn lại", f"=COUNTA(Mutants!B2:B{last_row})-COUNTA(Mutants!I2:I{last_row})"),
        ("equivalent", f'=COUNTIF(Mutants!I2:I{last_row},"equivalent")'),
        ("killable", f'=COUNTIF(Mutants!I2:I{last_row},"killable")'),
        ("unsure", f'=COUNTIF(Mutants!I2:I{last_row},"unsure")'),
    )
    for offset, (label_text, formula) in enumerate(formulas, start=23):
        c_name = ws_guide.cell(row=offset, column=1, value=label_text)
        c_val = ws_guide.cell(row=offset, column=2, value=formula)
        c_name.font = body_font
        c_val.font = styles.Font(name="Calibri", size=10, bold=True)
        c_name.border = border
        c_val.border = border
        c_val.alignment = styles.Alignment(horizontal="right", vertical="center")

    ws_guide["A30"] = (
        "Lưu ý thống kê: 164 mẫu thực tế của v2_full đều có dự đoán âm tính (0/549 dương tính "
        "ở Tầng 2), nên kết quả chấm kép đo chính xác Cohen's kappa, tỷ lệ đồng thuận, NPV, "
        "Specificity và tỷ lệ FN thực tế. Chỉ số Precision = TP/(TP+FP) = 0/0 không xác định "
        "trên tập toàn âm tính (được báo cáo song song qua kiểm toán phản chứng 180 đột biến vàng)."
    )
    ws_guide["A30"].font = styles.Font(name="Calibri", size=9, italic=True, color="595959")
    ws_guide.merge_cells("A30:C30")
    ws_guide["A30"].alignment = styles.Alignment(wrap_text=True, vertical="top")
    ws_guide.row_dimensions[30].height = 44

    ws_guide.column_dimensions["A"].width = 24
    ws_guide.column_dimensions["B"].width = 24
    ws_guide.column_dimensions["C"].width = 68

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_xlsx)
    return n_rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export blind C2 v2.0 annotation sheet CSV to formatted Excel (.xlsx)."
    )
    parser.add_argument("--src", type=Path, required=True, help="Input blind CSV path.")
    parser.add_argument("--out", type=Path, required=True, help="Output .xlsx workbook path.")
    parser.add_argument("--rater", default="rater1", help="Pre-filled rater identifier.")
    args = parser.parse_args(argv)

    count = export_blind_xlsx(args.src, args.out, rater=args.rater)
    print(f"Exported {count} unlabeled blind mutants -> {args.out} (rater={args.rater})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
