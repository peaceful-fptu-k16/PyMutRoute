# Thiết kế Kiến trúc và Biểu đồ UML — PyMutRoute

> **Tài liệu nguồn cho:** Chương 2 (Thiết kế kiến trúc & Thiết kế chi tiết) và Chương 4 (Cài đặt & Triển khai) — Đề án Thạc sĩ Kỹ thuật Phần mềm.
> **Đồng bộ mã nguồn:** Phản ánh 100% các gói, giao diện (`Protocol`), lớp cài đặt cụ thể và luồng xử lý thực tế trong `src/pymutroute/` (cập nhật mốc `phase-2-done` và thiết kế tích hợp `phase-3`).

---

## 1. Sơ đồ Ca sử dụng (Use Case Diagram)

Sơ đồ dưới đây mô hình hóa ranh giới hệ thống PyMutRoute, 3 nhóm tác nhân chính (Lập trình viên, Kỹ sư CI/CD, Nhà nghiên cứu thực nghiệm) và mối quan hệ phụ thuộc (`<<include>>`, `<<extend>>`) giữa các ca sử dụng cốt lõi:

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

---

## 2. Kiến trúc phân lớp và Sơ đồ Gói (Layered Architecture & Package Diagram)

PyMutRoute được tổ chức theo kiến trúc phân lớp hướng giao diện (*Interface-first Layered Architecture*) gồm **4 tầng** và **8 gói chức năng** cùng tầng điều phối `pipeline.py` và lõi dùng chung (`types.py`, `config.py`, `logging_utils.py`). Thiết kế này cô lập hoàn toàn 3 đóng góp khoa học **C1 (`slicer/`)**, **C2 (`mutation/`)**, **C3 (`router/`)** khỏi hạ tầng gọi mô hình (`models/`), hạ tầng thực thi (`runner/`) và các giao diện người dùng (`cli/`, `dashboard/`, GitHub Action).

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

### Bảng ánh xạ 8 gói phần mềm và tệp lõi

| Gói / Tệp (`src/pymutroute/`) | Vai trò kiến trúc | Đóng góp | Trạng thái |
|---|---|---|---|
| `types.py`, `config.py`, `logging_utils.py` | Lược đồ dữ liệu bất biến, nạp cấu hình YAML + env, ghi log JSONL tái lập | Shared Kernel | Hoàn thiện (P2) |
| `pipeline.py` | Hàm điều phối đầu-cuối `run_pipeline()`, nối factory C1–C3, xuất `metrics.json` & `per_symbol.csv` | Orchestration | Hoàn thiện (P2) |
| `slicer/` | Quét symbol, xây đồ thị lời gọi liên tệp, cắt ngữ cảnh theo ngân sách token, tính `cross_file_complexity` | **C1** | Hoàn thiện (P2) |
| `models/` | Giao tiếp HTTP chuẩn OpenAI-compatible (`httpx`), đếm token/chi phí, `FakeModelClient` offline | Hạ tầng C3 | Hoàn thiện (P2) |
| `router/` | Chính sách định tuyến thuần tất định theo 3 ngưỡng $(k, m, T)$ và Budget Guard | **C3** | Hoàn thiện (P2) |
| `runner/` | Hộp cát `pytest` + `coverage.py` nhánh, lọc biến môi trường nhạy cảm, timeout nhóm tiến trình | Hạ tầng | Hoàn thiện (P2) |
| `mutation/` | Bọc `mutmut` trên dòng đã phủ và bộ lọc đột biến tương đương 2 tầng (AST + SLM) | **C2** | Hoàn thiện (P2) |
| `agent/` | Vòng lặp tác tử sinh → kiểm tra cú pháp → chạy → sửa → tăng độ phủ (Phase A) → diệt đột biến (Phase B) | Tích hợp lõi | Hoàn thiện (P2) |
| `cli/` | Giao diện dòng lệnh `pymutroute` (`init`, `run`, `report`, `estimate-cost`) | Sản phẩm KTPM | Đang cài đặt (P3.1) |
| `dashboard/` | Web Dashboard trực quan hóa call-graph, coverage, mutation, chi phí và duyệt test | Sản phẩm KTPM | Kế hoạch (P3.3) |

---

## 3. Sơ đồ Lớp (Class Diagram — Protocol & Strategy Pattern)

