# ROADMAP v2.0 — PyMutRoute (`v0.2.0`)

> Kế hoạch nâng cấp chất lượng, hiệu năng và độ chặt chẽ khoa học (Lộ trình A) trên nhánh **`feat/roadmap-v2`**.
> Kế thừa từ [ROADMAP.md](ROADMAP.md) (`v0.1.0`, `47/48` task hoàn tất ngày `2026-12-09`).
> Ký hiệu: `[ ]` chưa làm · `[~]` đang làm · `[x]` xong · `[!]` bị chặn.

## 1. Mục tiêu Định lượng (KPIs v1.0 → v2.0)

| Chỉ số | Hiện trạng v1.0 (`300/300` thực đo) | Mục tiêu v2.0 (Bắt buộc) | Kỳ vọng (Stretch) |
| :--- | :--- | :--- | :--- |
| Thời gian thực thi | `63,2 phút/repo` (`Pure-LLM`: `35,9 phút`) | **`31–35 phút/repo` (`-45%` đến `-50%`)** | `≤ 30 phút/repo` |
| Mutation Score (All) | `71,06%` (`all_20`) / `73,68%` (`family_7`) | **`≥ 71%`** | `≥ 76–80%` |
| Line / Branch Coverage | `89,04%` / `82,27%` | **`≥ 89%` / `≥ 82%`** | `≥ 91%` / `≥ 85%` |
| Tiết kiệm chi phí API | `-25,02%` vs `llm_only` (`$1,31` vs `$1,75`/seed) | **`≥ 25%` vs `Pure-LLM` sạch** | `≥ 30–35%` |
| C2 Filter Precision / `κ` | `33,33%` (`14/21` FP), `κ = 0,2462` | **`Precision ≥ 70%`**, `κ ≥ 0,60` | `Precision ≥ 80%`, Stage 1 `> 0%` |
| Ý nghĩa thống kê | `MS_all` vs CoverUp `p = 0,1536` (NS); `n = 7` | **Holm–Bonferroni `p_adj < 0,05` từ code** | `n ≥ 12` họ độc lập |
| Tái lập & Toàn vẹn | `MANIFEST --verify` lỗi `52/60`; `3` bug lõi 🔴 | **`make verify` & `make reproduce` xanh `100%`** | Double-blind artifact sạch `100%` |

## 2. Phân rã Ngân sách Giảm Thời gian (63,2 → 31–35 phút/repo)

1. **Persistent & Incremental Mutation Engine (`V2.1.1–V2.1.2`):** ước tính **`-15%` đến `-22%`**.
2. **Batch Mutant Killing `B=3–5` (`V2.1.3`):** ước tính **`-10%` đến `-15%`** (và giảm `15–25%` token Phase B).
3. **Cost-Aware Predictive Router v2 (`V2.3.1`):** ước tính **`-12%` đến `-18%`** (khắc phục lỗi tăng `+46,6%` chi phí API của P4.8 cũ).
4. **Adaptive Early Stopping (`V2.3.2`):** ước tính **`-5%` đến `-8%`**.
5. **Parallel Execution & Multi-Layer Caching (`V2.3.3`):** ước tính **`-20%` đến `-30%`** wall-clock.

*(Tác động nhân, không cộng tuyến tính: tổng kỳ vọng `-48%` đến `-60%`, đưa trung bình xuống `25–33 phút/repo`.)*

## 3. Checklist theo Phase

### V2.0 — Vá lỗi nghiêm trọng, Chuẩn hóa Đo lường & Nền tảng Sạch
- [x] V2.0.1 Sửa 3 bug 🔴 (`mutmut results` timeout false-kill, `NaN` confidence bypass ở C2 Stage 2, cô lập workspace `mutmut` + `killpg` + `PYTHONHASHSEED=0`) (2026-12-22)
- [x] V2.0.2 Vá kế toán ngân sách C2, phạm vi mutant, bảo toàn kết quả khi `ModelClientError`, mở rộng `_sanitize_env`, bổ sung `coverage`/`mutmut` vào `pyproject.toml`/`action.yml` (2026-12-22)
- [x] V2.0.3 Thêm `TimingBreakdown` vào `AgentResult`, `per_symbol.csv`, và `metrics.json` (2026-12-22)
- [x] V2.0.4 Thêm cấu hình baseline `experiments/configs/pure_llm.yaml` (`stage1_enabled: false`, `stage2_enabled: false`) (2026-12-22)

### V2.1 — Tăng tốc Động cơ Mutation Testing
- [x] V2.1.1 `MutationSession` (Persistent Mutation Workspace + cache diff mutant) (2026-12-22)
- [x] V2.1.2 Incremental Mutation Testing (giữ `mutants/`, lọc theo `covered_lines`, chỉ chạy lại `current_surviving_ids`) (2026-12-22)
- [x] V2.1.3 Batch Mutant Killing (`group_mutants_for_batch`, `build_batch_mutant_kill_prompt`, partial kill handling) + ADR-0006 (2026-12-22)

### V2.2 — Nâng cấp Độ chính xác Bộ lọc C2
- [x] V2.2.1 Stage 1 purity fix + Rule 6 Bytecode TCE + Hard Non-Equivalent Veto Guards (`raise`, default param, key/str literal, `None` swap) (2026-12-22)
- [x] V2.2.2 Stage 2 Counterexample-first prompt + đồng nhất `confidence_threshold=0.85` + self-consistency + `CachedEquivalenceFilter` (2026-12-22)
- [ ] V2.2.3 *(Cần nhãn thực nghiệm mới)* Chấm lại 180–200 mẫu có đủ ngữ cảnh cho cả 2 rater (`κ ≥ 0,60`)

