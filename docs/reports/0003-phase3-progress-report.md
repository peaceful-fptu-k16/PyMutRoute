# Báo cáo tiến độ Đề án — Hoàn thành Phase 3 (Sản phẩm Kỹ thuật Phần mềm v0.1.0)

**Học viên:** Nguyễn Thanh Bình · **GVHD:** `<Họ tên>` · **Ngày báo cáo:** 2026-11-27
**Đề tài:** Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến

## 1. Công việc đã hoàn thành (Phase 3 — P3.1 đến P3.5)
| Task | Kết quả | Minh chứng |
|---|---|---|
| P3.1 | Gói dòng lệnh `pymutroute` (`typer` + `rich`): `init`, `run`, `report` (4 định dạng `text`/`json`/`html`/`markdown`), `estimate-cost` | `src/pymutroute/cli/`, `tests/test_cli.py` |
| P3.2 | Composite GitHub Action tự động sinh test trên PR, đăng/cập nhật PR comment bảng Coverage/Mutation/Chi phí và upload test artifact | `action.yml`, `examples/github/pymutroute.yml` |
| P3.3 | Web Dashboard Streamlit 4 tab (Overview KPIs, Cost & Routing vs Pure-LLM, Per-Symbol & Test Browser, Call-Graph Explorer) | `src/pymutroute/dashboard/`, `tests/test_dashboard.py` |
| P3.4 | Bộ tài liệu thiết kế KTPM chuẩn hội đồng cho Chương 2 & 4 (10 FR, 7 NFR, 4 đặc tả Use Case, 5 biểu đồ UML Mermaid) | `docs/design/{README,requirements,architecture_uml}.md` |
| P3.5 | Đóng gói `pymutroute-0.1.0` (`hatchling` wheel), kiểm chứng cài đặt sạch trên venv riêng, hoàn thiện `README.md`, `CHANGELOG.md`, `docs/testing_report.md` | `README.md`, `CHANGELOG.md`, `docs/testing_report.md` |

## 2. Kết quả kiểm thử chất lượng phần mềm (v0.1.0)
- **Kiểm tra tự động (`make verify`):** `verify_repo.py` ✅ · `ruff` ✅ · `mypy --strict` (**34 source files**, 0 lỗi) ✅ · `pytest`: **162 passed** (1 skipped, 1 live deselected).
- **Độ phủ mã nguồn:** **87%** toàn package (**90,6%** phần lõi + CLI + tầng dữ liệu dashboard, `dashboard/data.py` đạt 97%).
- **Kiểm chứng đóng gói wheel:** `pymutroute-0.1.0-py3-none-any.whl` cài sạch trên venv độc lập, chạy thành công `pymutroute --help` và `pymutroute estimate-cost`.

## 3. Kế hoạch kỳ tới (Phase 4 — Thực nghiệm RQ1–RQ4)
- **Cần chuẩn bị (P0.6):** Cấu hình `.env` gồm endpoint SLM (`Qwen2.5-Coder-7B-Instruct` trên Colab/Ollama/provider) và API key LLM Tier 2.
- Chạy **P1.6** (pilot `CoverUp`) & **P4.0** (lập ma trận cấu hình & ước tính chi phí chi tiết trình duyệt trước khi chạy), sau đó triển khai **P4.1–P4.7** (RQ1–RQ4, kiểm định Wilcoxon/Â12, biểu đồ Pareto, gán nhãn 150–200 mutant C2).

*Tiến độ tổng: Hoàn thành Phase 3 / 5 · Chi phí API đã dùng: \$0.00 / \$50.00*
