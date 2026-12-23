# Chapter 4: Implementation, Productization, and Verification

This chapter details the engineering realization of Chapter 2's architectural design and Chapter 3's algorithms into the installable software artifact **PyMutRoute `v0.1.0`**, covering package layout and core modules under `src/pymutroute/`, three user-facing Software Engineering interfaces (CLI, GitHub Action, Web Dashboard), clean-environment wheel distribution verification, and automated quality assurance and unit coverage audits.

---

## 4.1. Development Environment and Package Organization

PyMutRoute `v0.1.0` targets **Python 3.11+** (developed on Python 3.12) packaged under PEP 621 `pyproject.toml` with build backend `hatchling==1.33.0`. To guarantee lightweight CPU-only CI integration (`NFR-06`), the core runtime requires only **three minimal dependencies** (`pydantic`, `pyyaml`, `httpx`), isolating optional extras under `[dashboard]` (`streamlit`) and `[dev]` (`ruff`, `mypy`, `pytest`, `pytest-cov`, `build`).

At initial release `v0.1.0`, the core codebase comprised **34 Python modules (`3,200` executable statements)** aligned 1-to-1 with Chapter 2's four-layer design (subsequently extended cleanly to **38 modules** including `router/predictive.py` for P4.8 and `smells/` for P4.9):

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

The core modules adhere strictly to Architecture Decision Records `ADR-0002` through `ADR-0005`:

1. **Shared Kernel (`types.py`, `config.py`, `logging_utils.py` — 269 statements):** `types.py` defines all 12 immutable domain schemas (`Tier`, `ErrorKind`, `Message`, `Completion`, `Symbol`, `CodeContext`, `Mutant`, `FilterVerdict`, `FileCoverage`, `CoverageReport`, `RunResult`, `TaskState`). `config.py` validates YAML configurations via Pydantic v2 and applies `PMR_SLM_*` / `PMR_LLM_*` environment overrides so secrets are never committed. `logging_utils.py` appends every model call to `results/<run_id>/llm_calls.jsonl` with SHA-256 `prompt_hash`, token counts, USD spend, latency, and UTC timestamps.
2. **C1 Context Slicer (`slicer/` — 524 statements):** `RepoSymbolIndex` normalizes dotted package prefixes, climbs $\ell - 1$ directories for relative `ImportFrom` nodes, resolves multi-hop `__init__.py` re-exports while tracking `(module, attr)` pairs against cycles, packs caller neighborhoods within `max_context_tokens`, and computes `cross_file_complexity` before truncation (`WholeFileSlicer` supports *w/o C1* runs).
3. **Model Transport & C3 Routing (`models/`, `router/` — 312 statements):** `OpenAICompatClient` wraps `/v1/chat/completions` over `httpx` with exponential jittered backoff on HTTP 429 and Cloudflare 502/524/530 origin errors plus `MockTransport` hooks; `pricing.py` maintains exact per-model rates; `FakeModelClient` enables \$0.00 offline CI verification. `CascadedPolicy` implements Eq.~(3.4) and the Budget Guard cleanly.
4. **Sandboxed Test Runner (`runner/` — 160 statements):** `PytestSandboxRunner` sanitizes environment variables via `_sanitize_env()`, sets `start_new_session=True`, collects line/branch data via `coverage run --branch`, classifies `ErrorKind`, and kills hung process groups via `os.killpg(..., SIGKILL)`. Configuring `runner.python_executable` allows the Python~3.12 engine to test legacy Python~3.8–3.12 virtual environments cleanly.
5. **Mutation Engine & C2 Filter (`mutation/` — 645 statements):** Rather than fragile regex diff parsing, `MutmutEngine` bridges `mutmut 3.8.1` (`covered_only=True`), maps `mutmut show` offsets via AST function spans, and isolates `also_copy` + `conftest.py` path shims while restoring original `pyproject.toml` files. `AstEquivalenceFilter` applies Stage~1 AST normalization (\$0); `SlmEquivalenceFilter` enforces conservative JSON verdicts at `temperature = 0.0`.
6. **Agent Loop & Orchestrator (`agent/`, `pipeline.py` — 484 statements):** `TestGenAgent` executes Phase~A and Phase~B with anti-regression checks and atomic `checkpoint.jsonl` recovery; `run_pipeline()` wires factories via `_LoggingModelClientProxy` and emits redacted `config.yaml`, `generated_tests/`, `metrics.json`, and `per_symbol.csv`.

---

## 4.3. Productization Interfaces (`pymutroute v0.1.0`)

To fulfill the Software Engineering productization goal, PyMutRoute ships three cohesive user-facing interfaces atop `run_pipeline()`:

### 4.3.1. Command-Line Interface (`pymutroute` CLI)

