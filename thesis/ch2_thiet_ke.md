# Chương 2: Phân tích yêu cầu và Thiết kế hệ thống

Chương này trình bày quá trình phân tích bài toán theo chuẩn mực Kỹ thuật phần mềm cho hệ thống **PyMutRoute**, bao gồm: xác định các nhóm tác nhân, đặc tả 10 yêu cầu chức năng (FR-01 đến FR-10), 7 yêu cầu phi chức năng (NFR-01 đến NFR-07), đặc tả chi tiết 5 ca sử dụng cốt lõi (UC-01 đến UC-05), cùng thiết kế kiến trúc phân lớp hướng giao diện 4 tầng và hệ thống 5 biểu đồ UML (Ca sử dụng, Phân lớp/Gói, Lớp, Tuần tự và Triển khai). Toàn bộ thiết kế được đồng bộ trực tiếp với mã nguồn trong gói `src/pymutroute/` và các bản ghi quyết định kiến trúc (ADR-0002 đến ADR-0005).

---

## 2.1. Phân tích tác nhân và phạm vi hệ thống

Khác với các kịch bản nguyên mẫu nghiên cứu đơn lẻ, PyMutRoute được thiết kế theo phương pháp luận *Design Science Research* nhằm phục vụ song song nhu cầu phát triển phần mềm thực tế và nhu cầu thực nghiệm khoa học có thể tái lập. Hệ thống phục vụ **ba nhóm tác nhân chính** được tổng hợp trong Bảng 2.1.

**Bảng 2.1:** Danh sách các tác nhân chính của hệ thống PyMutRoute.

| Mã tác nhân | Tên tác nhân | Mô tả vai trò và mục tiêu | Giao diện tương tác chính |
| :--- | :--- | :--- | :--- |
| **A1** | **Lập trình viên Python** (*Developer*) | Phát triển dự án Python đa tệp; cần tự động sinh bộ kiểm thử đơn vị (`pytest`) đạt độ phủ và điểm đột biến cao với chi phí gọi API thấp, sau đó rà soát và tích hợp vào kho mã nguồn. | Giao diện dòng lệnh (`pymutroute` CLI), tệp cấu hình YAML, Web Dashboard (Streamlit). |
| **A2** | **Kỹ sư CI/CD** (*GitHub Actions*) | Thiết lập và vận hành đường ống tích hợp liên tục; tự động kích hoạt PyMutRoute khi có Pull Request (PR) mới, kiểm thử các tệp Python thay đổi, đăng báo cáo tổng hợp lên PR và lưu bộ kiểm thử dưới dạng artifact. | GitHub Action (`action.yml`), biến môi trường `PMR_*` / GitHub Secrets, CLI chế độ không tương tác. |
| **A3** | **Nhà nghiên cứu thực nghiệm** (*Researcher*) | Tiến hành thực nghiệm đối chứng với các phương pháp nền tảng (RQ1–RQ2), thực hiện cắt bỏ thành phần (*Ablation Study*) và phân tích độ nhạy tham số $(k, m, T)$ (RQ3), kiểm toán đột biến tương đương và phân tích lỗi (RQ4). | CLI kèm YAML thực nghiệm, Python API `run_pipeline()`, hồ sơ nhật ký tái lập `results/<run_id>/`. |

---

## 2.2. Đặc tả yêu cầu hệ thống

### 2.2.1. Yêu cầu chức năng (FR-01 đến FR-10)

Hệ thống PyMutRoute đáp ứng 10 yêu cầu chức năng cốt lõi, bao phủ trọn vẹn vòng đời từ phân tích tĩnh mã nguồn đa tệp, vòng lặp sinh–sửa–diệt đột biến, định tuyến tối ưu chi phí cho tới ba giao diện sản phẩm Kỹ thuật phần mềm (Bảng 2.2).

**Bảng 2.2:** Đặc tả yêu cầu chức năng (FR-01 đến FR-10) và ánh xạ mô-đun.

