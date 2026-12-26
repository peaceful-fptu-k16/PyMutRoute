# Chapter 4: Implementation, Productization, and Verification

This chapter documents how the requirements and architecture from Chapter~2 and the algorithms from Chapter~3 are realized in the shipped **PyMutRoute** software package. It covers repository layout and core module implementation under `src/pymutroute/`, three Software Engineering product interfaces (CLI, GitHub Action, and Streamlit Web Dashboard), wheel distribution and clean-room smoke testing, and automated offline quality assurance and statement coverage measured directly on the codebase.

---

## 4.1. Development Environment and Package Organization

PyMutRoute is developed on **Python 3.12** (requiring `Python >= 3.11` at runtime) using modern `pyproject.toml` packaging with `hatchling==1.33.0`. To stay lightweight on GPU-free CI/CD runners (`NFR-06`), the core package depends on only **three minimal libraries** (`pydantic`, `pyyaml`, and `httpx`), while optional extras isolate Streamlit (`[dashboard]`) and engineering verification tools (`[dev]`: `ruff`, `mypy`, `pytest`, `pytest-cov`, `build`).

The package under `src/pymutroute/` comprises **38 Python source modules** (**4,738 executable statements**), aligned 1-to-1 with the four-layer architecture defined in Chapter~2:

```text
pymutroute/
├── action.yml                      # Composite GitHub Action (CI/CD PR Bot)
├── pyproject.toml                  # Metadata, hatchling, ruff, mypy, pytest
├── Makefile                        # Automation: install, lint, type, test, verify
├── configs/default.yaml            # Default YAML configuration
├── examples/github/pymutroute.yml  # Sample Pull Request CI workflow
├── src/pymutroute/
│   ├── types.py                    # Immutable data schemas (@dataclass(frozen=True))
│   ├── config.py                   # Pydantic v2 config + PMR_* env overrides
│   ├── logging_utils.py            # LLMCallLogger (append-only SHA-256 JSONL)
│   ├── pipeline.py                 # End-to-end run_pipeline() + bounded parallelism
│   ├── slicer/                     # C1: RepoSymbolIndex, CallGraphSlicer, WholeFile
│   ├── models/                     # OpenAICompatClient (httpx), FakeClient, pricing
│   ├── router/                     # C3: Cascaded, SlmOnly, LlmOnly, PredictiveRouter
│   ├── runner/                     # PytestSandboxRunner + coverage.py + SIGKILL
│   ├── mutation/                   # C2: MutmutEngine, MutationSession, S1 & S2
│   ├── smells/                     # 7-smell AST detector + Refactorer + Gate
│   ├── agent/                      # TestGenAgent (Phase A/B), prompts, extraction
│   ├── cli/                        # Typer + Rich CLI and multi-format reports
│   └── dashboard/                  # Streamlit Web Dashboard (data.py + app.py)
└── tests/                          # Automated suite (280 offline tests passing)
```

---

## 4.2. Core Engine Implementation Details

Every core module strictly adheres to `ADR-0002` through `ADR-0005`, matching the exact statement counts measured by `pytest-cov`:

1. **Shared Kernel (`__init__.py`, `types.py`, `config.py`, `logging_utils.py` — 320 stmts):** `types.py` defines immutable data structures (`Tier`, `ErrorKind`, `Message`, `Completion`, `Symbol`, `CodeContext`, `Mutant`, `FilterVerdict`, `FileCoverage`, `CoverageReport`, `RunResult`, `TaskState`, and `TimingBreakdown`). `config.py` loads YAML via `load_config()`, validates bounds with Pydantic v2, and overrides endpoints/keys from `PMR_SLM_*`, `PMR_LLM_*`, and `PMR_PREDICTIVE_MODEL_PATH` so secrets never enter version control. `logging_utils.py` writes append-only `results/<run_id>/llm_calls.jsonl` records with SHA-256 `prompt_hash`, token counts, USD cost, latency, and UTC timestamps.
2. **Contribution C1 (`slicer/` — 526 stmts):** `RepoSymbolIndex` scans flat and `src/` layouts, resolving relative imports and cycle-guarded `__init__.py` re-exports. `CallGraphSlicer` packs minimal 1–2 hop BFS contexts within `max_context_tokens` and computes `cross_file_complexity` prior to truncation; `WholeFileSlicer` supports the *w/o C1* ablation.
3. **Model Transport and Contribution C3 (`models/`, `router/` — 638 stmts):** `OpenAICompatClient` talks to OpenAI-compatible `/v1/chat/completions` endpoints using `httpx` keep-alive connections with exponential backoff for 429/5xx responses and `httpx.MockTransport` support for offline tests. `pricing.py` maintains token pricing tables, and `FakeModelClient` enables \$0 end-to-end tests. `CascadedPolicy` implements the exact $(k, m, T)$ truth table and Budget Guard (`budget_cap_downgrade`), while `PredictiveRouterPolicy` provides the optional Platt-calibrated Tri-Zone XGBoost pre-router with zero disk I/O inside `decide()`.
4. **Execution Sandbox (`runner/` — 164 stmts):** `PytestSandboxRunner` sanitizes subprocess environments (`_sanitize_env()` strips secret variables), executes `coverage run --branch --source=<pkg> -m pytest` inside a new session (`start_new_session=True`), classifies failures by `ErrorKind`, and terminates hung process groups via `SIGKILL`. `runner.python_executable` enables the Python~3.12 host to test target projects inside Python~3.8–3.12 virtualenvs.
5. **Mutation Engine and Contribution C2 (`mutation/` — 1,134 stmts):** `MutmutEngine` and `MutationSession` wrap `mutmut 3.8.1` with `covered_only=True` inside isolated copies (`PYTHONHASHSEED=0`), clearing stale caches, verifying mutants directly via `MUTANT_UNDER_TEST`, and preserving original `pyproject.toml` files. `AstEquivalenceFilter` enforces five type-preserving AST rules, Rule~6 Bytecode TCE, and four *Hard Non-Equivalent Veto Guards* at \$0 cost; `SlmEquivalenceFilter` queries the local SLM at `temperature=0.0` with a *counterexample-first* JSON prompt and `0.85` threshold (rejecting `NaN`/`Infinity`); `TwoStageEquivalenceFilter` and `CachedEquivalenceFilter` chain both stages with short-circuiting and thread-safe SHA-256 memoization.
6. **Agent, Pipeline Orchestration, and Test-Smell Suite (`agent/`, `pipeline.py`, `smells/` — 1,123 stmts):** `TestGenAgent` executes Phase~A and Phase~B with batch mutant killing (`B=3`), adaptive early stopping, and non-regression checks. `run_pipeline()` wires factories from YAML, coordinates bounded symbol-level parallelism (`W=6`), records phase timers (`TimingBreakdown`, `cpu_sum_elapsed_s`, `network_retries`), wraps clients via `_LoggingModelClientProxy`, and emits `generated_tests/`, redacted `config.yaml`, `llm_calls.jsonl`, `metrics.json`, and `per_symbol.csv`. The `smells/` package detects seven Python AST test smells and provides `TestSmellRefactorer` guarded by `RegressionGate`.

---

## 4.3. Productization Interfaces

To satisfy the practical engineering goals of a Master of Software Engineering thesis, PyMutRoute exposes **three user-facing interfaces** backed by the shared `run_pipeline()` engine.

### 4.3.1. Command-Line Interface (`pymutroute` CLI)

Implemented in `src/pymutroute/cli/app.py` and `report_html.py` with `typer` and `rich` (422 stmts), exposing four subcommands:
- `pymutroute init [path]`: Generates an annotated YAML configuration template covering C1, C2, C3, parallelism, and budget limits.
- `pymutroute estimate-cost <project_dir>`: Statically indexes symbols and runs C1 slicing at \$0 cost to project tokens and USD spend across *Pure-SLM*, *Cascaded*, and *Pure-LLM* before calling any API.
- `pymutroute run <project_dir> --pkg <pkg> [--config] [--mode] [--max-budget] [--no-slicing] [--no-eq-filter] [--output]`: Executes the end-to-end pipeline with direct ablation flags and Rich KPI summary tables.
- `pymutroute report <run_dir> --format {text|json|html|markdown} [--out]`: Renders results in four formats, including standalone CDN-free HTML reports and PR-comment Markdown tagged with `<!-- pymutroute-pr-report -->`.

### 4.3.2. CI/CD Integration via GitHub Action

