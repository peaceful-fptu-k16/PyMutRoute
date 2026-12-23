# Chương 4: Cài đặt, Đóng gói Sản phẩm và Kiểm thử Hệ thống

Chương này trình bày quá trình hiện thực hóa thiết kế từ Chương 2 và thuật toán từ Chương 3 thành sản phẩm phần mềm hoàn chỉnh **PyMutRoute v0.1.0**, bao gồm: tổ chức mã nguồn và cài đặt các mô-đun lõi trong `src/pymutroute/`, xây dựng ba giao diện sản phẩm Kỹ thuật phần mềm (CLI, GitHub Action và Web Dashboard), quy trình đóng gói phân phối wheel, và báo cáo kết quả kiểm thử tự động, kiểm tra kiểu tĩnh cùng độ phủ mã nguồn thực tế của chính công cụ.

---

## 4.1. Môi trường phát triển và tổ chức mã nguồn

PyMutRoute phiên bản `0.1.0` được phát triển bằng ngôn ngữ **Python 3.12** (yêu cầu triển khai `Python >= 3.11`) theo chuẩn đóng gói hiện đại `pyproject.toml` với build backend `hatchling==1.33.0`. Nhằm bảo đảm tính gọn nhẹ và dễ tích hợp trên hạ tầng CI/CD không GPU (`NFR-06`), gói lõi chỉ phụ thuộc vào **3 thư viện nhẹ** (`pydantic`, `pyyaml`, `httpx`), cùng các nhóm phụ thuộc tùy chọn tách riêng (`[dashboard]` cho Streamlit và `[dev]` cho `ruff`, `mypy`, `pytest`, `pytest-cov`, `build`).

Toàn bộ mã nguồn gói nằm trong `src/pymutroute/` gồm **34 tệp Python** (**3.200 câu lệnh** thực thi), tổ chức tương ứng 1–1 với kiến trúc 4 tầng ở Chương 2:

```text
pymutroute/
├── action.yml                      # Composite GitHub Action (CI/CD PR Bot)
├── pyproject.toml                  # Khai báo metadata, hatchling, ruff, mypy, pytest
├── Makefile                        # Các lệnh tự động: install, lint, type, test, verify
├── configs/default.yaml            # Tệp cấu hình YAML mặc định
├── examples/github/pymutroute.yml  # Workflow mẫu tích hợp Pull Request
├── src/pymutroute/
│   ├── types.py                    # 12 kiểu dữ liệu bất biến (@dataclass(frozen=True))
│   ├── config.py                   # Cấu hình Pydantic v2 + ghi đè biến môi trường PMR_*
│   ├── logging_utils.py            # LLMCallLogger ghi nhật ký append-only JSONL
│   ├── pipeline.py                 # Điều phối đầu-cuối run_pipeline() và PipelineReport
│   ├── slicer/                     # C1: RepoSymbolIndex, CallGraphSlicer, WholeFileSlicer
│   ├── models/                     # OpenAICompatClient (httpx), FakeModelClient, pricing
│   ├── router/                     # C3: CascadedPolicy, SlmOnlyPolicy, LlmOnlyPolicy
│   ├── runner/                     # Hộp cát PytestSandboxRunner + coverage.py + SIGKILL
│   ├── mutation/                   # C2: MutmutEngine, AstEquivalenceFilter, SlmEquivalenceFilter
│   ├── agent/                      # TestGenAgent (Phase A + Phase B), prompts, code_extract
│   ├── cli/                        # Giao diện dòng lệnh Typer + Rich và xuất HTML/Markdown
│   └── dashboard/                  # Web Dashboard Streamlit (tách riêng data.py và app.py)
└── tests/                          # Bộ kiểm thử tự động (Unit, Integration, CLI, Action, Dashboard)
```

---

## 4.2. Cài đặt các mô-đun lõi hệ thống

Các mô-đun lõi được cài đặt tuân thủ chặt chẽ 4 bản ghi quyết định kiến trúc (ADR-0002 đến ADR-0005):

