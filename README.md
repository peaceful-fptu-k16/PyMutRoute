# PyMutRoute

**Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM–LLM Routing**

> *Đề án Thạc sĩ Kỹ thuật Phần mềm:* Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến.

PyMutRoute is an automated unit test generation engine, CLI, GitHub Action, and interactive dashboard for multi-file Python repositories. It combines static cross-file context slicing, two-stage equivalent mutant filtering, and execution-guided cascaded SLM → LLM routing to achieve high coverage and mutation scores at a fraction of Pure-LLM API cost.

---

## Core Contributions (C1–C3)

| ID | Contribution | Module | Purpose |
| :--- | :--- | :--- | :--- |
| **C1** | **Cross-File AST & Call-Graph Context Slicing** | `pymutroute.slicer` | Indexes repository symbols (`RepoSymbolIndex`) and extracts minimal token-budgeted context (target symbol + multi-hop callees + relevant imports + cross-file complexity score) instead of dumping whole files. |
| **C2** | **Two-Stage Equivalent Mutant Filter** | `pymutroute.mutation` | Restricts mutation testing to covered lines, then filters likely equivalent mutants before spending repair tokens: **Stage 1** deterministic AST rules (`ast`-based equivalence heuristics) + **Stage 2** low-cost SLM classifier with confidence threshold. |
| **C3** | **Execution-Guided Cascaded SLM → LLM Routing** | `pymutroute.router`, `pymutroute.models` | Routes tasks to a fast/low-cost Tier 1 SLM first (e.g., `Qwen2.5-Coder-7B-Instruct` via OpenAI-compatible endpoint) and escalates to a Tier 2 frontier LLM (e.g., `GPT-4o`) only when execution failures exceed `k` rounds, surviving mutants exceed `m` rounds, or cross-file complexity exceeds `T`, subject to a global USD budget cap. |

Every contribution is toggleable via YAML configuration or CLI flags (`--mode`, `--no-slicing`, `--no-eq-filter`) for clean ablation studies.

---

## Installation

Requires **Python ≥ 3.11**.

```bash
# Core package (engine + CLI)
pip install -e .

# With interactive Streamlit dashboard
pip install -e ".[dashboard]"

# With development, linting, typing, testing, and wheel build tools
pip install -e ".[dev]"
```

Or using the provided `Makefile`:

```bash
make install
```

### Model Endpoint Configuration

PyMutRoute never hardcodes API keys or model providers. Configure OpenAI-compatible endpoints via `pymutroute.yaml` and override secrets through `PMR_*` environment variables (see `.env.example`):

```bash
export PMR_SLM_BASE_URL="http://localhost:11434/v1"
export PMR_SLM_MODEL="qwen2.5-coder:7b-instruct"
export PMR_SLM_API_KEY="ollama"

export PMR_LLM_BASE_URL="https://api.openai.com/v1"
export PMR_LLM_MODEL="gpt-4o"
export PMR_LLM_API_KEY="sk-..."
```

---

## CLI Quickstart

PyMutRoute installs the `pymutroute` CLI with four primary commands:

### 1. Initialize Configuration

```bash
pymutroute init pymutroute.yaml
```

### 2. Estimate Token Usage & Cost Before Running

Scan a Python repository with `RepoSymbolIndex` + C1 slicer and compare projected Pure-SLM, Cascaded, and Pure-LLM costs:

```bash
pymutroute estimate-cost tests/fixtures/sample_projects/mini_calc
```

### 3. Run End-to-End Test Generation

```bash
pymutroute run ./my_project \
  --pkg my_package \
  --config pymutroute.yaml \
  --mode cascaded \
  --max-budget 1.0 \
  --output results/demo_run
```

Ablation flags: `--mode slm_only`, `--mode llm_only`, `--no-slicing`, `--no-eq-filter`.

Each run writes reproducible artifacts under `<output_dir>/`:
- `config.yaml` (sanitized configuration with API keys masked)
- `generated_tests/` (generated `pytest` test modules)
- `llm_calls.jsonl` (append-only log of every SLM/LLM call, tokens, cost, latency, and prompt hash)
- `metrics.json` (run-level KPI summary and usage stats)
- `per_symbol.csv` (per-symbol pass status, line/branch coverage, mutants, escalations, and cost)

### 4. Render Reports (Text / JSON / HTML / Markdown)

```bash
pymutroute report results/demo_run --format text
pymutroute report results/demo_run --format html --out results/demo_run/report.html
pymutroute report results/demo_run --format markdown --out results/demo_run/report.md
pymutroute report results/demo_run --format json --out results/demo_run/report.json
```

---

## GitHub Action (CI/CD Integration)

PyMutRoute ships a composite GitHub Action (`action.yml`) and a ready-to-use workflow template (`examples/github/pymutroute.yml`) that:

1. Runs `pymutroute run` on Python pull requests with configurable routing mode and USD budget cap.
2. Posts or updates a Markdown summary comment on the PR (coverage, mutation score, equivalent mutants filtered, SLM/LLM calls, and total USD cost).
3. Uploads `generated_tests/`, `report.html`, `report.md`, `metrics.json`, and `per_symbol.csv` as workflow artifacts.

Example usage in `.github/workflows/pymutroute.yml`:

```yaml
- name: Run PyMutRoute
  uses: ./ # or <owner>/pymutroute@v0.1.0
  env:
    PMR_SLM_BASE_URL: ${{ vars.PMR_SLM_BASE_URL }}
    PMR_SLM_MODEL: ${{ vars.PMR_SLM_MODEL }}
    PMR_SLM_API_KEY: ${{ secrets.PMR_SLM_API_KEY }}
    PMR_LLM_BASE_URL: ${{ vars.PMR_LLM_BASE_URL }}
    PMR_LLM_MODEL: ${{ vars.PMR_LLM_MODEL }}
    PMR_LLM_API_KEY: ${{ secrets.PMR_LLM_API_KEY }}
  with:
    project-dir: "."
    source-pkg: "my_package"
    routing-mode: "cascaded"
    max-budget-usd: "1.0"
    post-pr-comment: "true"
    github-token: ${{ secrets.GITHUB_TOKEN }}
```

---

## Interactive Web Dashboard

Install the `dashboard` extra and launch the Streamlit dashboard to inspect completed runs under `results/`:

```bash
pip install -e ".[dashboard]"
streamlit run src/pymutroute/dashboard/app.py
```

The dashboard provides four tabs:
1. **Overview & KPIs:** Pass rate, line/branch coverage, mutation score, equivalent mutants filtered, SLM self-resolution rate, and actual cost vs. Pure-LLM savings.
2. **Cost & Routing Analysis:** SLM vs. LLM call distribution, tier cost/token breakdown, actual vs. hypothetical Pure-LLM cost chart, and escalation event log.
3. **Per-Symbol & Test Browser:** Filterable per-symbol table (All / Passed / Failed / Escalated) plus syntax-highlighted generated test viewer with one-click `.py` download.
4. **Call-Graph Explorer:** Interactive Mermaid `flowchart LR` visualization and edge table built from `RepoSymbolIndex` + C1 static call-graph analysis.

---

## Repository Structure

```text
pymutroute/
├── action.yml                    # Composite GitHub Action (P3.2)
├── CHANGELOG.md                  # Release changelog
├── Makefile                      # install / lint / type / test / verify targets
├── pyproject.toml                # Package metadata, hatchling build, ruff/mypy/pytest config
├── configs/default.yaml          # Default YAML configuration template
├── examples/github/pymutroute.yml# Sample PR workflow
├── src/pymutroute/
│   ├── slicer/                   # C1: RepoSymbolIndex, CallGraphSlicer, WholeFileSlicer
│   ├── models/                   # OpenAI-compatible client, pricing table, FakeModelClient
│   ├── router/                   # C3: Cascaded, SLM-only, LLM-only routing policies
│   ├── runner/                   # Subprocess pytest + coverage sandbox runner
│   ├── mutation/                 # C2: MutmutEngine, Stage 1 AST rules, Stage 2 SLM classifier
│   ├── agent/                    # Generate -> Execute -> Repair -> Kill-Mutants loop
│   ├── cli/                      # Typer + Rich CLI and HTML/Markdown report renderers
│   ├── dashboard/                # Streamlit dashboard + pure analytics module
│   ├── config.py                 # Pydantic v2 config schema + PMR_* env overrides
│   ├── logging_utils.py          # JSONL reproducibility call logger
│   ├── pipeline.py               # End-to-end pipeline orchestration
│   └── types.py                  # Core immutable dataclasses and enums
├── tests/                        # Unit, integration, CLI, action, and dashboard tests
├── docs/                         # Proposal, ROADMAP, ADRs, UML design, testing report
├── experiments/                  # Benchmark and evaluation scripts (RQ1–RQ4)
└── results/                      # Timestamped run artifacts (git-ignored raw runs)
```

---

## Verification & Quality Checks

```bash
make verify                                          # Repo integrity + ruff + mypy --strict + pytest
.venv/bin/python -m pytest --cov=pymutroute          # Unit & integration tests with coverage
.venv/bin/python -m build                            # Build sdist and wheel in dist/
```

See [docs/testing_report.md](docs/testing_report.md) for the detailed verification and coverage report, [docs/design/](docs/design/) for software engineering design artifacts, and [docs/ROADMAP.md](docs/ROADMAP.md) for project progress.

---

## Citation

If you use PyMutRoute in academic work, please cite:

```bibtex
@software{pymutroute2026,
  title   = {PyMutRoute: Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM--LLM Routing},
  author  = {PyMutRoute Contributors},
  year    = {2026},
  version = {0.1.0},
  license = {MIT}
}
```