### V2.3 — Cost-Aware Predictive Router v2, Early Stopping, Song song hóa & Feature Parity
- [x] V2.3.1 Vá `dedent`/disk I/O trong `predictive.py` + Platt calibration + Tri-Zone Cost-Aware Policy + nâng cấp `train_predictive_router.py` (2026-12-22)
- [x] V2.3.2 Adaptive Early Stopping (Phase A coverage patience & Phase B target MS / zero-kill batches) (2026-12-22)
- [x] V2.3.3 `ExecutionConfig` (`max_workers`, semaphore theo tier, caching) + song song hóa theo tệp nguồn trong `pipeline.py` (2026-12-22)
- [x] V2.3.4 Vá `RegressionGate` (check sớm + `try/finally` rollback) + đồng bộ CLI (`--mode predictive`, `--workers`, `--batch-mutants`, `--enable-smell-refactor`), `action.yml`, và Dashboard + ADR-0007/0008 (2026-12-22)
- [x] V2.3.5 Siết chặt vòng lặp hot-path & đồng bộ `run_p4_1.py` (`MUTANT_UNDER_TEST` direct verify vượt cache cũ `mutmut 3.8.1`, C2 dừng sớm ở `max_mutants`, bỏ `coverage json` khi test fail, lọc trùng/thoái lui coverage trước `mutmut`, mang tiếp tier LLM ở Phase B, phạm vi symbol-local cho coverage Phase A & `build_coverage_prompt`, song song hóa cấp symbol trong `pipeline.py`, HTTP keep-alive, memoize SHA-256 tệp, `mutmut_show_s` song song, và wall-clock thực + `TimingBreakdown` + cache/semaphore v2 trong `run_p4_1.py`) (2026-12-22)

### V2.4 — Thực nghiệm Thống nhất `v0.2.0` & Củng cố Thống kê
- [x] V2.4.1 *(Ngoại tuyến `$0`)* Cài **Holm–Bonferroni (`p_adj`)** vào `stats.py`/`run_p4_3.py`/`make_tables.py`, tạo config v2 ablation kép, lập danh mục dự án mở rộng `n ≥ 12` họ (`experiments/v2_benchmark_candidates.md`) (2026-12-22)
- [ ] V2.4.2 *(Cần xác nhận API live)* Chạy lại thực nghiệm chính 3 seeds (`v2_full`, `pure_llm`, `CoverUp`) + cross-model API chính hãng + BugsInPy công bằng
- [ ] V2.4.3 *(Cần xác nhận API live)* Ablation kép: Component Ablation (C1/C2/C3) + Speed Optimization Ablation (6 giải pháp)

### V2.5 — Vệ sinh Repo, Tái lập 100%, CI & Đồng bộ Tài liệu
- [x] V2.5.1 Thêm `LICENSE` (MIT), `.gitattributes` (LF), chuẩn hóa CSV, sửa xung đột `MANIFEST.sha256` & `.gitignore` để `make reproduce` exit `0` (2026-12-22)
- [x] V2.5.2 Dọn `pynguin-report/` và file trùng, xóa đường dẫn cứng (`/home/antigravity/pymutroute`, `D:\PyMutRoute`, `/winfonts/`), nâng cấp CI & `verify_repo.py` (2026-12-22)
- [x] V2.5.3 Đồng bộ `README.md`, `REPRODUCE.md`, `CHANGELOG.md`, `CITATION.cff`, `docs/ROADMAP.md`, `docs/risks.md`, `docs/reports/`, `defense_slides.md`, `paper/submissions/README.md` (2026-12-22)

### V2.6 — Đồng bộ Paper, Đề án & Gói Nộp (Sau V2.4.2–V2.4.3)
- [ ] V2.6.1 Rà soát SOTA định kỳ, bổ sung `Straubinger et al.` & `AdverTest` vào `tab:sota`, chốt DOI Meta ACH & BibTeX
- [ ] V2.6.2 Cập nhật số liệu v2 vào paper/đề án/slide, tạo Anonymous GitHub/Zenodo, biên dịch TeX Live 2024+ & kiểm tra `pdftotext` ẩn danh, mở rộng `fse2027_tool/` kèm video demo

## 4. Nhật ký v2.0
- 2026-12-22 · Khởi tạo nhánh `feat/roadmap-v2` từ `main` (`eab34f6`) theo Lộ trình A (Mốc 1–6 ngoại tuyến `$0`, dừng chờ xác nhận trước Mốc 7 live API).
- 2026-12-22 · Hoàn tất Mốc 1–6 ngoại tuyến (`V2.0`, `V2.1`, `V2.2`, `V2.3`, `V2.4.1`, `V2.5`) với gói `pymutroute v0.2.0`, `MANIFEST.sha256` (`58/58` verified), `make verify` & `make reproduce` xanh. Dừng chờ kết nối endpoint SLM/LLM để bắt đầu Mốc 7 (`V2.4.2–V2.4.3` + `V2.6`).
- 2026-12-22 · Hoàn tất Mốc 6b (`V2.3.5` ngoại tuyến `$0`): vá 9 điểm nghẽn hot-path (`MUTANT_UNDER_TEST` direct verify, C2 dừng sớm, bỏ `coverage json` khi fail, lọc trùng/thoái lui trước `mutmut`, tier carryover, symbol-local coverage, song song hóa cấp symbol, HTTP keep-alive + SHA-256 memoization, `mutmut_show_s` song song, và đồng bộ toàn diện `run_p4_1.py` với wall-clock thực + `TimingBreakdown`). Sẵn sàng cho Mốc 7.
