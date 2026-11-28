# Báo cáo Kiểm thử & Đóng gói Sản phẩm PyMutRoute (v0.1.0)

> **Mục đích:** Tài liệu tổng hợp kết quả kiểm thử tự động, kiểm tra chất lượng mã nguồn (lint, static typing), độ phủ mã (code coverage) và kiểm chứng đóng gói wheel của hệ thống **PyMutRoute v0.1.0** — làm nguyên liệu trực tiếp cho **Chương 4 (Cài đặt và Kiểm thử)** của Đề án Thạc sĩ Kỹ thuật Phần mềm.

---

## 1. Môi trường & Thông tin đợt kiểm thử

| Thuộc tính | Giá trị ghi nhận |
| :--- | :--- |
| **Phiên bản gói** | `pymutroute 0.1.0` |
| **Ngày thực hiện** | 2026-11-28 |
| **Hệ điều hành** | Linux |
| **Trình thông dịch Python** | Python `3.12.16` |
| **Chi phí API phát sinh** | `$0.00` (sử dụng `FakeModelClient` và fixture cục bộ; bài kiểm thử `@pytest.mark.live` mặc định được tách riêng) |
| **Công cụ kiểm chứng** | `scripts/verify_repo.py`, `ruff`, `mypy --strict`, `pytest`, `pytest-cov`, `python -m build` (`hatchling==1.33.0`) |

---

## 2. Tổng hợp kết quả kiểm tra chất lượng (`make verify`)

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả | Chi tiết |
| :--- | :--- | :---: | :--- |
| **Toàn vẹn cấu trúc repo** | `.venv/bin/python scripts/verify_repo.py` | **PASS** | `ALL CHECKS PASSED` (kiểm tra đủ file, skill, agent registry, đồng bộ ROADMAP & thẻ phase) |
| **Phân tích tĩnh & chuẩn mã** | `.venv/bin/python -m ruff check .` | **PASS** | `All checks passed!` (0 lỗi, 0 cảnh báo trên `src/`, `tests/`, `scripts/`) |
| **Kiểm tra kiểu tĩnh nghiêm ngặt** | `.venv/bin/python -m mypy` (`strict = true`) | **PASS** | `Success: no issues found in 34 source files` |
| **Kiểm thử tự động (Unit + Integration + CLI + Dashboard)** | `.venv/bin/python -m pytest` | **PASS** | **162 passed**, **1 skipped**, **1 deselected** (thời gian chạy: `60.02s`) |
| **Độ phủ mã nguồn** | `.venv/bin/python -m pytest --cov=pymutroute --cov-report=term-missing` | **PASS** | **87%** tổng thể (`3,200` câu lệnh, `416` chưa phủ; `90.6%` nếu tách riêng lớp giao diện Streamlit `dashboard/app.py`) |
| **Đóng gói & cài đặt sạch (.whl)** | `.venv/bin/python -m build` + cài vào venv sạch | **PASS** | Đóng gói thành công `pymutroute-0.1.0-py3-none-any.whl` và `pymutroute-0.1.0.tar.gz`; chạy thành công `pymutroute --help` và `pymutroute estimate-cost` trên venv sạch |

### Giải trình các test được bỏ qua / không chọn
- **1 test `skipped`** (`tests/test_mutation.py`): bài test tích hợp trực tiếp với binary `mutmut` được gắn `@pytest.mark.skipif(not _HAS_MUTMUT, reason="mutmut is not installed in the current environment")` do môi trường dev chuẩn không cài sẵn `mutmut` (được cài trong môi trường thực nghiệm P4). Toàn bộ logic điều phối `MutmutEngine` và bộ lọc đột biến tương đương C2 đã được kiểm thử đầy đủ qua fake runner/engine.
- **1 test `deselected`** (`tests/test_models.py`): bài test gắn nhãn `@pytest.mark.live` gọi endpoint SLM/LLM thật, mặc định được loại trừ qua `addopts = "-q -m 'not live'"` trong `pyproject.toml` để đảm bảo bộ test CI/dev chạy ngoại tuyến và tốn `$0`.

---

## 3. Kết quả độ phủ mã nguồn theo từng module (`pytest-cov`)

Đo trực tiếp từ lệnh `.venv/bin/python -m pytest --cov=pymutroute --cov-report=term-missing` (162 passed, 1 skipped, 1 deselected trong `65.06s`):