Implemented in `src/pymutroute/cli/app.py` and `report_html.py` with `typer` + `rich` (403 statements), exposing four subcommands:
- `pymutroute init [path]`: Generates an annotated starter YAML configuration covering C1, C2, C3, and budget settings.
- `pymutroute estimate-cost <project_dir>`: Statically indexes symbols via C1 (\$0 API cost) and prints estimated symbol counts, average sliced tokens, total token volume, and projected USD costs across *Pure-SLM*, *Cascaded*, and *Pure-LLM* modes prior to spending.
- `pymutroute run <project_dir> --pkg <pkg> [--config] [--mode] [--max-budget] [--no-slicing] [--no-eq-filter] [--output]`: Executes the full pipeline with direct ablation flags and Rich KPI summaries.
- `pymutroute report <run_dir> --format {text|json|html|markdown} [--out]`: Renders self-contained HTML reports (zero external CDN dependencies) and PR-tagged Markdown reports (`<!-- pymutroute-pr-report -->`).

### 4.3.2. CI/CD Integration via Composite GitHub Action (`action.yml`)

`action.yml` and `examples/github/pymutroute.yml` provide drop-in Pull Request test automation:
- **Inputs & Secrets:** Accepts `project-dir`, `source-pkg`, `config`, `routing-mode` (`cascaded`), `max-budget-usd` (`1.0`), `python-version` (`3.12`), `post-pr-comment`, and `github-token`, reading `PMR_SLM_*` and `PMR_LLM_*` safely from GitHub Secrets/Vars.
- **Four-Step Execution:** (1) provisions Python (`actions/setup-python@v5`), (2) installs `pymutroute` from `github.action_path`, (3) executes `pymutroute run` and exports `report.md`/`report.html` alongside five `GITHUB_OUTPUT` variables, and (4) upserts the PR comment via `actions/github-script@v7` and uploads test/report artifacts via `actions/upload-artifact@v4`.

### 4.3.3. Interactive Web Dashboard (Streamlit)

The Dashboard enforces strict separation between data loading (`src/pymutroute/dashboard/data.py`, 255 statements, **97% test coverage** and `mypy --strict` clean) and Streamlit rendering (`app.py`, 143 statements), offering **four interactive tabs**:
1. **Tab 1 — Overview & KPIs:** Pass rate, line/branch coverage, mutation score, filtered equivalents, SLM self-resolution share, actual spend, and savings vs. `Pure-LLM`.
2. **Tab 2 — Cost & Routing Analysis:** Per-tier call/token breakdowns, spend vs. hypothetical `Pure-LLM`, and chronological escalation trigger logs.
3. **Tab 3 — Per-Symbol & Test Browser:** Interactive filter table from `per_symbol.csv` (*All / Passed / Failed / Escalated*) with syntax-highlighted `test_*.py` inspection and one-click download.
4. **Tab 4 — Call-Graph Explorer:** Renders cross-file Mermaid `flowchart LR` graphs and dependency edge tables built directly from `RepoSymbolIndex`.

---

## 4.4. Distribution Packaging and Clean-Environment Smoke Check

Building with `python -m build` (`hatchling==1.33.0`) produces clean standard Python distributions:
- `dist/pymutroute-0.1.0-py3-none-any.whl` (`81,114` bytes)
- `dist/pymutroute-0.1.0.tar.gz` (`241,452` bytes)

Installing the wheel inside an isolated empty virtualenv (`/tmp/pmr-wheel-check`) verified two end-to-end checks cleanly:
1. `pymutroute --help` exited `0`, exposing `init`, `run`, `report`, and `estimate-cost`.
2. `pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc` exited `0`, indexing **3 modules** and **6 symbols** with **174.3 mean tokens/context** after C1 slicing (`18,438` estimated tokens across 3 rounds), projecting **\$0.0000** for *Pure-SLM*, **\$0.0318** for *Cascaded* (25% escalation, 75.0% savings), and **\$0.1271** for *Pure-LLM*.

---

## 4.5. Software Quality Assurance and Per-Module Coverage

All engineering gates execute automatically at **\$0.00 API cost** via `make verify` using `FakeModelClient` and local fixtures (canonical baseline record in `docs/testing_report.md`).

### 4.5.1. Automated Verification Gates (`make verify`)

Table 4.1 summarizes the automated repository verification gates passed at release `v0.1.0` (and subsequently maintained across all 38 source modules and 200+ unit tests with SHA-256 manifest verification).

**Table 4.1:** Automated repository quality assurance gates (`make verify` / `v0.1.0` release audit).

