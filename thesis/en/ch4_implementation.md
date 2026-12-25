# Chapter 4: Implementation, Productization, and Verification

This chapter details the software engineering realization of Chapter~2's architectural design and Chapter~3's core algorithms in the installable open-source package **PyMutRoute** (initial release `v0.1.0` evolved cleanly to `v0.2.0`). It covers package organization under `src/pymutroute/`, core module implementation, three user-facing SE interfaces (CLI, Composite GitHub Action, and Streamlit Web Dashboard), clean-environment wheel verification, and automated offline quality assurance.

---

## 4.1. Development Environment and Package Organization

PyMutRoute targets **Python~3.11+** (developed and verified on Python~3.12) and is packaged under PEP~621 `pyproject.toml` using the `hatchling==1.33.0` build backend. To keep CPU-only CI runners lightweight (`NFR-06`), the core runtime requires only **three pure-Python dependencies** (`pydantic`, `pyyaml`, and `httpx`), isolating optional extras under `[dashboard]` (`streamlit`) and `[dev]` (`ruff`, `mypy`, `pytest`, `pytest-cov`, and `build`).

At initial release `v0.1.0`, the core package spanned **34 Python modules (3,200 executable statements)** aligned one-to-one with Chapter~2's four-layer architecture. Subsequent integration of `router/predictive.py` (`P4.8` and v2.0 Tri-Zone), `smells/` (`P4.9`), and v2.0 parallel/session orchestration extended the package cleanly to **38 strictly typed Python modules**:

```text
pymutroute/
├── action.yml                      # Composite GitHub Action (CI/CD PR Bot)
├── pyproject.toml                  # PEP 621 metadata, hatchling, ruff, mypy, pytest
├── Makefile                        # Automated QA targets: install, lint, type, test, verify
├── configs/default.yaml            # Default YAML runtime & threshold configuration
├── examples/github/pymutroute.yml  # Reference Pull Request CI workflow template
├── src/pymutroute/
│   ├── types.py                    # 12 immutable schemas (@dataclass(frozen=True)) & StrEnums
│   ├── config.py                   # Pydantic v2 config validation + PMR_* env overrides
│   ├── logging_utils.py            # Append-only LLMCallLogger writing SHA-256 JSONL logs
│   ├── pipeline.py                 # End-to-end orchestrator run_pipeline() & PipelineReport
│   ├── slicer/                     # C1: RepoSymbolIndex, CallGraphSlicer, WholeFileSlicer
│   ├── models/                     # OpenAICompatClient (httpx), FakeModelClient, pricing
│   ├── router/                     # C3 & P4.8: CascadedPolicy, SlmOnly, LlmOnly, Predictive
│   ├── runner/                     # Sandboxed PytestSandboxRunner + coverage.py + SIGKILL
│   ├── mutation/                   # C2: MutmutEngine, AstEquivalenceFilter, SlmEquivalenceFilter
│   ├── agent/                      # TestGenAgent (Phase A + Phase B), prompts, code_extract
│   ├── smells/                     # P4.9: TestSmellDetector (7 AST smells) + RegressionGate
│   ├── cli/                        # Typer + Rich CLI app & standalone HTML/MD reporters
│   └── dashboard/                  # 4-tab Streamlit Dashboard (decoupled data.py + app.py)
└── tests/                          # Offline Unit, E2E Pipeline, CLI, Action & Dashboard suites
```

---

## 4.2. Core Engine Implementation Details

Every core subsystem adheres strictly to Architecture Decision Records `ADR-0002` through `ADR-0005`:

1. **Shared Kernel (`types.py`, `config.py`, `logging_utils.py` — 269 statements at `v0.1.0`):** `types.py` defines all 12 immutable domain schemas (`Tier`, `ErrorKind`, `Message`, `Completion`, `Symbol`, `CodeContext`, `Mutant`, `FilterVerdict`, `FileCoverage`, `CoverageReport`, `RunResult`, and `TaskState`). `config.py` validates YAML files via Pydantic~v2 and resolves `PMR_SLM_*` and `PMR_LLM_*` environment overrides so API secrets never touch version control. `logging_utils.py` appends every model request to `results/<run_id>/llm_calls.jsonl` with SHA-256 `prompt_hash`, token usage, USD cost, latency, and UTC timestamps.
2. **C1 Context Slicer (`slicer/` — 524 statements):** `RepoSymbolIndex` normalizes dotted package names, ascends $\ell - 1$ levels for relative `ImportFrom` statements, traverses multi-hop `__init__.py` re-exports with cycle protection over `(module, attr)` pairs, packs caller neighborhoods within `max_context_tokens`, and computes `cross_file_complexity` prior to truncation (`WholeFileSlicer` supports *w/o C1* ablations).
3. **Model Transport & C3 Routing (`models/`, `router/` — 312 statements):** `OpenAICompatClient` wraps `/v1/chat/completions` over `httpx` with exponential jittered backoff on HTTP~429 and Cloudflare~502/524/530 origin errors alongside `MockTransport` hooks for deterministic testing. `pricing.py` stores per-model token rates, `FakeModelClient` powers \$0.00 offline CI verification, and `CascadedPolicy` implements the deterministic routing rule of Section~3.4.1 and the two-layer Budget Guard cleanly.
4. **Sandboxed Test Runner (`runner/` — 160 statements):** `PytestSandboxRunner` sanitizes environment variables via `_sanitize_env()`, spawns child processes with `start_new_session=True`, gathers line and branch metrics via `coverage run --branch`, classifies `ErrorKind`, and terminates hung process groups via `os.killpg(..., SIGKILL)`. Setting `runner.python_executable` enables the Python~3.12 orchestrator to test legacy Python~3.8–3.12 virtual environments safely.
5. **Mutation Engine & C2 Filter (`mutation/` — 645 statements):** Rather than relying on brittle regex diff parsing, `MutmutEngine` integrates `mutmut 3.8.1` (`covered_only=True`), maps `mutmut show` offsets against AST function spans, injects isolated `also_copy` and `conftest.py` shims, and restores target `pyproject.toml` files cleanly. `AstEquivalenceFilter` enforces Stage~1 AST rules (\$0.00 cost), while `SlmEquivalenceFilter` enforces conservative JSON verdicts at `temperature = 0.0` (hardened in `v0.2.0` with Hard Non-Equivalent Veto Guards, bytecode TCE, counterexample-first prompting, and $\theta_{\text{conf}} = 0.85$).
6. **Agent Loop & Orchestrator (`agent/`, `pipeline.py` — 484 statements):** `TestGenAgent` executes Phase~A and Phase~B with strict anti-regression checks and atomic `checkpoint.jsonl` persistence. `run_pipeline()` wires protocol factories through `_LoggingModelClientProxy`, adds bounded worker parallelism ($W=6$) and batch mutant killing ($B=3$) in `v0.2.0`, and writes redacted `config.yaml`, `generated_tests/`, `metrics.json`, and `per_symbol.csv`.

---

## 4.3. Productization Interfaces

To satisfy the Software Engineering productization objective, PyMutRoute ships three cohesive user-facing interfaces built directly over `run_pipeline()`.

### 4.3.1. Command-Line Interface (`pymutroute` CLI)

Implemented in `src/pymutroute/cli/app.py` and `report_html.py` with `typer` and `rich` (403 statements), the CLI exposes four ergonomic subcommands:

- `pymutroute init [path]`: Scaffolds an annotated starter YAML configuration covering C1, C2, C3, and spending limits.
- `pymutroute estimate-cost <project_dir>`: Runs C1 static indexing at \$0.00 API cost to report symbol counts, mean sliced prompt tokens, projected token volume, and estimated USD spend across *Pure-SLM*, *Cascaded*, and *Pure-LLM* modes prior to execution.
- `pymutroute run <project_dir> --pkg <pkg> [--config] [--mode] [--max-budget] [--no-slicing] [--no-eq-filter] [--output]`: Executes the full pipeline with direct ablation flags and prints Rich KPI summaries.
- `pymutroute report <run_dir> --format {text|json|html|markdown} [--out]`: Generates self-contained HTML reports (zero external CDN links) and PR-tagged Markdown reports (`<!-- pymutroute-pr-report -->`).

### 4.3.2. CI/CD Integration via GitHub Action

`action.yml` and `examples/github/pymutroute.yml` provide drop-in Pull Request test automation for GitHub repositories:

- **Inputs & Secrets:** Accepts `project-dir`, `source-pkg`, `config`, `routing-mode` (`cascaded`), `max-budget-usd` (1.0), `python-version` (3.12), `post-pr-comment`, and `github-token`, injecting `PMR_SLM_*` and `PMR_LLM_*` safely from GitHub Secrets and repository variables.
- **Four-Step Execution:** (1) provisions Python (`actions/setup-python@v5`), (2) installs `pymutroute` from `github.action_path`, (3) executes `pymutroute run` and exports `report.md` and `report.html` alongside five `GITHUB_OUTPUT` variables, and (4) upserts the PR comment via `actions/github-script@v7` while archiving test suites and reports via `actions/upload-artifact@v4`.

### 4.3.3. Interactive Web Dashboard (Streamlit)

The Web Dashboard enforces a strict split between headless analytics (`src/pymutroute/dashboard/data.py`, 255 statements, **97% test coverage** and `mypy --strict` clean) and Streamlit rendering (`app.py`, 143 statements). It provides **four interactive tabs**:

1. **Tab~1 — Overview & KPIs:** Displays pass rate, line and branch coverage, mutation score, filtered equivalents, SLM self-resolution share, actual API spend, and cost savings versus `Pure-LLM`.
2. **Tab~2 — Cost & Routing Analysis:** Visualizes per-tier call and token shares, spend relative to hypothetical `Pure-LLM`, and chronological escalation trigger logs.
3. **Tab~3 — Per-Symbol & Test Browser:** Offers an interactive table backed by `per_symbol.csv` (*All / Passed / Failed / Escalated*) with syntax-highlighted `test_*.py` inspection and one-click download.
4. **Tab~4 — Call-Graph Explorer:** Renders cross-file Mermaid `flowchart LR` graphs and dependency edge tables generated directly from `RepoSymbolIndex`.

---

## 4.4. Distribution Packaging and Smoke Verification

Running `python -m build` (`hatchling==1.33.0`) produces clean standard Python wheel and source distributions: `dist/pymutroute-0.1.0-py3-none-any.whl` (81,114 bytes) and `dist/pymutroute-0.1.0.tar.gz` (241,452 bytes). Installing the built wheel into an isolated empty virtual environment (`/tmp/pmr-wheel-check`) passed two end-to-end smoke checks without external dependencies:

1. `pymutroute --help` exited with status 0, registering `init`, `run`, `report`, and `estimate-cost`.
2. `pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc` exited with status 0, indexing **3 modules** and **6 symbols** at **174.3 mean tokens/context** after C1 slicing (18,438 estimated tokens across 3 rounds), projecting **\$0.0000** for *Pure-SLM*, **\$0.0318** for *Cascaded* (25% escalation, 75.0% cost savings), and **\$0.1271** for *Pure-LLM*.

---

## 4.5. Software Quality Assurance and Per-Module Coverage

All engineering verification gates run automatically at **\$0.00 API cost** via `make verify`, relying on `FakeModelClient` and deterministic local fixtures (canonical baseline archived in `docs/testing_report.md`).

### 4.5.1. Automated Verification Gates (`make verify`)

Table~4.1 summarizes the automated repository verification gates passed at initial release `v0.1.0` and continuously maintained across the final `v0.2.0` codebase (**38 strictly typed modules**, **278 passing offline `pytest` tests** with 1 deselected live test, and **58/58 verified SHA-256 artifacts** in `results/MANIFEST.sha256`).

**Table 4.1:** Automated repository quality assurance gates (`make verify`).

| Verification Gate | Command Executed | Outcome | Measured Details |
| :--- | :--- | :---: | :--- |
| **Repository Integrity** | `python scripts/verify_repo.py` | **PASS** | `ALL CHECKS PASSED` (package layout, skills, agent registry, lockfiles). |
| **Lint & Code Style** | `python -m ruff check .` | **PASS** | `All checks passed!` (0 warnings/errors across `src/`, `tests/`, `scripts/`). |
| **Strict Static Typing** | `python -m mypy` (`strict = true`) | **PASS** | `Success: no issues found` (34 release modules; 0 errors across all 38 final modules). |
| **Automated Test Suite** | `python -m pytest` | **PASS** | 162 passed, 1 skipped, 1 deselected at `v0.1.0` (60.02 s); **278 passed** (1 deselected) in `v0.2.0`. |
| **Statement Coverage** | `python -m pytest --cov=pymutroute` | **PASS** | **87%** overall (3,200 stmts, 416 missed); **90.6%** (2,769/3,057) across core logic. |
| **Replication & Wheel** | `build_replication_manifest.py --verify` & `build` | **PASS** | **58/58** verified `MANIFEST.sha256` artifacts; clean `.whl` (81,114 B) & `.tar.gz` (241,452 B). |