`action.yml` defines a Composite GitHub Action paired with `examples/github/pymutroute.yml`:
- **Inputs:** `project-dir`, `source-pkg` (required), `config`, `routing-mode` (default `cascaded`), `max-budget-usd` (default `1.0`), `python-version` (default `3.12`), `post-pr-comment`, and `github-token`, reading endpoint secrets safely via `PMR_SLM_*` and `PMR_LLM_*`.
- **Four-Step Flow:** (1) provision Python (`actions/setup-python@v5`); (2) install `pymutroute` from `github.action_path`; (3) invoke `pymutroute run` to emit `report.md`, `report.html`, and five `GITHUB_OUTPUT` keys (`run-dir`, `line-coverage`, `mutation-score`, `total-cost-usd`, `report-markdown`); (4) post or update the PR comment via `actions/github-script@v7` and archive artifacts via `actions/upload-artifact@v4`.

### 4.3.3. Interactive Web Dashboard (Streamlit)

The dashboard cleanly separates analytics logic from presentation: `src/pymutroute/dashboard/data.py` (260 stmts, **97% test coverage**, clean `mypy --strict`) computes savings, escalation breakdowns, and Mermaid call graphs, while `src/pymutroute/dashboard/app.py` (149 stmts) renders **four Streamlit tabs**:
1. **Overview & KPIs:** Pass rate, line/branch coverage, mutation score, filtered equivalent mutants, SLM offload share, USD spend, and savings versus Pure-LLM.
2. **Cost & Routing Analysis:** SLM vs. LLM call/token charts, realized vs. Pure-LLM counterfactual cost, and filterable escalation event logs.
3. **Per-Symbol & Test Browser:** Symbol-level table (*All / Passed / Failed / Escalated*) from `per_symbol.csv` with syntax-highlighted `test_*.py` inspection and downloads.
4. **Call-Graph Explorer:** Interactive Mermaid `flowchart LR` rendering and dependency edge table directly from `RepoSymbolIndex` and C1.

---

## 4.4. Distribution Packaging and Smoke Verification

`pymutroute` builds standard Python `wheel` and `sdist` distributions via `python -m build` (`hatchling==1.33.0`). Installing the built `.whl` inside a clean virtual environment (`/tmp/pmr-wheel-check`) passes two end-to-end smoke checks:
1. `pymutroute --help` exits `0`, exposing `init`, `run`, `report`, and `estimate-cost`.
2. `pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc` exits `0` on the multi-file `mini_calc` fixture: indexing **3 modules** and **6 symbols**, yielding **174.3 mean tokens** after C1 slicing and **18,438 estimated tokens** (3 rounds/symbol: `7,638` prompt, `10,800` completion), projecting **\$0.0000** (*Pure-SLM*), **\$0.0318** (*Cascaded*, 25% escalation, 75.0% savings), and **\$0.1271** (*Pure-LLM*, `gpt-4o`).

---

## 4.5. Software Quality Assurance and Per-Module Coverage

All engineering quality gates execute offline via `make verify` and `ruff format --check .` on Linux / Python `3.12` at **\$0.00 API cost** using `FakeModelClient`, `httpx.MockTransport`, and local fixtures.

### 4.5.1. Automated Verification Gates (`make verify`)

Table~4.1 summarizes seven automated verification gates run on the current **38-module, 280-test** repository state.

**Table 4.1:** Automated repository quality assurance gates (`make verify` and replication).

| Verification Gate | Command | Status | Observed Result |
| :--- | :--- | :---: | :--- |
| **Repository integrity** | `python scripts/verify_repo.py` | **PASS** | `ALL CHECKS PASSED` (structure, skills, docs sync). |
| **Linting & formatting** | `ruff check .` & `ruff format --check .` | **PASS** | `All checks passed!` (`209 files already formatted`). |
| **Strict static typing** | `python -m mypy` (`strict = true`) | **PASS** | `Success: no issues found in 38 source files`. |
| **Automated test suite** | `python -m pytest` | **PASS** | **280 passed, 1 deselected** (`@pytest.mark.live` isolated). |
| **Statement coverage** | `python -m pytest --cov=pymutroute` | **PASS** | **87%** overall (4,738 stmts, 598 miss); **89.9%** (4,125 / 4,589) excl. `dashboard/app.py`. |
| **SHA-256 replication check** | `build_replication_manifest.py --verify` | **PASS** | `VERIFIED 58 artifacts cleanly.` (`make reproduce` passes). |
| **Clean-room `.whl` smoke** | `python -m build` + empty venv | **PASS** | Clean install; `--help` and `estimate-cost` exit `0`. |

