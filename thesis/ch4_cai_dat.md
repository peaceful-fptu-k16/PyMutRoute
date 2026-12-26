# Chương 4: Cài đặt, Đóng gói Sản phẩm và Kiểm thử Hệ thống

Chương này trình bày quá trình hiện thực hóa thiết kế từ Chương 2 và thuật toán từ Chương 3 thành sản phẩm phần mềm hoàn chỉnh **PyMutRoute**, bao gồm: tổ chức mã nguồn và cài đặt các mô-đun lõi trong `src/pymutroute/`, xây dựng ba giao diện sản phẩm Kỹ thuật phần mềm (CLI, GitHub Action và Web Dashboard), quy trình đóng gói phân phối wheel, cùng báo cáo kiểm thử tự động, kiểm tra kiểu tĩnh và code coverage thực đo trên chính công cụ.

---

## 4.1. Môi trường phát triển và tổ chức mã nguồn

PyMutRoute được phát triển trên **Python 3.12** (yêu cầu triển khai `Python >= 3.11`) theo chuẩn đóng gói hiện đại `pyproject.toml` với build backend `hatchling==1.33.0`. Nhằm bảo đảm tính gọn nhẹ và dễ tích hợp trên hạ tầng CI/CD không GPU (`NFR-06`), gói lõi chỉ phụ thuộc vào **ba thư viện nhẹ** (`pydantic`, `pyyaml`, `httpx`), cùng các nhóm phụ thuộc tùy chọn tách riêng (`[dashboard]` cho Streamlit và `[dev]` cho `ruff`, `mypy`, `pytest`, `pytest-cov`, `build`).

Gói `src/pymutroute/` gồm **38 tệp Python** (**4.738 câu lệnh thực thi**), tổ chức tương ứng 1–1 với kiến trúc 4 tầng ở Chương 2:

```text
pymutroute/
├── action.yml                      # Composite GitHub Action (CI/CD PR Bot)
├── pyproject.toml                  # Metadata, hatchling, ruff, mypy, pytest
├── Makefile                        # Lệnh tự động: install, lint, type, test, verify
├── configs/default.yaml            # Tệp cấu hình YAML mặc định
├── examples/github/pymutroute.yml  # Workflow mẫu tích hợp Pull Request
├── src/pymutroute/
│   ├── types.py                    # Lược đồ dữ liệu bất biến (@dataclass(frozen=True))
│   ├── config.py                   # Cấu hình Pydantic v2 + ghi đè biến môi trường PMR_*
│   ├── logging_utils.py            # LLMCallLogger ghi log append-only JSONL
│   ├── pipeline.py                 # Điều phối đầu-cuối run_pipeline() và song song hóa
│   ├── slicer/                     # C1: RepoSymbolIndex, CallGraphSlicer, WholeFileSlicer
│   ├── models/                     # OpenAICompatClient (httpx), FakeModelClient, pricing
│   ├── router/                     # C3: CascadedPolicy, SlmOnly, LlmOnly, PredictiveRouter
│   ├── runner/                     # Sandbox PytestSandboxRunner + coverage.py + SIGKILL
│   ├── mutation/                   # C2: MutmutEngine, MutationSession, Stage 1 & Stage 2
│   ├── smells/                     # Detector 7 test smell AST + TestSmellRefactorer + Gate
│   ├── agent/                      # TestGenAgent (Pha A + Pha B), prompts, code_extract
│   ├── cli/                        # Giao diện dòng lệnh Typer + Rich và xuất báo cáo
│   └── dashboard/                  # Web Dashboard Streamlit (tách data.py và app.py)
└── tests/                          # Bộ kiểm thử tự động (280 test ngoại tuyến pass)
```

---

## 4.2. Cài đặt các mô-đun lõi hệ thống

Các mô-đun lõi được cài đặt tuân thủ chặt chẽ bốn ADR (ADR-0002 đến ADR-0005), phản ánh trực tiếp quy mô câu lệnh đo bằng `pytest-cov`:

1. **Lõi dùng chung (`__init__.py`, `types.py`, `config.py`, `logging_utils.py` — 320 câu lệnh):** `types.py` định nghĩa các cấu trúc dữ liệu bất biến (`Tier`, `ErrorKind`, `Message`, `Completion`, `Symbol`, `CodeContext`, `Mutant`, `FilterVerdict`, `FileCoverage`, `CoverageReport`, `RunResult`, `TaskState`, `TimingBreakdown`); `config.py` nạp YAML qua `load_config()`, kiểm định ràng buộc miền giá trị bằng Pydantic v2 và tự động ghi đè từ các biến môi trường `PMR_SLM_*`, `PMR_LLM_*` cùng `PMR_PREDICTIVE_MODEL_PATH` nhằm không bao giờ lưu khóa bí mật trong repository; `logging_utils.py` ghi từng lời gọi mô hình theo chế độ *append-only* vào `results/<run_id>/llm_calls.jsonl` kèm mã băm SHA-256 `prompt_hash`, số token, chi phí USD, độ trễ và dấu thời gian UTC.
2. **Mô-đun C1 (`slicer/` — 526 câu lệnh):** `RepoSymbolIndex` lập chỉ mục toàn bộ mô-đun và ràng buộc `import`, `CallGraphSlicer` phân giải *relative import*, chuỗi *re-export* qua `__init__.py` có chống vòng lặp, đóng gói ngữ cảnh theo ngân sách token và tính `cross_file_complexity` trước khi cắt token budget; `WholeFileSlicer` phục vụ nhánh ablation *w/o C1*.
3. **Mô-đun Giao tiếp mô hình và Định tuyến C3 (`models/`, `router/` — 638 câu lệnh):** `OpenAICompatClient` giao tiếp chuẩn `/v1/chat/completions` bằng `httpx` với kết nối *keep-alive* (tự động thử lại lỗi 429/5xx, hỗ trợ inject `httpx.MockTransport` cho kiểm thử ngoại tuyến), `pricing.py` quản lý bảng giá token theo mô hình và `FakeModelClient` cho phép kiểm thử trọn vẹn pipeline với chi phí \$0. `CascadedPolicy` hiện thực hóa chính xác bảng chân trị 3 ngưỡng $(k, m, T)$ và Budget Guard (`budget_cap_downgrade`), còn `PredictiveRouterPolicy` cung cấp tùy chọn bộ tiền định tuyến *Tri-Zone XGBoost* hiệu chỉnh xác suất Platt (không đọc đĩa trong `decide()`).
4. **Mô-đun execution sandbox (`runner/` — 164 câu lệnh):** `PytestSandboxRunner` cô lập tiến trình con qua `_sanitize_env()` (lọc sạch khóa API) và `start_new_session=True`, đo line/branch coverage bằng `coverage run --branch`, phân loại lỗi theo `ErrorKind` và hủy cả nhóm tiến trình bằng `SIGKILL` nếu vượt `timeout_s`. Tham số `runner.python_executable` cho phép lõi PyMutRoute (Python 3.12) kiểm thử các dự án đích chạy trên môi trường ảo Python 3.8–3.12 khác nhau.
5. **Mô-đun Đột biến và Lọc tương đương C2 (`mutation/` — 1.134 câu lệnh):** `MutmutEngine` và `MutationSession` bọc `mutmut 3.8.1` trên dòng đã phủ (`covered_only=True`), cô lập bản sao workspace với `PYTHONHASHSEED=0`, dọn cache cũ, xác minh trực tiếp qua `MUTANT_UNDER_TEST` và bảo toàn `pyproject.toml` gốc. `AstEquivalenceFilter` cài đặt 5 luật AST bảo toàn kiểu Python, Luật 6 Bytecode TCE và bốn *Hard Non-Equivalent Veto Guards* ở chi phí \$0; `SlmEquivalenceFilter` truy vấn SLM tại `temperature=0.0` với prompt *counterexample-first*, bộ phân tích JSON nghiêm ngặt và ngưỡng tin cậy 0,85 (chặn `NaN`/`Infinity`); `TwoStageEquivalenceFilter` và `CachedEquivalenceFilter` nối hai tầng theo cơ chế short-circuit và cache SHA-256 an toàn luồng.
6. **Mô-đun Agent, Điều phối và Kiểm toán test smell (`agent/`, `pipeline.py`, `smells/` — 1.123 câu lệnh):** `TestGenAgent` thực thi vòng lặp Pha A và Pha B kèm batch mutant killing (`B=3`), adaptive early stopping và xác minh chống coverage regression; `run_pipeline()` ghép nối các factory theo cấu hình YAML, điều phối luồng song song có giới hạn (`W=6`), ghi nhận phân rã thời gian (`TimingBreakdown`, `cpu_sum_elapsed_s`, `network_retries`), bọc `ModelClient` bằng `_LoggingModelClientProxy` và xuất đầy đủ `generated_tests/`, `config.yaml` (đã che `api_key`), `llm_calls.jsonl`, `metrics.json` và `per_symbol.csv`; gói `smells/` phát hiện 7 loại test smell AST và cung cấp `TestSmellRefactorer` kèm `RegressionGate`.

