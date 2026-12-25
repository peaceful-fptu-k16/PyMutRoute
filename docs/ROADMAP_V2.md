# ROADMAP v2.0 — PyMutRoute (`v0.2.0`)

> Kế hoạch nâng cấp chất lượng, hiệu năng và độ chặt chẽ khoa học (Lộ trình A) trên nhánh **`feat/roadmap-v2`**.
> Kế thừa từ [ROADMAP.md](ROADMAP.md) (`v0.1.0`, `47/48` task hoàn tất ngày `2026-12-09`).
> Ký hiệu: `[ ]` chưa làm · `[~]` đang làm · `[x]` xong · `[!]` bị chặn.

## 1. Mục tiêu Định lượng (KPIs v1.0 → v2.0)

| Chỉ số | Hiện trạng v1.0 (`300/300` thực đo) | Mục tiêu v2.0 (Bắt buộc) | Thực đo v2.0 (`150/150` tổ hợp sạch) |
| :--- | :--- | :--- | :--- |
| Thời gian thực thi | `63,22 phút/repo` (`Pure-LLM`: `35,86 phút`) | `31–35 phút/repo` (`-45%` đến `-50%`) | **`6,11 phút/repo`** (`-90,34%`, `10,35×`; `v2_pure_llm`: `5,24 phút`) |
| Mutation Score (All) | `71,06%` (`all_20`) / `73,68%` (`family_7`) | `≥ 71%` | **`71,60%`** (đối xứng 19 repo `n=57`: `74,32%` vs `v2_pure_llm` `84,05%`; `MS_cov = 83,63%`) |
| Line / Branch Coverage | `89,04%` / `82,27%` | `≥ 89%` / `≥ 82%` | `87,10%` / `80,29%` (đối xứng 19 repo `n=57`: `90,34%` / `83,44%` vs `95,41%` / `90,27%`) |
| Tiết kiệm chi phí API | `-25,02%` vs `llm_only` (`$1,31` vs `$1,75`/seed) | `≥ 25%` vs `Pure-LLM` sạch | **`-24,89%`** vs `v2_pure_llm` (`$2,626` vs `$3,496`/60 runs; `n=57`: `-23,66%`); **`-33,24%`** vs `v1_full`; **`-49,95%`** vs `v1_llm_only` |
| C2 Filter Precision / `κ` | `33,33%` (`14/21` FP), `κ = 0,2462` | `Precision ≥ 70%`, `κ ≥ 0,60` | Counterfactual 180 mẫu vàng (Rater-1): **`58,33%`** / **`63,64%`** (`0/9` & `0/22` loại nhầm); **blind labeling live `164` mẫu (`rater1`)**: **`100,00%` Spec, `83,70%` NPV/Acc**, `22/135` FN (`18/22` hallucinated CE), Precision live `N/A` (0 pos), 1 rater nên không tính mới `κ` |
| Ý nghĩa thống kê | `MS_all` vs CoverUp `p = 0,1536` (NS); `n = 7` | Holm–Bonferroni `p_adj < 0,05` từ code | **Đạt:** `v2_full` vs `v1_full` thời gian & chi phí `p_adj = 7,64e-6`; vs `v2_pure_llm` chi phí `p_adj = 9,54e-5` (`n = 20`) |
| Tái lập & Toàn vẹn | `MANIFEST --verify` lỗi `52/60`; `3` bug lõi 🔴 | `make verify` & `make reproduce` xanh `100%` | **Đạt:** `make verify` pass (`278` tests), `MANIFEST.sha256` `58/58` verified |

## 2. Phân rã Thực đo Đóng góp Từng Tối ưu (`seed=42`, 6 dự án lõi, `30/30` tổ hợp sạch)

Số liệu thực đo từ `results/summary/v2_ablation_summary.csv` (so với cấu hình đầy đủ `v2_full`: `31,31 phút`, `$0,1780`, `MS_all = 76,43%`):

