# Chapter 2: Software Engineering Design and System Architecture

This chapter presents the Software Engineering specification and architectural design of **PyMutRoute** (established for the initial `v0.1.0` release and preserved cleanly through `v0.2.0`). It covers stakeholder analysis, 10 Functional Requirements (FR-01 to FR-10), 7 Non-Functional Requirements (NFR-01 to NFR-07), five core Use Cases (UC-01 to UC-05), and a four-layer interface-driven architecture documented across five UML views (Use Case, Layered Package, Protocol Class, Sequence, and Deployment diagrams). Every architectural choice traces directly to `src/pymutroute/` and Architecture Decision Records (`ADR-0002` through `ADR-0005`).

---

## 2.1. Stakeholder Analysis and System Scope

Rather than acting as one-off experimental scripts, PyMutRoute follows *Design Science Research* principles to serve both daily CI/CD engineering teams and reproducible empirical benchmarking. Table~2.1 summarizes the three primary stakeholder roles and their interaction surfaces.

**Table 2.1:** Primary system stakeholders and interfaces for PyMutRoute.

| ID | Actor Name | Role Description and Core Goals | Primary Interaction Interface |
| :--- | :--- | :--- | :--- |
| **A1** | **Python Developer** (*Developer*) | Builds multi-file Python packages; requires automated `pytest` generation achieving high coverage and mutation adequacy at minimal API spend, followed by suite inspection and repository integration. | `pymutroute` CLI, YAML config, Streamlit Web Dashboard. |
| **A2** | **CI/CD Engineer** (*GitHub Actions*) | Maintains CI/CD pipelines; triggers PyMutRoute automatically on Pull Requests to test modified Python modules, posts PR summary comments, and archives test and report artifacts. | Composite GitHub Action (`action.yml`), `PMR_*` env vars and Secrets, non-interactive CLI. |
| **A3** | **Empirical Researcher** (*Researcher*) | Executes comparative baseline studies (RQ1–RQ2), component ablations and threshold sweeps (RQ3), manual mutant audits, and failure root-cause analysis (RQ4). | Experimental YAML configs, Python `run_pipeline()` API, append-only `results/<run_id>/` logs. |

---

## 2.2. Functional and Non-Functional Requirements

### 2.2.1. Functional Requirements (FR-01 to FR-10)

PyMutRoute implements ten functional requirements spanning static cross-file slicing, two-phase test synthesis and mutation killing, deterministic cascaded routing, and three user-facing SE product interfaces (Table~2.2).

**Table 2.2:** Functional requirements (FR-01 to FR-10) and module mappings.