---

## 4.3. Ba giao diện sản phẩm Kỹ thuật phần mềm

Nhằm đáp ứng yêu cầu ứng dụng thực tiễn của Đề án Thạc sĩ Kỹ thuật phần mềm, PyMutRoute được đóng gói thành **ba giao diện hoàn chỉnh** dùng chung lõi điều phối `run_pipeline()`.

### 4.3.1. Giao diện dòng lệnh `pymutroute` (CLI)

Được cài đặt tại `src/pymutroute/cli/app.py` và `report_html.py` bằng thư viện `typer` kết hợp `rich` (422 câu lệnh), cung cấp 4 lệnh con chính:
- `pymutroute init [path]`: Sinh tệp cấu hình YAML chuẩn kèm chú thích đầy đủ các tham số C1, C2, C3, song song hóa và ngân sách.
- `pymutroute estimate-cost <project_dir>`: Quét tĩnh dự án bằng `RepoSymbolIndex` và C1 `CallGraphSlicer` (chi phí \$0), in bảng ước lượng số symbol, độ dài ngữ cảnh trung bình, tổng token và chi phí dự kiến cho ba kịch bản (*Pure-SLM*, *Cascaded* và *Pure-LLM*) trước khi người dùng gọi API.
- `pymutroute run <project_dir> --pkg <pkg> [--config] [--mode] [--max-budget] [--no-slicing] [--no-eq-filter] [--output]`: Chạy trọn vẹn pipeline đầu-cuối, hỗ trợ trực tiếp các cờ ablation thành phần cho thực nghiệm và hiển thị bảng tổng hợp KPI ngay trên terminal.
- `pymutroute report <run_dir> --format {text|json|html|markdown} [--out]`: Đọc thư mục kết quả `results/<run_id>/` và kết xuất báo cáo theo 4 định dạng, trong đó báo cáo HTML độc lập (không phụ thuộc CDN ngoài) phục vụ lưu trữ/chia sẻ và báo cáo Markdown gắn thẻ `<!-- pymutroute-pr-report -->` phục vụ bình luận PR tự động.

### 4.3.2. Tích hợp CI/CD qua GitHub Action (`action.yml`)