| Module / Tệp nguồn | Số câu lệnh (`Stmts`) | Chưa phủ (`Miss`) | Độ phủ (`Cover`) | Vai trò / Đóng góp |
| :--- | ---: | ---: | ---: | :--- |
| `src/pymutroute/__init__.py` | 3 | 0 | **100%** | Điểm vào package (`__version__ = "0.1.0"`) |
| `src/pymutroute/types.py` | 109 | 0 | **100%** | Lược đồ dữ liệu bất biến dùng chung |
| `src/pymutroute/config.py` | 84 | 1 | **99%** | Cấu hình Pydantic v2 + biến môi trường `PMR_*` |
| `src/pymutroute/logging_utils.py` | 76 | 1 | **99%** | Ghi nhật ký JSONL tái lập |
| `src/pymutroute/pipeline.py` | 178 | 19 | **89%** | Điều phối pipeline end-to-end |
| `src/pymutroute/slicer/__init__.py` | 4 | 0 | **100%** | C1 — Package export |
| `src/pymutroute/slicer/base.py` | 13 | 1 | **92%** | C1 — Protocol `ContextSlicer` & ước lượng token |
| `src/pymutroute/slicer/ast_slicer.py` | 507 | 66 | **87%** | C1 — `RepoSymbolIndex`, `CallGraphSlicer`, `WholeFileSlicer` |
| `src/pymutroute/models/__init__.py` | 5 | 0 | **100%** | C3 — Package export |
| `src/pymutroute/models/base.py` | 12 | 0 | **100%** | C3 — Protocol `ModelClient` |
| `src/pymutroute/models/pricing.py` | 26 | 0 | **100%** | C3 — Bảng giá token & `estimate_cost_usd` |
| `src/pymutroute/models/fake.py` | 49 | 5 | **90%** | Hạ tầng test — `FakeModelClient` |
| `src/pymutroute/models/openai_compat.py` | 132 | 38 | **71%** | C3 — Client OpenAI-compatible (một số nhánh retry/HTTP live) |
| `src/pymutroute/router/__init__.py` | 4 | 0 | **100%** | C3 — Package export |
| `src/pymutroute/router/base.py` | 21 | 0 | **100%** | C3 — Protocol `RoutingPolicy` |
| `src/pymutroute/router/policies.py` | 63 | 1 | **98%** | C3 — Chính sách `Cascaded`, `SLMOnly`, `LLMOnly` |
| `src/pymutroute/runner/__init__.py` | 3 | 0 | **100%** | Hạ tầng — Package export |
| `src/pymutroute/runner/base.py` | 8 | 0 | **100%** | Hạ tầng — Protocol `TestRunner` |
| `src/pymutroute/runner/pytest_runner.py` | 149 | 15 | **90%** | Hạ tầng — Sandbox `pytest` + `coverage.py` |
| `src/pymutroute/mutation/__init__.py` | 6 | 0 | **100%** | C2 — Package export |
| `src/pymutroute/mutation/base.py` | 17 | 0 | **100%** | C2 — Protocol `MutationEngine` & `EquivalenceFilter` |
| `src/pymutroute/mutation/engine.py` | 181 | 29 | **84%** | C2 — `MutmutEngine` trên dòng đã phủ |
| `src/pymutroute/mutation/stage1_rules.py` | 312 | 57 | **82%** | C2 — Bộ lọc tương đương Tầng 1 (luật AST) |
| `src/pymutroute/mutation/stage2_slm.py` | 129 | 4 | **97%** | C2 — Bộ lọc tương đương Tầng 2 (SLM + ngưỡng tin cậy) |
| `src/pymutroute/agent/__init__.py` | 5 | 0 | **100%** | Tích hợp — Package export |
| `src/pymutroute/agent/code_extract.py` | 42 | 7 | **83%** | Tích hợp — Trích xuất mã Python từ phản hồi LLM |
| `src/pymutroute/agent/prompts.py` | 41 | 2 | **95%** | Tích hợp — Template prompt sinh/sửa/diệt mutant |
| `src/pymutroute/agent/loop.py` | 218 | 11 | **95%** | Tích hợp — Vòng lặp `TestGenAgent` |
| `src/pymutroute/cli/__init__.py` | 4 | 0 | **100%** | Sản phẩm — Package export |
| `src/pymutroute/cli/app.py` | 321 | 18 | **94%** | Sản phẩm — CLI `init`, `run`, `report`, `estimate-cost` |
| `src/pymutroute/cli/report_html.py` | 78 | 5 | **94%** | Sản phẩm — Xuất báo cáo HTML độc lập |
| `src/pymutroute/dashboard/__init__.py` | 2 | 0 | **100%** | Sản phẩm — Package export |
| `src/pymutroute/dashboard/data.py` | 255 | 8 | **97%** | Sản phẩm — Logic thuần tải run, so sánh chi phí, sinh Call-Graph Mermaid |
| `src/pymutroute/dashboard/app.py` | 143 | 128 | **10%** | Sản phẩm — Lớp giao diện Streamlit (yêu cầu runtime Streamlit) |
| **TỔNG CỘNG (toàn bộ 34 tệp)** | **3,200** | **416** | **87%** | **90.6%** (`2,769 / 3,057` câu lệnh) khi tách riêng lớp UI `dashboard/app.py` |

