# ROADMAP — PyMutRoute

> Nguồn sự thật về tiến độ (`v0.1.0`). Bản nâng cấp `v0.2.0` xem tại [ROADMAP_V2.md](ROADMAP_V2.md). Ký hiệu: `[ ]` chưa làm · `[~]` đang làm · `[x]` xong · `[!]` bị chặn.
> Mốc khởi động: 2026-11-30 (Tuần 1). Mục tiêu nộp: APSEC 2027 / ASE 2027 Tool Track (tháng 6–7/2027).

## P0 — Hạ tầng dự án (Tuần 0)
- [x] P0.1 Khởi tạo repo, cấu trúc thư mục, git (2026-11-27)
- [x] P0.2 Bộ skill dự án (`.agents/skills/`) (2026-11-27)
- [x] P0.3 Bộ agent dự án (`.agents/agents/`) (2026-11-27)
- [x] P0.4 Đề cương + ROADMAP + log templates (2026-11-27)
- [ ] P0.5 Duyệt đề tài với GVHD (người dùng)
- [x] P0.6 Cấu hình endpoint SLM (Colab GPU T4 Ollama `qwen2.5-coder:7b-instruct`) + khóa API LLM (`deepseek-v4-pro`) qua `.env` (`make check-models` xanh cả 2 tier) (2026-11-27)
- [x] P0.7 Công cụ dev chuẩn (`pyproject.toml`, `Makefile`, CI, smoke test) (2026-11-27)
- [x] P0.8 Playbook điều phối + 6 mẫu tài liệu (`.agents/PLAYBOOK.md`, `.agents/templates/`) (2026-11-27)
- [x] P0.9 Thẻ task chi tiết cho P0–P5 (`docs/phases/P0.md`–`P5.md`) (2026-11-27)
- [x] P0.10 Tài liệu hỗ trợ (`glossary.md`, `budget.md`, `risks.md`) (2026-11-27)
- [x] P0.11 Script tự kiểm tra toàn vẹn repo (`scripts/verify_repo.py`, `make verify`) (2026-11-27)

## P1 — Khảo sát & Benchmark (Tuần 1–4) · pmr-researcher, pmr-experimenter
- [x] P1.1 Rà soát SOTA toàn diện → `docs/related_work.md`, `paper/refs.bib`, cập nhật bảng so sánh (2026-11-27)
- [x] P1.2 Xác định nguồn tải + license: ProjectTest/MultiFileTest, CoverUp benchmark, BugsInPy, SWT-bench (2026-11-27)
- [x] P1.3 Dockerfile môi trường thực nghiệm; cài 20 dự án Python ProjectTest, ghi commit hash (2026-11-27)
- [x] P1.4 Chạy thử pytest-cov + mutmut trên 2–3 dự án pilot (đo thời gian, số mutant) (2026-11-27)
- [x] P1.5 Cài & chạy baseline Pynguin trên pilot (2026-11-27)
- [x] P1.6 Cài & chạy baseline CoverUp trên pilot (ước tính chi phí) (2026-11-28)
- [x] P1.7 Chọn 20–30 bug BugsInPy/SWT-bench tái lập được (2026-11-27)
- [x] P1.8 Viết chương 1 (Tổng quan) bản nháp · review bởi pmr-reviewer (2026-11-27)

## P2 — Lõi Engine (Tuần 5–10) · pmr-engineer
- [x] P2.1 Package skeleton, config YAML, logging JSONL, CI (ruff/mypy/pytest) (2026-11-27)
- [x] P2.2 `models/`: ModelClient (OpenAI-compatible) + đếm token/chi phí + fake client (2026-11-27)
- [x] P2.3 `runner/`: sandbox pytest + coverage, timeout, parse kết quả (2026-11-27)
- [x] P2.4 `slicer/` (C1): AST + call-graph liên tệp, CodeContext tối thiểu (2026-11-27)
- [x] P2.5 `agent/`: vòng lặp sinh → chạy → sửa → tăng coverage (single-tier) (2026-11-27)
- [x] P2.6 `mutation/`: mutmut trên dòng đã phủ + Stage 1 luật AST (C2) (2026-11-27)
- [x] P2.7 `mutation/`: Stage 2 SLM classifier (C2) (2026-11-27)
- [x] P2.8 `router/` (C3): cascaded policy k, m, T + chế độ slm_only/llm_only (2026-11-27)
- [x] P2.9 Tích hợp end-to-end trên 1 dự án pilot · review pmr-reviewer (2026-11-27)