Tệp `action.yml` định nghĩa một *Composite GitHub Action* hoàn chỉnh kèm workflow mẫu tại `examples/github/pymutroute.yml`, cho phép đội ngũ phát triển tích hợp PyMutRoute vào kho GitHub chỉ với vài dòng cấu hình YAML:
- **Đầu vào (`inputs`):** `project-dir`, `source-pkg` (bắt buộc), `config`, `routing-mode` (mặc định `cascaded`), `max-budget-usd` (mặc định `1.0`), `python-version` (mặc định `3.12`), `post-pr-comment` và `github-token`. Các khóa API và endpoint được truyền an toàn qua GitHub Secrets/Vars (`PMR_SLM_*`, `PMR_LLM_*`).
- **Quy trình thực thi 4 bước:** (1) Cài đặt Python qua `actions/setup-python@v5`; (2) Cài đặt gói `pymutroute` trực tiếp từ `github.action_path`; (3) Chạy `pymutroute run` và xuất `report.md` kèm `report.html`, đồng thời đẩy 5 biến đầu ra (`run-dir`, `line-coverage`, `mutation-score`, `total-cost-usd`, `report-markdown`) vào `GITHUB_OUTPUT`; (4) Tự động tạo mới hoặc cập nhật bình luận tổng kết trên Pull Request qua `actions/github-script@v7` và tải `generated_tests/`, `report.html`, `report.md`, `metrics.json`, `per_symbol.csv` lên làm artifact bằng `actions/upload-artifact@v4`.

### 4.3.3. Web Dashboard tương tác bằng Streamlit

Giao diện Web Dashboard được xây dựng theo nguyên tắc **tách biệt hoàn toàn lớp dữ liệu và lớp hiển thị**: toàn bộ logic nạp phiên chạy, tính mức tiết kiệm so với Pure-LLM, thống kê sự kiện escalation và sinh call graph Mermaid nằm trong `src/pymutroute/dashboard/data.py` (260 câu lệnh, đạt độ phủ kiểm thử **97%** và `mypy --strict` sạch), còn `src/pymutroute/dashboard/app.py` (149 câu lệnh) đảm nhiệm kết xuất giao diện Streamlit gồm **4 tab chức năng**:
1. **Tab 1 — Overview & KPIs:** Hiển thị các chỉ số tổng quan (Pass Rate, Line/Branch Coverage, Mutation Score, số equivalent mutant đã lọc, tỷ lệ SLM tự giải, chi phí thực tế USD và phần trăm tiết kiệm so với kịch bản Pure-LLM).
2. **Tab 2 — Cost & Routing Analysis:** Biểu đồ phân bổ lượt gọi và token giữa Tầng 1 SLM và Tầng 2 LLM, đối chiếu chi phí thực tế với chi phí giả định khi dùng thuần LLM, và bảng log chi tiết các sự kiện escalation theo từng loại tín hiệu.
3. **Tab 3 — Per-Symbol & Test Browser:** Bảng lọc từng symbol từ `per_symbol.csv` theo trạng thái (*All / Passed / Failed / Escalated*), xem mã test `generated_tests/test_*.py` có tô sáng cú pháp và tải trực tiếp tệp `.py`.
4. **Tab 4 — Call-Graph Explorer:** Trực quan hóa call graph liên tệp dạng Mermaid `flowchart LR` cùng bảng danh sách cạnh phụ thuộc được xây dựng trực tiếp từ `RepoSymbolIndex` và C1.

---

## 4.4. Đóng gói phân phối và kiểm chứng cài đặt sạch

Gói `pymutroute` được đóng gói theo chuẩn phân phối Python (`wheel` và `sdist`) bằng lệnh `python -m build` với backend `hatchling==1.33.0`, bảo đảm cài đặt sạch không phụ thuộc môi trường phát triển. Khi cài đặt tệp `.whl` trong một môi trường ảo hoàn toàn trống (`/tmp/pmr-wheel-check`), hệ thống vượt qua hai kịch bản kiểm thử đầu-cuối:
1. Lệnh `pymutroute --help` thoát với mã `0`, hiển thị đầy đủ 4 lệnh con `init`, `run`, `report` và `estimate-cost`.
2. Lệnh `pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc` thoát với mã `0`, ghi nhận kết quả thực đo trên dự án mẫu đa tệp `mini_calc`: lập chỉ mục **3 mô-đun** và **6 symbol**, ngữ cảnh trung bình sau slicing C1 đạt **174,3 token**, tổng lượng token ước tính (3 vòng/symbol) là **18.438 token** (`7.638` prompt và `10.800` completion); chi phí ước tính tương ứng đạt **\$0,0000** cho Pure-SLM (`qwen2.5-coder:7b-instruct`), **\$0,0318** cho Cascaded 25% escalate (`qwen2.5-coder:7b-instruct -> gpt-4o`, tiết kiệm 75,0%) và **\$0,1271** cho Pure-LLM (`gpt-4o`).