1. **Parallel Execution & Caching (`V2.3.3`):** Động lực tăng tốc số 1 — tắt (`max_workers=1`, cache off) làm tổng wall time tăng **`+219,6%` (`3,20×` chậm hơn, `31,31 → 100,06 phút`)** và tốc độ song song sụt `3,69× → 1,00×`.
2. **Batch Mutant Killing `B=3` (`V2.1.3`):** Tắt (`batch_size=1`) làm `mutmut_exec_s` phình `3,24×` (`56,9 → 184,1s/repo`), wall time tăng **`+30,1%` (`40,74 phút`)**, chi phí tăng **`+16,1%` (`$0,2066`)**.
3. **Adaptive Early Stopping (`V2.3.2`):** Tắt làm wall time tăng **`+26,5%` (`39,60 phút`)**, `phase_b_llm_s` tăng `+75,0%`, chi phí tăng **`+36,6%` (`$0,2432`)**, đổi lại `MS_all` tăng `+3,36 pp` (`76,43% → 79,79%`).
4. **Persistent & Incremental Mutation (`V2.1.1–V2.1.2`):** Tắt (`persistent_session=false, incremental=false`) cho kết quả **trung tính** trên `mutmut 3.8` (`-6,7%` wall time, `+6,6%` chi phí, CPU-sum gần như không đổi `1.264,9s` vs `1.260,2s`).
5. **Cost-Aware Predictive Router v2 — XGBoost LOFO `0,85/0,92` (`V2.3.1`):** Giảm **`-57,9%`** lượt gọi SLM (`235 → 99`), giảm **`-78,8%`** `phase_a_slm_s` (`571,9 → 121,3s`), giảm `-24,7%` CPU-sum (`1.260,2 → 949,5s`), rẻ hơn `pure_llm` **`-10,1%`**. Trên `5/6` dự án không dính outlier `slugify` Phase-A, đạt **`MS_all = 83,48%`** (`+8,06 pp` so với `v2_full` `75,42%`, sát `pure_llm` `84,20%`).

## 3. Checklist theo Phase

### V2.0 — Vá lỗi nghiêm trọng, Chuẩn hóa Đo lường & Nền tảng Sạch
- [x] V2.0.1 Sửa 3 bug 🔴 (`mutmut results` timeout false-kill, `NaN` confidence bypass ở C2 Stage 2, cô lập workspace `mutmut` + `killpg` + `PYTHONHASHSEED=0`) (2026-12-22)
- [x] V2.0.2 Vá kế toán ngân sách C2, phạm vi mutant, bảo toàn kết quả khi `ModelClientError`, mở rộng `_sanitize_env`, bổ sung `coverage`/`mutmut` vào `pyproject.toml`/`action.yml` (2026-12-22)
- [x] V2.0.3 Thêm `TimingBreakdown` vào `AgentResult`, `per_symbol.csv`, và `metrics.json` (2026-12-22)
- [x] V2.0.4 Thêm cấu hình baseline `experiments/configs/pure_llm.yaml` (`stage1_enabled: false`, `stage2_enabled: false`) (2026-12-22)

### V2.1 — Tăng tốc Mutation Engine
- [x] V2.1.1 `MutationSession` (Persistent Mutation Workspace + cache diff mutant) (2026-12-22)
- [x] V2.1.2 Incremental Mutation Testing (giữ `mutants/`, lọc theo `covered_lines`, chỉ chạy lại `current_surviving_ids`) (2026-12-22)
- [x] V2.1.3 Batch Mutant Killing (`group_mutants_for_batch`, `build_batch_mutant_kill_prompt`, partial kill handling) + ADR-0006 (2026-12-22)

### V2.2 — Nâng cấp Độ chính xác Bộ lọc C2
- [x] V2.2.1 Stage 1 purity fix + Rule 6 Bytecode TCE + Hard Non-Equivalent Veto Guards (`raise`, default param, key/str literal, `None` swap) (2026-12-22)
- [x] V2.2.2 Stage 2 Counterexample-first prompt + đồng nhất `confidence_threshold=0.85` + self-consistency + `CachedEquivalenceFilter` (2026-12-22)
- [x] V2.2.3 *(Hoàn tất blind audit 1 rater)* Chấm lại mẫu có đủ ngữ cảnh (`164/164` mẫu live `seed_42` trên Excel `v2_blind_rater1.xlsx`, `113` killable / `22` equivalent / `29` unsure; `135` definitive → **`100,00%` Spec, `83,70%` NPV/Acc**, `22/135 = 16,30%` FN với `18/22` do hallucinated CE, `4/22` bề mặt; `0/22` bị Hard Veto loại nhầm; kết hợp counterfactual audit `58,33%/63,64%` tại `results/summary/v2_c2_filter_audit.csv`. *Minh bạch: 1 rater nên không tính mới `κ`; Precision live `N/A` do 0/549 dương tính* — 2026-12-25)