1. **Lõi dùng chung (`types.py`, `config.py`, `logging_utils.py` — 269 câu lệnh):** `types.py` định nghĩa toàn bộ 12 cấu trúc dữ liệu bất biến (`Tier`, `ErrorKind`, `Message`, `Completion`, `Symbol`, `CodeContext`, `Mutant`, `FilterVerdict`, `FileCoverage`, `CoverageReport`, `RunResult`, `TaskState`); `config.py` nạp tệp YAML qua `load_config()`, kiểm định ràng buộc miền giá trị bằng Pydantic v2 và tự động áp dụng ghi đè từ các biến môi trường `PMR_SLM_*` và `PMR_LLM_*` nhằm không bao giờ lưu khóa bí mật vào kho mã nguồn; `logging_utils.py` ghi từng lời gọi mô hình theo chế độ append-only vào `results/<run_id>/llm_calls.jsonl`, kèm mã băm SHA-256 `prompt_hash`, số token, chi phí USD, độ trễ và dấu thời gian UTC.
2. **Mô-đun C1 (`slicer/` — 524 câu lệnh):** `RepoSymbolIndex` lập chỉ mục toàn bộ mô-đun và ràng buộc nhập, `CallGraphSlicer` giải relative import, chuỗi re-export qua `__init__.py` có chống vòng lặp, đóng gói ngữ cảnh theo ngân sách token và tính `cross_file_complexity` trước khi cắt giảm; `WholeFileSlicer` phục vụ nhánh ablation *w/o C1*.
3. **Mô-đun Giao tiếp mô hình & Định tuyến C3 (`models/`, `router/` — 312 câu lệnh):** `OpenAICompatClient` giao tiếp chuẩn `/v1/chat/completions` bằng `httpx` (tự động thử lại lỗi 429/5xx, hỗ trợ inject `httpx.MockTransport` để kiểm thử offline), `pricing.py` quản lý bảng giá token theo model, `FakeModelClient` cho phép kiểm thử toàn bộ pipeline với chi phí \$0. `CascadedPolicy` thực thi chính xác bảng chân trị 3 ngưỡng $(k, m, T)$ và Budget Guard (`budget_cap_downgrade`).
4. **Mô-đun Hộp cát thực thi (`runner/` — 160 câu lệnh):** `PytestSandboxRunner` cô lập tiến trình con qua `_sanitize_env()` (lọc sạch khóa API) và `start_new_session=True`, đo độ phủ dòng và nhánh bằng `coverage run --branch`, phân loại lỗi thành `ErrorKind` và hủy cả nhóm tiến trình bằng `SIGKILL` nếu vượt `timeout_s`. Tham số `runner.python_executable` cho phép lõi PyMutRoute (Python 3.12) kiểm thử dự án đích chạy trên các môi trường ảo Python 3.8–3.12 khác nhau.
5. **Mô-đun Đột biến & Lọc tương đương C2 (`mutation/` — 645 câu lệnh):** `MutmutEngine` bọc `mutmut` trên dòng đã phủ (`covered_only=True`), tự dọn cache cũ và bảo toàn `pyproject.toml` gốc. `AstEquivalenceFilter` cài đặt 5 luật AST bảo toàn kiểu dữ liệu Python (\$0); `SlmEquivalenceFilter` truy vấn SLM ở `temperature=0.0` với bộ phân tích JSON nghiêm ngặt; `TwoStageEquivalenceFilter` nối hai tầng theo cơ chế short-circuit.
6. **Mô-đun Tác tử & Điều phối (`agent/`, `pipeline.py` — 484 câu lệnh):** `TestGenAgent` thực hiện vòng lặp Phase A và Phase B kèm xác minh chống thoái lui độ phủ; `run_pipeline()` ghép nối toàn bộ các factory theo cấu hình YAML, bao bọc `ModelClient` bằng `_LoggingModelClientProxy` và xuất đầy đủ `generated_tests/`, `config.yaml` (đã che `api_key`), `llm_calls.jsonl`, `metrics.json` và `per_symbol.csv`.