## P3 — Sản phẩm KTPM (Tuần 11–14) · pmr-engineer
- [x] P3.1 CLI `pymutroute` (typer + rich) (2026-11-27)
- [x] P3.2 GitHub Action (chạy trên PR, comment báo cáo) (2026-11-27)
- [x] P3.3 Dashboard Streamlit/FastAPI (call-graph, coverage, mutation, chi phí) (2026-11-27)
- [x] P3.4 Tài liệu thiết kế KTPM: use case, UML, kiến trúc (phục vụ chương 2, 4) (2026-11-27)
- [x] P3.5 Test & đóng gói (pip installable), README (2026-11-27)

## P4 — Thực nghiệm (Tuần 15–19) · pmr-experimenter
- [x] P4.0 Kế hoạch chạy & ước tính chi phí (`experiments/plan_p4.md`, chờ người dùng duyệt + P0.6) (2026-11-27)
- [x] P4.1 RQ1 full run (20 dự án ProjectTest × 5 phương pháp × 3 seed = 300/300 tổ hợp → `results/summary/rq1.csv`, cập nhật `run_p4_3.py`) (2026-12-08)
- [x] P4.2 RQ1 real-bug detection (26/26 BugsInPy: PyMutRoute-full **15/26 = 57.7%** vs CoverUp **2/26 = 7.7%**) (2026-11-29)
- [x] P4.3 RQ2 chi phí + Pareto (`results/summary/rq2_cost.csv`, `pareto_frontier.csv`, `paper/figures/pareto.svg`, `rq1_rq2_stats.csv`, 6 cặp bảng LaTeX/Markdown) (2026-11-29)
- [x] P4.4 RQ3 ablation + sensitivity (`wo_c1`, `wo_c2_s1`, `wo_c2_s2` × 6 dự án Đợt 1 = 18/18 tổ hợp, 252 symbol + 6 điểm axial quanh `(k=2, m=1, T=5)` × 3 dự án = 18/18 ô → `rq3_ablation.csv`, `rq3_sensitivity.csv`, `rq3_sensitivity_heatmap.svg`) (2026-12-09)
- [x] P4.5 Gán nhãn 150–200 mutant, P/R/F1 bộ lọc C2 (`180` mẫu: P=33.33% R=77.78% F1=46.67% Acc=91.11%, Cohen's κ=0.2462 fair / 0.4773 moderate trên 158 mẫu dứt khoát → `results/summary/c2_filter_prf.csv`) (2026-12-08)
- [x] P4.6 RQ4 phân tích lỗi (`results/summary/rq4_failures.md`, Seed 42 + 26 BugsInPy + C2 FP/FN) (2026-12-08)
- [x] P4.7 Kiểm định thống kê, bảng/hình tự động · review pmr-reviewer (`run_p4_3.py` 7 họ độc lập + `rq1_rq2_stats.csv` + 21 cặp bảng LaTeX/Markdown + `pareto.svg`, `Makefile tables`) (2026-12-08)
- [x] P4.8 Predictive router (XGBoost) thay ngưỡng cố định k, m, T (`PredictiveRouterPolicy` + tests + 3-seed LOFO CV 1.056 symbol: Accuracy `95,36%`, PR-AUC `0,9798`, tránh `1.975` lượt SLM thừa → `rq_predictive_router.csv`; kiểm chứng **live** 6 dự án / 84 symbol: giảm `76,2%` SLM calls & `20,6%` wall-clock latency → `rq_predictive_router_live.csv`) (2026-12-09)
- [x] P4.9 Phát hiện (AST) & tái cấu trúc test smells bằng SLM cục bộ có Regression Gate (`smells/` + tests + kiểm toán 300 bộ test P4.1: `full 1,0252` vs `coverup 1,4712` smell/test → `smells_summary.csv`; tái cấu trúc **live** bằng SLM 7B `$0` API: Gate nhận `9/31` tệp, giảm `-7,89%` smells [`621->572`], bảo toàn 100% pass/cov/MS trên 6/6 dự án → `test_smells_before_after.csv`) (2026-12-09)

## P5 — Viết & Nộp (Tuần 20–24) · pmr-writer
- [x] P5.1 Paper EN bản nháp đầy đủ (`paper/main.tex` + `sections/*.tex`, trọn bộ số liệu 300/300, BugsInPy, C2, P4.8/P4.9, 0 TODO) (2026-12-08)
- [x] P5.2 Phản biện mô phỏng 3 reviewer → sửa (`docs/reviews/paper_round1.md` & `paper_round2.md`, hiệu chỉnh Holm–Bonferroni + chặn biên FP C2, đạt 0 🔴 / 0 🟠) (2026-12-08)
- [x] P5.3 Replication package (`REPRODUCE.md`, `CITATION.cff`, `scripts/build_replication_manifest.py`, `results/MANIFEST.sha256` 58 tạo tác) (2026-12-08)
- [x] P5.4 Quyển đề án VI (`thesis/ch1`–`ch6` đồng bộ trọn bộ 300/300, `26/26` BugsInPy, `180` C2, P4.7/P4.8/P4.9, 0 `[TODO]`/`[CHỜ]`) (2026-12-08)
- [x] P5.5 Slide bảo vệ + checklist + xuất 4 bản PDF chuẩn xuất bản (`thesis/slides/defense_slides.md` 15 slide + `docs/submission_checklist.md` + `paper/main.pdf`, `paper/main_vi.pdf`, `thesis/de_an_thac_si.pdf`, `thesis/masters_thesis_en.pdf` với tác giả Nguyễn Thanh Bình / Nguyen Thanh Binh, sơ đồ vector TikZ/pgfplots, 0 lỗi tràn lề) (2026-12-09)

## Backlog (ý tưởng ngoài phạm vi — chỉ làm khi dư thời gian)
- *(Đã chuyển lên kế hoạch chính thức: Predictive router XGBoost → P4.8; Phát hiện & tái cấu trúc test smells → P4.9.)*

## Nhật ký
- 2026-11-27 · P0.1–P0.4 · Khởi tạo repo, 6 skill, 5 agent, roadmap.
- 2026-11-27 · P0.7–P0.11 · Hoàn thiện playbook, registry, 6 mẫu tài liệu, thẻ task P0–P5, glossary/budget/risks, công cụ dev & `make verify`.
- 2026-11-27 · P1.1–P1.2 · Rà soát 34 paper (0 va chạm 🔴), tạo 10 paper notes + 34 BibTeX, xác minh 6 nguồn benchmark/baseline (`experiments/benchmarks.md`); đã qua `pmr-reviewer` và khắc phục 3 điểm 🔴 + 4 điểm 🟠.
- 2026-11-27 · P1.3–P1.5, P1.8 · Build Docker `pymutroute-bench:py311`, clone & kiểm chứng 20/20 dự án ProjectTest (`benchmarks.lock`), chạy pilot `mutmut 3.8.1` (~16s/dự án, giảm 32–46% mutant với `covered_only`) và baseline `Pynguin 0.48.0` (0 USD); hoàn thành bản nháp Chương 1 (`thesis/ch1_tong_quan.md`) + `paper/sections/related_work.tex` qua `pmr-reviewer` (0 🔴).
- 2026-11-27 · P1.7 & Phase 1 Gate · Sàng lọc 46 bug BugsInPy → chốt & kiểm chứng 26/26 bug (100% PASS fixed / FAIL buggy) trên 6 dự án (`experiments/bugs/selected_bugs.csv`); lập báo cáo GVHD Phase 1 (`docs/reports/0001-phase1-progress-report.md`); tag `phase-1-done`.
- 2026-11-27 · P2.1–P2.3 · Hoàn thiện `types.py`, `config.py` (Pydantic YAML+env), `logging_utils.py` (JSONL), `models/` (OpenAI-compat + Fake + pricing), `runner/` (`PytestSandboxRunner` hỗ trợ `python_executable`, timeout, branch coverage), ADR-0002; `make verify` xanh (26 passed, mypy strict 12 files, ruff sạch).
- 2026-11-27 · P2.4, P2.6, P2.8 · Hoàn thiện 3 module lõi C1 (`slicer/` + ADR-0003), C2-Stage1 (`mutation/` 5 luật AST bảo toàn kiểu + `MutmutEngine` + ADR-0004), C3 (`router/` CascadedPolicy k/m/T + Budget Guard + ADR-0005); `make verify` xanh (112 passed, mypy strict 22 files, ruff sạch).
- 2026-11-27 · P2.5, P2.7, P2.9 & Phase 2 Gate · Hoàn thiện `mutation/stage2_slm.py` (C2-Stage2), `agent/` loop, `pipeline.py` (E2E 4 chế độ ablation trên `mini_calc`); qua 2 vòng review `pmr-reviewer` (khắc phục 5 🔴 + 5 🟠, vòng 2 đạt 0 🔴); `make verify` xanh (145 passed, mypy strict 28 files, coverage package **89%** ≥ 70%); lập báo cáo GVHD Phase 2; tag `phase-2-done`.
- 2026-11-27 · P3.1, P3.2, P3.4 · Hoàn thiện CLI `pymutroute` (`init`, `run`, `report` 4 định dạng, `estimate-cost`), GitHub Action (`action.yml` + workflow mẫu), và bộ tài liệu thiết kế KTPM (`docs/design/`: 10 FR, 7 NFR, 4 UC, 5 UML Mermaid); `make verify` xanh (154 passed, mypy strict 31 files, ruff sạch).
- 2026-11-27 · P3.3, P3.5 & Phase 3 Gate · Hoàn thiện Web Dashboard Streamlit 4 tab (`src/pymutroute/dashboard/`), `README.md`, `CHANGELOG.md` (v0.1.0), `docs/testing_report.md`, build wheel `pymutroute-0.1.0` & kiểm chứng cài trên venv sạch; `make verify` xanh (162 passed, mypy strict 34 files, coverage 87% / 90.6% phần lõi); lập báo cáo GVHD Phase 3; tag `phase-3-done`.
- 2026-11-27 · P4.0 & Tiền-P5 · Quét thực tế 20 dự án `MultiFileTest` (997 symbols, C1 giảm **70.2%** prompt token), lập `experiments/plan_p4.md` (Phương án A ~\$31.86 < \$50), tạo 6 YAML config + `experiments/analysis/{stats,pareto,make_tables}.py` + `label_mutants.py`; soạn khung IEEE LaTeX (`paper/main.tex` + 4 mục, ~6.5–7 trang) và Chương 2–3–4 Đề án (`thesis/ch2`–`ch4`, nâng tổng nháp lên ~40–46 trang A4); `make verify` xanh (176 passed).
- 2026-11-28 · P1.6 · Cài `coverup==0.6.3` vào `pymutroute-bench:py311`, chạy pilot trên 3 dự án (`slugify`, `blackjack`, `fuzzywuzzy`) bằng `deepseek-v4-pro`: TB **99.69% pass**, **92.59% Line Cov**, **85.00% Branch Cov**, **80.61% MS (all)**, chi phí **\$0.0709** (ước tính full 20 dự án × 3 lần ~\$1.91); Phase 1 đạt **8/8 (100%)**.
- 2026-11-28 · Tối ưu tiền-P4.1 · Khử trùng lặp Class/Method trong `discover_symbols()` (giảm 75→38 symbols, **−49.3%** trên 3 pilot); sửa 3 lỗi gốc của `mutmut 3.8.1` gây `eq_filtered=0` (stage test trong repo + `also_copy`/`conftest.py` shim + ánh xạ số dòng tương đối trong `mutmut show` về số dòng file bằng AST); nâng SLM `timeout_s=120s`, bọc `ModelClientError` per-symbol, nới `seed`/`temp` khi retry; `make verify` xanh (**184 passed**, 0 skipped).
- 2026-11-29 · P4.1 Batch 1 (30/30) · Hoàn tất 6 dự án đa họ × 5 phương pháp (Seed 42, `results/summary/rq1_batch1.csv`, chi phí **\$0.6960**, lũy kế **\$1.1251/\$50**): `PyMutRoute-full` đạt **99.85% pass**, **93.64% Line** (+3.17pp vs CoverUp), **89.48% Branch** (+4.14pp vs CoverUp), **77.47% MS All** (`blackjack` **90.76%** vs 73.10%; `svm` **64.81%** & rẻ hơn CoverUp 36.1%), lọc **22 equivalent mutants** trên 6/6 dự án, và **tiết kiệm 29.78% chi phí** so với `llm_only` (68.9% lượt gọi do SLM xử lý).
- 2026-11-29 · P4.2 (26/26 BugsInPy) · Hoàn tất `experiments/scripts/run_p4_2.py` & `results/summary/rq1_bugs.csv` (chi phí **\$0.5326**, lũy kế **\$1.6577/\$50**): `PyMutRoute-full` phát hiện **15/26 (57.7%)** bug thật trên 6/6 dự án (gồm bug đa tệp `tqdm#2`; 2 bug `tqdm#1`, `youtube-dl#43` phát hiện bằng **SLM-only \$0.00**; TB **\$0.0163/bug**) so với `CoverUp` **2/26 (7.7%)** (+50.0pp).
- 2026-12-08 · ROADMAP · Bổ sung chính thức P4.8 (Predictive router XGBoost) và P4.9 (Phát hiện & tái cấu trúc test smells) vào Phase 4 từ Backlog (Phương án A).
- 2026-12-08 · P4.1 (300/300) · Hoàn tất toàn bộ 6 đợt P4.1 (20 dự án × 5 phương pháp × 3 seed = 300/300 tổ hợp), tổng lũy kế \$13.2604/\$50, chạy lại `run_p4_3.py` xuất bảng & kiểm định thống kê đa seed.
- 2026-12-08 · P4.7, P4.8/P4.9 (3-seed) & P5.1–P5.5 · Sửa `run_p4_3.py` (7 họ + LOC thực), chạy P4.8 LOFO CV trên `1.056` symbol (95,36% Acc) & P4.9 kiểm toán `300` bộ test (`1,0252` smell/test), hoàn thiện paper EN + phản biện 2 vòng (`0` 🔴), gói tái lập SHA-256 (`58` tạo tác), quyển đề án VI (`ch1`–`ch6`), slide bảo vệ (14+3 slide) và `submission_checklist.md`.
- 2026-12-09 · Hoàn thiện Live P4.4/P4.8/P4.9, nâng cấp trình bày & biên dịch 4 bản PDF (VI+EN) · Chạy live 100% `P4.4` (ablation 18/18 + 6 điểm axial sensitivity), `P4.8` (`-20,6%` wall-clock, `-76,2%` SLM calls), `P4.9` (`$0` API, giảm `-7,89%` smells dưới RegressionGate, bảo toàn 100% pass/MS), chốt chi phí **`$14.9636 / $50.00`**, cập nhật tác giả **Nguyễn Thanh Bình / Nguyen Thanh Binh**, biên soạn & xuất trọn bộ 4 PDF chuẩn xuất bản không tràn lề (`paper/main.pdf`, `paper/main_vi.pdf`, `thesis/de_an_thac_si.pdf`, `thesis/masters_thesis_en.pdf`) kèm sơ đồ vector TikZ/pgfplots, và xác minh xanh toàn bộ `MANIFEST.sha256` / `verify_repo` / `ruff` / `mypy` / `pytest`.
