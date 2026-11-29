<div align="center">

# PyMutRoute

**Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM–LLM Routing**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.1.0-blue.svg)](CHANGELOG.md)
[![Code Style: Ruff](https://img.shields.io/badge/linter-ruff-D7FF64?logo=ruff&logoColor=black)](pyproject.toml)
[![Type Checked: mypy strict](https://img.shields.io/badge/typing-mypy%20strict-2A6DB2)](pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-187%20passing-brightgreen)](docs/testing_report.md)

[Architecture](#architecture) · [Key Results](#empirical-highlights) · [Quickstart](#quickstart) · [CLI & Dashboard](#interfaces--tooling) · [Reproducibility](#reproducibility--ablation-protocol) · [Citation](#citation)

</div>

---

## Overview

Large Language Models (LLMs) have substantially advanced automated unit test generation, yet deploying them on **real-world, multi-file Python repositories** remains hindered by three tightly coupled bottlenecks:

1. **Cross-file context & import fragility:** Naive file-level prompting either omits callee definitions/re-exports (causing `ImportError` and broken mocks) or overflows the effective context window of small models.
2. **The coverage–mutation gap & equivalent mutant waste:** Coverage-only generators (e.g., CoverUp) frequently reach >90% line coverage while leaving dozens of surviving mutants; conversely, naive mutation-guided loops repeatedly waste LLM calls trying to kill unkillable *equivalent mutants*.
3. **Prohibitive frontier API cost:** Running iterative repair and mutation-killing loops exclusively on frontier LLMs is costly for continuous integration (CI/CD) and academic/enterprise budgets.

**PyMutRoute** addresses all three challenges through a **tightly coupled neuro-symbolic architecture** combining three contributions:

- **C1 — Token-Budgeted Cross-File AST & Call-Graph Slicing (`slicer/`):** Resolves relative imports, package `__init__.py` re-exports, and 1–2 hop cross-file callees to build compact, import-resolved prompts—reducing static prompt tokens by **70.2%** across 20 `MultiFileTest` projects—while computing a structural `cross_file_complexity` score for routing.
- **C2 — Python-Specific Two-Stage Equivalent Mutant Filter (`mutation/`):** Distinct from `mutmut`'s infrastructure-level `mutate_only_covered_lines`, C2 pairs **Stage 1** (5 conservative, type-preserving Python AST rules replacing bytecode-based TCE) with **Stage 2** (a precision-first local SLM classifier) to short-circuit unkillable mutants before they trigger costly LLM calls.
- **C3 — Training-Free Execution-Guided Cascaded Routing (`router/`):** Executes a local/low-cost **Tier 1 SLM** (`Qwen2.5-Coder-7B-Instruct`) by default and escalates to a **Tier 2 Frontier LLM** (`DeepSeek` / `GPT-4o`) only upon deterministic `pytest`/`mutmut`/AST signals—consecutive test failures ($k$), stubborn surviving mutants ($m$), or cross-file complexity ($T$)—protected by a hard-stop **Budget Guard**.

> **Why tight coupling matters:** **C1** compresses multi-file context so a 7B SLM can solve easy/moderate tasks at Tier 1 and classify mutants accurately in **C2**; **C2** prevents unkillable equivalent mutants from exceeding $m$ rounds and triggering false escalations that would otherwise collapse the cost savings of **C3**.

---

## Architecture

```mermaid
flowchart TD
    Repo["Multi-File Python Repository"] --> Slicer["C1: AST & Call-Graph Slicer\n(Relative Imports · Re-exports · Token Budget)"]
    Slicer --> Context["Minimal CodeContext +\nCross-File Complexity Score (T)"]

    Context --> Router{"C3: Execution-Guided\nCascaded Router (k, m, T)\n+ Hard-Stop Budget Guard"}
    Router -->|"Default / Easy Task"| SLM["Tier 1: Local SLM\n(Qwen2.5-Coder-7B-Instruct)"]
    Router -->|"Escalation Trigger:\nFail >= k | Mutant >= m | Complexity >= T"| LLM["Tier 2: Frontier LLM API\n(DeepSeek / GPT-4o)"]

    SLM --> Suite["Candidate pytest Suite"]
    LLM --> Suite

    Suite --> Sandbox["Isolated Sandbox Runner\n(pytest + coverage.py · Secret-Stripped Env · Process-Group Timeout)"]
    Sandbox -->|"Syntax / Import / Assertion / Runtime Error"| Router
    Sandbox -->|"Pass & Coverage Report"| CovGate{"Target Coverage\nReached?"}
    CovGate -->|"Uncovered Lines / Branches"| Router

    CovGate -->|"Yes (Phase B)"| Mut["Target-Scoped Mutation Engine\n(mutmut 3.8+ · only_mutate & covered_only)"]
    Mut --> EqFilter["C2: Two-Stage Equivalent Mutant Filter\n(Stage 1: 5 Python AST Rules -> Stage 2: Conservative SLM)"]
    EqFilter -->|"Actionable Surviving Mutants"| Router
    EqFilter -->|"All Killed / Budget Met"| Out["Verified Test Suite +\nCLI · GitHub Action · Streamlit Dashboard · JSONL Logs"]
```

Design decisions for each core subsystem are documented as Architecture Decision Records: [ADR-0001](docs/decisions/0001-project-agents-and-skills.md) · [ADR-0002 (Core Schema)](docs/decisions/0002-core-data-schema.md) · [ADR-0003 (C1 Slicing)](docs/decisions/0003-context-slicing-strategy.md) · [ADR-0004 (C2 AST Rules)](docs/decisions/0004-equivalent-mutant-stage1-rules.md) · [ADR-0005 (C3 Routing Triggers)](docs/decisions/0005-cascaded-routing-triggers.md).

---

## Empirical Highlights

All numbers below are measured from logged, reproducible runs in isolated Docker sandboxes (`pymutroute-bench:py311`, `--network=none`) using `Qwen2.5-Coder-7B-Instruct` (Tier 1, T4 GPU) and `deepseek-v4-pro` (Tier 2). Full logs are maintained in [`docs/experiment_log.md`](docs/experiment_log.md).

### 1. Multi-File Benchmark (`MultiFileTest` — 6 Diverse Project Families, Seed 42)
Evaluated uniformly on `slugify`, `blackjack`, `fuzzywuzzy`, `keras_preprocessing`, `stock2`, and `svm` (macro average across 6 projects):

| Method | Pass Rate | Line Cov | Branch Cov | Mutation Score (All) | Eq. Filtered (C2) | SLM / LLM Calls | Total Cost (USD) | Cost vs. `llm_only` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Pynguin 0.48.0` | 40.90% | 70.89% | 57.68% | 15.18% | 0 | 0 / 0 | \$0.0000 | — |
| `PyMutRoute (slm_only)` | 83.33% | 30.21% | 15.16% | 13.67% | 2 | 562 / 0 | \$0.0000 | — |
| `CoverUp 0.6.3` | 99.84% | 90.47% | 85.34% | **79.27%** | 0 | 0 / 289 | \$0.1501 | — |
| **`PyMutRoute (full)`** | **99.85%** | **93.64%** | **89.48%** | 77.47% | **22** *(6/6 projects)* | **522 / 236** | **\$0.2843** | **−29.78%** |
| `PyMutRoute (llm_only)` | 100.00% | 98.28% | 96.48% | 75.72%\* | 23 | 119 / 222 | \$0.4048 | Baseline |

- **Multi-file OOP & scientific strength:** On `blackjack` (multi-file OOP), `PyMutRoute (full)` achieves **90.76% MS All** (+17.66 pp over CoverUp) and **96.97% Branch Cov** (+33.33 pp). On `svm` (NumPy multi-file), it outperforms CoverUp across Line (+15.44 pp), Branch (+18.18 pp), and MS All (+2.96 pp) while being **36.1% cheaper** (\$0.0134 vs. \$0.0209).
- **SLM offloading:** **68.9%** of all model calls (522/758) are served by the local Tier 1 SLM; C1 static slicing reduces total prompt tokens across all 20 `MultiFileTest` projects (997 symbols) by **70.2%**.

### 2. Real-Bug Detection (`BugsInPy` — 26 Verified Real Bugs across 6 Projects)
Regression testing protocol (`PASS` on `fixed/` → `FAIL` on `buggy/`), evaluated in each bug's pinned `uv` environment:

| Project | Bugs | `PyMutRoute (full)` | `CoverUp 0.6.3` | `PyMutRoute` Cost | `CoverUp` Cost |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `PySnooper` | 1 | **1 / 1** (100.0%) | 1 / 1 (100.0%) | \$0.0261 | \$0.0235 |
| `tqdm` *(incl. multi-file `#2`)* | 6 | **4 / 6** (66.7%) | 1 / 6 (16.7%) | \$0.1028 | \$0.0531 |
| `youtube-dl` | 6 | **2 / 6** (33.3%) | 0 / 6 (0.0%) | \$0.0126 | \$0.0057 |
| `thefuck` | 4 | **2 / 4** (50.0%) | 0 / 4 (0.0%) | \$0.0035 | \$0.0275 |
| `httpie` | 3 | **2 / 3** (66.7%) | 0 / 3 (0.0%) | \$0.0132 | \$0.0215 |
| `black` | 6 | **4 / 6** (66.7%) | 0 / 6 (0.0%) | \$0.0869 | \$0.0103 |
| **Total** | **26** | **15 / 26 (57.7%)** | **2 / 26 (7.7%)** | **\$0.2451** | **\$0.1417** |

- **7.5× more real bugs caught (+50.0 pp)** than CoverUp at **\$0.0163 per bug detected**, including the multi-file bug `tqdm#2` and **2 real bugs (`tqdm#1`, `youtube-dl#43`) detected purely by SLM-only at \$0.0000**.

---

## Installation

Requires **Python ≥ 3.11**.

```bash
git clone https://github.com/peaceful-fptu-k16/PyMutRoute.git
cd PyMutRoute

# Base package + CLI
pip install -e .

# With interactive Streamlit dashboard
pip install -e ".[dashboard]"

# Full development environment (pytest, pytest-cov, ruff, mypy, build)
make install
```

### Model Configuration (`.env`)

PyMutRoute uses a unified HTTP client supporting both **OpenAI-compatible** (`/v1/chat/completions` — Ollama, vLLM, OpenRouter, OpenAI, DeepSeek) and **Anthropic-compatible** (`/v1/messages`) endpoints. Copy `.env.example` to `.env` (never committed):

```bash
cp .env.example .env
```

```env
# Tier 1 — Local/Colab SLM (e.g., Ollama on GPU T4 via scripts/colab_slm_server.ipynb)
PMR_SLM_BASE_URL=http://localhost:11434/v1
PMR_SLM_MODEL=qwen2.5-coder:7b-instruct
PMR_SLM_API_KEY=ollama

# Tier 2 — Frontier LLM API
PMR_LLM_BASE_URL=https://api.openai.com/v1
PMR_LLM_MODEL=gpt-4o
PMR_LLM_API_KEY=sk-...
```

Verify both tiers before running:

```bash
set -a && source .env && set +a && make check-models
```

---

## Quickstart

```bash
# 1. Create a starter configuration file
pymutroute init pymutroute.yaml

# 2. Estimate token usage & USD cost across routing strategies (free, offline)
pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc --avg-rounds 3

# 3. Run the full C1 + C2 + C3 cascaded pipeline with a hard budget cap
pymutroute run tests/fixtures/sample_projects/mini_calc \
  --pkg mini_calc \
  --mode cascaded \
  --max-budget 0.25 \
  --output results/demo-mini-calc

# 4. Render self-contained HTML or Markdown PR reports from any run directory
pymutroute report results/demo-mini-calc --format html --out results/demo-mini-calc/report.html
pymutroute report results/demo-mini-calc --format markdown
```

---

## Interfaces & Tooling

PyMutRoute ships three production-ready interfaces designed for practical Software Engineering adoption:

### 1. Command-Line Interface (`pymutroute`)
Built with `typer` + `rich`: `init`, `estimate-cost`, `run` (with ablation flags `--mode`, `--no-slicing`, `--no-eq-filter`, `--max-budget`), and `report` (`text`, `json`, `html`, `markdown`).

### 2. GitHub Action (`action.yml`)
Drop [`examples/github/pymutroute.yml`](examples/github/pymutroute.yml) into `.github/workflows/` to automatically generate tests on Python Pull Requests, post/update a Markdown Coverage/Mutation/Cost summary comment, and upload generated test suites + HTML reports as artifacts:

```yaml
- uses: peaceful-fptu-k16/PyMutRoute@main
  with:
    project-dir: .
    source-pkg: my_package
    routing-mode: cascaded
    max-budget-usd: "0.50"
    post-pr-comment: "true"
    github-token: ${{ secrets.GITHUB_TOKEN }}
  env:
    PMR_SLM_BASE_URL: ${{ vars.PMR_SLM_BASE_URL }}
    PMR_SLM_MODEL: ${{ vars.PMR_SLM_MODEL }}
    PMR_LLM_BASE_URL: ${{ vars.PMR_LLM_BASE_URL }}
    PMR_LLM_MODEL: ${{ vars.PMR_LLM_MODEL }}
    PMR_LLM_API_KEY: ${{ secrets.PMR_LLM_API_KEY }}
```

### 3. Interactive Web Dashboard (`dashboard/`)
Launch the 4-tab Streamlit dashboard (*Overview & KPIs*, *Cost & Routing Analysis vs. Pure-LLM*, *Per-Symbol & Test Browser* with download buttons, and *Call-Graph Explorer*):

```bash
streamlit run src/pymutroute/dashboard/app.py
```

---

## Reproducibility & Ablation Protocol

Every run persists `config.yaml` (API keys masked as `"***"`), `metrics.json`, `per_symbol.csv`, `llm_calls.jsonl` (every prompt, response, token count, latency, and USD cost), and `generated_tests/` under `results/<run_id>/`.

- **6 Ready-to-Run Ablation Configs (`experiments/configs/`):** `full.yaml`, `wo_c1.yaml`, `wo_c2_s1.yaml`, `wo_c2_s2.yaml`, `slm_only.yaml`, `llm_only.yaml`.
- **Docker Evaluation Sandbox:** [`experiments/docker/Dockerfile`](experiments/docker/Dockerfile) (`python:3.11-slim-bookworm` + `pytest-cov==7.1.0` + `mutmut==3.8.1` + `pynguin==0.48.0` + `coverup==0.6.3`), executed with `--network=none`.
- **Resumable Experiment Runners & Statistical Toolkit:**
  - [`experiments/scripts/run_p4_1.py`](experiments/scripts/run_p4_1.py) (MultiFileTest RQ1–RQ2), [`experiments/scripts/run_p4_2.py`](experiments/scripts/run_p4_2.py) (26 verified BugsInPy real bugs)
  - [`experiments/analysis/stats.py`](experiments/analysis/stats.py) (Wilcoxon signed-rank, Vargha–Delaney $\hat{A}_{12}$, Precision/Recall/F1, Cohen's $\kappa$), [`pareto.py`](experiments/analysis/pareto.py), [`make_tables.py`](experiments/analysis/make_tables.py), and [`experiments/labels/label_mutants.py`](experiments/labels/label_mutants.py).
- **Quality & Integrity Gate:** Run `make verify` to execute repository integrity checks, `ruff check`, `mypy --strict` (34 source files), and the full offline test suite (**187 passing tests**, 87% overall / 90.6% core coverage).

---

## Repository Structure

```text
pymutroute/
├── src/pymutroute/
│   ├── slicer/          # C1: AST symbol index, cross-file call-graph slicer & whole-file baseline
│   ├── mutation/        # C2: Target-scoped mutmut engine, Stage-1 AST rules & Stage-2 SLM filter
│   ├── router/          # C3: Pure execution-guided CascadedPolicy (k, m, T) & Budget Guard
│   ├── models/          # Unified OpenAI/Anthropic HTTP client, FakeModelClient & token pricing
│   ├── runner/          # Secret-stripped subprocess pytest + coverage.py sandbox
│   ├── agent/           # Two-phase test synthesis, repair, coverage & mutant-killing loop
│   ├── cli/             # Typer + Rich CLI & self-contained HTML/Markdown report renderers
│   ├── dashboard/       # 4-tab Streamlit analytics dashboard + pure data layer
│   └── pipeline.py      # End-to-end orchestrator with JSONL reproducibility logging
├── experiments/         # Dockerfiles, benchmark locks, baselines, ablation configs & stats toolkit
├── docs/                # Proposal, ROADMAP, SOTA survey (34 papers), ADRs, UML design & reports
├── paper/               # IEEE LaTeX manuscript (main.tex, sections/, refs.bib)
├── thesis/              # Master's thesis chapters (Vietnamese, Chapters 1–4 drafted)
├── tests/               # 187 unit & E2E ablation tests + multi-file sample fixtures
├── action.yml           # Composite GitHub Action
└── Makefile             # Standard dev & verification targets (make verify)
```

---

## Citation

If you use **PyMutRoute** in your research or software engineering workflow, please cite:

```bibtex
@misc{pymutroute2026,
  title  = {PyMutRoute: Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM--LLM Routing},
  author = {PyMutRoute Authors},
  year   = {2026},
  url    = {https://github.com/peaceful-fptu-k16/PyMutRoute}
}
```

---

## License

Released under the [MIT License](LICENSE).