---

## 4.3. Ba giao diện sản phẩm Kỹ thuật phần mềm

Nhằm đáp ứng yêu cầu ứng dụng thực tiễn của Đề án Thạc sĩ Kỹ thuật phần mềm, PyMutRoute được đóng gói thành **ba giao diện hoàn chỉnh** dùng chung một lõi điều phối `run_pipeline()`.

### 4.3.1. Giao diện dòng lệnh `pymutroute` (CLI)

Được cài đặt tại `src/pymutroute/cli/app.py` và `report_html.py` bằng thư viện `typer` kết hợp `rich` (tổng 403 câu lệnh), cung cấp 4 lệnh con chính:
- `pymutroute init [path]`: Sinh tệp cấu hình YAML chuẩn kèm chú thích đầy đủ các tham số C1, C2, C3 và ngân sách.
- `pymutroute estimate-cost <project_dir>`: Quét tĩnh dự án bằng `RepoSymbolIndex` và C1 `CallGraphSlicer` (chi phí \$0), in bảng ước lượng số symbol, độ dài ngữ cảnh trung bình, tổng token và chi phí dự kiến cho 3 kịch bản (*Pure-SLM*, *Cascaded* và *Pure-LLM*) trước khi người dùng chi tiêu API.
- `pymutroute run <project_dir> --pkg <pkg> [--config] [--mode] [--max-budget] [--no-slicing] [--no-eq-filter] [--output]`: Chạy trọn vẹn pipeline đầu-cuối, hỗ trợ trực tiếp các cờ ablation cho thực nghiệm và in bảng tổng hợp KPI ngay trên terminal.
- `pymutroute report <run_dir> --format {text|json|html|markdown} [--out]`: Đọc thư mục kết quả `results/<run_id>/` và kết xuất báo cáo theo 4 định dạng, trong đó báo cáo HTML độc lập (không phụ thuộc CDN ngoài) phục vụ lưu trữ/chia sẻ và báo cáo Markdown gắn thẻ `<!-- pymutroute-pr-report -->` phục vụ bình luận PR tự động.

### 4.3.2. Tích hợp CI/CD qua GitHub Action (`action.yml`)

Tệp `action.yml` định nghĩa một *Composite GitHub Action* hoàn chỉnh kèm mẫu workflow tại `examples/github/pymutroute.yml`, cho phép đội ngũ phát triển tích hợp PyMutRoute vào kho GitHub chỉ với vài dòng YAML:
- **Đầu vào (`inputs`):** `project-dir`, `source-pkg` (bắt buộc), `config`, `routing-mode` (mặc định `cascaded`), `max-budget-usd` (mặc định `1.0`), `python-version` (mặc định `3.12`), `post-pr-comment` và `github-token`. Các khóa API và endpoint được truyền an toàn qua GitHub Secrets/Vars (`PMR_SLM_*`, `PMR_LLM_*`).
- **Quy trình thực thi 4 bước:** (1) Cài đặt Python bằng `actions/setup-python@v5`; (2) Cài đặt gói `pymutroute` trực tiếp từ `github.action_path`; (3) Chạy `pymutroute run` và xuất `report.md` + `report.html`, đồng thời đẩy 5 biến đầu ra (`run-dir`, `line-coverage`, `mutation-score`, `total-cost-usd`, `report-markdown`) vào `GITHUB_OUTPUT`; (4) Tự động tạo mới hoặc cập nhật bình luận tổng kết trên Pull Request qua `actions/github-script@v7` và tải `generated_tests/`, `report.html`, `report.md`, `metrics.json`, `per_symbol.csv` lên làm artifact bằng `actions/upload-artifact@v4`.

### 4.3.3. Web Dashboard tương tác bằng Streamlit

