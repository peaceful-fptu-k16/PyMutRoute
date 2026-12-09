# Submission & Defense Checklist (`docs/submission_checklist.md`)

Tài liệu kiểm tra trước khi nộp bài báo hội nghị (APSEC / ASE / SANER) và bảo vệ Đề án Thạc sĩ Kỹ thuật Phần mềm.

---

## 1. Kiểm tra Bài báo (`paper/main.tex` & `paper/main_vi.tex`) — Camera-Ready

- [x] **Thông tin tác giả & Lời cảm ơn:** Đã cập nhật chính thức tác giả **Nguyen Thanh Binh** / **Nguyễn Thanh Bình**, Email `binh25ms13259@fsb.edu.vn`, đơn vị **FPT School of Business and Technology, FPT University, Vietnam**, kèm mục `\section*{Acknowledgment}` / `\section*{Lời cảm ơn}` trong cả `paper/main.tex`, `paper/main_vi.tex`, và `CITATION.cff`.
- [x] **Loại bỏ toàn bộ placeholder:** `0` thẻ `\pmrtodo` hoặc `TODO`, `0` ký hiệu Markdown thô (`**`, backticks) trong toàn bộ các tệp `.tex`.
- [x] **Khớp số liệu với `results/summary/`:** Toàn bộ số liệu khớp trọn bộ **300/300** `rq1.csv`, **26/26** `rq1_bugs.csv`, **180** mẫu `c2_filter_prf.csv`, `rq3_ablation.csv` (`36` dòng), `rq3_sensitivity.csv` (`18` dòng), `rq_predictive_router.csv` (`1,056` symbol), `rq_predictive_router_live.csv` (`84` symbol), `smells_summary.csv` (`300` suites), `test_smells_before_after.csv` (`6` dự án), và `docs/budget.md` (**`$14.9636 / $50.00`**).
- [x] **Kiểm định thống kê & minh bạch khoa học:** Đã bổ sung cột hiệu chỉnh đa so sánh **Holm–Bonferroni ($p_{\text{adj}}$)** và giải thích giới hạn lực thống kê $n=7$ trong `tab:rq1_stats`; giữ nguyên toàn bộ lượt `0%` thô của `mutmut` và `doudizhu`; tách rõ kết quả 300/300 và các mở rộng live P4.4/P4.8/P4.9.
- [x] **Phản biện nội bộ (`P5.2`):** Đã hoàn tất Round 1 (`docs/reviews/paper_round1.md`) và xử lý dứt điểm sang Round 2 (`docs/reviews/paper_round2.md`, `0` 🔴 Major / `0` 🟠 Minor).
- [x] **Biên dịch PDF chuẩn xuất bản (Tectonic XeTeX Docker):** Đã biên dịch thành công cả **`paper/main.pdf`** (tiếng Anh IEEE) và **`paper/main_vi.pdf`** (tiếng Việt IEEE, font Unicode chuẩn), bổ sung sơ đồ vector TikZ/pgfplots, hộp tóm tắt shaded, `table*` toàn chiều rộng và xác minh **0 lỗi tràn lề >2pt**.

---

## 2. Kiểm tra Gói Tái lập (`P5.3`)

- [x] `REPRODUCE.md` cập nhật đúng lệnh Docker `--gen-only` + host `--resume --jobs 4 --no-reuse-pilot`, cùng lệnh ngoại tuyến 1 bước (`make tables`, `make reproduce`).
- [x] `CITATION.cff` hoàn thiện siêu dữ liệu chuẩn CFF 1.2.0 (`v0.1.0`, MIT).
- [x] `scripts/build_replication_manifest.py` sinh và xác minh sạch `results/MANIFEST.sha256` (`60` tạo tác: `benchmarks.lock`, `selected_bugs.csv`, 3 CSV gán nhãn C2, toàn bộ `results/summary/*.csv`, `rq4_failures.md`, `predictive_router.json`, `pareto.svg`, `rq3_sensitivity_heatmap.svg`, `paper/tables/*.tex`).
- [ ] **Khi nộp Double-Blind / Camera-Ready:**
  - Nếu venue yêu cầu URL ẩn danh: đóng gói zip mã nguồn + `results/summary/` + `experiments/labels/` lên *Anonymous GitHub / Figshare / Zenodo* và điền liên kết vào Abstract + Conclusion của `paper/`.
  - Tuyệt đối **không** đưa `.env` hoặc khóa API vào gói nộp (kiểm tra `.gitignore` và chạy `git status --ignored` trước khi nén).

---

## 3. Kiểm tra Quyển Đề án & Slide Bảo vệ (`thesis/`)

- [x] `thesis/ch1_tong_quan.md` – `thesis/ch6_ket_luan.md` đã đồng bộ sạch `300/300`, `26/26` BugsInPy, `180` mẫu C2 ($\kappa = 0,2462 / 0,4773$), `P4.7`, live `P4.4`, live `P4.8` (`84` symbol), live `P4.9` (`$0` API); còn **0 `[TODO]`** và **0 `[CHỜ ...]`**.
- [x] `thesis/slides/defense_slides.md`: Đủ 12 slide chính + 3 slide Q&A dự phòng, kèm sơ đồ kiến trúc Mermaid, thông tin tác giả **Nguyễn Thanh Bình**, và *speaker notes* cho khung 15–20 phút.
- [x] **Biên dịch 2 bản PDF Quyển Đề án Thạc sĩ (Tiếng Việt & Tiếng Anh):** Đã sinh và biên dịch cả **`thesis/de_an_thac_si.pdf`** (từ `thesis/ch1`–`ch6`) và **`thesis/masters_thesis_en.pdf`** (từ `thesis/en/ch1`–`ch6`) qua `scripts/build_thesis_pdf.py --lang both` + `tectonic` với bìa khung đôi FSB–FPT, Lời cảm ơn, Mục lục/Bảng/Hình, 5 sơ đồ TikZ + 2 biểu đồ pgfplots, bảng `tabularx` sạch tràn lề.

---

## 4. Thực nghiệm Live Mở rộng (Hoàn tất 100%)

- [x] Chạy live `P4.4` (ma trận ablation `wo_c1`, `wo_c2_s1`, `wo_c2_s2` × 6 dự án + 6 điểm axial quanh `(k=2, m=1, T=5)`) kèm bảng & `paper/figures/rq3_sensitivity_heatmap.svg`.
- [x] Chạy live kiểm chứng `PredictiveRouterPolicy` (`-20,6%` *wall-clock* latency, `-76,2%` SLM calls) và `TestSmellRefactorer` dưới `RegressionGate` (`9/31` tệp chấp nhận, `-7,89%` smells, `0` hồi quy, `$0,0000` API).