### V2.3 — Cost-Aware Predictive Router v2, Early Stopping, Song song hóa & Feature Parity
- [x] V2.3.1 Vá `dedent`/disk I/O trong `predictive.py` + Platt calibration + Tri-Zone Cost-Aware Policy + nâng cấp `train_predictive_router.py` (2026-12-22)
- [x] V2.3.2 Adaptive Early Stopping (Phase A coverage patience & Phase B target MS / zero-kill batches) (2026-12-22)
- [x] V2.3.3 `ExecutionConfig` (`max_workers`, semaphore theo tier, caching) + song song hóa theo tệp nguồn trong `pipeline.py` (2026-12-22)
- [x] V2.3.4 Vá `RegressionGate` (check sớm + `try/finally` rollback) + đồng bộ CLI (`--mode predictive`, `--workers`, `--batch-mutants`, `--enable-smell-refactor`), `action.yml`, và Dashboard + ADR-0007/0008 (2026-12-22)
- [x] V2.3.5 Siết chặt vòng lặp hot-path & đồng bộ `run_p4_1.py` (`MUTANT_UNDER_TEST` direct verify vượt cache cũ `mutmut 3.8.1`, C2 early stopping ở `max_mutants`, bỏ `coverage json` khi test fail, lọc trùng/thoái lui coverage trước `mutmut`, mang tiếp tier LLM ở Phase B, phạm vi symbol-local cho coverage Phase A & `build_coverage_prompt`, song song hóa cấp symbol trong `pipeline.py`, HTTP keep-alive, memoize SHA-256 tệp, `mutmut_show_s` song song, và wall-clock thực + `TimingBreakdown` + cache/semaphore v2 trong `run_p4_1.py`) (2026-12-22)

### V2.4 — Thực nghiệm Thống nhất `v0.2.0` & Củng cố Thống kê
- [x] V2.4.1 *(Ngoại tuyến `$0`)* Cài **Holm–Bonferroni (`p_adj`)** vào `stats.py`/`run_p4_3.py`/`make_tables.py`, tạo config v2 ablation kép, lập danh mục dự án mở rộng `n ≥ 12` họ (`experiments/v2_benchmark_candidates.md`) (2026-12-22)
- [x] V2.4.2 Chạy lại thực nghiệm chính 3 seeds trên Colab L4 (`12 vCPU`) đồng nhất: **`120/120` sạch** (`v2_full` + `pure_llm`, 20 dự án × 3 seeds, `0` retry, `0` `not_checked`; `results/summary/v2_rq1{,_summary,_stats}.csv`). *Ghi chú: cross-model API chính hãng và chạy lại BugsInPy/CoverUp trên v2 là mở rộng tùy chọn.* (2026-12-23)
- [x] V2.4.3 Ablation tốc độ & predictive routing Gói 2: **`30/30` sạch** (`v2_predictive_trizone` LOFO `0,85/0,92` + `no_persistent`, `no_batch`, `no_early_stop`, `no_parallel` trên 6 dự án lõi, `seed=42`; kết hợp với Component Ablation C1/C2/C3 ở `P4.4`; `results/summary/v2_ablation_{seed42,summary}.csv`). (2026-12-23)