Giao diện Web Dashboard được thiết kế theo nguyên tắc **tách biệt hoàn toàn lớp dữ liệu và lớp hiển thị**: toàn bộ logic nạp phiên chạy, tính mức tiết kiệm so với Pure-LLM, thống kê sự kiện leo thang và sinh đồ thị lời gọi Mermaid nằm trong `src/pymutroute/dashboard/data.py` (255 câu lệnh, đạt độ phủ kiểm thử **97%** và `mypy --strict` sạch), còn `src/pymutroute/dashboard/app.py` (143 câu lệnh) đảm nhiệm kết xuất giao diện Streamlit gồm **4 tab chức năng**:
1. **Tab 1 — Overview & KPIs:** Hiển thị các chỉ số tổng quan (Pass Rate, Line/Branch Coverage, Mutation Score, số đột biến tương đương đã lọc, tỷ lệ SLM tự giải, chi phí thực tế USD và phần trăm tiết kiệm so với kịch bản Pure-LLM).
2. **Tab 2 — Cost & Routing Analysis:** Biểu đồ phân bổ lượt gọi và token giữa Tier 1 SLM và Tier 2 LLM, đối chiếu chi phí thực tế với chi phí giả định khi dùng thuần LLM, và bảng nhật ký chi tiết các sự kiện leo thang theo từng loại trigger.
3. **Tab 3 — Per-Symbol & Test Browser:** Bảng lọc từng biểu tượng từ `per_symbol.csv` theo trạng thái (*All / Passed / Failed / Escalated*), xem mã kiểm thử `generated_tests/test_*.py` có tô sáng cú pháp và nút tải tệp `.py` trực tiếp.
4. **Tab 4 — Call-Graph Explorer:** Hiển thị đồ thị lời gọi liên tệp tương tác dạng Mermaid `flowchart LR` cùng bảng danh sách cạnh phụ thuộc được xây dựng trực tiếp từ `RepoSymbolIndex` và C1.

---

## 4.4. Quy trình đóng gói phân phối và kiểm chứng cài đặt sạch

Gói `pymutroute` được đóng gói thành chuẩn phân phối Python (`wheel` và `sdist`) bằng lệnh `python -m build` với backend `hatchling==1.33.0`, tạo ra hai gói phân phối hợp lệ:
- `dist/pymutroute-0.1.0-py3-none-any.whl` (`81.114` bytes)
- `dist/pymutroute-0.1.0.tar.gz` (`241.452` bytes)

Để kiểm chứng khả năng cài đặt độc lập (không phụ thuộc môi trường phát triển), gói `.whl` đã được cài đặt trên một môi trường ảo hoàn toàn sạch (`/tmp/pmr-wheel-check`) và kiểm tra hai kịch bản đầu-cuối:
1. Lệnh `pymutroute --help` thoát mã `0`, hiển thị đầy đủ 4 lệnh con `init`, `run`, `report`, `estimate-cost`.
2. Lệnh `pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc` thoát mã `0`, ghi nhận kết quả thực đo trên dự án mẫu đa tệp `mini_calc`: lập chỉ mục **3 mô-đun** và **6 biểu tượng**, ngữ cảnh trung bình sau C1 slicing đạt **174,3 tokens**, tổng lượng token ước tính (3 vòng/biểu tượng) là **18.438 tokens** (`7.638` prompt + `10.800` completion); chi phí ước tính tương ứng là **\$0,0000** cho Pure-SLM (`qwen2.5-coder:7b-instruct`), **\$0,0318** cho Cascaded 25% escalation (`qwen2.5-coder:7b-instruct -> gpt-4o`, tiết kiệm 75,0%) và **\$0,1271** cho Pure-LLM (`gpt-4o`).

---

## 4.5. Kết quả kiểm thử và đảm bảo chất lượng phần mềm

Toàn bộ chất lượng kỹ thuật của mã nguồn PyMutRoute v0.1.0 được kiểm chứng tự động thông qua cổng chất lượng `make verify` trên môi trường Linux với Python `3.12.16` ở chi phí API **\$0,00** (sử dụng `FakeModelClient` và fixture cục bộ; kết quả gốc lưu tại `docs/testing_report.md`).