### Nhận xét về độ phủ
- Các thành phần lõi mang tính quyết định khoa học đều đạt độ phủ cao: **C3 Router (`98%`)**, **Pricing (`100%`)**, **Types (`100%`)**, **Config (`99%`)**, **JSONL Logger (`99%`)**, **C2 Stage 2 SLM Filter (`97%`)**, **Dashboard Data Layer (`97%`)**, **Agent Loop (`95%`)**, **CLI (`94%`)**, **Runner (`90%`)**, **Pipeline (`89%`)**, **C1 AST Slicer (`87%`)**.
- Lớp giao diện Streamlit (`src/pymutroute/dashboard/app.py`) được cố ý tách khỏi logic tính toán (`src/pymutroute/dashboard/data.py` — đạt `97%`) và cài qua extra tùy chọn `pymutroute[dashboard]`, giúp toàn bộ hệ thống lõi duy trì `mypy --strict` xanh và dễ kiểm thử không phụ thuộc giao diện đồ họa.

---

## 4. Kiểm chứng đóng gói Wheel và cài đặt trên môi trường sạch

Quy trình kiểm chứng phân phối gói (P3.5):

1. **Xây dựng gói phân phối:** chạy `.venv/bin/python -m build` sử dụng backend `hatchling==1.33.0`, tạo thành công hai artifact trong `dist/`:
   - `dist/pymutroute-0.1.0-py3-none-any.whl` (`81,114` bytes)
   - `dist/pymutroute-0.1.0.tar.gz` (`241,452` bytes)
2. **Cài đặt trên virtualenv sạch hoàn toàn (`/tmp/pmr-wheel-check`):**
   - Tạo môi trường mới bằng `python3 -m venv /tmp/pmr-wheel-check` và cài duy nhất file wheel vừa build (`pip install dist/pymutroute-0.1.0-py3-none-any.whl`).
   - Kiểm tra lệnh `/tmp/pmr-wheel-check/bin/pymutroute --help`: thoát mã `0`, hiển thị đầy đủ 4 lệnh con `init`, `run`, `report`, `estimate-cost`.
   - Kiểm tra lệnh `/tmp/pmr-wheel-check/bin/pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc`: thoát mã `0`, kết quả thực đo trên dự án mẫu `mini_calc`:
     - Số module lập chỉ mục: `3` · Số symbol kiểm thử: `6` · Ngữ cảnh trung bình sau C1 slicing: `174.3` tokens
     - Ước lượng tổng token (3 vòng/symbol): `18,438` tokens (`7,638` prompt + `10,800` completion)
     - **Pure-SLM** (`qwen2.5-coder:7b-instruct`): `$0.0000` (tiết kiệm `100.0%`)
     - **Cascaded (25% escalation)** (`qwen2.5-coder:7b-instruct -> gpt-4o`): `$0.0318` (tiết kiệm `75.0%`)
     - **Pure-LLM** (`gpt-4o`): `$0.1271`
3. **Dọn dẹp:** xóa hoàn toàn thư mục tạm `/tmp/pmr-wheel-check` sau khi kiểm chứng xong.

---

## 5. Giới hạn kiểm thử hiện tại & Hướng tiếp theo (Phase 4)

- Bộ kiểm thử hiện tại xác nhận độ đúng đắn chức năng, kiểu tĩnh, và khả năng đóng gói của toàn bộ sản phẩm ở chi phí `$0` bằng `FakeModelClient` và dự án mẫu cục bộ.
- Các phép đo hiệu năng thực nghiệm trên mô hình thật (SLM `Qwen2.5-Coder-7B-Instruct` và frontier LLM `GPT-4o`) cùng `mutmut` trên bộ benchmark đa tệp (ProjectTest/MultiFileTest, CoverUp, BugsInPy) thuộc phạm vi **Phase 4 (Thực nghiệm RQ1–RQ4)** và sẽ được ghi nhận đầy đủ trong `docs/experiment_log.md`.
