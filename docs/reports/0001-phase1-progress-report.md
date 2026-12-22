# Báo cáo tiến độ Đề án — Hoàn thành Phase 1 (Khảo sát & Benchmark)

**Học viên:** Nguyễn Thanh Bình · **GVHD:** `<Họ tên>` · **Ngày báo cáo:** 2026-11-27
**Đề tài:** Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến

## 1. Công việc đã hoàn thành (Phase 0 & Phase 1)
| Task | Kết quả | Minh chứng |
|---|---|---|
| P0.1–P0.11 | Hoàn thiện hạ tầng repo, 6 skill, 5 agent, playbook, thẻ task P0–P5, CI & script kiểm tra tự động (`make verify`) | `docs/ROADMAP.md`, `scripts/verify_repo.py` |
| P1.1 | Rà soát & kiểm chứng **34 bài báo SOTA** (2015–2026), tạo 10 paper notes chi tiết và 34 mục BibTeX; xác nhận **0 va chạm mức cao** với tổ hợp C1+C2+C3 trên Python | `docs/related_work.md`, `paper/refs.bib`, `docs/notes/papers/` |
| P1.2 | Xác minh nguồn tải chính thức, commit khóa và license cho 6 bộ benchmark/baseline (`MultiFileTest/ProjectTest`, `CoverUp`, `BugsInPy`, `SWT-bench`, `Pynguin`, `mutmut`/`pytest-cov`) | `experiments/benchmarks.md` |
| P1.3 | Build Docker `pymutroute-bench:py311` (`--network=none`), tải và kiểm chứng **20/20 dự án Python** của `MultiFileTest` (122 tệp `.py`, 13.092 LOC) | `experiments/docker/Dockerfile`, `experiments/benchmarks.lock` |
| P1.4 | Chạy pilot `pytest-cov` + `mutmut 3.8.1` trên 3 dự án (`slugify`, `blackjack`, `fuzzywuzzy`) | `results/20261128-0456-mutmut-pilot-projecttest/` |
| P1.5 | Chạy baseline `Pynguin 0.48.0` trên 3 dự án pilot | `results/20261128-0504-pynguin-pilot-projecttest/` |
| P1.7 | Sàng lọc 46 bug `BugsInPy` → chốt & kiểm chứng **26/26 bug (100% PASS fixed / FAIL buggy)** thuộc 6 dự án thuần Python (`tqdm`, `youtube-dl`, `black`, `thefuck`, `httpie`, `PySnooper`) | `experiments/bugs/selected_bugs.csv`, `results/20261128-0532-bugsinpy-verify-selected/` |
| P1.8 | Hoàn thành bản nháp Chương 1 (~14–18 trang A4, trích dẫn 34/34 nguồn) và mục *Related Work* tiếng Anh chuẩn IEEE (~1,35 trang 2 cột) | `thesis/ch1_tong_quan.md`, `paper/sections/related_work.tex` |

## 2. Kết quả thực nghiệm sơ bộ chính
- **Tốc độ `mutmut 3.8.1` (`20261128-0456-mutmut-pilot-projecttest`):** trung bình **~16 giây/dự án**; tùy chọn `mutate_only_covered_lines = true` giảm **32,3% – 46,4%** số đột biến trên dòng chưa phủ.
- **Baseline `Pynguin 0.48.0` (`20261128-0504-pynguin-pilot-projecttest`):**
  - `fuzzywuzzy`: Line Coverage **97,56%** nhưng Mutation Score toàn dự án chỉ **48,30%** (minh chứng khoảng trống coverage–mutation cho C2).
  - `blackjack` (OOP đa tệp): Line Coverage **47,18%**, Branch Coverage **15,15%**, Mutation Score **13,32%**.
  - `slugify`: Pass Rate **0%** do lỗi shadow tên module/import nội bộ (minh chứng vai trò của C1).
- **Tập lỗi thực tế (`20261128-0532-bugsinpy-verify-selected`):** **26/26 bug** (gồm 2 bug đa tệp `tqdm#2`, `httpie#2`) tái lập sạch 100% theo giao thức kiểm thử hồi quy (*PASS trên fixed, FAIL trên buggy*).

## 3. Khó khăn & hướng xử lý
- **Bất đồng nhất import trong `MultiFileTest` (`R10`) và môi trường Python 3.8 của `BugsInPy` (`R12`):** đã chuẩn hóa qua `conftest.py` (cô lập `sys.path` cho `mutmut`) và `uv` venv riêng theo từng dự án (`checkout_and_verify.py`). Ở Phase 2, `runner/` sẽ hỗ trợ tham số `python_executable`.
- **Chưa chạy P1.6 (baseline `CoverUp`):** tạm dời sang đầu Phase 2 khi cấu hình xong khóa API ở P0.6.

## 4. Kế hoạch kỳ tới (Phase 2 — Tuần 5–10)
- Xây dựng lõi package `pymutroute`: `config`/`types`/`logging_utils` (P2.1), `ModelClient` + fake client (P2.2), `Sandbox Runner` (P2.3), `Context Slicer` C1 (P2.4), `Agent Loop` (P2.5), `Mutation + Bộ lọc Equivalent 2 tầng` C2 (P2.6–P2.7), `Cascaded Router` C3 (P2.8), và chạy tích hợp E2E + baseline `CoverUp` (P1.6, P2.9).

## 5. Câu hỏi xin ý kiến thầy/cô
- Kính nhờ thầy/cô góp ý về tên đề tài tiếng Việt, 3 đóng góp cốt lõi (C1–C3) và phạm vi benchmark trong bản nháp Chương 1 (`thesis/ch1_tong_quan.md`).

*Tiến độ tổng: Hoàn thành Phase 1 / 5 · Chi phí API đã dùng: \$0.00 / \$50.00*