### 4.5.1. Tổng hợp kết quả cổng kiểm tra chất lượng (`make verify`)

Bảng 4.1 tổng hợp 6 hạng mục kiểm chứng tự động mà hệ thống đã vượt qua ở mốc phát hành `v0.1.0`.

**Bảng 4.1:** Tổng hợp kết quả kiểm tra chất lượng tự động của sản phẩm PyMutRoute v0.1.0.

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả | Chi tiết thực đo |
| :--- | :--- | :---: | :--- |
| **Toàn vẹn cấu trúc kho mã** | `python scripts/verify_repo.py` | **PASS** | `ALL CHECKS PASSED` (đủ cấu trúc gói, kỹ năng, đồng bộ tài liệu). |
| **Phân tích tĩnh & chuẩn mã** | `python -m ruff check .` | **PASS** | `All checks passed!` (0 lỗi, 0 cảnh báo trên `src/`, `tests/`, `scripts/`). |
| **Kiểm tra kiểu tĩnh nghiêm ngặt** | `python -m mypy` (`strict = true`) | **PASS** | `Success: no issues found in 34 source files`. |
| **Kiểm thử tự động (Unit + Integration + CLI + Dashboard)** | `python -m pytest` | **PASS** | **162 passed**, **1 skipped**, **1 deselected** (thời gian chạy: `60,02s`). |
| **Độ phủ mã nguồn** | `python -m pytest --cov=pymutroute` | **PASS** | **87%** tổng thể (`3.200` câu lệnh, `416` chưa phủ); **90,6%** (`2.769 / 3.057`) cho toàn bộ phần lõi ngoài giao diện Streamlit `dashboard/app.py`. |
| **Đóng gói & cài đặt sạch (`.whl`)** | `python -m build` + venv sạch | **PASS** | Build thành công `.whl` (`81.114` B) & `.tar.gz` (`241.452` B); chạy sạch CLI trên venv trống. |

*Giải trình 2 ca kiểm thử không thực thi trong đợt chạy mặc định:* (i) `1 skipped` trong `tests/test_mutation.py` là ca kiểm thử tích hợp trực tiếp với binary `mutmut` (được bỏ qua có điều kiện khi môi trường dev không cài sẵn `mutmut`, vốn được đóng gói trong Docker thực nghiệm P4); (ii) `1 deselected` trong `tests/test_models.py` mang nhãn `@pytest.mark.live` gọi API thật, được tách riêng mặc định để giữ bộ kiểm thử CI ngoại tuyến và không phát sinh chi phí.

### 4.5.2. Phân tích độ phủ mã nguồn theo từng mô-đun (`pytest-cov`)

Bảng 4.2 trình bày chi tiết độ phủ câu lệnh thực đo trên từng nhóm mô-đun của `src/pymutroute/` (162 passed trong `65,06s`).

**Bảng 4.2:** Kết quả độ phủ kiểm thử đơn vị theo từng nhóm mô-đun của PyMutRoute v0.1.0.

