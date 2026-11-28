# Đặc tả Yêu cầu Phần mềm (Software Requirements Specification) — PyMutRoute

> **Tài liệu nguồn cho:** Chương 2 (Phân tích yêu cầu & Đặc tả ca sử dụng) — Đề án Thạc sĩ Kỹ thuật Phần mềm.
> **Thuật ngữ chuẩn:** Tuân thủ [`docs/glossary.md`](../glossary.md).
> **Tham chiếu mã nguồn:** Bám sát kiến trúc đã cài đặt tại `src/pymutroute/` và phạm vi sản phẩm Phase 3 (`docs/phases/P3.md`).

---

## 1. Tác nhân hệ thống (Actors)

Hệ thống PyMutRoute phục vụ 3 nhóm tác nhân chính với mục tiêu và giao diện tương tác khác nhau:

| Mã tác nhân | Tên tác nhân | Mô tả vai trò | Giao diện tương tác chính |
|---|---|---|---|
| **A1** | **Lập trình viên Python (Developer)** | Người phát triển dự án Python đa tệp muốn tự động sinh bộ kiểm thử đơn vị (unit test) chất lượng cao (đạt độ phủ và điểm đột biến cao) với chi phí gọi API thấp, sau đó duyệt và tích hợp vào kho mã nguồn. | Giao diện dòng lệnh (`pymutroute` CLI), tệp cấu hình YAML, Web Dashboard (Streamlit). |
| **A2** | **Kỹ sư CI/CD (GitHub Actions)** | Hệ thống tích hợp liên tục (hoặc kỹ sư DevOps cấu hình pipeline) tự động kích hoạt PyMutRoute mỗi khi có Pull Request (PR) mới, kiểm thử các tệp Python vừa thay đổi, đăng báo cáo tổng hợp lên PR và lưu trữ bộ kiểm thử sinh ra làm artifact. | GitHub Action (`action.yml`), biến môi trường `PMR_*` / GitHub Secrets, CLI chế độ không tương tác. |
| **A3** | **Nhà nghiên cứu thực nghiệm (Researcher)** | Học viên cao học / nhà nghiên cứu AI4SE tiến hành thực nghiệm so sánh với các phương pháp đối chứng (RQ1–RQ2), chạy nghiên cứu cắt bỏ thành phần (Ablation Study) và phân tích độ nhạy tham số $(k, m, T)$ (RQ3), gán nhãn đột biến tương đương và phân tích lỗi (RQ4). | CLI kèm tệp YAML thực nghiệm, hàm Python API `run_pipeline()`, tập nhật ký tái lập (`results/<run_id>/`). |

---

## 2. Yêu cầu chức năng (Functional Requirements: FR-01 → FR-10)