### V2.5 — Vệ sinh Repo, Tái lập 100%, CI & Đồng bộ Tài liệu
- [x] V2.5.1 Thêm `LICENSE` (MIT), `.gitattributes` (LF), chuẩn hóa CSV, sửa xung đột `MANIFEST.sha256` & `.gitignore` để `make reproduce` exit `0` (2026-12-22)
- [x] V2.5.2 Dọn `pynguin-report/` và file trùng, xóa đường dẫn cứng (`/home/antigravity/pymutroute`, `D:\PyMutRoute`, `/winfonts/`), nâng cấp CI & `verify_repo.py` (2026-12-22)
- [x] V2.5.3 Đồng bộ `README.md`, `REPRODUCE.md`, `CHANGELOG.md`, `CITATION.cff`, `docs/ROADMAP.md`, `docs/risks.md`, `docs/reports/`, `defense_slides.md`, `paper/submissions/README.md` (2026-12-22)

### V2.6 — Đồng bộ Paper, Đề án & Gói Nộp (Sau V2.4.2–V2.4.3)
- [x] V2.6.1 Rà soát SOTA định kỳ, bổ sung `Straubinger et al.` & `AdverTest` vào `tab:sota`, chốt DOI Meta ACH & BibTeX *(DOI `10.1145/3696630.3728544`; `AdverTest` v3 có Python/SWE-Rebench; thêm `chu2026llmutgsurvey`, `bruches2026rmrf`, `yang2026rada`; `refs.bib` `37` mục, `0` khóa thiếu — 2026-12-23)*
- [~] V2.6.2 Cập nhật số liệu v2 vào paper/đề án/slide, tạo Anonymous GitHub/Zenodo, biên dịch TeX Live 2024+ & kiểm tra `pdftotext` ẩn danh *(đã xong toàn bộ 8 bảng LaTeX/MD `v2_*`, 3 biểu đồ SVG `v2_*`, script `run_v2_analysis.py`, và báo cáo GVHD `0004-v2-benchmark-ablation-report.md` — 2026-12-23; đã chèn kiến trúc, số liệu, 3 bảng và 3 hình pgfplots v2.0 vào `paper/main.tex` + `paper/sections/*`, `paper/main_vi.tex`, đề án VI/EN (Chương 3–6, bìa/tóm tắt, `de_an_thac_si.tex`, `masters_thesis_en.tex`) và `defense_slides.md` (18 slide chính + 4 dự phòng); đã biên dịch thử bằng TeX Live 2023 (`pdflatex`/`xelatex`, 0 lỗi, 0 trích dẫn/tham chiếu thiếu): paper EN 18 trang, paper VI 8 trang, đề án VI 74 trang, đề án EN 67 trang — 2026-12-23. Còn lại: Anonymous GitHub/Zenodo và đồng bộ `paper/submissions/*` khi chốt hội nghị)*