| Mã FR | Tên yêu cầu | Mô tả chi tiết và ràng buộc nghiệp vụ | Mô-đun ánh xạ | Đóng góp / Phạm vi |
| :--- | :--- | :--- | :--- | :--- |
| **FR-01** | **Khám phá biểu tượng và cắt lát ngữ cảnh liên tệp** | Quét toàn bộ dự án Python (hỗ trợ cả bố cục phẳng và `src/`), loại trừ thư mục ảo/cache (`.venv`, `__pycache__`, `.git`, `build`, `dist`) để lập chỉ mục các `Symbol` thuộc `source_pkg`. Xây dựng đồ thị lời gọi liên tệp theo `max_hops` (mặc định 2), phân giải `import`, `from ... import`, *relative imports* và chuỗi *re-export* qua `__init__.py` (có chống vòng lặp). Đóng gói `CodeContext` theo ngân sách `max_context_tokens` và tính chỉ số `cross_file_complexity` ($|\mathcal{C}_{\text{cross}}| + |\mathcal{E}_{\text{ext}}|$) trước khi cắt ngân sách. | `slicer/ast_slicer.py` (`RepoSymbolIndex`, `CallGraphSlicer`, `WholeFileSlicer`) | **C1** |
| **FR-02** | **Vòng lặp sinh, kiểm tra cú pháp và sửa lỗi (Pha A)** | Với mỗi `Symbol`, sinh mã kiểm thử `pytest` từ `CodeContext`, trích xuất mã Python và kiểm tra cú pháp bằng `ast.parse` trước khi chạy hộp cát. Khi kiểm thử lỗi, phản hồi thông báo lỗi để mô hình tự sửa. Khi kiểm thử chạy xanh nhưng độ phủ dòng cục bộ chưa đạt `target_coverage_pct` (mặc định 90%), gửi danh sách dòng/nhánh chưa phủ để sinh bổ sung. Luôn bảo toàn phiên bản chạy xanh có thứ hạng độ phủ cao nhất (`best_test_code`). | `agent/loop.py` (`TestGenAgent`), `agent/prompts.py`, `agent/code_extract.py` | Lõi tích hợp |
| **FR-03** | **Thực thi hộp cát và đo độ phủ dòng/nhánh** | Thực thi tệp kiểm thử sinh ra trong tiến trình con độc lập (`coverage run --branch --source=<pkg> -m pytest`) với trình thông dịch Python cấu hình được (`runner.python_executable`). Phân tích đầu ra `pytest`, phân loại lỗi (`ErrorKind`: `NONE`, `SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, `TIMEOUT`) và xuất `CoverageReport` (độ phủ dòng/nhánh tổng và theo từng tệp). | `runner/pytest_runner.py` (`PytestSandboxRunner`) | Hạ tầng |
| **FR-04** | **Kiểm thử đột biến trên dòng đã phủ và diệt đột biến (Pha B)** | Kích hoạt `mutmut 3.8.1` trên gói đích với cờ tầng hạ tầng `mutate_only_covered_lines = true`, tự dọn cache `mutants/` cũ và bảo toàn `pyproject.toml` gốc. Lọc các đột biến còn sống thuộc phạm vi của `Symbol`, hỗ trợ gom lô (*batch killing*, mặc định `B=3`) và dừng sớm thích ứng ở `v0.2.0`. Chấp nhận mã kiểm thử mới chỉ khi chạy xanh, giảm thực sự số đột biến còn sống và không thoái lui độ phủ; ngược lại khôi phục `best_test_code`. | `mutation/engine.py` (`MutmutEngine`, `MutationSession`), `agent/loop.py` | Hạ tầng + C2 |
| **FR-05** | **Lọc đột biến tương đương hai tầng bảo thủ** | Phân loại đột biến còn sống theo nguyên tắc ưu tiên độ chính xác (*precision-first*): **Tầng 1 (`AstEquivalenceFilter`)** áp dụng các luật AST bảo toàn kiểu Python ở chi phí \$0 (ở `v0.2.0` bổ sung Luật 6 Bytecode TCE và bốn chốt chặn *Hard Non-Equivalent Veto Guards*); **Tầng 2 (`SlmEquivalenceFilter`)** chỉ gọi khi Tầng 1 chưa kết luận (*short-circuit*), truy vấn SLM ở `temperature = 0.0` yêu cầu JSON chặt (ngưỡng tin cậy 0,70 ở v1.0, nâng lên 0,85 kèm câu lệnh nhắc *counterexample-first* ở `v0.2.0`); mọi lỗi phân tích đều trả về `False` bảo thủ. | `mutation/stage1_rules.py`, `mutation/stage2_slm.py` | **C2** |
| **FR-06** | **Định tuyến phân tầng SLM→LLM và bảo vệ ngân sách** | Hàm thuần, tất định (`RoutingPolicy.decide(TaskState) -> RoutingDecision`) chọn `Tier.SLM` mặc định và leo thang lên `Tier.LLM` theo thứ tự ưu tiên chặt: (1) lỗi liên tiếp $\ge k$ (`fail_rounds_exceeded`, mặc định $k=2$), (2) vòng diệt đột biến thất bại $\ge m$ (`stubborn_mutant`, mặc định $m=1$), (3) độ phức tạp liên tệp $\ge T$ (`cross_file_complexity`, mặc định $T=5$). Hỗ trợ tùy chọn `PredictiveRouterPolicy` (Tri-Zone XGBoost). Khi chi phí tích lũy chạm `max_cost_usd`, **Budget Guard** hạ cấp an toàn về `Tier.SLM` (`budget_cap_downgrade`) và dừng sớm khi chạm trần cứng. | `router/policies.py` (`CascadedPolicy`, `SlmOnlyPolicy`, `LlmOnlyPolicy`), `router/predictive.py` | **C3** |
| **FR-07** | **Quản lý cấu hình YAML, biến môi trường và chuyển mạch Ablation** | Nạp và kiểm định cấu hình bằng Pydantic v2 (`PyMutRouteConfig`), hỗ trợ ghi đè khóa bí mật qua biến môi trường `PMR_SLM_*` và `PMR_LLM_*`. Cho phép bật/tắt độc lập từng đóng góp cho thực nghiệm RQ3 (`slicing.enabled`, `eq_filter.stage1_enabled`, `eq_filter.stage2_enabled`, `routing.mode`, ngưỡng $k, m, T$, song song hóa `W`, kích thước lô `B`). | `config.py` (`PyMutRouteConfig`, `load_config`) | Hạ tầng + RQ3 |
| **FR-08** | **Giao diện dòng lệnh `pymutroute` (CLI)** | Đóng gói bằng `typer` và `rich` gồm 4 lệnh: `init` (sinh YAML mẫu), `run` (chạy pipeline đầu-cuối), `report` (xuất báo cáo Text/JSON/HTML/Markdown), và `estimate-cost` (quét tĩnh ước lượng token và chi phí trước khi gọi API). | `cli/app.py`, `cli/report_html.py` | Sản phẩm KTPM |
| **FR-09** | **Tích hợp CI/CD qua GitHub Action** | Cung cấp Composite GitHub Action (`action.yml`) và workflow mẫu (`examples/github/pymutroute.yml`) tự động chạy `pymutroute run` trên Pull Request với trần ngân sách PR, tự động đăng hoặc cập nhật bình luận tổng hợp lên PR và lưu bộ kiểm thử kèm báo cáo làm artifact. | `action.yml`, `examples/github/pymutroute.yml` | Sản phẩm KTPM |
| **FR-10** | **Nhật ký tái lập khoa học và Web Dashboard trực quan** | Xuất trọn bộ hồ sơ thực nghiệm vào `results/<run_id>/` (`config.yaml` đã ẩn khóa API, `llm_calls.jsonl` kèm mã băm SHA-256, `metrics.json`, `per_symbol.csv`, `generated_tests/`). Cung cấp Web Dashboard (Streamlit) gồm 4 tab trực quan hóa KPI, phân tích chi phí/định tuyến, duyệt mã kiểm thử và khám phá đồ thị lời gọi. | `logging_utils.py`, `pipeline.py`, `dashboard/` | Tái lập + Sản phẩm KTPM |

### 2.2.2. Yêu cầu phi chức năng (NFR-01 đến NFR-07)

Bên cạnh yêu cầu chức năng, hệ thống được ràng buộc bởi 7 yêu cầu phi chức năng với các tiêu chí đo lường cụ thể nhằm bảo đảm tính an toàn, hiệu năng, khả năng mở rộng và độ tin cậy khoa học (Bảng 2.3).

**Bảng 2.3:** Đặc tả yêu cầu phi chức năng (NFR-01 đến NFR-07).

| Mã NFR | Nhóm chất lượng | Tiêu chí đo lường cụ thể | Cơ chế hiện thực hóa trong hệ thống |
| :--- | :--- | :--- | :--- |
| **NFR-01** | **An toàn hộp cát thực thi** (*Security & Isolation*) | Mã kiểm thử do AI sinh ra không tiếp cận được khóa API của máy chủ, không treo vô hạn và không để lại tiến trình mồ côi. | `_sanitize_env()` loại bỏ toàn bộ biến `PMR_*`, `*_API_KEY`, `*_SECRET`, `*_TOKEN`, `*_PASSWORD`; chạy tiến trình con với `start_new_session=True` và hủy cả nhóm bằng `os.killpg(..., SIGKILL)` khi vượt `timeout_s` (30 giây); che mọi `api_key` thành `***` trong `config.yaml`; chạy thực nghiệm trong Docker `--network=none`. |
| **NFR-02** | **Hiệu năng và kiểm soát ngân sách** (*Performance & Cost*) | Cắt lát C1 và lọc AST Tầng 1 C2 đạt mức mili-giây với chi phí \$0; chi phí API không vượt trần cấu hình `max_cost_usd`. | C1 và C2-Stage1 chạy thuần Python `ast` không gọi mạng; giới hạn ngữ cảnh bằng `estimate_tokens(text) = max(1, len(text) // 4)` theo `max_context_tokens` (4.096); Budget Guard hai lớp tại `RoutingPolicy` và `TestGenAgent`/`run_pipeline`; song song hóa có giới hạn (`W=6`) và batch killing (`B=3`) ở `v0.2.0`. |
| **NFR-03** | **Khả năng mở rộng và giảm ghép nối** (*Extensibility*) | Thay đổi nhà cung cấp mô hình (Ollama, vLLM, OpenAI, DeepSeek), chiến lược cắt lát, bộ lọc hoặc chính sách định tuyến mà không sửa đổi `TestGenAgent`. | Kiến trúc hướng giao diện (*Interface-first*) với 6 `@runtime_checkable Protocol` kết hợp Strategy Pattern và các hàm factory (`build_slicer`, `build_equivalence_filter`, `build_router`); chuẩn hóa giao tiếp HTTP OpenAI-compatible qua `httpx`. |
| **NFR-04** | **Tính tái lập khoa học** (*Reproducibility*) | Mọi lượt chạy truy vết được đầy đủ cấu hình, chuỗi lời gọi, token và chi phí; hỗ trợ kiểm thử hồi quy ngoại tuyến với chi phí \$0. | Cố định `seed`, `temperature` (`0.2` khi sinh kiểm thử, `0.0` khi phân loại C2); thư mục định danh `YYYYMMDD-HHMM-<tag>`; nhật ký *append-only* `llm_calls.jsonl` có mã băm SHA-256 `prompt_hash`; cung cấp `FakeModelClient`, `_LoggingModelClientProxy` và tệp kiểm chứng toàn vẹn `results/MANIFEST.sha256` (**58/58** tạo tác). |
| **NFR-05** | **Chất lượng mã nguồn và khả năng kiểm thử** (*Testability*) | Độ phủ kiểm thử đơn vị của chính gói `pymutroute` đạt $\ge 70\%$; không tồn tại lỗi kiểu tĩnh và lỗi định dạng mã. | Kiểm chứng tự động qua `make verify`: ở mốc `v0.2.0` đạt **278 ca kiểm thử ngoại tuyến `pytest` vượt qua** (1 deselected cho bài kiểm thử API trực tiếp), `mypy --strict` sạch trên **38/38 tệp nguồn**, `ruff check` sạch 0 cảnh báo; độ phủ đo ở mốc cơ sở `v0.1.0` đạt **87%** tổng thể (**90,6%** cho phần lõi ngoài giao diện Streamlit). |
| **NFR-06** | **Tính tương thích và triển khai không GPU** (*Portability*) | Kiểm thử được các dự án đích chạy Python 3.8–3.12 đồng thời vận hành gọn nhẹ trên runner CI/CD chỉ có CPU. | Gói lõi chỉ cần 3 phụ thuộc nhẹ (`pydantic`, `pyyaml`, `httpx`); tách trình thông dịch đích qua `runner.python_executable`; tách suy luận SLM sang endpoint HTTP từ xa (Ollama/vLLM cục bộ hoặc Google Colab). |
| **NFR-07** | **Khả năng bảo trì và quan sát lỗi** (*Maintainability*) | Trạng thái truyền giữa các mô-đun không có hiệu ứng phụ ẩn; mọi quyết định định tuyến và nguyên nhân lỗi được ghi nhận tường minh. | Toàn bộ lược đồ dữ liệu trong `types.py` bất biến (`@dataclass(frozen=True)`, `StrEnum`); `RoutingDecision` trả về `(tier, escalated, reason, trigger)`; `RunResult` phân loại rõ `ErrorKind`; lưu đầy đủ 5 tài liệu quyết định kiến trúc ADR trong `docs/decisions/`. |

---

## 2.3. Đặc tả các ca sử dụng cốt lõi (Use Cases)

Hình 2.1 minh họa sơ đồ ca sử dụng tổng quan của hệ thống PyMutRoute, thể hiện ranh giới hệ thống, ba nhóm tác nhân và các quan hệ phụ thuộc (`<<include>>`, `<<extend>>`) giữa những ca sử dụng chính.

```mermaid
flowchart LR
    Dev["Lập trình viên Python\n(Developer)"]
    CI["Kỹ sư CI/CD\n(GitHub Actions)"]
    Res["Nhà nghiên cứu thực nghiệm\n(Researcher)"]

    subgraph Sys["Hệ thống PyMutRoute"]
        UC01(["UC-01: Sinh kiểm thử đơn vị qua CLI"])
        UC02(["UC-02: Tự động kiểm thử trên Pull Request"])
        UC03(["UC-03: Chạy thực nghiệm Ablation & Độ nhạy"])
        UC04(["UC-04: Xem báo cáo & duyệt test trên Dashboard"])
        UC_Est(["UC-05: Ước lượng chi phí trước khi chạy"])
        UC_Pipe(["Chạy lõi Pipeline\n(C1 Slicer + Phase A + Phase B C2 + C3 Router)"])
        UC_Log(["Ghi nhật ký tái lập JSONL & Báo cáo"])
    end

    Dev --> UC01
    Dev --> UC04
    Dev --> UC_Est
    CI --> UC02
    Res --> UC03
    Res --> UC04
    Res --> UC_Est

    UC01 -. "<<include>>" .-> UC_Pipe
    UC02 -. "<<include>>" .-> UC_Pipe
    UC03 -. "<<include>>" .-> UC_Pipe
    UC_Pipe -. "<<include>>" .-> UC_Log
    UC04 -. "<<extend>>" .-> UC_Log
```

**Hình 2.1:** Sơ đồ Ca sử dụng (Use Case Diagram) của hệ thống PyMutRoute.

### 2.3.1. UC-01: Sinh bộ kiểm thử đơn vị tự động qua CLI

- **Tác nhân chính:** Lập trình viên Python (**A1**). **Tác nhân phụ:** Máy chủ Tầng 1 SLM, API Tầng 2 Frontier LLM.
- **Tiền điều kiện:** Dự án Python đích tồn tại trên đĩa; gói `pymutroute` đã được cài đặt; tệp cấu hình YAML và các biến môi trường `PMR_*` đã sẵn sàng.
- **Hậu điều kiện:** Thư mục `results/<run_id>/` lưu đầy đủ `generated_tests/test_*.py`, `metrics.json`, `per_symbol.csv`, `config.yaml` (đã ẩn khóa API) và `llm_calls.jsonl`.
- **Luồng sự kiện chính:**
  1. Lập trình viên thực thi `pymutroute run <project_dir> --pkg <pkg> --config pymutroute.yaml`.
  2. Hệ thống nạp cấu hình qua `load_config()`, khởi tạo `LLMCallLogger` và lưu bản sao `config.yaml` đã che khóa bí mật.
  3. Hệ thống khởi tạo các thành phần qua các hàm factory (`build_slicer`, `build_router`, `build_equivalence_filter`), `PytestSandboxRunner`, `MutmutEngine` và `TestGenAgent`.
  4. `ContextSlicer.discover_symbols()` quét dự án và trích danh sách `Symbol` thuộc `source_pkg`.
  5. Với từng `Symbol` (khi chưa chạm `max_cost_usd`): thực hiện cắt lát C1 → Pha A (sinh, kiểm tra cú pháp, chạy hộp cát, sửa lỗi, tăng độ phủ đến 90%) → Pha B (chạy `mutmut` trên dòng đã phủ, lọc tương đương hai tầng C2, diệt đột biến khả thi kèm xác minh chống thoái lui độ phủ) → ghi tệp kiểm thử tốt nhất.
  6. Tổng hợp `PipelineReport`, xuất `metrics.json`, `per_symbol.csv` và in bảng kết quả ra màn hình CLI.
- **Ngoại lệ chính:** (E1) Lỗi cấu hình hoặc thiếu tệp khiến CLI thoát với mã khác 0; (E2) Chạm trần ngân sách kích hoạt `budget_cap_downgrade` và dừng sớm an toàn; (E3) Mã kiểm thử treo bị hủy bằng `SIGKILL` và trả về `ErrorKind.TIMEOUT`; (E4) Lỗi mạng HTTP 429/5xx được tự động thử lại theo `max_retries`.

### 2.3.2. UC-02: Kiểm thử tự động trên Pull Request (CI/CD)

- **Tác nhân chính:** Kỹ sư CI/CD / GitHub Actions (**A2**). **Tác nhân phụ:** Lập trình viên mở PR (**A1**), Endpoint SLM, API Tầng 2 LLM.
- **Tiền điều kiện:** Kho mã nguồn đã khai báo workflow tham chiếu `action.yml` và cấu hình GitHub Secrets (`PMR_LLM_API_KEY`, `PMR_SLM_BASE_URL`).
- **Hậu điều kiện:** Pull Request hiển thị bình luận bảng tổng hợp mới nhất (được cập nhật tại chỗ nhờ thẻ đánh dấu `<!-- pymutroute-pr-report -->`), đồng thời bộ kiểm thử và báo cáo HTML/Markdown được lưu thành GitHub Actions Artifact.
- **Luồng sự kiện chính:** Khi có sự kiện PR, runner CPU-only cài đặt Python và `pymutroute`, gọi `pymutroute run` với trần ngân sách PR (`max-budget-usd`), gọi `pymutroute report` sinh `report.md` và `report.html`, xuất các biến đầu ra (`line-coverage`, `mutation-score`, `total-cost-usd`), đăng hoặc cập nhật bình luận PR qua `actions/github-script@v7`, và tải thư mục kết quả lên `actions/upload-artifact@v4`.

### 2.3.3. UC-03: Thực nghiệm cắt bỏ thành phần và độ nhạy

- **Tác nhân chính:** Nhà nghiên cứu thực nghiệm (**A3**). **Tác nhân phụ:** Tầng 1 SLM (`Qwen2.5-Coder-7B-Instruct`), Tầng 2 LLM (`deepseek-v4-pro` qua giao diện OpenAI-compatible).
- **Tiền điều kiện:** Các bộ chuẩn đánh giá (20 dự án MultiFileTest và 26 lỗi thực tế BugsInPy) đã được khóa phiên bản commit trong `experiments/benchmarks.lock`; ngân sách thực nghiệm đã được ước lượng và phê duyệt.
- **Hậu điều kiện:** Mỗi cấu hình sinh một thư mục `results/<run_id>/` riêng biệt để các kịch bản phân tích đọc trực tiếp, chạy kiểm định thống kê và dựng biên tối ưu Pareto.
- **Luồng sự kiện chính:** Nhà nghiên cứu chuẩn bị tệp YAML cho từng biến thể (*Full PyMutRoute*, *w/o C1*, *w/o C2-Stage1*, *w/o C2-Stage2*, *w/o C3*, các biến thể tốc độ v2.0 và lưới siêu tham số $k \in \{1,2,3\}, m \in \{1,2\}, T \in \{3,5,8\}$), chạy `pymutroute estimate-cost` hoặc chạy thử ngoại tuyến với `FakeModelClient` để kiểm chứng đường ống, sau đó chạy lặp 3 hạt giống độc lập (`seed ∈ {42, 1337, 2026}`) và tổng hợp bảng kết quả tự động.

### 2.3.4. UC-04: Phân tích kết quả trên Web Dashboard

- **Tác nhân chính:** Lập trình viên Python (**A1**) hoặc Nhà nghiên cứu thực nghiệm (**A3**).
- **Tiền điều kiện:** Tồn tại ít nhất một thư mục `results/<run_id>/` hợp lệ.
- **Hậu điều kiện:** Người dùng nắm rõ chất lượng bộ kiểm thử, mức tiết kiệm chi phí so với kịch bản thuần LLM, cấu trúc phụ thuộc liên tệp và tải về các tệp `test_*.py` đã duyệt.
- **Luồng sự kiện chính:** Người dùng mở Dashboard Streamlit, chọn `<run_id>`, quan sát 4 tab phân tích (*Overview & KPIs*, *Cost & Routing Analysis*, *Per-Symbol & Test Browser*, *Call-Graph Explorer*) và tải các tệp kiểm thử đạt yêu cầu về kho mã nguồn.

### 2.3.5. UC-05: Ước lượng chi phí tĩnh trước khi chạy

- **Tác nhân chính:** Lập trình viên Python (**A1**) hoặc Nhà nghiên cứu thực nghiệm (**A3**).
- **Tiền điều kiện:** Dự án Python đích tồn tại trên đĩa và gói `pymutroute` đã được cài đặt (không cần khóa API hay máy chủ mô hình).
- **Hậu điều kiện:** Người dùng nhận bảng dự toán số biểu tượng, độ dài ngữ cảnh trung bình sau cắt lát C1, tổng token và chi phí USD ước tính cho ba kịch bản (*Pure-SLM*, *Cascaded* và *Pure-LLM*) với chi phí thực tế \$0.
- **Luồng sự kiện chính:** Người dùng chạy `pymutroute estimate-cost <project_dir> --pkg <pkg>`; hệ thống quét tĩnh bằng `RepoSymbolIndex` và `CallGraphSlicer` (C1), tính ước lượng token tất định $\widehat{\text{tok}}(x)$ cùng bảng đơn giá trong `pricing.py`, rồi hiển thị bảng dự toán để người dùng thiết lập trần ngân sách `max_cost_usd` phù hợp trước khi kích hoạt `UC-01` hoặc `UC-03`.

---

## 2.4. Thiết kế kiến trúc tổng thể và thiết kế chi tiết

### 2.4.1. Kiến trúc phân lớp hướng giao diện (4 tầng, 8 gói)

PyMutRoute áp dụng kiến trúc phân lớp hướng giao diện (*Interface-first Layered Architecture*) gồm **4 tầng** tách biệt rõ ràng (Hình 2.2):
1. **Tầng 1 — Giao diện sản phẩm KTPM (*Presentation & Integration Layer*):** Gồm `pymutroute.cli`, `pymutroute.dashboard` và GitHub Action (`action.yml`). Tầng này không chứa logic thuật toán mà chỉ gọi `run_pipeline()` hoặc đọc dữ liệu từ `results/<run_id>/`.
2. **Tầng 2 — Điều phối quy trình và Tác tử (*Orchestration Layer*):** Gồm `pymutroute.pipeline` (kết nối các factory C1–C3, điều phối song song hóa và xuất báo cáo) và `pymutroute.agent` (vòng lặp hai pha `TestGenAgent`, quản lý câu lệnh nhắc và trích xuất mã).
3. **Tầng 3 — Các mô-đun lõi khoa học và Hạ tầng thực thi (*Core & Infrastructure Layer*):** Cô lập hoàn toàn ba đóng góp khoa học `slicer/` (**C1**), `mutation/` (**C2**), `router/` (**C3**), mô-đun mở rộng `smells/` cùng hạ tầng thực thi `runner/` và giao tiếp mô hình `models/`.
4. **Tầng 4 — Lõi dùng chung (*Shared Kernel*):** Gồm `types.py` (lược đồ dữ liệu bất biến), `config.py` (cấu hình Pydantic v2) và `logging_utils.py` (ghi nhật ký JSONL tái lập).

```mermaid
flowchart TD
    subgraph L1["Tầng 1: Giao diện sản phẩm KTPM (Presentation & Integration Layer)"]
        CLI["pymutroute.cli\n(Typer + Rich CLI)"]
        DASH["pymutroute.dashboard\n(Streamlit Dashboard)"]
        GHA["GitHub Action\n(action.yml / PR Bot)"]
    end

    subgraph L2["Tầng 2: Điều phối quy trình & Tác tử (Orchestration Layer)"]
        PIPE["pymutroute.pipeline\n(run_pipeline, PipelineReport)"]
        AGENT["pymutroute.agent\n(TestGenAgent, prompts, code_extract)"]
    end

    subgraph L3["Tầng 3: Các mô-đun lõi khoa học & Hạ tầng thực thi (Core & Infrastructure Layer)"]
        SLICER["pymutroute.slicer [C1]\n(RepoSymbolIndex, CallGraphSlicer,\nWholeFileSlicer)"]
        ROUTER["pymutroute.router [C3]\n(CascadedPolicy, SlmOnlyPolicy,\nLlmOnlyPolicy, Budget Guard)"]
        MUT["pymutroute.mutation [C2]\n(MutmutEngine, AstEquivalenceFilter,\nSlmEquivalenceFilter, TwoStageFilter)"]
        RUNNER["pymutroute.runner\n(PytestSandboxRunner,\ncoverage.py + SIGKILL timeout)"]
        MODELS["pymutroute.models\n(OpenAICompatClient, FakeModelClient,\npricing table)"]
    end

    subgraph L4["Tầng 4: Lõi dùng chung (Shared Kernel)"]
        TYPES["pymutroute.types\n(Immutable @dataclass & StrEnum)"]
        CFG["pymutroute.config\n(Pydantic v2 YAML + PMR_* env)"]
        LOG["pymutroute.logging_utils\n(LLMCallLogger -> llm_calls.jsonl)"]
    end

    CLI --> PIPE
    GHA --> CLI
    DASH -. "Đọc results/{run_id}/" .-> LOG

    PIPE --> AGENT
    PIPE --> SLICER
    PIPE --> ROUTER
    PIPE --> MUT
    PIPE --> RUNNER
    PIPE --> MODELS
    PIPE --> CFG
    PIPE --> LOG

    AGENT --> ROUTER
    AGENT --> MUT
    AGENT --> RUNNER
    AGENT --> MODELS
    MUT --> MODELS

    SLICER --> TYPES
    ROUTER --> TYPES
    MUT --> TYPES
    RUNNER --> TYPES
    MODELS --> TYPES
    MODELS --> LOG
    AGENT --> TYPES
    AGENT --> CFG
```

**Hình 2.2:** Kiến trúc phân lớp 4 tầng và sơ đồ phụ thuộc gói của hệ thống PyMutRoute.

### 2.4.2. Thiết kế lớp với 6 Protocol và Strategy Pattern

Để bảo đảm khả năng mở rộng (`NFR-03`) và chuyển mạch sạch cho thực nghiệm cắt bỏ thành phần (RQ3), toàn bộ các điểm mở rộng của hệ thống được định nghĩa thông qua **6 giao diện `@runtime_checkable Protocol`** kết hợp **Strategy Pattern** (Hình 2.3):
- `ModelClient`: triển khai bởi `OpenAICompatClient` (dùng `httpx`), `FakeModelClient` (kiểm thử ngoại tuyến \$0) và `_LoggingModelClientProxy` (mẫu Proxy tự động ghi nhật ký JSONL).
- `ContextSlicer`: triển khai bởi `CallGraphSlicer` (C1) và `WholeFileSlicer` (chế độ cắt bỏ *w/o C1*).
- `TestRunner`: triển khai bởi `PytestSandboxRunner`.
- `MutationEngine`: triển khai bởi `MutmutEngine` (kèm phiên đột biến `MutationSession` ở `v0.2.0`).
- `EquivalenceFilter`: triển khai bởi `AstEquivalenceFilter` (Tầng 1), `SlmEquivalenceFilter` (Tầng 2), `TwoStageEquivalenceFilter` (kết hợp đoản mạch), `CachedEquivalenceFilter` (bộ nhớ đệm chia sẻ ở `v0.2.0`) và `NoOpEquivalenceFilter` (chế độ cắt bỏ *w/o C2*).
- `RoutingPolicy`: triển khai bởi `CascadedPolicy` (C3), `PredictiveRouterPolicy` (Tri-Zone XGBoost), `SlmOnlyPolicy` (Pure-SLM) và `LlmOnlyPolicy` (Pure-LLM).

```mermaid
classDiagram
    direction TB

    class ModelClient {
        <<Protocol>>
        +tier: Tier
        +model_id: str
        +complete(messages, max_tokens, temperature, seed, task_id) Completion
    }
    class OpenAICompatClient {
        -base_url: str
        -api_key: str
        -timeout_s: float
        -max_retries: int
        +complete(...) Completion
        +close() None
    }
    class FakeModelClient {
        -responses: Sequence~str~
        +complete(...) Completion
    }
    class _LoggingModelClientProxy {
        -_inner: ModelClient
        -_call_logger: LLMCallLogger
        +complete(...) Completion
    }
    ModelClient <|.. OpenAICompatClient
    ModelClient <|.. FakeModelClient
    ModelClient <|.. _LoggingModelClientProxy
    _LoggingModelClientProxy o--> ModelClient : wraps

    class ContextSlicer {
        <<Protocol>>
        +slice(target: Symbol, max_tokens: int) CodeContext
        +discover_symbols(project_dir: Path) list~Symbol~
    }
    class RepoSymbolIndex {
        +modules: dict
        +resolve_symbol(module_name, attr_name) Symbol
    }
    class CallGraphSlicer {
        -max_hops: int
        -index: RepoSymbolIndex
        +slice(target: Symbol, max_tokens: int) CodeContext
        +discover_symbols(project_dir: Path) list~Symbol~
    }
    class WholeFileSlicer {
        +slice(target: Symbol, max_tokens: int) CodeContext
        +discover_symbols(project_dir: Path) list~Symbol~
    }
    ContextSlicer <|.. CallGraphSlicer
    ContextSlicer <|.. WholeFileSlicer
    CallGraphSlicer *-- RepoSymbolIndex

    class TestRunner {
        <<Protocol>>
        +run(project_dir, test_file, source_pkg, timeout_s) RunResult
    }
    class PytestSandboxRunner {
        -python_executable: str
        -_build_env(project_dir, coverage_file) dict
        +run(...) RunResult
    }
    TestRunner <|.. PytestSandboxRunner

    class MutationEngine {
        <<Protocol>>
        +run(project_dir, source_pkg, test_dir, covered_only, timeout_s) MutationRunResult
    }
    class MutmutEngine {
        -python_executable: str
        +run(...) MutationRunResult
    }
    MutationEngine <|.. MutmutEngine

    class EquivalenceFilter {
        <<Protocol>>
        +is_equivalent(mutant: Mutant, context: CodeContext) FilterVerdict
    }
    class AstEquivalenceFilter {
        -include_warnings: bool
        +is_equivalent(mutant, context) FilterVerdict
    }
    class SlmEquivalenceFilter {
        -client: ModelClient
        -confidence_threshold: float
        +is_equivalent(mutant, context) FilterVerdict
    }
    class TwoStageEquivalenceFilter {
        -stage1: EquivalenceFilter
        -stage2: EquivalenceFilter
        +is_equivalent(mutant, context) FilterVerdict
    }
    class NoOpEquivalenceFilter {
        +is_equivalent(mutant, context) FilterVerdict
    }
    EquivalenceFilter <|.. AstEquivalenceFilter
    EquivalenceFilter <|.. SlmEquivalenceFilter
    EquivalenceFilter <|.. TwoStageEquivalenceFilter
    EquivalenceFilter <|.. NoOpEquivalenceFilter
    TwoStageEquivalenceFilter o--> EquivalenceFilter : stage1 / stage2
    SlmEquivalenceFilter --> ModelClient : queries SLM

    class RoutingPolicy {
        <<Protocol>>
        +decide(state: TaskState) RoutingDecision
    }
    class CascadedPolicy {
        +max_fail_rounds: int
        +max_mutant_rounds: int
        +complexity_threshold: int
        +max_budget_usd: float
        +decide(state: TaskState) RoutingDecision
    }
    class SlmOnlyPolicy {
        +decide(state: TaskState) RoutingDecision
    }
    class LlmOnlyPolicy {
        +max_budget_usd: float
        +decide(state: TaskState) RoutingDecision
    }
    RoutingPolicy <|.. CascadedPolicy
    RoutingPolicy <|.. SlmOnlyPolicy
    RoutingPolicy <|.. LlmOnlyPolicy

    class TestGenAgent {
        -target_coverage_pct: float
        +run(symbol, context, project_dir, source_pkg, initial_cost_usd) AgentResult
    }
    TestGenAgent --> ModelClient : slm_client / llm_client
    TestGenAgent --> RoutingPolicy : router
    TestGenAgent --> TestRunner : runner
    TestGenAgent --> MutationEngine : mutation_engine
    TestGenAgent --> EquivalenceFilter : eq_filter
```

**Hình 2.3:** Sơ đồ lớp (Class Diagram) mô tả 6 giao diện `Protocol`, Strategy Pattern và liên kết với `TestGenAgent`.

Theo quyết định kiến trúc **ADR-0002**, toàn bộ các cấu trúc dữ liệu trao đổi cốt lõi trong `src/pymutroute/types.py` (`Tier`, `ErrorKind`, `Message`, `Completion`, `Symbol`, `CodeContext`, `Mutant`, `FilterVerdict`, `FileCoverage`, `CoverageReport`, `RunResult`, `TaskState`, cùng `TimingBreakdown` ở `v0.2.0`) đều sử dụng `@dataclass(frozen=True)` và `StrEnum`. Tính bất biến giúp các hàm định tuyến và lọc AST trở thành hàm thuần (*pure functions*), loại bỏ hoàn toàn tác dụng phụ ẩn trong vòng lặp tác tử và bảo đảm an toàn luồng khi chạy song song.

### 2.4.3. Luồng tương tác xử lý biểu tượng (Sequence)

Hình 2.4 mô tả đầy đủ luồng tương tác tuần tự khi `run_pipeline()` xử lý một `Symbol` qua cả hai pha: Pha A (sinh kiểm thử, kiểm tra cú pháp, chạy hộp cát, sửa lỗi và lấp đầy độ phủ) và Pha B (chạy `mutmut` trên dòng đã phủ, lọc tương đương hai tầng C2, diệt đột biến khả thi và xác minh chống thoái lui độ phủ).

```mermaid
sequenceDiagram
    autonumber
    participant Pipe as "run_pipeline()"
    participant Slicer as "CallGraphSlicer (C1)"
    participant Agent as "TestGenAgent"
    participant Router as "CascadedPolicy (C3)"
    participant Models as "SLM / LLM Client"
    participant Runner as "PytestSandboxRunner"
    participant Mut as "MutmutEngine"
    participant EqF as "TwoStageEquivalenceFilter (C2)"
    participant Log as "LLMCallLogger"

    Pipe->>Slicer: slice(symbol, max_tokens)
    Slicer-->>Pipe: CodeContext (source, callees, cross_file_complexity)
    Pipe->>Agent: run(symbol, context, initial_cost_usd)

    rect rgb(235, 245, 255)
        Note over Agent,Runner: Phase A — Sinh kiểm thử, Sửa lỗi & Tăng độ phủ (tối đa max_rounds vòng)
        loop "round_idx in 0 .. max_rounds - 1 (nếu chưa chạm ngân sách cứng)"
            Agent->>Router: decide(TaskState)
            Note right of Router: Ưu tiên k (fail_rounds) > m > T (complexity)<br/>Nếu total_cost >= max_cost -> hạ về SLM (Budget Guard)
            Router-->>Agent: RoutingDecision (Tier.SLM hoặc Tier.LLM)
            Agent->>Models: complete(initial / repair / coverage prompt)
            Models->>Log: log_call(prompt_hash, tokens, cost_usd, latency_s)
            Models-->>Agent: Completion (mã test đề xuất)
            Agent->>Agent: extract_python_code() + validate_python_syntax()
            alt "Lỗi cú pháp AST"
                Agent-->>Agent: RunResult(ErrorKind.SYNTAX), tăng consecutive_failures
            else "Cú pháp hợp lệ"
                Agent->>Runner: run(project_dir, test_file, source_pkg, timeout_s)
                Runner-->>Agent: RunResult (passed, ErrorKind, CoverageReport)
                alt "passed == True"
                    Agent-->>Agent: Cập nhật best_test_code, reset consecutive_failures = 0
                    Note over Agent: Dừng sớm Phase A nếu symbol_line_cov >= 90%
                else "passed == False"
                    Agent-->>Agent: Tăng consecutive_failures (tích lũy trigger k)
                end
            end
        end
    end

    rect rgb(245, 240, 255)
        Note over Agent,EqF: Phase B — Kiểm thử đột biến, Lọc C2 2 tầng & Diệt đột biến
        alt "passed == True và có MutationEngine"
            Agent->>Mut: run(project_dir, source_pkg, mut_dir, covered_only=True)
            Mut-->>Agent: MutationRunResult (killed_count, surviving_mutants)
            loop "Từng surviving_mutant thuộc phạm vi dòng của symbol"
                Agent->>EqF: is_equivalent(mutant, context)
                Note right of EqF: Tầng 1: AstEquivalenceFilter (5 luật, $0)<br/>Short-circuit nếu True; ngược lại gọi Tầng 2 SLM (temp=0.0)
                EqF-->>Agent: FilterVerdict (is_equivalent, stage, confidence)
            end
            loop "Từng actionable_mutant (không tương đương)"
                loop "attempt in 0 .. max(2, m + 1) - 1 (kiểm tra Budget Guard)"
                    Agent->>Router: decide(TaskState)
                    Note right of Router: Kích hoạt trigger m (stubborn_mutant)<br/>nếu surviving_mutant_rounds >= m
                    Router-->>Agent: RoutingDecision (SLM / LLM / budget_cap_downgrade)
                    Agent->>Models: complete(mutant_kill hoặc repair prompt)
                    Models->>Log: log_call(...)
                    Models-->>Agent: Completion (mã test diệt đột biến)
                    Agent->>Runner: run(project_dir, candidate_test, source_pkg)
                    Runner-->>Agent: RunResult
                    alt "Test chạy xanh"
                        Agent->>Mut: run(project_dir, source_pkg, mut_dir, covered_only=True)
                        Mut-->>Agent: remaining_surviving_mutants
                        alt "Đột biến mục tiêu bị diệt & giảm tổng sống & không thoái lui coverage"
                            Agent-->>Agent: Chấp nhận best_test_code mới, thoát vòng mutant này
                        else "Đột biến vẫn sống hoặc thoái lui coverage"
                            Agent-->>Agent: Khôi phục best_test_code cũ, tăng surviving_mutant_rounds
                        end
                    else "Test lỗi"
                        Agent-->>Agent: Tăng surviving_mutant_rounds & consecutive_failures
                    end
                end
            end
        end
    end

    Agent-->>Pipe: AgentResult (best_test_code, coverage, mutation, calls, cost)
    Pipe->>Pipe: Ghi generated_tests/, per_symbol.csv, metrics.json
```

**Hình 2.4:** Sơ đồ tuần tự (Sequence Diagram) quy trình xử lý một biểu tượng qua Pha A và Pha B.

### 2.4.4. Kiến trúc triển khai vật lý (Deployment Diagram)

Mô hình triển khai của PyMutRoute được tối ưu cho thực tế máy trạm lập trình viên và runner GitHub Actions **không có GPU** (Hình 2.5). Toàn bộ lõi phân tích tĩnh (C1, C2 Tầng 1), bộ định tuyến (C3), hộp cát thực thi và Web Dashboard chạy trên nút CPU; suy luận SLM được tách sang nút GPU 8–24 GB VRAM (Ollama/vLLM cục bộ hoặc Google Colab T4/L4) qua giao thức HTTP chuẩn OpenAI-compatible; và Tầng 2 LLM được gọi qua HTTPS khi phát sinh tín hiệu leo thang.

```mermaid
flowchart LR
    subgraph Host["Nút 1: Máy trạm Dev / GitHub Actions Runner (CPU-only)"]
        CLI_App["pymutroute CLI /\nGitHub Action Runner"]
        Core["Lõi Engine PyMutRoute\n(pipeline, slicer C1, router C3,\nAstEquivalenceFilter C2-S1, agent)"]
        Dash_App["Streamlit Web Dashboard\n(Cổng HTTP cục bộ)"]
        CLI_App --> Core
    end

    subgraph Sandbox["Nút 2: Hộp cát Thực thi (Execution Sandbox)"]
        Subproc["Subprocess cô lập\n(_sanitize_env + start_new_session\n+ os.killpg SIGKILL)"]
        Docker["Docker Container (Tùy chọn thực nghiệm)\n--network=none · Python 3.8-3.12\n(pytest + coverage.py + mutmut)"]
        Subproc -. "Hoặc thực thi trong container" .-> Docker
    end

    subgraph Tier1["Nút 3: Hạ tầng Tier 1 SLM (GPU 8-24GB VRAM)"]
        SLM_Srv["Ollama / vLLM Server\n(Máy cá nhân hoặc Google Colab T4/L4)\nQwen2.5-Coder-7B-Instruct"]
    end

    subgraph Tier2["Nút 4: Hạ tầng Đám mây Tier 2 Frontier LLM"]
        LLM_API["OpenAI-Compatible Cloud API\n(deepseek-v4-pro / GPT-4o / Claude)"]
    end

    subgraph Storage["Nút 5: Kho lưu trữ Kết quả & Tái lập"]
        FS["results/{run_id}/\n- config.yaml (đã che API key)\n- llm_calls.jsonl (SHA-256 hash)\n- metrics.json & per_symbol.csv\n- generated_tests/test_*.py"]
    end

    Core -- "Thực thi test & đột biến\n(qua runner.python_executable)" --> Sandbox
    Core -- "HTTP POST /v1/chat/completions\n(httpx · Mặc định Tier 1 & C2-S2)" --> SLM_Srv
    Core -- "HTTPS POST /v1/chat/completions\n(httpx · Khi leo thang C3)" --> LLM_API
    Core -- "Ghi append-only & xuất báo cáo" --> FS
    Dash_App -- "Đọc dữ liệu hiển thị" --> FS
```

**Hình 2.5:** Sơ đồ triển khai (Deployment Diagram) phân tách nút CPU, hộp cát thực thi, nút GPU SLM và API LLM.

---

## 2.5. Tổng kết Chương 2

Chương 2 đã xây dựng hoàn chỉnh bộ đặc tả yêu cầu (3 tác nhân, 10 yêu cầu chức năng FR-01 đến FR-10, 7 yêu cầu phi chức năng NFR-01 đến NFR-07, 5 ca sử dụng cốt lõi) cùng kiến trúc phần mềm hướng giao diện (4 tầng, 6 `Protocol`, 5 biểu đồ UML) của PyMutRoute. Thiết kế này không chỉ bảo đảm tính an toàn, khả năng tái lập và dễ mở rộng của một sản phẩm Kỹ thuật phần mềm hoàn chỉnh mà còn cô lập sạch ba đóng góp khoa học C1, C2 và C3 — nội dung sẽ được phân tích sâu về mặt thuật toán và cơ sở kỹ thuật trong Chương 3.