*Note on excluded test:* `1 deselected` (`@pytest.mark.live` in `tests/test_models.py`) calls a live API endpoint and is intentionally skipped by default to keep CI strictly offline and zero-cost.

### 4.5.2. Per-Module Unit Coverage Breakdown (`pytest-cov`)

Table~4.2 reports exact statement coverage measured across all **38 Python source modules** in `src/pymutroute/` (**280 passed, 1 deselected**).

**Table 4.2:** Statement coverage across all 38 modules in `src/pymutroute/`.

| Module Group (`src/pymutroute/`) | Files | `Stmts` | `Miss` | `Cover` | Architectural Role |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `types.py` | 1 | 123 | 0 | **100%** | Immutable schemas (`TimingBreakdown`, `TaskState`, ...) |
| `__init__.py`, `config.py`, `logging_utils.py` | 3 | 197 | 2 | **99%** | Entry point, Pydantic v2 config, SHA-256 JSONL logger |
| `smells/` (`__init__`, `detector`, `refactor`) | 3 | 305 | 9 | **97%** | 7-smell AST detector (`98%`) & `RegressionGate` (`95%`) |
| `dashboard/data.py`, `dashboard/__init__.py` | 2 | 262 | 8 | **97%** | Dashboard analytics and Mermaid call-graph builder |
| `router/` (`__init__`, `base`, `policies`, `predictive`) | 4 | 296 | 14 | **95%** | **C3** — `policies.py` (`99%`), Tri-Zone `predictive.py` (`94%`) |
| `cli/` (`__init__`, `app`, `report_html`) | 3 | 422 | 23 | **95%** | Typer/Rich CLI (`95%`) and HTML report renderer (`94%`) |
| `runner/` (`__init__`, `base`, `pytest_runner`) | 3 | 164 | 16 | **90%** | Execution sandbox (`pytest-cov` + `SIGKILL`) |
| `pipeline.py` | 1 | 244 | 26 | **89%** | End-to-end orchestration, `W=6` parallelism, shared cache |
| `agent/` (`__init__`, `code_extract`, `prompts`, `loop`) | 4 | 574 | 64 | **89%** | `TestGenAgent` Phase A/B (`88%`), `prompts` (`94%`) |
| `slicer/` (`__init__`, `base`, `ast_slicer`) | 3 | 526 | 65 | **88%** | **C1** — Cross-file AST & call-graph slicer (`87%`) |
| `mutation/` (`__init__`, `base`, `engine`, `stage1_rules`, `stage2_slm`) | 5 | 1,134 | 155 | **86%** | **C2** — `engine.py` (`84%`), S1 (`85%`), S2 (`94%`) |
| `models/` (`__init__`, `base`, `pricing`, `fake`, `openai_compat`) | 5 | 342 | 82 | **76%** | `OpenAICompatClient` (`71%`), `FakeClient` (`90%`), `pricing` (`82%`) |
| `dashboard/app.py` | 1 | 149 | 134 | **10%** | Streamlit UI rendering layer (requires UI runtime) |
| **TOTAL** | **38** | **4,738** | **598** | **87%** | **89.9%** (4,125 / 4,589) excluding `dashboard/app.py` |

Every scientifically critical core package substantially exceeds the `NFR-05` threshold ($\ge 70\%$): `smells/` (97%), Dashboard data layer (97%), Router C3 (95%), CLI (95%), C2 Stage~2 (94%), Sandbox (90%), Pipeline (89%), Agent (89%), C1 Slicer (88%), and `mutation/` (86%), with zero `mypy --strict` or `ruff` issues.

---

## 4.6. Summary

Chapter~4 documented the complete implementation, packaging, and automated verification of **PyMutRoute**: **38 Python source modules** (4,738 executable statements), three product interfaces (CLI, GitHub Action, and Streamlit Web Dashboard), clean-room `.whl` distribution, **280 passing offline `pytest` tests**, **87% overall / 89.9% core coverage**, clean `mypy --strict` and `ruff` checks, and **58/58 SHA-256–verified replication artifacts**—establishing a reproducible engineering foundation for the empirical evaluation in Chapter~5.