| FR ID | Requirement Name | Detailed Specification and Business Constraints | Primary Module | Contribution / Scope |
| :--- | :--- | :--- | :--- | :--- |
| **FR-01** | **Symbol Discovery & Cross-File Context Slicing** | Traverse multi-file Python repositories (flat and `src/` layouts), excluding caches (`.venv`, `__pycache__`, `.git`, `build`, `dist`), to index target `Symbol` objects. Expand call graphs up to `max_hops` (default 2), resolving `import`, `from ... import`, relative imports, and cycle-guarded `__init__.py` re-exports. Pack `CodeContext` within `max_context_tokens` while computing `cross_file_complexity` ($|\mathcal{C}_{\text{cross}}| + |\mathcal{E}_{\text{ext}}|$) prior to truncation. | `slicer/ast_slicer.py` (`RepoSymbolIndex`, `CallGraphSlicer`, `WholeFileSlicer`) | **C1** |
| **FR-02** | **Phase A Generation, Syntax Validation & Coverage Loop** | For each target `Symbol`, synthesize `pytest` code from `CodeContext`, extract Python blocks, and verify syntax via `ast.parse` before sandbox execution. Feed runtime tracebacks into repair prompts; when passing tests fall below `target_coverage_pct` (default 90%), request gap-filling tests. Retain the highest-ranked passing candidate (`best_test_code`). | `agent/loop.py` (`TestGenAgent`), `agent/prompts.py`, `agent/code_extract.py` | Integrated Core |
| **FR-03** | **Sandboxed Execution & Branch Coverage Measurement** | Run candidate suites inside an isolated subprocess (`coverage run --branch --source=<pkg> -m pytest`) using configurable target interpreters (`runner.python_executable`). Classify failures (`ErrorKind`: `NONE`, `SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, `TIMEOUT`) and emit `CoverageReport` (per-file and overall line/branch coverage). | `runner/pytest_runner.py` (`PytestSandboxRunner`) | Infrastructure |
| **FR-04** | **Coverage-Masked Mutation Testing & Mutant Killing (Phase B)** | Run `mutmut` with `mutate_only_covered_lines = true`, clearing stale caches while preserving the target repository's `pyproject.toml`. Extract surviving mutants within each `Symbol` span; iteratively strengthen assertions and verify via `pytest` and `mutmut` that (i) the target mutant is killed, (ii) surviving mutants strictly drop, and (iii) coverage does not regress, rolling back otherwise. | `mutation/engine.py` (`MutmutEngine`), `agent/loop.py` | Infra + C2 |
| **FR-05** | **Precision-First Two-Stage Equivalent Mutant Filter** | Classify surviving mutants conservatively: **Stage~1 (`AstEquivalenceFilter`)** applies five \$0 Python-specific AST rules (extended in v2.0 with bytecode TCE and Hard Non-Equivalent Veto Guards); **Stage~2 (`SlmEquivalenceFilter`)** runs only on Stage~1 misses (short-circuit), prompting Tier~1 SLM at `temperature = 0.0` for strict JSON and marking equivalent iff `equivalent == True` and `confidence >= confidence_threshold` (0.70 in v1.0; 0.85 in v2.0), defaulting safely to `False`. | `mutation/stage1_rules.py`, `mutation/stage2_slm.py` | **C2** |
| **FR-06** | **Cascaded SLM$\rightarrow$LLM Routing & Budget Guard** | Pure deterministic policy (`RoutingPolicy.decide(TaskState) -> RoutingDecision`) defaults to `Tier.SLM` and escalates to `Tier.LLM` in strict priority: (1) consecutive failures $\ge k$ (`fail_rounds_exceeded`, $k=2$), (2) failed mutant rounds $\ge m$ (`stubborn_mutant`, $m=1$), (3) structural score $\ge T$ (`cross_file_complexity`, $T=5$). When spend reaches `max_cost_usd`, **Budget Guard** downgrades cleanly to `Tier.SLM` (`budget_cap_downgrade`) and halts cleanly at the hard cap. | `router/policies.py` (`CascadedPolicy`, `SlmOnlyPolicy`, `LlmOnlyPolicy`) | **C3** |
| **FR-07** | **YAML Configuration, Env Overrides & Ablation Toggles** | Validate YAML configs via Pydantic v2 (`PyMutRouteConfig`) with `PMR_SLM_*` and `PMR_LLM_*` secret overrides. Expose independent switches for RQ3 ablations (`slicing.enabled`, `eq_filter.stage1_enabled`, `eq_filter.stage2_enabled`, `routing.mode`, and thresholds $k, m, T$). | `config.py` (`PyMutRouteConfig`, `load_config`) | Infra + RQ3 |
| **FR-08** | **Command-Line Interface (`pymutroute` CLI)** | Built with `typer` and `rich`, exposing four subcommands: `init` (generate starter YAML), `run` (execute end-to-end pipeline), `report` (export Text, JSON, HTML, or Markdown), and `estimate-cost` (zero-cost static token and USD pre-run estimator). | `cli/app.py`, `cli/report_html.py` | SE Product |
| **FR-09** | **CI/CD Automation via Composite GitHub Action** | Provide `action.yml` and workflow template (`examples/github/pymutroute.yml`) running `pymutroute run` on Pull Requests under a strict PR USD cap, updating summary PR comments in-place, and uploading suites and reports as workflow artifacts. | `action.yml`, `examples/github/pymutroute.yml` | SE Product |
| **FR-10** | **Reproducibility Artifacts & Web Dashboard UI** | Persist complete run artifacts in `results/<run_id>/` (redacted `config.yaml`, SHA-256 `llm_calls.jsonl`, `metrics.json`, `per_symbol.csv`, `generated_tests/`). Provide a 4-tab Streamlit Dashboard visualizing Key Performance Indicators (KPIs), cost savings, generated suites, and call graphs. | `logging_utils.py`, `pipeline.py`, `dashboard/` | Reproducibility + SE Product |

### 2.2.2. Non-Functional Requirements (NFR-01 to NFR-07)

Seven quantitative Non-Functional Requirements enforce sandbox safety, \$0-cost static preprocessing, strict static typing, and full scientific reproducibility across every pipeline run (Table~2.3).

**Table 2.3:** Non-functional requirements (NFR-01 to NFR-07) and verification.

| NFR ID | Quality Attribute | Quantitative Verification Criterion | Realization Mechanism |
| :--- | :--- | :--- | :--- |
| **NFR-01** | **Execution Sandbox Isolation** (*Security*) | Untrusted generated tests never read host API keys, hang indefinitely, or leak orphaned child processes. | `_sanitize_env()` strips `PMR_*`, `*_API_KEY`, `*_SECRET`, `*_TOKEN`, `*_PASSWORD`; subprocesses launch with `start_new_session=True` and terminate via `os.killpg(..., SIGKILL)` upon `timeout_s` (30 s); `api_key` values are masked as `***` in `config.yaml`; benchmark suites run inside `--network=none` Docker containers. |
| **NFR-02** | **Performance & Budget Predictability** (*Cost*) | C1 slicing and C2 Stage~1 AST checks complete in milliseconds at \$0 cost; Tier~2 API spend never silently exceeds `max_cost_usd`. | C1 and C2 Stage~1 execute purely in-memory via Python `ast` with zero network I/O; context length is capped using `estimate_tokens(text) = max(1, len(text) // 4)` (`max_context_tokens = 4,096`); a two-layer Budget Guard enforces caps in both `RoutingPolicy` and `TestGenAgent`/`run_pipeline`. |
| **NFR-03** | **Extensibility & Loose Coupling** | Swapping model endpoints (Ollama, vLLM, OpenAI, DeepSeek), slicers, filters, or routers requires zero edits to `TestGenAgent`. | *Interface-first* architecture built on six `@runtime_checkable` `Protocol` interfaces paired with the Strategy Pattern and explicit factory builders (`build_slicer`, `build_equivalence_filter`, `build_router`) over standardized OpenAI-compatible HTTP transport. |
| **NFR-04** | **Scientific Reproducibility** | Every run logs complete config, calls, tokens, and costs; offline regression runs cost \$0.00. | Fixed `seed = 42` (`{42, 1337, 2026}` in multi-seed campaigns), deterministic temperatures (0.2 generation, 0.0 C2 Stage~2), `YYYYMMDD-HHMM-<tag>` run IDs, append-only `llm_calls.jsonl` with SHA-256 `prompt_hash`, plus `FakeModelClient` and `_LoggingModelClientProxy`. |
| **NFR-05** | **Code Hygiene & Testability** | Unit test statement coverage $\ge 70\%$ across core modules with zero static typing or lint errors. | Automated via `make verify`: the `v0.1.0` audit passed 162/162 core tests (87% total coverage; 90.6% excluding Streamlit UI `app.py`), expanded in `v0.2.0` to **38 strictly typed modules** (`mypy --strict` clean, `ruff` clean) and **278 passing offline `pytest` tests** (1 deselected live test). |
| **NFR-06** | **Portability & GPU-Free CI** | Supports target suites across Python~3.8–3.12 while executing on lightweight CPU-only CI runners. | Core runtime depends solely on three pure-Python packages (`pydantic`, `pyyaml`, `httpx`); target interpreter decouples via `runner.python_executable`; Tier~1 SLM inference offloads cleanly over OpenAI-compatible HTTP (local GPU or Colab tunnel). |
| **NFR-07** | **Maintainability & Observability** | Inter-module state carries zero hidden side effects; all routing triggers and error causes remain inspectable. | Immutable domain dataclasses (`@dataclass(frozen=True)`, `StrEnum`) in `types.py`; explicit `RoutingDecision(tier, escalated, reason, trigger)` and `ErrorKind` enums; five Architecture Decision Records archived in `docs/decisions/`. |

---

## 2.3. Actors and Core Use Cases

Figure~2.1 presents the system-level Use Case diagram defining PyMutRoute's system boundary, three primary actors (`A1`–`A3`), five flagship use cases (`UC-01`–`UC-05`), and orthogonal `<<include>>` relationships linking execution flows to the shared C1 and Phase~A/B (C2 + C3) core engine.

```mermaid
flowchart LR
    Dev["Python Developer"] --> UC01
```

### 2.3.1. UC-01: Automated CLI Unit Test Generation

- **Primary Actor:** Python Developer (**A1**) · **Secondary Actors:** Tier~1 SLM Server, Tier~2 Frontier LLM API.
- **Preconditions:** Target repository exists locally; `pymutroute` is installed; YAML configuration and `PMR_*` environment variables are set.
- **Postconditions:** `results/<run_id>/` contains `generated_tests/test_*.py`, `metrics.json`, `per_symbol.csv`, redacted `config.yaml`, and append-only `llm_calls.jsonl`.
- **Main Flow:**
  1. Developer invokes `pymutroute run <project_dir> --pkg <pkg> --config pymutroute.yaml`.
  2. Pipeline validates configuration (`load_config()`), initializes `LLMCallLogger`, and persists a redacted `config.yaml`.
  3. Factory builders instantiate `ContextSlicer`, `RoutingPolicy`, `EquivalenceFilter`, `PytestSandboxRunner`, `MutmutEngine`, and `TestGenAgent`.
  4. `ContextSlicer.discover_symbols()` indexes all target `Symbol` entries inside `source_pkg`.
  5. While cumulative spend remains below `max_cost_usd`, each symbol executes C1 slicing $\rightarrow$ Phase~A coverage repair $\rightarrow$ Phase~B mutation refinement with C2 filtering $\rightarrow$ persistence of the best non-regressing suite.
  6. `PipelineReport` writes `metrics.json` and `per_symbol.csv` and prints a Rich terminal KPI summary.
- **Exceptions:** (E1) Invalid config or missing package exits non-zero; (E2) reaching `max_cost_usd` triggers `budget_cap_downgrade` and graceful termination; (E3) hung tests trigger `SIGKILL` returning `ErrorKind.TIMEOUT`; (E4) transient HTTP 429/5xx responses retry with jittered exponential backoff.

### 2.3.2. UC-02: Pull Request Testing via GitHub Action

- **Primary Actor:** CI/CD Engineer / GitHub Actions (**A2**) · **Secondary Actors:** PR Author (**A1**), SLM and LLM endpoints.
- **Preconditions:** Repository workflow invokes `action.yml` with GitHub Secrets configured (`PMR_LLM_API_KEY`, `PMR_SLM_BASE_URL`).
- **Postconditions:** The Pull Request displays an up-to-date summary comment (matched via `<!-- pymutroute-pr-report -->`), and generated suites plus HTML/Markdown reports upload as workflow artifacts.
- **Main Flow:** On Pull Request events, the CPU runner installs Python and `pymutroute`, executes `pymutroute run` under `max-budget-usd`, exports `report.md` and `report.html` via `pymutroute report`, exposes five outputs (`run-dir`, `line-coverage`, `mutation-score`, `total-cost-usd`, `report-markdown`) to `GITHUB_OUTPUT`, upserts the PR comment via `actions/github-script@v7`, and archives artifacts via `actions/upload-artifact@v4`.

### 2.3.3. UC-03: Ablation and Sensitivity Benchmarking

- **Primary Actor:** Empirical Researcher (**A3**) · **Secondary Actors:** Local 7B SLM, Frontier LLM API.
- **Preconditions:** Benchmark commits (20 MultiFileTest projects and 26 verified BugsInPy bugs) are pinned in `experiments/benchmarks.lock` and pre-budgeted via `estimate-cost`.
- **Postconditions:** Each experimental variant writes a self-contained `results/<run_id>/` directory consumed by automated statistical analysis scripts (`experiments/make_tables.py`).
- **Main Flow:** Researcher launches YAML-configured variants (*Full*, *w/o C1*, *w/o C2-Stage1*, *w/o C2-Stage2*, `slm_only`, `llm_only`) alongside 6-point axial sensitivity sweeps over $(k, m, T)$ and v2.0 Package~2 throughput ablations, verifying pipelines upfront via `FakeModelClient` dry-runs prior to multi-seed execution (`{42, 1337, 2026}`).

### 2.3.4. UC-04: Interactive Web Dashboard Inspection

- **Primary Actor:** Python Developer (**A1**) or Researcher (**A3**).
- **Preconditions:** At least one completed `results/<run_id>/` directory exists on disk.
- **Postconditions:** User audits test adequacy, API cost savings relative to `Pure-LLM`, escalation triggers, and inter-module call graphs, downloading verified `test_*.py` modules directly.
- **Main Flow:** User opens the Streamlit Dashboard, selects `<run_id>`, inspects the four tabs (*Overview & KPIs*, *Cost & Routing Analysis*, *Per-Symbol & Test Browser*, *Call-Graph Explorer*), and exports passing test suites.

### 2.3.5. UC-05: Static Pre-Run Cost Estimation

- **Primary Actor:** Python Developer (**A1**) or Empirical Researcher (**A3**).
- **Preconditions:** Target repository exists locally and `pymutroute` is installed; no remote API keys or live GPUs are required.
- **Postconditions:** Console prints exact symbol counts, mean C1-sliced prompt token counts, and projected USD budgets across *Pure-SLM*, *Cascaded*, and *Pure-LLM* modes at \$0.00 API cost.
- **Main Flow:** User invokes `pymutroute estimate-cost <project_dir>`, which executes `RepoSymbolIndex` and `CallGraphSlicer` statically in memory and applies pricing rates from `models/pricing.py` so teams can calibrate `max_cost_usd` before spending tokens.

---

## 2.4. Multi-View Software Architecture

### 2.4.1. Four-Layer Interface-Driven Architecture

PyMutRoute organizes its package into a **four-layer interface-driven architecture** (Figure~2.2) that strictly decouples user interfaces from scientific algorithms and sandbox execution:

1. **Layer 1 — Presentation & Integration (`cli/`, `dashboard/`, `action.yml`):** Exposes developer and CI workflows without embedding algorithmic logic.
2. **Layer 2 — Workflow Orchestration (`pipeline.py`, `agent/`):** Coordinates end-to-end execution, prompt construction, bounded symbol-level parallelism in `v0.2.0`, and two-phase Phase~A/B control flow.
3. **Layer 3 — Scientific Core (`slicer/`, `mutation/`, `router/`, `smells/`):** Isolates C1 slicing, C2 two-stage equivalent filtering, C3/P4.8 routing, and P4.9 AST smell refactoring behind typed protocols.
4. **Layer 4 — Execution & Model Infrastructure (`runner/`, `models/`, `config.py`, `logging_utils.py`, `types.py`):** Supplies sandboxed subprocess execution, `mutmut` bridging, resilient HTTP transport, Pydantic v2 validation, and SHA-256 JSONL audit logs.

```mermaid
flowchart TD
    L1 --> L2
```

### 2.4.2. Protocol Class Design and Strategy Pattern

Six `@runtime_checkable` Python `Protocol` interfaces enforce modularity and clean RQ3 ablations (Figure~2.3): `ModelClient` (`OpenAICompatClient`, `FakeModelClient`, `_LoggingModelClientProxy`), `ContextSlicer` (`CallGraphSlicer`, `WholeFileSlicer`), `TestRunner` (`PytestSandboxRunner`), `MutationEngine` (`MutmutEngine`), `EquivalenceFilter` (`AstEquivalenceFilter`, `SlmEquivalenceFilter`, `TwoStageEquivalenceFilter`, `NoOpEquivalenceFilter`, plus `CachedEquivalenceFilter` in `v0.2.0`), and `RoutingPolicy` (`CascadedPolicy`, `SlmOnlyPolicy`, `LlmOnlyPolicy`, `PredictiveRouterPolicy`). Under **ADR-0002**, all 12 domain schemas in `types.py` use immutable `@dataclass(frozen=True)` and `StrEnum` definitions so routing and AST normalization remain pure, side-effect-free functions.

```mermaid
classDiagram
```

### 2.4.3. Per-Symbol Execution Sequence

Figure~2.4 traces the UML interaction sequence for a single target `Symbol` executed by `run_pipeline()`. Initial C1 call-graph slicing returns `CodeContext` and complexity score $\sigma$. Phase~A then iterates syntax validation, sandboxed `pytest-cov` runs, and C3-routed repairs until coverage reaches 90% or `max_rounds` expires. Finally, Phase~B extracts covered-line surviving mutants via `MutmutEngine`, applies C2's short-circuit AST+SLM filter, kills actionable mutants under zero-regression checks, and commits atomic per-symbol checkpoints.

```mermaid
sequenceDiagram
```

### 2.4.4. Physical Deployment Topology

PyMutRoute's physical deployment topology (Figure~2.5) supports **GPU-free developer laptops and CPU-only CI runners**. Static slicing (C1), AST rules (C2 Stage~1), C3 routing, and the Streamlit Dashboard execute locally on the host CPU. Untrusted test and mutation workloads run inside sanitized subprocesses or `--network=none` Docker containers via `runner.python_executable`. Tier~1 7B SLM inference runs on an 8–24 GB VRAM GPU node (local Ollama/vLLM or a Colab T4/L4 tunnel) over OpenAI-compatible HTTP, while escalated Tier~2 calls route over authenticated HTTPS bounded by the USD Budget Guard.

```mermaid
flowchart LR
```

---

## 2.5. Summary

Chapter~2 defined PyMutRoute's Software Engineering blueprint—three stakeholders, 10 FRs, 7 NFRs, five use cases (`UC-01`–`UC-05`), and five architectural UML views—establishing strict sandbox isolation, immutable state modeling, SHA-256 JSONL reproducibility, and modular decoupling of C1, C2, and C3. Chapter~3 formalizes the exact algorithms behind these three contributions and their v2.0 architectural upgrades.