Sơ đồ lớp dưới đây thể hiện 6 giao diện `@runtime_checkable Protocol` cốt lõi, các lớp cài đặt cụ thể theo **Strategy Pattern** (hỗ trợ bật/tắt sạch cho thực nghiệm Ablation RQ3), và mối quan hệ kết hợp với `TestGenAgent`:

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

### Lược đồ dữ liệu bất biến cốt lõi (`src/pymutroute/types.py`)

Mọi đối tượng trao đổi giữa các mô-đun đều là `@dataclass(frozen=True)` (hoặc `StrEnum`), đảm bảo hàm định tuyến `RoutingPolicy.decide()` và bộ lọc AST không gây tác dụng phụ ẩn:
- `Symbol` $\rightarrow$ đầu vào cho `ContextSlicer.slice()` $\rightarrow$ `CodeContext` (mang `cross_file_complexity`).
- `TaskState` (ảnh chụp trạng thái vòng lặp) $\rightarrow$ đầu vào cho `RoutingPolicy.decide()` $\rightarrow$ `RoutingDecision(tier, escalated, reason, trigger)`.
- `RunResult` (mang `ErrorKind` và `CoverageReport`) $\rightarrow$ tín hiệu phản hồi cho Phase A.
- `Mutant` $\rightarrow$ đầu vào cho `EquivalenceFilter.is_equivalent()` $\rightarrow$ `FilterVerdict(is_equivalent, stage, confidence, reason, slm_calls, cost_usd)`.

---

## 4. Sơ đồ Tuần tự (Sequence Diagram — Luồng xử lý 1 Symbol qua Phase A & Phase B)

Sơ đồ dưới đây mô tả chi tiết luồng tương tác đầy đủ của một `Symbol` từ khi `run_pipeline()` gọi cắt lát ngữ cảnh C1 cho tới khi kết thúc vòng lặp Phase A (Coverage & Repair) và Phase B (Mutation Testing + Lọc C2 2 tầng + Diệt đột biến + Budget Guard):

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

---

## 5. Sơ đồ Triển khai (Deployment Diagram)

Mô hình triển khai của PyMutRoute được thiết kế đặc biệt cho bối cảnh **máy chủ CI/CD và máy trạm lập trình viên không có GPU**: toàn bộ lõi phân tích tĩnh (C1, C2 Tầng 1), điều phối định tuyến (C3) và chạy hộp cát nằm trên máy chủ CPU; tầng suy luận SLM chạy tách biệt qua giao thức HTTP OpenAI-compatible (Ollama/vLLM cục bộ hoặc Google Colab GPU), còn tầng Frontier LLM gọi qua HTTPS đám mây.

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

    subgraph Tier1["Nút 3: Hạ tầng Tier 1 SLM (GPU 8-12GB VRAM)"]
        SLM_Srv["Ollama / vLLM Server\n(Máy cá nhân hoặc Google Colab)\nQwen2.5-Coder-7B-Instruct"]
    end

    subgraph Tier2["Nút 4: Hạ tầng Đám mây Tier 2 Frontier LLM"]
        LLM_API["OpenAI-Compatible Cloud API\n(GPT-4o / DeepSeek / Claude Proxy)"]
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

### Ghi chú triển khai quan trọng cho Hội đồng KTPM
1. **Không yêu cầu GPU trên CI/CD:** Nhờ chuẩn hóa giao tiếp qua `OpenAICompatClient` (`httpx`), GitHub Actions runner chuẩn (Ubuntu CPU) có thể chạy trọn vẹn quy trình kiểm thử mà không cần phần cứng chuyên dụng.
2. **Đa phiên bản Python cho dự án đích:** Tham số `runner.python_executable` cho phép lõi PyMutRoute (chạy trên Python 3.11/3.12) kiểm thử an toàn các dự án đích thuộc nhiều phiên bản Python (3.8–3.12) mà không xung đột cây phụ thuộc.
3. **Cô lập an toàn hai cấp:** Ở chế độ subprocess mặc định, `_sanitize_env()` chặn rò rỉ khóa bí mật và `os.killpg(..., SIGKILL)` chặn tiến trình treo; ở chế độ thực nghiệm benchmark quy mô lớn (`pymutroute-bench`), toàn bộ mã nguồn dự án đích chạy trong Docker với cờ `--network=none` để ngăn truy cập mạng ngoài ý muốn.
