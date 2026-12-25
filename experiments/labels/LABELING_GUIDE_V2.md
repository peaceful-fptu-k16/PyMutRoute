# Hướng dẫn gán nhãn kép mù cho Bộ lọc Đột biến Tương đương C2 v2.0 (`V2.2.3`)

Bộ tài liệu này giúp **2 người chấm độc lập** (`rater1`, `rater2`) gán nhãn mù trên **164 đột biến sống sót** từ pha thực nghiệm `v2_main/v2_full` (`seed=42`) mà **không bị thiên lệch mỏ neo** (*anchoring bias*).

## 1. Các tệp dữ liệu

| Tệp | Vai trò | Ghi chú |
| --- | --- | --- |
| `v2_blind_rater1.xlsx` | **Phiếu chấm Excel của Người chấm 1** (khuyên dùng) | Tab `Mutants` (dropdown `equivalent`/`killable`/`unsure`, tô màu tự động, code `Consolas`, `rater1` điền sẵn) + tab `Huong_dan` có công thức đếm tiến độ |
| `v2_blind_rater2.xlsx` | **Phiếu chấm Excel của Người chấm 2** (khuyên dùng) | Giống hệt `v2_blind_rater1.xlsx`, `rater2` điền sẵn; đã ẩn toàn bộ dự đoán & lý do của SLM |
| `v2_blind_rater1.csv` / `v2_blind_rater2.csv` | Bản CSV mù tương ứng | Dùng khi muốn chấm qua CLI tương tác hoặc công cụ văn bản |
| `v2_mutants_sample_164_context.csv` | Bảng gốc đối chiếu dự đoán C2 v2 (**không mở khi đang chấm**) | Đầy đủ `predicted_equivalent`, `stage2_confidence`, `slm_counterexample`, `slm_reason` |

> **Nguyên tắc độc lập:** Hai người chấm làm việc tách biệt, không trao đổi trước khi khóa file và **không mở** `v2_mutants_sample_164_context.csv` cho tới khi hoàn tất gán nhãn.

## 2. Quy ước 3 nhãn

| Nhãn (`label`) | Nghĩa | Khi nào chọn |
| --- | --- | --- |
| `equivalent` | Đột biến tương đương | **Không tồn tại** đầu vào hợp lệ nào làm thay đổi hành vi quan sát được (giá trị trả về, trạng thái biến/thuộc tính, ngoại lệ, giá trị `logger` nghiệp vụ). |
| `killable` | Có thể giết được | **Tồn tại ít nhất 1 đầu vào/trạng thái** tạo khác biệt hành vi quan sát được (kể cả khi bộ test hiện tại chưa kiểm tới). |
| `unsure` | Chưa chắc chắn | Ngữ cảnh `context_snippet` không đủ để kết luận an toàn (ví dụ gọi hàm ngoại vi khó xác minh). |

## 3. Bốn mẫu Hard Non-Equivalent Veto Guards (gợi ý kiểm tra nhanh)

Trước khi gán `equivalent`, hãy tự hỏi đột biến có rơi vào 1 trong 4 mẫu **hầu như luôn là `killable`** dưới đây không:

1. **Đổi `None` hoặc hằng số trả về/so sánh** (`None` ↔ `""`/`0`/`False`, `x == y` ↔ `x != y`, đổi ngưỡng biên `<` ↔ `<=`).
2. **Thay đổi ngoại lệ `raise ...Error("...")`** (đổi loại ngoại lệ hoặc đổi thông điệp lỗi quan sát được).
3. **Thay đổi khóa `dict` hoặc chuỗi literal nghiệp vụ** (khóa truy cập, định dạng trả về, tên cờ/trạng thái).
4. **Thay đổi giá trị mặc định của tham số hàm/phương thức** (`def f(x=1)` → `def f(x=2)` hoặc `None`).

## 4. Ba cách gán nhãn

### Cách 1: Microsoft Excel / Google Sheets (`.xlsx` — giống bản 1, tiện nhất)
1. Mở `experiments/labels/v2_blind_rater1.xlsx` (hoặc bản trên Google Drive trong thư mục `PyMutRoute_v2_main`) cho Người 1, và `v2_blind_rater2.xlsx` cho Người 2.
2. Trên tab `Mutants`, chỉ cần điền **2 cột màu vàng**:
   - `label`: bấm dropdown chọn `equivalent` / `killable` / `unsure` (tự tô màu xanh/cam/vàng).
   - `reason`: ghi chú ngắn (có thể kèm phản ví dụ nếu chọn `killable`).
