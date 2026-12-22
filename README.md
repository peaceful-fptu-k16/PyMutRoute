<div align="center">

# PyMutRoute

**Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM–LLM Routing**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.2.0-blue.svg)](CHANGELOG.md)
[![Code Style: Ruff](https://img.shields.io/badge/linter-ruff-D7FF64?logo=ruff&logoColor=black)](pyproject.toml)
[![Type Checked: mypy strict](https://img.shields.io/badge/typing-mypy%20strict-2A6DB2)](pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-256%20passing-brightgreen)](docs/testing_report.md)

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

Design decisions for each core subsystem are documented as Architecture Decision Records: [ADR-0001](docs/decisions/0001-project-agents-and-skills.md) · [ADR-0002 (Core Schema)](docs/decisions/0002-core-data-schema.md) · [ADR-0003 (C1 Slicing)](docs/decisions/0003-context-slicing-strategy.md) · [ADR-0004 (C2 AST Rules)](docs/decisions/0004-equivalent-mutant-stage1-rules.md) · [ADR-0005 (C3 Routing Triggers)](docs/decisions/0005-cascaded-routing-triggers.md) · [ADR-0006 (MutationSession & Batch)](docs/decisions/0006-persistent-incremental-batch-mutation.md) · [ADR-0007 (Predictive Router v2)](docs/decisions/0007-cost-aware-predictive-router-v2.md) · [ADR-0008 (Parallelism & Early Stop)](docs/decisions/0008-parallel-execution-and-early-stopping.md).

---

## Empirical Highlights

All baseline numbers below are measured from logged, reproducible **`v0.1.0`** runs in isolated Docker sandboxes (`pymutroute-bench:py311`, `--network=none`) using `Qwen2.5-Coder-7B-Instruct` (Tier 1, T4 GPU) and `deepseek-v4-pro` (Tier 2). Total verified spend through `v0.1.0` (incl. live P4.4/P4.8/P4.9): **\$14.9636 / \$50.00**. Full logs are maintained in [`docs/experiment_log.md`](docs/experiment_log.md); Roadmap v2.0 upgrades (`v0.2.0`) are tracked in [`docs/ROADMAP_V2.md`](docs/ROADMAP_V2.md).

### 1. Multi-File Benchmark (`MultiFileTest` — 20 Projects × 5 Methods × 3 Seeds = 300 Runs)
Macro averages across all 20 repositories (`13,092` LOC) and 7 independent project families (`seeds = {42, 1337, 2026}`):

| Method | Scope | Pass Rate | Line Cov | Branch Cov | Mutation Score (All) | MS (Cov) | SLM / LLM (avg/seed) | Cost / Seed (USD) | vs. `llm_only` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Pynguin 0.48.0` | `all_20` | 46.11% ± 25.80% | 56.34% ± 29.88% | 41.82% ± 32.21% | 8.77% ± 13.47% | 18.70% | 0 / 0 | \$0.0000 | — |
| `PyMutRoute (slm_only)` | `all_20` | 73.33% ± 33.51% | 21.76% ± 12.92% | 9.16% ± 14.89% | 4.59% ± 3.90% | 45.71% | 1,615.7 / 0 | \$0.0000 | — |
| `CoverUp 0.6.3` | `all_20` | **98.02% ± 7.44%** | 86.11% ± 14.80% | 78.94% ± 20.73% | 57.61% ± 31.74% | 69.27% | 0 / 1,965.0 | \$0.9758 | — |
| **`PyMutRoute (full)`** | **`all_20`** | 96.57% ± 14.89% | 89.04% ± 16.48% | 82.27% ± 19.08% | **71.06% ± 20.35%** | **79.80%** | **1,732.3 / 887.7** | **\$1.3112** | **−25.02%** |
| `PyMutRoute (llm_only)` | `all_20` | 94.92% ± 16.29% | **91.27% ± 17.87%** | **86.90% ± 17.91%** | 68.82% ± 28.56% | 73.81% | 405.0 / 883.7 | \$1.7488 | Baseline |
| **`PyMutRoute (full)`** | **`family_7`** | **98.88% ± 2.85%** | 91.50% ± 7.54% | 85.51% ± 10.30% | **73.68% ± 11.74%** | **82.33%** | — | **\$0.0473/proj** | **−33.2%** |

- **Statistical honesty (Holm–Bonferroni `p_adj`):** On `all_20`, `full` reduces API cost vs. `llm_only` (`p_adj < 0.001`) and outperforms `pynguin`/`slm_only` on MS (`p_adj < 0.001`); `full` vs. `coverup` MS_all is `+13.45 pp` (`p_adj = 0.3073`) and `full` vs. `llm_only` Line/Branch deltas become non-significant after Holm–Bonferroni (`p_adj = 0.0579` / `0.0607`). On `family_7`, the exact Wilcoxon floor `p = 0.0156` adjusts to `p_adj = 0.0625`, motivating expansion to `n = 15` families in [`experiments/v2_benchmark_candidates.md`](experiments/v2_benchmark_candidates.md).
- **SLM offloading & C1 slicing:** **66.12%** of `full` calls are served by Tier 1 SLM; C1 static slicing reduces static prompt tokens across 20 projects (997 symbols) by **70.2%**.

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

- **7.5× more real bugs caught (+50.0 pp)** than CoverUp at **\$0.0163 per bug detected** (note: `CoverUp` hit container permission/timeout issues in v0.1.0; fair rerun protocol is staged for `V2.4.2`).

### 3. C2 Audit, Predictive Router (P4.8) & Test Smells (P4.9)
- **C2 Manual Audit (`180` stratified mutants):** `Accuracy = 91.11%`, `Recall = 77.78%`, `Precision = 33.33%`, `F1 = 46.67%`, Cohen's `κ = 0.2462` (`0.4773` on 158 decisive pairs); `v0.2.0` adds Rule 6 bytecode TCE, hard non-equivalent veto guards, and counterexample-first Stage-2 prompting (`confidence_threshold = 0.85`).
- **P4.8 Live Predictive Router (6 repos, 84 symbols):** `-76.2%` SLM calls and `-20.6%` wall-clock latency (`13,595 s → 10,799 s`), but `+46.62%` API cost (`\$0.2843 → \$0.4168`); `v0.2.0` introduces `phase_a_fail` target, Platt calibration, and Tri-Zone cost-aware routing (ADR-0007).
- **P4.9 AST Test Smells (300 suites + live refactor):** `full` averages `1.0252` smells/test vs. `1.4712` (`coverup`) and `1.5458` (`pynguin`); live local-SLM refactoring under `RegressionGate` accepted `9/31` files (`-7.89%` smells at `\$0` API).

### 4. What's New in `v0.2.0` (Engineering Upgrades, Pending Live Re-Benchmark `V2.4.2`)
- **Persistent/Incremental `MutationSession` & Batch Killing (`batch_size=3`)** eliminating redundant repo copies and `mutmut show` subprocesses.
- **Cost-Aware Tri-Zone Predictive Router v2** with `textwrap.dedent()`, zero disk I/O in `decide()`, and Platt scaling.
- **Adaptive Early Stopping**, **File-Grouped Parallelism** (`--workers`, per-tier semaphores), and thread-safe **`CachedEquivalenceFilter`**.
- **Holm–Bonferroni `p_adj`**, **`TimingBreakdown` telemetry**, clean `pure_llm.yaml`, **`LICENSE` + `.gitattributes` + verified `MANIFEST.sha256` (`58/58`)**.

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
Built with `typer` + `rich`: `init`, `estimate-cost`, `run` (with ablation & `v0.2.0` flags `--mode {cascaded,slm_only,llm_only,predictive}`, `--predictive-model`, `--predictive-threshold`, `--workers`, `--batch-mutants`, `--enable-smell-refactor`, `--no-slicing`, `--no-eq-filter`, `--max-budget`), and `report` (`text`, `json`, `html`, `markdown`).

### 2. GitHub Action (`action.yml`)
Drop [`examples/github/pymutroute.yml`](examples/github/pymutroute.yml) into `.github/workflows/` to automatically generate tests on Python Pull Requests, post/update a Markdown Coverage/Mutation/Cost summary comment, and upload generated test suites + HTML reports as artifacts:

```yaml
- uses: peaceful-fptu-k16/PyMutRoute@main
  with:
    project-dir: .
    source-pkg: my_package
    routing-mode: cascaded
    workers: "1"
    batch-mutants: "3"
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
Launch the 4-tab Streamlit dashboard (*Overview & KPIs* incl. `TimingBreakdown`, *Cost & Routing Analysis vs. Pure-LLM*, *Per-Symbol & Test Browser* with download buttons, and *Call-Graph Explorer*):

```bash
streamlit run src/pymutroute/dashboard/app.py
```

---

## Reproducibility & Ablation Protocol

Every run persists `config.yaml` (API keys masked as `"***"`), `metrics.json` (incl. `timing`), `per_symbol.csv`, `llm_calls.jsonl` (every prompt, response, token count, latency, and USD cost), and `generated_tests/` under `results/<run_id>/`.

- **14 Ready-to-Run Configs (`experiments/configs/`):** 8 baseline/v1 configs (`full`, `wo_c1`, `wo_c2_s1`, `wo_c2_s2`, `slm_only`, `llm_only`, `pure_llm`, `predictive`) + 6 unified `v0.2.0` configs (`v2_full`, `v2_ablation_no_persistent`, `v2_ablation_no_batch`, `v2_ablation_no_early_stop`, `v2_ablation_no_parallel`, `v2_predictive_trizone`).
- **Docker Evaluation Sandbox:** [`experiments/docker/Dockerfile`](experiments/docker/Dockerfile) (`python:3.11-slim-bookworm` + `pytest-cov==7.1.0` + `mutmut==3.8.1` + `pynguin==0.48.0` + `coverup==0.6.3`), executed with `--network=none`.
- **Resumable Experiment Runners & Statistical Toolkit:**
  - [`experiments/scripts/run_p4_1.py`](experiments/scripts/run_p4_1.py) (MultiFileTest RQ1–RQ2), [`experiments/scripts/run_p4_2.py`](experiments/scripts/run_p4_2.py) (26 verified BugsInPy real bugs), [`experiments/scripts/train_predictive_router.py`](experiments/scripts/train_predictive_router.py) (Platt calibration + Tri-Zone Pareto sweep)
  - [`experiments/analysis/stats.py`](experiments/analysis/stats.py) (Wilcoxon signed-rank, **Holm–Bonferroni `p_adj`**, Vargha–Delaney $\hat{A}_{12}$, Precision/Recall/F1, Cohen's $\kappa$), [`pareto.py`](experiments/analysis/pareto.py), [`make_tables.py`](experiments/analysis/make_tables.py), and [`experiments/labels/label_mutants.py`](experiments/labels/label_mutants.py).
- **Quality & Integrity Gate:** Run `make verify && make reproduce` to execute repository integrity checks, `ruff check`, `mypy --strict` (**38 source files**), the full offline test suite (**241 passing tests**), SHA-256 manifest verification (**58/58 artifacts**), and table/figure regeneration.

---

## Repository Structure

```text
pymutroute/
├── src/pymutroute/
│   ├── slicer/          # C1: AST symbol index, cross-file call-graph slicer & whole-file baseline
│   ├── mutation/        # C2: Persistent MutationSession, Stage-1 AST/TCE/veto & Stage-2 SLM/cache
│   ├── router/          # C3: CascadedPolicy (k, m, T) & Tri-Zone PredictiveRouterPolicy
│   ├── smells/          # P4.9: AST test-smell detector & RegressionGate SLM refactorer
│   ├── models/          # Unified OpenAI/Anthropic HTTP client, FakeModelClient & token pricing
│   ├── runner/          # Secret-stripped subprocess pytest + coverage.py sandbox
│   ├── agent/           # Two-phase loop, batch mutant killing & adaptive early stopping
│   ├── cli/             # Typer + Rich CLI & self-contained HTML/Markdown report renderers
│   ├── dashboard/       # 4-tab Streamlit analytics dashboard + pure data layer
│   └── pipeline.py      # File-grouped parallel orchestrator with TimingBreakdown logging
├── experiments/         # Dockerfiles, benchmark locks, v2 candidates, 14 configs & stats toolkit
├── docs/                # Proposal, ROADMAP v1/v2, SOTA survey, ADRs 0001–0008, UML & reports
├── paper/               # IEEE/ACM LaTeX manuscripts (main.tex, main_vi.tex, 5 venue packages)
├── thesis/              # Master's thesis (Chapters 1–6, VI & EN) + defense slides
├── tests/               # 241 unit & E2E tests + multi-file sample fixtures
├── action.yml           # Composite GitHub Action
└── Makefile             # Standard dev & reproduction targets (make verify, make reproduce)
```

---

## Citation

If you use **PyMutRoute** in your research or software engineering workflow, please cite:

```bibtex
@misc{pymutroute2026,
  title  = {PyMutRoute: Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM--LLM Routing},
  author = {Nguyen, Thanh Binh},
  year   = {2026},
  url    = {https://github.com/peaceful-fptu-k16/PyMutRoute}
}
```

---

## License

Released under the [MIT License](LICENSE).