## 4. Log v2.0
- 2026-12-22 · Khởi tạo nhánh `feat/roadmap-v2` từ `main` (`eab34f6`) theo Lộ trình A (Mốc 1–6 ngoại tuyến `$0`, dừng chờ xác nhận trước Mốc 7 live API).
- 2026-12-22 · Hoàn tất Mốc 1–6 ngoại tuyến (`V2.0`, `V2.1`, `V2.2`, `V2.3`, `V2.4.1`, `V2.5`) với gói `pymutroute v0.2.0`, `MANIFEST.sha256` (`58/58` verified), `make verify` & `make reproduce` xanh. Dừng chờ kết nối endpoint SLM/LLM để bắt đầu Mốc 7 (`V2.4.2–V2.4.3` + `V2.6`).
- 2026-12-22 · Hoàn tất Mốc 6b (`V2.3.5` ngoại tuyến `$0`): vá 9 điểm nghẽn hot-path (`MUTANT_UNDER_TEST` direct verify, C2 early stopping, bỏ `coverage json` khi fail, lọc trùng/thoái lui trước `mutmut`, tier carryover, symbol-local coverage, song song hóa cấp symbol, HTTP keep-alive + SHA-256 memoization, `mutmut_show_s` song song, và đồng bộ toàn diện `run_p4_1.py` với wall-clock thực + `TimingBreakdown`). Sẵn sàng cho Mốc 7.
- 2026-12-23 · Hoàn tất **`V2.4.2` (`120/120` tổ hợp sạch)** trên Colab L4 (`12 vCPU`) và Docker eval `--network=none` (`0` retry, `0` `not_checked`): `v2_full` đạt **`6,11 phút/repo` (`-90,34%` vs `v1_full`, `p_adj = 7,64e-6`)**, chi phí **`$2,6260` (`-24,89%` vs `v2_pure_llm`, `p_adj = 9,54e-5`)**, `MS_all = 71,60%` (`74,07%` excl. `doudizhu 0%`), `MS_cov = 83,63%`.
- 2026-12-23 · Hoàn tất huấn luyện lại XGBoost nested-LOFO Platt calibration trên `1,056` symbol v2 (`ROC-AUC = 0,7103`, `PR-AUC = 0,9620`, ngưỡng Tri-Zone `(0,85, 0,92)`) và hoàn tất **`V2.4.3` Gói 2 (`30/30` tổ hợp sạch, `seed=42`, 6 dự án lõi)**: Parallelism (`3,20×`), Batch Killing (`+30,1%` thời gian / `+16,1%` chi phí), Early Stopping (`+26,5%` thời gian / `+36,6%` chi phí), Persistent (`-6,7%` trung tính trên `mutmut 3.8`), Predictive Tri-Zone LOFO (`-57,9%` SLM calls, `-78,8%` `phase_a_slm_s`, `83,48%` `MS_all` trên `5/6` dự án ngoài outlier `slugify`).
- 2026-12-23 · Xuất đủ bộ bảng/biểu đồ tái lập v2.0 (`experiments/analysis/run_v2_analysis.py`, `8` bảng `paper/tables/v2_*.tex`, `8` bảng `thesis/tables/v2_*.md`, `3` biểu đồ `paper/figures/v2_*.svg`) và báo cáo gửi GVHD (`docs/reports/0004-v2-benchmark-ablation-report.md`). `MANIFEST.sha256` giữ nguyên `58/58` verified.
- 2026-12-23 · Hoàn tất **`V2.2.3` (phần không cần nhãn người)**: C2 v2 nâng counterfactual Precision `33,33% → 58,33%` (`63,64%` với `raise` nhiều dòng), `0/9` mutant tương đương thật bị Veto chặn nhầm; thực tế `v2_full` `549` lượt Tầng 2 (`-79,4%` vs `798`), `0` dương tính. Hoàn tất **`V2.6.1`** (SOTA cuối kỳ) và **`V2.6.2`** (chèn v2.0 vào paper EN/VI, đề án VI/EN, slide bảo vệ).
- 2026-12-25 · **PA1+ & bộ phiếu blind C2 v2:** Bổ sung phân tích độ nhạy đối xứng 19 dự án sạch ngoài `doudizhu` (`n=57`/phương pháp) cho cả `v2_full` (`74,32% MS_all`, `17,07 MS/1¢`, `\$2,4823`) và `v2_pure_llm` (`84,05% MS_all`, `14,73 MS/1¢`, `\$3,2518`, tiết kiệm `-23,66%`) xuyên suốt `run_v2_analysis.py`, bảng `v2_rq1_summary`, paper EN/VI, đề án VI/EN, slide và báo cáo `0004`. Bổ sung `export-blind`, `--predictions-csv` trong `label_mutants.py`, xuất `v2_blind_rater{1,2}.csv` (ẩn dự đoán/lý do SLM) và `LABELING_GUIDE_V2.md` để chấm kép độc lập.
- 2026-12-25 · **Hoàn tất `V2.2.3` (blind audit 1 rater trên Excel):** Nhập và chấm `164/164` mẫu live từ `v2_blind_rater1.xlsx` (`113` killable / `22` equivalent / `29` unsure; `135` definitive → `TP=0, FP=0, TN=113, FN=22`, **`100,00%` Specificity**, **`83,70%` NPV/Acc**, `Precision=N/A`, `18/22` FN do hallucinated counterexample của SLM 7B, `4/22` bề mặt, `0/22` Hard Veto loại nhầm). Đồng bộ `v2_c2_filter_audit.csv`, bảng LaTeX/MD, paper EN/VI, đề án VI/EN, slide bảo vệ và báo cáo `0004`.