3. Cột `rater` đã điền sẵn `rater1` / `rater2`; **không xóa hoặc sửa cột `mutant_id`**.
4. Theo dõi tiến độ trực tiếp ở tab `Huong_dan` (công thức `COUNTA`/`COUNTIF`).
5. **Lưu lại đúng `.xlsx`** (không cần chuyển sang CSV) — gửi lại cả 2 file `.xlsx` là chấm điểm được ngay.

### Cách 2: Chuyển đổi CSV hoặc sinh lại `.xlsx` (nếu cần)
```bash
# Sinh lại file Excel mù từ CSV (dùng /usr/bin/python3 có python3-openpyxl)
/usr/bin/python3 experiments/labels/export_excel.py \
  --src experiments/labels/v2_blind_rater1.csv \
  --out experiments/labels/v2_blind_rater1.xlsx \
  --rater rater1

# Chuyển file .xlsx đã chấm về CSV mù (không cần openpyxl)
.venv/bin/python -m experiments.labels.label_mutants import-xlsx \
  --xlsx experiments/labels/v2_blind_rater1.xlsx \
  --out experiments/labels/v2_blind_rater1.csv
```

### Cách 3: CLI tương tác trên CSV (tự lưu tiến độ)
```bash
# Người chấm 1
.venv/bin/python -m experiments.labels.label_mutants label \
  experiments/labels/v2_blind_rater1.csv --rater rater1

# Người chấm 2
.venv/bin/python -m experiments.labels.label_mutants label \
  experiments/labels/v2_blind_rater2.csv --rater rater2
```

Phím tắt: `e` = `equivalent`, `k` = `killable`, `u` = `unsure`, `s` = bỏ qua tạm, `q` = lưu và thoát. CLI tự giữ nguyên lược đồ cột mù (không lộ dự đoán SLM).

## 5. Lệnh chấm điểm trực tiếp từ `.xlsx` (hoặc `.csv`)

```bash
.venv/bin/python -m experiments.labels.label_mutants evaluate \
  experiments/labels/v2_blind_rater1.xlsx \
  --secondary-csv experiments/labels/v2_blind_rater2.xlsx \
  --predictions-csv experiments/labels/v2_mutants_sample_164_context.csv \
  --out-csv results/summary/v2_c2_dual_rater_164.csv
```

*(Đọc trực tiếp `.xlsx` bằng thư viện chuẩn Python `zipfile`/`xml` — không cần cài `openpyxl` trong `.venv`.)*

## 6. Lưu ý thống kê quan trọng (minh bạch khoa học)

Trên toàn bộ 60 lượt thực tế `v2_main/v2_full` (`27.546` đột biến), gợi nhắc *counterexample-first* khiến C2 Tầng 2 cực kỳ bảo thủ: **tất cả 164 mẫu trong `v2_mutants_sample_164_context.csv` đều có `predicted_equivalent = false`** (`0/549` dương tính thực tế). Vì vậy:

- Bộ 164 mẫu này đo chính xác: **độ đồng thuận liên người chấm Cohen's $\kappa$** (mục tiêu $\ge 0,60$), **tỷ lệ đồng thuận (%)**, **NPV / Specificity**, và **tỷ lệ FN thực tế của C2 Tầng 2** (bao nhiêu đột biến thực sự tương đương bị Tầng 2 bỏ sót).
- Chỉ số **`Precision = TP / (TP + FP) = 0 / 0` không xác định** trên tập toàn âm tính (`predicted_equivalent = false`). Trong bài báo/đề án, `Precision` được báo cáo song song qua kiểm toán phản chứng trên 180 đột biến vàng (`33,33% → 58,33%` / `63,64%`, `0` FN mới) tại `results/summary/v2_c2_filter_audit.csv`. Nếu muốn đo lại `Precision` mới bằng 2 người chấm độc lập cho v2.0, cần bổ sung mẫu có cả dự đoán dương tính (ví dụ xuất bản mù kèm ngữ cảnh của tập 180 đột biến vàng v1.0).
