# Báo cáo tiến độ Đề án — Hoàn thành Phase 2 (Lõi Engine PyMutRoute)

**Học viên:** Nguyễn Thanh Bình · **GVHD:** `<Họ tên>` · **Ngày báo cáo:** 2026-11-27
**Đề tài:** Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến

## 1. Công việc đã hoàn thành (Phase 2 — P2.1 đến P2.9)
| Task | Kết quả | Minh chứng |
|---|---|---|
| P2.1 | Schema dữ liệu bất biến, cấu hình Pydantic (YAML + env + cờ ablation C1–C3), JSONL logger, ADR-0002 | `src/pymutroute/{types,config,logging_utils}.py`, `configs/default.yaml` |
| P2.2 | Giao diện `ModelClient`, `OpenAICompatClient` (`httpx`, retry, auto-logging), `FakeModelClient`, bảng giá `pricing.py` | `src/pymutroute/models/` |
| P2.3 | Hộp cát thực thi `PytestSandboxRunner` cô lập process-group timeout, lọc biến môi trường nhạy cảm, hỗ trợ `python_executable` cho `BugsInPy` | `src/pymutroute/runner/` |
| P2.4 (C1) | `CallGraphSlicer` (AST symbol index, BFS 1–2 hop, relative imports & `__init__.py` re-exports, token budget, chỉ số `cross_file_complexity` cho ngưỡng $T$) + `WholeFileSlicer` (ablation không rò rỉ C3) + ADR-0003 | `src/pymutroute/slicer/` |
| P2.6–P2.7 (C2) | `MutmutEngine` (`mutate_only_covered_lines`, dọn `mutants/`) + Bộ lọc tương đương 2 tầng: Tầng 1 `AstEquivalenceFilter` (5 luật bảo toàn kiểu Python, ADR-0004) → Tầng 2 `SlmEquivalenceFilter` (bảo thủ, đồng bộ hạch toán chi phí/token) | `src/pymutroute/mutation/` |
| P2.8 (C3) | `CascadedPolicy(k, m, T)` + Budget Guard chống vỡ ngân sách + `SlmOnlyPolicy` / `LlmOnlyPolicy` + ADR-0005 | `src/pymutroute/router/` |
| P2.5 & P2.9 | Vòng lặp `TestGenAgent` (Phase A coverage + repair, Phase B diệt mutant + regression guard) & `run_pipeline()` xuất `generated_tests/`, `metrics.json`, `per_symbol.csv`, `config.yaml` (masked), `llm_calls.jsonl` | `src/pymutroute/agent/`, `src/pymutroute/pipeline.py` |

## 2. Kết quả kiểm thử chất lượng phần mềm & tích hợp E2E
- **Kiểm tra tự động (`make verify`):** `verify_repo.py` ✅ · `ruff` ✅ · `mypy --strict` (**28 source files**, 0 lỗi) ✅ · `pytest`: **145 passed** (0 warnings).
- **Độ phủ mã nguồn của chính package `pymutroute`:** **89%** (vượt ngưỡng Exit Criteria ≥ 70%).
- **Kiểm chứng E2E 4 chế độ ablation trên dự án đa tệp `mini_calc` (`tests/test_pipeline_e2e.py`):**
  - Chế độ `full` (C1+C2+C3) lọc thành công 2/2 equivalent mutants, diệt 1/1 killable mutant (**100% MS**) chỉ với **1 lần leo thang LLM**.
  - Chế độ `wo_c2` (tắt C2) làm 2 equivalent mutants lọt vào Phase B và kích hoạt **3 lần leo thang LLM** (gấp 3 lần `full`) — minh chứng trực tiếp cho cơ chế cộng hưởng C2 → C3.
- **Phản biện nội bộ (`pmr-reviewer`):** Đã qua 2 vòng Code Review, khắc phục dứt điểm 5 lỗi chặn & 5 mục quan trọng, vòng cuối đạt **0 lỗi chặn**.

## 3. Kế hoạch kỳ tới (Phase 3 — Tuần 11–14)
- Đóng gói sản phẩm Kỹ thuật phần mềm hoàn chỉnh:
  - **P3.1:** Python CLI `pymutroute` (`typer` + `rich`).
  - **P3.2:** GitHub Action tự động chạy trên Pull Request & bình luận báo cáo.
  - **P3.3:** Web Dashboard (Streamlit) trực quan hóa call-graph, coverage, mutation score, chi phí và duyệt test.
  - **P3.4–P3.5:** Tài liệu thiết kế KTPM (use case, UML, kiến trúc cho Chương 2 & 4) và đóng gói wheel + báo cáo kiểm thử.

*Tiến độ tổng: Hoàn thành Phase 2 / 5 · Chi phí API đã dùng: \$0.00 / \$50.00*