| Mã FR | Tên yêu cầu | Mô tả chi tiết & Ràng buộc nghiệp vụ | Thành phần / Mã nguồn ánh xạ | Đóng góp / Phạm vi |
|---|---|---|---|---|
| **FR-01** | **Khám phá symbol & Cắt lát ngữ cảnh liên tệp theo ngân sách token** | Quét toàn bộ dự án Python (hỗ trợ cả cấu trúc phẳng và `src/`), loại trừ thư mục ảo/cache (`.venv`, `__pycache__`, `.git`, `build`, `dist`) để liệt kê danh sách `Symbol` (hàm, phương thức, lớp) thuộc gói nguồn `source_pkg`. Với mỗi `Symbol`, xây dựng đồ thị lời gọi (call graph) liên tệp theo bước `max_hops` (mặc định 2), giải chính xác `import`, `from ... import ...`, relative imports (`.ops`, `..pkg`) và chuỗi re-export qua `__init__.py` (có chống vòng lặp vô hạn). Đóng gói `CodeContext` theo ngân sách `max_context_tokens` (ưu tiên: mã nguồn hàm đích → imports liên quan → callees theo BFS, rút gọn chữ ký + docstring khi vượt ngân sách) và tính chỉ số `cross_file_complexity` ($|\mathcal{C}_{\text{cross}}| + |\mathcal{E}_{\text{ext}}|$) trước khi cắt ngân sách. | `slicer/ast_slicer.py` (`RepoSymbolIndex`, `CallGraphSlicer`, `WholeFileSlicer`, `build_slicer`) | **C1** |
| **FR-02** | **Vòng lặp sinh, kiểm tra cú pháp và sửa lỗi bộ kiểm thử (Phase A)** | Với mỗi `Symbol`, sinh mã kiểm thử `pytest` từ `CodeContext` (`build_initial_test_prompt`), trích xuất khối mã Python (`extract_python_code`) và kiểm tra nhanh cú pháp bằng `ast.parse` (`validate_python_syntax`) trước khi chạy hộp cát. Khi kiểm thử thất bại, phản hồi thông điệp lỗi và mã cũ để yêu cầu mô hình tự sửa (`build_repair_prompt`). Khi kiểm thử chạy xanh nhưng độ phủ dòng cục bộ của `Symbol` chưa đạt `target_coverage_pct` (mặc định 90%), gửi danh sách dòng/nhánh chưa phủ để sinh bổ sung (`build_coverage_prompt`). Luôn lưu giữ phiên bản kiểm thử chạy xanh có hạng độ phủ cao nhất (`best_test_code`). | `agent/loop.py` (`TestGenAgent`), `agent/prompts.py`, `agent/code_extract.py` | Lõi tích hợp |
| **FR-03** | **Thực thi hộp cát kiểm thử và đo độ phủ dòng/nhánh** | Chạy tệp kiểm thử sinh ra đối với dự án đích trong tiến trình con độc lập (`coverage run --branch --source=<pkg> -m pytest`) với trình thông dịch Python có thể cấu hình riêng (`runner.python_executable`). Phân tích đầu ra `pytest` để đếm số test `passed/failed/errored`, phân loại nhóm lỗi thô (`ErrorKind`: `NONE`, `SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, `TIMEOUT`), và xuất `coverage json` thành `CoverageReport` (độ phủ dòng/nhánh tổng và chi tiết `FileCoverage` theo từng tệp). | `runner/pytest_runner.py` (`PytestSandboxRunner`, `classify_error`, `parse_coverage_json`) | Hạ tầng |
| **FR-04** | **Kiểm thử đột biến trên dòng đã phủ và diệt đột biến (Phase B)** | Sau khi có bộ kiểm thử chạy xanh ở Phase A, kích hoạt công cụ `mutmut` trên gói đích với tùy chọn tầng hạ tầng `mutate_only_covered_lines = true` (`covered_only=True`), tự dọn cache `mutants/` cũ và bảo toàn `pyproject.toml` gốc của dự án đích. Lọc các đột biến còn sống (surviving mutants) nằm trong phạm vi tệp và dòng của `Symbol`. Với mỗi đột biến khả thi (không tương đương), yêu cầu mô hình sinh bổ sung khẳng định (`build_mutant_kill_prompt`), chạy lại `pytest` và `mutmut` để xác minh: (i) đột biến mục tiêu bị tiêu diệt, (ii) tổng số đột biến còn sống giảm thực sự, và (iii) không gây thoái lui độ phủ (`no_cov_regression`); nếu không đạt thì khôi phục `best_test_code`. | `mutation/engine.py` (`MutmutEngine`), `agent/loop.py` (Phase B) | Hạ tầng + C2 |
| **FR-05** | **Lọc đột biến tương đương 2 tầng bảo thủ** | Phân loại các đột biến còn sống theo nguyên tắc *precision-first* (tránh loại nhầm đột biến có thể tiêu diệt): **Tầng 1 (`AstEquivalenceFilter`)** áp dụng 5 luật phân tích tĩnh AST đặc thù Python có chi phí \$0 (`docstring_or_comment_only`, `type_annotation_only`, `dead_code_branch`, `logging_or_debug_string`, `algebraic_identity` bảo toàn kiểu dữ liệu Python). **Tầng 2 (`SlmEquivalenceFilter`)** chỉ được gọi khi Tầng 1 chưa kết luận tương đương (short-circuit trong `TwoStageEquivalenceFilter`), truy vấn Mô hình ngôn ngữ cỡ nhỏ (SLM) ở `temperature=0.0` yêu cầu JSON chặt `{"equivalent", "confidence", "reason"}` và chỉ kết luận tương đương khi `equivalent == True` và `confidence >= confidence_threshold` (mặc định 0.7 trong cấu hình); mọi lỗi phân tích JSON hoặc lỗi mạng đều trả về `False` bảo thủ. | `mutation/stage1_rules.py`, `mutation/stage2_slm.py` (`AstEquivalenceFilter`, `SlmEquivalenceFilter`, `TwoStageEquivalenceFilter`, `NoOpEquivalenceFilter`, `build_equivalence_filter`) | **C2** |
| **FR-06** | **Định tuyến theo tầng SLM→LLM và Bảo vệ ngân sách (Budget Guard)** | Quyết định thuần, tất định (`RoutingPolicy.decide(TaskState) -> RoutingDecision`) chọn `Tier.SLM` mặc định và leo thang lên `Tier.LLM` theo 3 điều kiện có thứ tự ưu tiên chặt: (1) `consecutive_failures >= max_fail_rounds` ($k$, mặc định 2, trigger `fail_rounds_exceeded`), (2) `surviving_mutant_rounds >= max_mutant_rounds` ($m$, mặc định 1, trigger `stubborn_mutant`), (3) `cross_file_complexity >= complexity_threshold` ($T$, mặc định 5, trigger `cross_file_complexity`). Khi chi phí tích lũy `total_cost_usd >= max_cost_usd`, cơ chế **Budget Guard** chặn gọi `Tier.LLM` và hạ cấp an toàn về `Tier.SLM` với trigger `budget_cap_downgrade` (đồng thời vòng lặp `pipeline`/`agent` dừng sớm khi chạm trần ngân sách cứng). | `router/policies.py` (`CascadedPolicy`, `SlmOnlyPolicy`, `LlmOnlyPolicy`, `build_router`), `pipeline.py` | **C3** |
| **FR-07** | **Quản lý cấu hình YAML, ghi đè biến môi trường và chuyển mạch Ablation** | Nạp cấu hình từ tệp YAML (`load_config`) có kiểm tra ràng buộc kiểu và miền giá trị bằng Pydantic v2 (`PyMutRouteConfig`), hỗ trợ ghi đè khóa bí mật và endpoint từ biến môi trường (`PMR_SLM_BASE_URL`, `PMR_SLM_MODEL`, `PMR_SLM_API_KEY`, `PMR_LLM_*`). Cho phép bật/tắt độc lập mọi thành phần để chạy nghiên cứu cắt bỏ thành phần (RQ3): `slicing.enabled` (`CallGraphSlicer` vs `WholeFileSlicer`), `eq_filter.stage1_enabled`, `eq_filter.stage2_enabled`, `routing.mode` (`cascaded` / `slm_only` / `llm_only`), và lưới ngưỡng $(k, m, T)$. | `config.py` (`PyMutRouteConfig`, `load_config`) | Hạ tầng + RQ3 |
| **FR-08** | **Giao diện dòng lệnh `pymutroute` (CLI)** | Cung cấp công cụ dòng lệnh đóng gói bằng `typer` + `rich` gồm các lệnh: `pymutroute init` (sinh tệp cấu hình YAML mẫu), `pymutroute run <path> [--config] [--source-pkg] [--output-dir]` (chạy toàn bộ `run_pipeline()` và hiển thị tiến độ/bảng tổng kết), `pymutroute report <run_id>` (đọc `results/<run_id>/` và xuất báo cáo định dạng JSON/HTML), và `pymutroute estimate-cost <path>` (quét tĩnh dự án để ước lượng số symbol, token và chi phí trước khi gọi API). | `cli/` *(P3.1)*, gọi `pipeline.py` | Sản phẩm KTPM |
| **FR-09** | **Tích hợp CI/CD qua GitHub Action** | Cung cấp composite GitHub Action (`action.yml`) và workflow mẫu (`examples/github/pymutroute.yml`) tự động phát hiện các tệp Python thay đổi trong Pull Request (`git diff`), chạy `pymutroute run` với giới hạn ngân sách PR, tự động đăng bình luận bảng tổng hợp (Pass Rate, Line/Branch Coverage, Mutation Score, tỷ lệ SLM tự giải, chi phí USD) lên PR, và tải thư mục `generated_tests/` làm build artifact. | `action.yml`, `examples/github/pymutroute.yml` *(P3.2)* | Sản phẩm KTPM |
| **FR-10** | **Ghi nhật ký tái lập khoa học và Web Dashboard trực quan** | Tự động xuất trọn bộ hồ sơ thực nghiệm vào `results/<run_id>/`: `config.yaml` (đã che khóa API thành `***`), `llm_calls.jsonl` (nhật ký append-only từng lời gọi mô hình gồm `task_id`, `tier`, `model_id`, `prompt_hash` SHA-256, `prompt_tokens`, `completion_tokens`, `cost_usd`, `latency_s`, `timestamp`), `metrics.json`, `per_symbol.csv`, và `generated_tests/`. Cung cấp Web Dashboard (Streamlit) đọc trực tiếp `results/<run_id>/` để trực quan hóa: đồ thị lời gọi (call graph), tiến trình Coverage/Mutation, so sánh chi phí thực tế theo tầng với ước tính thuần LLM, danh sách đột biến còn sống và xem/tải bộ kiểm thử sinh ra. | `logging_utils.py` (`LLMCallLogger`), `pipeline.py` (`PipelineReport`), `dashboard/` *(P3.3)* | Tái lập + Sản phẩm KTPM |

---

## 3. Yêu cầu phi chức năng (Non-Functional Requirements: NFR-01 → NFR-07)

| Mã NFR | Nhóm chất lượng | Tiêu chí đo lường cụ thể | Cơ chế hiện thực hóa trong hệ thống |
|---|---|---|---|
| **NFR-01** | **An toàn hộp cát thực thi (Security & Isolation)** | Mã kiểm thử do AI sinh ra không bao giờ được tiếp cận khóa API bí mật của máy chủ chạy PyMutRoute và không được treo vô hạn hoặc để lại tiến trình mồ côi (*zombie/orphan processes*). | (1) `_sanitize_env()` trong `runner/pytest_runner.py` loại bỏ toàn bộ biến môi trường bắt đầu bằng `PMR_` hoặc kết thúc bằng `_API_KEY`, `_SECRET`, `_TOKEN`, `_PASSWORD` trước khi `Popen`. (2) Chạy tiến trình con với `start_new_session=True`; khi quá `timeout_s` (mặc định 30s), gửi `SIGKILL` tới toàn bộ nhóm tiến trình qua `os.killpg(os.getpgid(proc.pid), signal.SIGKILL)`. (3) `_sanitized_config_dict()` che mọi `api_key` thành `***` khi ghi `config.yaml`. (4) Hỗ trợ cấu hình triển khai trong container Docker `--network=none`. |
| **NFR-02** | **Hiệu năng và kiểm soát ngân sách (Performance & Cost Control)** | Tốc độ cắt lát ngữ cảnh C1 và lọc AST Tầng 1 C2 đạt mức mili-giây trên mỗi symbol/mutant với chi phí \$0; chi phí API không bao giờ vượt quá ngân sách cấu hình (`max_cost_usd`). | (1) `CallGraphSlicer` và `AstEquivalenceFilter` chạy thuần Python `ast` không gọi mạng. (2) Hàm `estimate_tokens(text) = max(1, len(text) // 4)` giới hạn kích thước ngữ cảnh theo `max_context_tokens` (mặc định 4096). (3) Cơ chế **Budget Guard** hai lớp: hạ cấp `budget_cap_downgrade` tại `RoutingPolicy` và dừng sớm tại `TestGenAgent`/`run_pipeline` khi chạm `max_cost_usd`; giới hạn số vòng `max_rounds` (mặc định 6). |
| **NFR-03** | **Khả năng mở rộng và giảm ghép nối (Extensibility & Modularity)** | Có thể thay đổi nhà cung cấp mô hình (Ollama, vLLM, OpenAI, DeepSeek, Claude proxy), chiến lược cắt ngữ cảnh, công cụ đột biến, bộ lọc tương đương hoặc chính sách định tuyến mà không sửa đổi vòng lặp lõi `TestGenAgent`. | Kiến trúc *Interface-first* với 6 `@runtime_checkable Protocol` (`ModelClient`, `ContextSlicer`, `TestRunner`, `MutationEngine`, `EquivalenceFilter`, `RoutingPolicy`) kết hợp Strategy Pattern và các hàm factory (`build_slicer`, `build_equivalence_filter`, `build_router`). Giao tiếp mô hình chuẩn hóa theo OpenAI-compatible `/chat/completions` qua `httpx` nhẹ, hỗ trợ inject `httpx.MockTransport`. |
| **NFR-04** | **Tính tái lập khoa học (Reproducibility)** | Mọi lượt chạy thực nghiệm đều có thể truy vết đầy đủ cấu hình, chuỗi lời gọi mô hình, số token và chi phí; cho phép kiểm thử toàn bộ pipeline offline với chi phí \$0. | Cố định `seed` (mặc định 42) và `temperature` (0.2 cho sinh test, 0.0 cho phân loại C2 Stage 2); đặt tên thư mục theo `run_id = YYYYMMDD-HHMM-<tag>`; ghi append-only `llm_calls.jsonl` kèm mã băm SHA-256 `prompt_hash`; cung cấp `FakeModelClient` và `_LoggingModelClientProxy` để chạy kiểm thử hồi quy không tốn chi phí. |
| **NFR-05** | **Khả năng kiểm thử và chất lượng mã nguồn (Testability & Code Quality)** | Độ phủ kiểm thử đơn vị của chính gói phần mềm `pymutroute` đạt **$\ge 70\%$**; không có lỗi kiểu tĩnh và lỗi định dạng/lint. | Kiểm chứng tự động qua `make verify`: `pytest` đạt **145/145 test pass**, độ phủ gói `src/pymutroute` đạt **89%** (vượt ngưỡng 70% tại mốc `phase-2-done`), `mypy --strict` sạch trên 28 tệp mã nguồn, `ruff check` sạch 0 cảnh báo. |
| **NFR-06** | **Tính tương thích môi trường và triển khai không GPU (Compatibility & Portability)** | Có thể kiểm thử các dự án đích sử dụng Python 3.8–3.12 (như tập 20 dự án ProjectTest và 26 lỗi BugsInPy) đồng thời chạy nhẹ trên máy chủ CI/CD không có GPU. | Tách biệt môi trường chạy lõi `pymutroute` (chỉ 3 phụ thuộc lõi `pydantic`, `pyyaml`, `httpx`) với môi trường thực thi dự án đích thông qua tham số `runner.python_executable` (dùng chung cho cả `PytestSandboxRunner` và `MutmutEngine`). Tách biệt suy luận SLM sang endpoint HTTP từ xa (Ollama/vLLM cục bộ hoặc Google Colab) nên máy chủ CI chỉ cần CPU. |
| **NFR-07** | **Khả năng bảo trì và quan sát lỗi (Maintainability & Observability)** | Trạng thái trao đổi giữa các module không có hiệu ứng phụ ẩn (*side-effect*); mọi quyết định định tuyến và nguyên nhân lỗi đều được ghi nhận rõ ràng. | Toàn bộ lược đồ dữ liệu lõi trong `types.py` là bất biến (`@dataclass(frozen=True)` và `StrEnum`); `RoutingDecision` trả về tường minh `(tier, escalated, reason, trigger)`; `RunResult` phân loại rõ `ErrorKind`; mọi quyết định thiết kế lớn được ghi nhận trong 5 ADR (`docs/decisions/0001`–`0005`). |

---

## 4. Đặc tả chi tiết 4 Use Case chính

### UC-01: Sinh bộ kiểm thử đơn vị qua giao diện dòng lệnh (CLI)

| Thuộc tính | Nội dung đặc tả |
|---|---|
| **Mã & Tên Use Case** | **UC-01** — Sinh bộ kiểm thử đơn vị tự động qua CLI (`pymutroute run`) |
| **Tác nhân chính** | Lập trình viên Python (**A1**) |
| **Tác nhân phụ** | Máy chủ Tier 1 SLM (Ollama/vLLM), API Tier 2 Frontier LLM |
| **Mục tiêu** | Tự động sinh bộ kiểm thử `pytest` cho một dự án Python đa tệp, tối ưu đồng thời độ phủ, điểm đột biến và chi phí token. |
| **Tiền điều kiện** | Dự án Python đích tồn tại trên đĩa; người dùng đã cài đặt gói `pymutroute`; đã khởi tạo cấu hình YAML (hoặc dùng mặc định) và cung cấp endpoint SLM / khóa API LLM qua biến môi trường `PMR_*`. |
| **Hậu điều kiện** | Thư mục `results/<run_id>/` chứa đầy đủ bộ kiểm thử sinh ra (`generated_tests/test_*.py`), báo cáo tổng hợp (`metrics.json`, `per_symbol.csv`), cấu hình đã che khóa bí mật (`config.yaml`) và nhật ký lời gọi (`llm_calls.jsonl`). |
| **Ánh xạ FR/NFR** | `FR-01` → `FR-08`, `FR-10`, `NFR-01`, `NFR-02`, `NFR-04` |

**Luồng sự kiện chính (Main Flow):**
1. Lập trình viên chạy lệnh `pymutroute run <project_dir> --source-pkg <pkg> --config pymutroute.yaml`.
2. Hệ thống nạp và kiểm định cấu hình qua `load_config()` (áp dụng ghi đè `PMR_*`), khởi tạo thư mục đầu ra và `LLMCallLogger`, lưu bản sao `config.yaml` đã ẩn API key.
3. Hệ thống khởi tạo các thành phần theo cấu hình: `build_slicer()` (C1), `build_router()` (C3), `build_equivalence_filter()` (C2), `PytestSandboxRunner`, `MutmutEngine` và `TestGenAgent`.
4. `ContextSlicer.discover_symbols()` quét dự án và lọc các `Symbol` thuộc `source_pkg`.
5. Với từng `Symbol` (khi chi phí tích lũy chưa chạm `budget.max_cost_usd`):
   - **Bước 5a (C1):** `slicer.slice(symbol, max_tokens)` tạo `CodeContext` tối thiểu và tính `cross_file_complexity`.
   - **Bước 5b (Phase A — Coverage & Repair):** `TestGenAgent` lặp tối đa `max_rounds` vòng: gọi `router.decide(TaskState)` chọn Tier 1 SLM (hoặc leo thang Tier 2 LLM nếu kích hoạt $T$ hoặc $k$), sinh/sửa mã test, kiểm tra cú pháp `ast.parse`, thực thi qua `PytestSandboxRunner`, cập nhật `best_test_code` và dừng sớm khi độ phủ dòng đạt `target_coverage_pct` (90%).
   - **Bước 5c (Phase B — Mutation & C2):** Nếu test đã chạy xanh, `MutmutEngine.run(covered_only=True)` sinh đột biến trên dòng đã phủ; mỗi đột biến còn sống thuộc `Symbol` đi qua `TwoStageEquivalenceFilter` (Stage 1 AST → Stage 2 SLM). Các đột biến không tương đương được đưa vào vòng lặp diệt đột biến (tối đa `max(2, m + 1)` lượt), có leo thang trigger $m$ và xác minh chống thoái lui độ phủ.
   - **Bước 5d:** Ghi `best_test_code` vào `generated_tests/test_<module>_<qualname>.py`.
6. Sau khi hoàn tất mọi `Symbol`, hệ thống tổng hợp `PipelineReport`, xuất `metrics.json`, `per_symbol.csv` và in bảng kết quả (Pass Rate, Coverage, Mutation Score, tỷ lệ SLM tự giải, tổng chi phí USD) ra màn hình CLI.

**Luồng thay thế & Ngoại lệ (Alternative / Exception Flows):**
- **E1 (Lỗi cấu hình / thiếu tệp):** `load_config()` phát sinh `FileNotFoundError` hoặc lỗi kiểm định Pydantic; CLI báo lỗi chi tiết và thoát với mã lỗi khác 0.
- **E2 (Chạm trần ngân sách `max_cost_usd`):** Tại `RoutingPolicy`, mọi yêu cầu leo thang LLM bị hạ cấp về `Tier.SLM` (`budget_cap_downgrade`); nếu ngân sách cứng cạn kiệt, vòng lặp dừng sớm an toàn và vẫn xuất đầy đủ kết quả của các symbol đã xử lý.
- **E3 (Mã kiểm thử sinh ra treo vô hạn):** `PytestSandboxRunner` kích hoạt `TimeoutExpired`, hủy toàn bộ nhóm tiến trình bằng `SIGKILL`, trả về `ErrorKind.TIMEOUT` để agent sửa ở vòng kế tiếp.
- **E4 (Mất kết nối endpoint SLM/LLM):** `OpenAICompatClient` tự động thử lại theo `max_retries` đối với lỗi HTTP 429/5xx; nếu vẫn lỗi thì ghi log và chuyển sang xử lý ngoại lệ an toàn.

---

### UC-02: Tự động sinh và đánh giá kiểm thử trên Pull Request (GitHub Action)

| Thuộc tính | Nội dung đặc tả |
|---|---|
| **Mã & Tên Use Case** | **UC-02** — Tự động sinh và đánh giá kiểm thử đơn vị trên Pull Request |
| **Tác nhân chính** | Kỹ sư CI/CD / GitHub Actions (**A2**) |
| **Tác nhân phụ** | Lập trình viên mở PR (**A1**), Endpoint SLM, API Tier 2 LLM |
| **Mục tiêu** | Tự động kiểm tra và bổ sung unit test cho các tệp Python bị thay đổi trong PR, cung cấp phản hồi tức thì về Coverage, Mutation Score và chi phí ngay trên giao diện Pull Request. |
| **Tiền điều kiện** | Kho mã nguồn đã cấu hình workflow `.github/workflows/pymutroute.yml` tham chiếu tới `action.yml`; các khóa bí mật (`PMR_LLM_API_KEY`, `PMR_SLM_BASE_URL`) đã khai báo trong GitHub Secrets. |
| **Hậu điều kiện** | Pull Request có bình luận bảng báo cáo mới nhất từ PyMutRoute; bộ kiểm thử sinh ra được tải lên thành GitHub Actions Artifact để lập trình viên tải về hoặc cherry-pick. |
| **Ánh xạ FR/NFR** | `FR-01` → `FR-07`, `FR-09`, `NFR-01`, `NFR-02`, `NFR-06` |

**Luồng sự kiện chính (Main Flow):**
1. Lập trình viên đẩy commit mới hoặc mở Pull Request trên GitHub.
2. GitHub Actions kích hoạt job trên runner CPU-only (không cần GPU), checkout mã nguồn và cài đặt môi trường Python đích cùng `pymutroute`.
3. Action xác định danh sách tệp `.py` thay đổi trong PR (`git diff --name-only`) thuộc gói nguồn đích.
4. Action thực thi `pymutroute run` với cấu hình ngân sách giới hạn cho PR (ví dụ `max_cost_usd <= 0.50`) và `runner.python_executable` trỏ tới venv của dự án đích.
5. Hệ thống sinh kiểm thử qua quy trình Phase A + Phase B (tương tự bước 4–6 của `UC-01`) trong hộp cát đã lọc sạch biến môi trường nhạy cảm (`NFR-01`).
6. Action đọc `metrics.json` và `per_symbol.csv`, định dạng bảng Markdown (số symbol, Pass Rate, Line/Branch Coverage, Mutation Score, % SLM tự giải, chi phí USD) và đăng bình luận lên Pull Request.
7. Action nén và tải lên thư mục `generated_tests/` cùng báo cáo làm Artifact của phiên CI.

**Luồng thay thế & Ngoại lệ (Alternative / Exception Flows):**
- **A1 (PR không thay đổi tệp Python nào trong gói nguồn):** Action bỏ qua bước gọi mô hình, ghi thông báo gọn trong log CI và kết thúc thành công (chi phí \$0).
- **E1 (Thiếu GitHub Secret hoặc vượt ngân sách PR):** Nếu thiếu `PMR_LLM_API_KEY`, Action có thể fallback sang chế độ `slm_only` (nếu được cấu hình) hoặc báo lỗi rõ ràng mà không làm lộ thông tin bí mật trong log.

---

### UC-03: Chạy thực nghiệm cắt bỏ thành phần (Ablation Study) và phân tích độ nhạy

| Thuộc tính | Nội dung đặc tả |
|---|---|
| **Mã & Tên Use Case** | **UC-03** — Chạy thực nghiệm Ablation (RQ3) và so sánh chi phí–hiệu quả (RQ1–RQ2) |
| **Tác nhân chính** | Nhà nghiên cứu thực nghiệm (**A3**) |
| **Tác nhân phụ** | Endpoint SLM (`Qwen2.5-Coder-7B-Instruct`), API Tier 2 LLM (`GPT-4o` / `DeepSeek`) |
| **Mục tiêu** | Đo lường độc lập đóng góp của C1 (Slicing), C2 (Lọc tương đương 2 tầng), C3 (Định tuyến theo tầng) và khảo sát độ nhạy ngưỡng $(k, m, T)$ trên tập benchmark chuẩn với tính tái lập cao. |
| **Tiền điều kiện** | Bộ dữ liệu benchmark (20 dự án ProjectTest / tập con CoverUp / 26 lỗi BugsInPy) đã được cài đặt và cố định commit hash (`benchmarks.lock`); ngân sách thực nghiệm đã được ước tính và phê duyệt. |
| **Hậu điều kiện** | Mỗi biến thể cấu hình tạo ra một thư mục `results/<run_id>/` riêng biệt, chứa đầy đủ `config.yaml`, `llm_calls.jsonl`, `metrics.json`, `per_symbol.csv` để script phân tích thống kê và vẽ đường biên Pareto đọc tự động. |
| **Ánh xạ FR/NFR** | `FR-01`, `FR-05`, `FR-06`, `FR-07`, `FR-10`, `NFR-03`, `NFR-04`, `NFR-06` |

**Luồng sự kiện chính (Main Flow):**
1. Nhà nghiên cứu chuẩn bị các tệp cấu hình YAML cho từng biến thể thực nghiệm (cố định `seed = 42`, `temperature = 0.2`):
   - *Full PyMutRoute:* `slicing.enabled=true`, `eq_filter.stage1/stage2=true`, `routing.mode=cascaded`.
   - *w/o C1:* `slicing.enabled=false` (kích hoạt `WholeFileSlicer`).
   - *w/o C2:* `eq_filter.stage1_enabled=false`, `stage2_enabled=false` (kích hoạt `NoOpEquivalenceFilter`), hoặc tắt riêng từng tầng Stage 1 / Stage 2.
   - *w/o C3 (Baselines):* `routing.mode=slm_only` (Pure-SLM) và `routing.mode=llm_only` (Pure-LLM).
   - *Sensitivity Grid:* Quét lưới tham số $k \in \{1, 2, 3\}$, $m \in \{1, 2\}$, $T \in \{3, 5, 8\}$.
2. Nhà nghiên cứu chạy thử lệnh `pymutroute estimate-cost` (hoặc chạy dry-run với `FakeModelClient`) để kiểm tra trước tổng chi phí ước tính.
3. Nhà nghiên cứu thực thi script benchmark gọi `run_pipeline()` qua từng cấu hình và lặp $N = 3$ lần cho mỗi dự án đích.
4. Với mỗi lượt chạy, hệ thống ghi nhận toàn bộ lời gọi mô hình vào `llm_calls.jsonl`, thống kê phân bổ trigger (`default_slm`, `fail_rounds_exceeded`, `stubborn_mutant`, `cross_file_complexity`, `budget_cap_downgrade`) và xuất `metrics.json` + `per_symbol.csv`.
5. Nhà nghiên cứu chạy script tổng hợp (`experiments/make_tables.py`) đọc trực tiếp từ `results/` để tính kiểm định thống kê (Wilcoxon / Mann-Whitney U, effect size) và vẽ đường biên Pareto (USD vs. Mutation Score).

**Luồng thay thế & Ngoại lệ (Alternative / Exception Flows):**
- **A1 (Kiểm chứng offline trước khi chạy thật):** Nhà nghiên cứu inject `FakeModelClient` vào `run_pipeline()` để xác minh toàn bộ đường ống 4 chế độ ablation hoạt động đúng với chi phí \$0.
- **E1 (Dự án benchmark dùng phiên bản Python cũ hơn máy chủ):** Cấu hình `runner.python_executable` trỏ tới môi trường ảo chuyên biệt (hoặc container `pymutroute-bench`) của từng dự án benchmark để tránh xung đột thư viện.

---

### UC-04: Xem báo cáo phân tích và duyệt bộ kiểm thử trên Web Dashboard

| Thuộc tính | Nội dung đặc tả |
|---|---|
| **Mã & Tên Use Case** | **UC-04** — Khám phá kết quả, phân tích chi phí và duyệt bộ kiểm thử trên Web Dashboard |
| **Tác nhân chính** | Lập trình viên Python (**A1**) hoặc Nhà nghiên cứu thực nghiệm (**A3**) |
| **Tác nhân phụ** | Không có (đọc dữ liệu cục bộ từ `results/<run_id>/`) |
| **Mục tiêu** | Cung cấp góc nhìn trực quan về cấu trúc phụ thuộc liên tệp (call graph), tiến trình tăng Coverage & Mutation Score, hiệu quả tiết kiệm chi phí so với Pure-LLM, và cho phép duyệt/tải bộ kiểm thử sinh ra. |
| **Tiền điều kiện** | Đã có ít nhất một thư mục kết quả hợp lệ tại `results/<run_id>/` chứa `metrics.json`, `per_symbol.csv`, `llm_calls.jsonl` và `generated_tests/`. |
| **Hậu điều kiện** | Người dùng nắm bắt được chất lượng bộ test, xác định được các đột biến còn sống cần bổ sung thủ công (nếu có) và tải về các tệp `test_*.py` đã duyệt. |
| **Ánh xạ FR/NFR** | `FR-08`, `FR-10`, `NFR-04`, `NFR-07` |

**Luồng sự kiện chính (Main Flow):**
1. Người dùng khởi chạy Dashboard (Streamlit) trỏ tới thư mục `results/` và chọn một phiên chạy `<run_id>` từ danh sách.
2. Dashboard nạp `metrics.json`, `per_symbol.csv`, `llm_calls.jsonl` và `config.yaml` của phiên chạy đó.
3. Giao diện hiển thị 4 khung phân tích chính:
   - **Tổng quan chất lượng:** Các thẻ KPI (Pass Rate, Line/Branch Coverage, Mutation Score, tỷ lệ SLM tự giải, tổng chi phí USD, thời gian chạy).
   - **Đồ thị lời gọi (Call-Graph View):** Trực quan hóa các symbol mục tiêu, mức độ `cross_file_complexity` và mối quan hệ gọi liên tệp.
   - **Phân tích định tuyến & chi phí:** Biểu đồ so sánh số lượt gọi và chi phí giữa Tier 1 SLM và Tier 2 LLM, ước tính mức tiết kiệm so với kịch bản dùng thuần Tier 2 LLM, và thống kê tỷ lệ từng loại trigger leo thang.
   - **Chi tiết theo Symbol & Duyệt mã kiểm thử:** Bảng lọc từng symbol từ `per_symbol.csv`, xem danh sách đột biến còn sống, xem mã nguồn `generated_tests/test_*.py` có tô sáng cú pháp và bấm nút tải tệp về.
4. Người dùng chọn lọc các tệp kiểm thử đạt yêu cầu và tải về để đưa vào thư mục `tests/` của dự án.

**Luồng thay thế & Ngoại lệ (Alternative / Exception Flows):**
- **E1 (Thư mục `results/` trống hoặc thiếu tệp `metrics.json`):** Dashboard hiển thị thông báo hướng dẫn chạy `pymutroute run` trước thay vì phát sinh ngoại lệ không kiểm soát.
- **A1 (So sánh nhiều phiên chạy):** Nhà nghiên cứu chọn đồng thời nhiều `<run_id>` (ví dụ `cascaded` vs `slm_only` vs `llm_only`) để đối chiếu trực tiếp các chỉ số trên cùng bảng biểu.