---

## 4.5. Kết quả kiểm thử và đảm bảo chất lượng phần mềm

Toàn bộ chất lượng kỹ thuật của mã nguồn PyMutRoute được kiểm chứng tự động qua cổng chất lượng `make verify` và `ruff format --check .` trên môi trường Linux với Python `3.12` ở chi phí API **\$0,00** (sử dụng `FakeModelClient`, `httpx.MockTransport` và fixture cục bộ).

### 4.5.1. Kết quả cổng kiểm tra chất lượng (`make verify`)

Bảng 4.1 tổng hợp 7 hạng mục kiểm chứng tự động trên mã nguồn hiện hành của hệ thống (**38 tệp nguồn**, **280 test case ngoại tuyến**).

**Bảng 4.1:** Kết quả kiểm tra chất lượng tự động của hệ thống (`make verify` và tái lập).

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả | Chi tiết thực đo |
| :--- | :--- | :---: | :--- |
| **Toàn vẹn cấu trúc repository** | `python scripts/verify_repo.py` | **PASS** | `ALL CHECKS PASSED` (đủ cấu trúc gói, kỹ năng, đồng bộ tài liệu). |
| **Phân tích tĩnh và định dạng mã** | `ruff check .` & `ruff format --check .` | **PASS** | `All checks passed!` (`209 files already formatted`, 0 cảnh báo). |
| **Kiểm tra kiểu tĩnh nghiêm ngặt** | `python -m mypy` (`strict = true`) | **PASS** | `Success: no issues found in 38 source files`. |
| **Kiểm thử tự động (Unit + Integration + CLI + Dashboard)** | `python -m pytest` | **PASS** | **280 passed, 1 deselected** (`@pytest.mark.live` tách riêng). |
| **Code coverage** | `python -m pytest --cov=pymutroute` | **PASS** | **87%** tổng thể (4.738 câu lệnh, 598 chưa phủ); **89,9%** (4.125 / 4.589) ngoài `dashboard/app.py`. |
| **Xác thực gói tái lập SHA-256** | `build_replication_manifest.py --verify` | **PASS** | `VERIFIED 58 artifacts cleanly.` (tái lập bảng tự động sạch). |
| **Đóng gói và cài đặt sạch (`.whl`)** | `python -m build` + venv trống | **PASS** | Cài đặt sạch và chạy thông `pymutroute --help` cùng `estimate-cost`. |

*Giải trình ca kiểm thử tách riêng:* `1 deselected` trong `tests/test_models.py` mang nhãn `@pytest.mark.live` gọi API thật, được tách riêng mặc định nhằm giữ test suite CI hoàn toàn ngoại tuyến với chi phí \$0.

### 4.5.2. Độ phủ kiểm thử theo từng mô-đun (`pytest-cov`)

Bảng 4.2 trình bày chi tiết statement coverage thực đo trên toàn bộ **38 tệp Python** trong `src/pymutroute/` (**280 passed, 1 deselected**).

**Bảng 4.2:** Độ phủ unit test theo nhóm mô-đun trên toàn bộ 38 tệp nguồn `src/pymutroute/`.