*Excluded Tests Note:* Under offline CI (`pytest`), one skipped test in `tests/test_mutation.py` requires a host `mutmut` binary (preinstalled inside benchmark Docker containers), and one deselected test (`@pytest.mark.live`) prevents accidental paid API calls during CI execution.

### 4.5.2. Per-Module Unit Coverage Breakdown (`pytest-cov`)

Table~4.2 details statement coverage across every module group in the `pymutroute v0.1.0` release audit (`src/pymutroute/`), exceeding `NFR-05`'s 70% threshold across every scientific and infrastructure component.

**Table 4.2:** Per-module unit test statement coverage of `pymutroute` v0.1.0.

| Module Group (`src/pymutroute/`) | Statements (`Stmts`) | Missed (`Miss`) | Coverage (`Cover`) | Architectural Role |
| :--- | ---: | ---: | ---: | :--- |
| `__init__.py`, `types.py` | 112 | 0 | **100%** | Package entrypoint & immutable schemas |
| `config.py`, `logging_utils.py` | 160 | 2 | **99%** | Pydantic v2 validation & SHA-256 JSONL logs |
| `pipeline.py` | 178 | 19 | **89%** | End-to-end orchestration & CSV/JSON metrics |
| `slicer/` (`__init__`, `base`, `ast_slicer`) | 524 | 67 | **87%** | **C1** — Cross-file AST & call-graph slicing |
| `models/` (`base`, `pricing`, `fake`, `openai_compat`) | 224 | 43 | **81%** | OpenAI HTTP client, pricing (100%), Fake (90%) |
| `router/` (`__init__`, `base`, `policies`) | 88 | 1 | **99%** | **C3** — Cascaded routing policies (98%) |
| `runner/` (`__init__`, `base`, `pytest_runner`) | 160 | 15 | **91%** | Isolated `pytest` + `coverage.py` sandbox (90%) |
| `mutation/` (`engine`, `stage1_rules`, `stage2_slm`) | 645 | 90 | **86%** | **C2** — `MutmutEngine` (84%), S1 (82%), S2 (97%) |
| `agent/` (`code_extract`, `prompts`, `loop`) | 306 | 20 | **93%** | Two-phase `TestGenAgent` (95%) & prompts (95%) |
| `cli/` (`__init__`, `app`, `report_html`) | 403 | 23 | **94%** | Typer CLI (94%) & HTML/MD reporter (94%) |
| `dashboard/data.py` & `dashboard/__init__.py` | 257 | 8 | **97%** | Dashboard analytics & Mermaid edge extraction |
| `dashboard/app.py` | 143 | 128 | **10%** | Streamlit UI view bindings (UI runtime layer) |
| **TOTAL (34 core modules)** | **3,200** | **416** | **87%** | **90.6%** (2,769 / 3,057) excluding Streamlit UI |

---

## 4.6. Summary

Chapter~4 documented PyMutRoute's implementation, clean wheel packaging, three operational SE interfaces, and offline QA baseline (`v0.1.0`: 162 passing core tests and 90.6% core coverage). Extending this foundation cleanly, **PyMutRoute `v0.2.0`** encompasses **38 strictly typed modules** under `src/pymutroute/` (`mypy --strict` clean, `ruff` clean), integrates per-phase `TimingBreakdown` telemetry (`cpu_sum_elapsed_s`, `network_retries`, `timing_contaminated`), `PMR_PREDICTIVE_MODEL_PATH` overrides, C2~v2 counterfactual and live auditing scripts (`audit_c2_v2.py`, `label_mutants.py --include-context`), reproducible Colab L4 notebooks (`colab_v2_runner.ipynb`, `colab_v2_ablation_runner.ipynb`), and **278 passing offline `pytest` tests** (1 deselected live test) alongside **58/58 verified v1.0 SHA-256 artifacts** in `results/MANIFEST.sha256`. This verified software artifact underpins both the v1.0 and v2.0 empirical evaluations reported in Chapter~5.