| Verification Gate | Command Executed | Outcome | Measured Details |
| :--- | :--- | :---: | :--- |
| **Repository Integrity** | `python scripts/verify_repo.py` | **PASS** | `ALL CHECKS PASSED` (package layout, skills, agent registry, lockfiles). |
| **Lint & Code Style** | `python -m ruff check .` | **PASS** | `All checks passed!` (0 warnings/errors across `src/`, `tests/`, `scripts/`). |
| **Strict Static Typing** | `python -m mypy` (`strict = true`) | **PASS** | `Success: no issues found` (34 release modules; 0 errors across 38 final modules). |
| **Automated Test Suite** | `python -m pytest` | **PASS** | **162 passed**, 1 skipped, 1 deselected at release (`60.02s`); expanded cleanly across P4.8/P4.9. |
| **Statement Coverage** | `python -m pytest --cov=pymutroute` | **PASS** | **87%** overall (`3,200` stmts, `416` missed); **90.6%** (`2,769/3,057`) across core logic. |
| **Clean Wheel Packaging** | `python -m build` + clean venv | **PASS** | `.whl` (`81,114` B) & `.tar.gz` (`241,452` B) install and run cleanly on bare venv. |

*Excluded Tests Note:* During offline CI (`pytest`), (i) `1 skipped` in `tests/test_mutation.py` requires a host `mutmut` binary (present inside benchmark Docker containers), and (ii) `1 deselected` (`@pytest.mark.live`) prevents accidental live API billing during CI.

### 4.5.2. Per-Module Unit Coverage Breakdown (`pytest-cov`)

Table 4.2 breaks down statement coverage across every source module group of `pymutroute v0.1.0` (exceeding `NFR-05`'s 70% threshold across every scientific component).

**Table 4.2:** Per-module unit test statement coverage of `pymutroute v0.1.0` (`src/pymutroute/`).

| Module Group (`src/pymutroute/`) | Statements (`Stmts`) | Missed (`Miss`) | Coverage (`Cover`) | Architectural Role |
| :--- | ---: | ---: | ---: | :--- |
| `__init__.py`, `types.py` | 112 | 0 | **100%** | Package entrypoint & immutable schemas |
| `config.py`, `logging_utils.py` | 160 | 2 | **99%** | Pydantic v2 validation & SHA-256 JSONL logs |
| `pipeline.py` | 178 | 19 | **89%** | End-to-end orchestration & CSV/JSON metrics |
| `slicer/` (`__init__`, `base`, `ast_slicer`) | 524 | 67 | **87%** | **C1** — Cross-file AST & call-graph slicing |
| `models/` (`base`, `pricing`, `fake`, `openai_compat`) | 224 | 43 | **81%** | OpenAI HTTP client, pricing (`100%`), Fake (`90%`) |
| `router/` (`__init__`, `base`, `policies`) | 88 | 1 | **99%** | **C3** — Cascaded routing policies (`98%`) |
| `runner/` (`__init__`, `base`, `pytest_runner`) | 160 | 15 | **91%** | Isolated `pytest` + `coverage.py` sandbox (`90%`) |
| `mutation/` (`engine`, `stage1_rules`, `stage2_slm`) | 645 | 90 | **86%** | **C2** — `MutmutEngine` (`84%`), S1 (`82%`), S2 (`97%`) |
| `agent/` (`code_extract`, `prompts`, `loop`) | 306 | 20 | **93%** | Two-phase `TestGenAgent` (`95%`) & prompts (`95%`) |
| `cli/` (`__init__`, `app`, `report_html`) | 403 | 23 | **94%** | Typer CLI (`94%`) & HTML/MD reporter (`94%`) |
| `dashboard/data.py` & `dashboard/__init__.py` | 257 | 8 | **97%** | Dashboard analytics & Mermaid edge extraction |
| `dashboard/app.py` | 143 | 128 | **10%** | Streamlit UI view bindings (UI runtime layer) |
| **TOTAL (34 core modules)** | **3,200** | **416** | **87%** | **90.6%** (`2,769 / 3,057`) excluding Streamlit UI |

---

## 4.6. Summary

Chapter 4 documented the engineering implementation, clean wheel packaging, three operational SE interfaces, and offline QA baseline of **PyMutRoute `v0.1.0`** (`162` passing core tests, `90.6%` core coverage). Building cleanly on that foundation, **PyMutRoute `v0.2.0`** spans **38 strictly typed modules** under `src/pymutroute/` (`mypy --strict` clean, `ruff` clean), adds per-phase `TimingBreakdown` telemetry (`cpu_sum_elapsed_s`, `network_retries`, `timing_contaminated`), `PMR_PREDICTIVE_MODEL_PATH` override, C2 v2 counterfactual/live auditing (`audit_c2_v2.py`, `label_mutants.py --include-context`), reproducible Colab L4 notebooks (`colab_v2_runner.ipynb`, `colab_v2_ablation_runner.ipynb`), and **273 passing offline `pytest` tests** (`1` deselected live test) alongside `58/58` verified v1.0 SHA-256 artifacts in `results/MANIFEST.sha256`. This verified engineering artifact anchors both the v1.0 and v2.0 empirical evaluations in Chapter 5.