| Nhóm mô-đun / Tệp nguồn (`src/pymutroute/`) | Số tệp | `Stmts` | `Miss` | `Cover` | Vai trò kiến trúc |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `types.py` | 1 | 123 | 0 | **100%** | Lược đồ dữ liệu bất biến (`TimingBreakdown`, `TaskState`, ...) |
| `__init__.py`, `config.py`, `logging_utils.py` | 3 | 197 | 2 | **99%** | entry point, cấu hình Pydantic v2 và log JSONL SHA-256 |
| `smells/` (`__init__`, `detector`, `refactor`) | 3 | 305 | 9 | **97%** | Kiểm toán 7 test smell AST (`98%`) & `RegressionGate` (`95%`) |
| `dashboard/data.py`, `dashboard/__init__.py` | 2 | 262 | 8 | **97%** | Lớp logic phân tích KPI và sinh Mermaid Dashboard |
| `router/` (`__init__`, `base`, `policies`, `predictive`) | 4 | 296 | 14 | **95%** | **C3** — `policies.py` (`99%`), `predictive.py` Tri-Zone (`94%`) |
| `cli/` (`__init__`, `app`, `report_html`) | 3 | 422 | 23 | **95%** | Giao diện dòng lệnh Typer/Rich (`95%`), báo cáo HTML (`94%`) |
| `runner/` (`__init__`, `base`, `pytest_runner`) | 3 | 164 | 16 | **90%** | Execution sandbox `pytest-cov` + `SIGKILL` |
| `pipeline.py` | 1 | 244 | 26 | **89%** | Điều phối đầu-cuối, song song hóa `W=6` và cache dùng chung |
| `agent/` (`__init__`, `code_extract`, `prompts`, `loop`) | 4 | 574 | 64 | **89%** | Vòng lặp `TestGenAgent` Pha A/B (`88%`), `prompts` (`94%`) |
| `slicer/` (`__init__`, `base`, `ast_slicer`) | 3 | 526 | 65 | **88%** | **C1** — Context slicing AST & call graph (`87%`) |
| `mutation/` (`__init__`, `base`, `engine`, `stage1_rules`, `stage2_slm`) | 5 | 1.134 | 155 | **86%** | **C2** — `engine.py` (`84%`), Tầng 1 (`85%`), Tầng 2 (`94%`) |
| `models/` (`__init__`, `base`, `pricing`, `fake`, `openai_compat`) | 5 | 342 | 82 | **76%** | `OpenAICompatClient` (`71%`), `FakeClient` (`90%`), `pricing` (`82%`) |
| `dashboard/app.py` | 1 | 149 | 134 | **10%** | Lớp kết xuất giao diện Streamlit (phụ thuộc runtime UI) |
| **TỔNG CỘNG** | **38** | **4.738** | **598** | **87%** | **89,9%** (4.125 / 4.589) nếu tách riêng UI `dashboard/app.py` |

Kết quả khẳng định độ tin cậy kỹ thuật cao của sản phẩm: toàn bộ các mô-đun lõi mang tính quyết định khoa học đều vượt xa mục tiêu độ phủ $\ge 70\%$ đề ra tại `NFR-05` (Gói `smells/` 97%, lớp dữ liệu Dashboard 97%, Router C3 95%, CLI 95%, C2 Tầng 2 94%, Sandbox 90%, Pipeline 89%, Agent 89%, C1 Slicer 88% và C2 `mutation/` 86%), đồng thời sạch 100% lỗi kiểu tĩnh `mypy --strict` và `ruff`.

---

## 4.6. Tổng kết Chương 4

Chương 4 đã trình bày đầy đủ quá trình cài đặt, đóng gói và kiểm thử sản phẩm phần mềm **PyMutRoute** gồm **38 tệp nguồn trong `src/pymutroute/`** (4.738 câu lệnh thực thi), ba giao diện vận hành (CLI, GitHub Action, Web Dashboard Streamlit), gói phân phối cài đặt sạch và quy trình đảm bảo chất lượng tự động. Toàn bộ cổng kiểm chứng (`verify_repo.py`, `ruff check`, `ruff format --check`, `mypy --strict` trên 38/38 tệp, **280 test case `pytest` ngoại tuyến**, độ phủ **87%** tổng thể / **89,9%** phần lõi và xác thực **58/58 artifact** SHA-256) đều vượt qua sạch ở chi phí API \$0. Nền tảng kỹ thuật này bảo đảm tính tái lập hoàn chỉnh cho toàn bộ chuỗi thực nghiệm trình bày trong Chương 5.