| Nhóm mô-đun / Tệp nguồn (`src/pymutroute/`) | Số câu lệnh (`Stmts`) | Chưa phủ (`Miss`) | Độ phủ (`Cover`) | Vai trò kiến trúc |
| :--- | ---: | ---: | ---: | :--- |
| `__init__.py`, `types.py` | 112 | 0 | **100%** | Điểm vào & lược đồ dữ liệu bất biến |
| `config.py`, `logging_utils.py` | 160 | 2 | **99%** | Cấu hình Pydantic v2 & nhật ký JSONL |
| `pipeline.py` | 178 | 19 | **89%** | Điều phối pipeline đầu-cuối |
| `slicer/` (`__init__`, `base`, `ast_slicer`) | 524 | 67 | **87%** | **C1** — Cắt lát ngữ cảnh AST & Call-Graph |
| `models/` (`__init__`, `base`, `pricing`, `fake`, `openai_compat`) | 224 | 43 | **81%** | Giao tiếp OpenAI-compat, bảng giá (`100%`), Fake (`90%`) |
| `router/` (`__init__`, `base`, `policies`) | 88 | 1 | **99%** | **C3** — Chính sách định tuyến (`policies.py`: `98%`) |
| `runner/` (`__init__`, `base`, `pytest_runner`) | 160 | 15 | **91%** | Hộp cát `pytest` + `coverage.py` (`pytest_runner.py`: `90%`) |
| `mutation/` (`__init__`, `base`, `engine`, `stage1_rules`, `stage2_slm`) | 645 | 90 | **86%** | **C2** — `MutmutEngine` (`84%`), Stage 1 (`82%`), Stage 2 (`97%`) |
| `agent/` (`__init__`, `code_extract`, `prompts`, `loop`) | 306 | 20 | **93%** | Vòng lặp `TestGenAgent` (`95%`), `prompts` (`95%`) |
| `cli/` (`__init__`, `app`, `report_html`) | 403 | 23 | **94%** | Sản phẩm CLI (`app.py`: `94%`, `report_html.py`: `94%`) |
| `dashboard/data.py` & `dashboard/__init__.py` | 257 | 8 | **97%** | Lớp logic phân tích & Mermaid của Dashboard |
| `dashboard/app.py` | 143 | 128 | **10%** | Lớp kết xuất giao diện Streamlit (yêu cầu runtime UI) |
| **TỔNG CỘNG (34 tệp nguồn)** | **3.200** | **416** | **87%** | **90,6%** (`2.769 / 3.057`) nếu tách riêng UI `dashboard/app.py` |

Kết quả trên khẳng định độ tin cậy kỹ thuật cao của sản phẩm: tất cả các thành phần cốt lõi mang tính quyết định khoa học đều vượt xa mục tiêu độ phủ $\ge 70\%$ đề ra ở `NFR-05` (C3 Router đạt 98–99%, C2 Stage 2 đạt 97%, Dashboard Data Layer đạt 97%, Agent Loop đạt 95%, CLI đạt 94%, Sandbox Runner đạt 90–91%, Pipeline đạt 89%, C1 Slicer đạt 87%), đồng thời đạt 100% sạch lỗi kiểu tĩnh `mypy --strict` và `ruff`.

---

## 4.6. Tổng kết Chương 4

Chương 4 đã trình bày đầy đủ quá trình cài đặt, đóng gói và kiểm thử sản phẩm phần mềm **PyMutRoute v0.1.0** (hoàn thiện 3 giao diện CLI, GitHub Action, Web Dashboard và đóng gói wheel cài đặt sạch; độ phủ 87% tổng thể và 90,6% phần lõi ở 162 ca kiểm thử cơ sở). Trên nền tảng đó, phiên bản **PyMutRoute `v0.2.0`** mở rộng lên **38 tệp nguồn trong `src/pymutroute/`** với đầy đủ kiểu tĩnh nghiêm ngặt (`mypy --strict` 0 lỗi, `ruff` 0 lỗi), tích hợp đo lường thời gian chi tiết (`TimingBreakdown`, `cpu_sum_elapsed_s`, `network_retries`, `timing_contaminated`), ghi đè mô hình qua `PMR_PREDICTIVE_MODEL_PATH`, bộ kiểm toán C2 v2 (`experiments/scripts/audit_c2_v2.py` và `label_mutants.py --include-context`), sổ tay thực nghiệm Colab L4 (`scripts/colab_v2_runner.ipynb`, `scripts/colab_v2_ablation_runner.ipynb`), và mở rộng bộ kiểm thử ngoại tuyến lên **273 ca `pytest` đạt xanh (1 deselected)** cùng **58/58 tạo tác v1.0** kiểm chứng nguyên vẹn qua `results/MANIFEST.sha256`. Nền tảng kỹ thuật vững chắc này đảm bảo tính tái lập hoàn chỉnh cho toàn bộ thực nghiệm v1.0 và v2.0 ở Chương 5.
