# Reproducing PyMutRoute Experiments & Verification (`REPRODUCE.md`)

This guide provides step-by-step instructions to set up **PyMutRoute v0.2.0**, verify repository integrity and cryptographic result checksums, and reproduce offline analyses (**P4.3, P4.5, P4.7, P4.8, P4.9**) as well as live benchmark evaluations (**P4.1–P4.4**, **V2.4.2–V2.4.3**) without storing secrets in the repository.

### Quick Offline Reproduction (No Colab / Docker Required)

If using the archived experiment outputs included in `results/`, verify cryptographic checksums and regenerate all Holm–Bonferroni statistical tests, Pareto plots, and LaTeX/Markdown tables in one step:

```bash
make verify
make reproduce     # runs build_replication_manifest.py --verify + make tables
```

---

## 1. Prerequisites & Environment Setup

- **Host OS / Runtime:** Linux or Windows 11 with **Python 3.11+** and **Docker** (used for isolated benchmark execution with `--network=none`).
- **Tier 1 Local SLM Endpoint:** An OpenAI-compatible inference server (e.g., Ollama / vLLM serving `qwen2.5-coder:7b-instruct`).
- **Tier 2 Frontier LLM API:** An OpenAI-compatible API endpoint + API key (e.g., GPT-4o or DeepSeek) for Tier 2 escalation.

Create the virtual environment and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev,dashboard,mutation]"
```

Verify package health, skills/agent registries, linting (`ruff`), strict typing (`mypy`), and unit/integration tests (`pytest`):

```bash
python scripts/verify_repo.py
ruff check .
mypy
pytest -q
```

### Key `v0.2.0` CLI Flags

`pymutroute run` exposes the Roadmap v2.0 performance and routing flags:

- `--mode predictive --predictive-model <path.json> --predictive-threshold <0..1>`
- `--workers <N>` (file-grouped parallel execution with per-tier semaphores)
- `--batch-mutants <B>` (Phase B batch mutant killing; default `3`, `1` for v1 ablation)
- `--enable-smell-refactor` (optional post-pass SLM test-smell refactoring under `RegressionGate`)

---

## 2. Environment Configuration (`.env`)

Copy `.env.example` to `.env` (git-ignored) and populate your endpoints and API key (**never commit `.env` or echo keys into logs**):

```env
PMR_SLM_BASE_URL=http://localhost:11434/v1
PMR_SLM_MODEL=qwen2.5-coder:7b-instruct
PMR_SLM_API_KEY=ollama

PMR_LLM_BASE_URL=https://api.openai.com/v1
PMR_LLM_MODEL=gpt-4o
PMR_LLM_API_KEY=<YOUR_API_KEY_HERE>
```

Check live endpoint connectivity before running experiments:

```bash
python -m pymutroute.models.openai_compat
```

---

## 3. Building the Isolated Benchmark Container

Build the sandboxed Python 3.11 runner image (`pymutroute-runner:py311`) from the repository Docker setup so target projects, `pytest-cov`, `mutmut 3.8.1`, and `pynguin 0.48.0` run in reproducible isolation:

```bash
docker build -t pymutroute-runner:py311 -f experiments/docker/Dockerfile .
```

All benchmark commits and SHA checksums are pinned in `experiments/benchmarks.lock`.

---

## 4. Reproducing Phase 4 Experiments

### 4.1. P4.1 — MultiFileTest (ProjectTest) Main Benchmark (`20 projects × 5 methods × 3 seeds = 300 runs`)

Two-stage resumable execution: first run generation (`--gen-only`) inside the Docker runner container, then run isolated Docker evaluation (`--resume --jobs 4 --no-reuse-pilot`, without `--gen-only`) from the host:

```bash
# Stage A: Test generation inside runner container (writes checkpoint.jsonl + gen_metrics.json)
docker run --rm --env-file .env -v "$(pwd):/repo" -w /repo -e PYTHONPATH=/repo/src \
  pymutroute-runner:py311 \
  python -u /repo/experiments/scripts/run_p4_1.py \
  --methods pynguin coverup slm_only llm_only full \
  --seeds 42 1337 2026 \
  --resume --gen-only --jobs 2 --max-budget-per-project 0.25 --total-budget-cap 20.00

# Stage B: Isolated Docker evaluation + summary CSV aggregation from host
PYTHONPATH=src:. python -u experiments/scripts/run_p4_1.py \
  --methods pynguin coverup slm_only llm_only full \
  --seeds 42 1337 2026 \
  --resume --jobs 4 --no-reuse-pilot \
  --summary-csv results/summary/rq1.csv
```

After split batch runs finish, merge batch CSVs deterministically into `results/summary/rq1.csv` (`300` unique `(project, method, seed)` rows; total verified empirical spend across pilots + 300 MultiFileTest runs + 52 BugsInPy runs + live P4.4/P4.8/P4.9: `$14.9636 / $50.00`).

### 4.2. P4.2 — BugsInPy Real-World Fault Detection (`26 verified bugs`)

```bash
PYTHONPATH=src:. python experiments/scripts/run_p4_2.py \
  --methods full coverup --resume \
  --summary-csv results/summary/rq1_bugs.csv
```

### 4.3. P4.3 — Multi-Seed Aggregation, Family Bias Control, Statistical Tests & Pareto Plot

Aggregates `results/summary/rq1.csv` (across both all 20 projects and 7 independent project families), computes paired Wilcoxon signed-rank + Holm–Bonferroni `p_adj` + Vargha–Delaney $\hat{A}_{12}$ tests, generates `paper/figures/pareto.svg`, and updates LaTeX/Markdown tables:

```bash
PYTHONPATH=src:. python experiments/analysis/run_p4_3.py \
  --rq1-csv results/summary/rq1.csv \
  --summary-dir results/summary
```

Outputs: `results/summary/rq1_summary.csv`, `results/summary/rq2_cost.csv`, `results/summary/pareto_frontier.csv`, `results/summary/rq1_rq2_stats.csv`, `results/summary/rq1_bugs_summary.csv`, `paper/tables/`, `thesis/tables/`.

### 4.4. P4.4 — RQ3 Ablation & Hyperparameter Sensitivity (`72 cells`)

Verify the 72-cell matrix (`wo_c1`, `wo_c2_s1`, `wo_c2_s2`, `wo_c2` + grid $k \in \{1,2,3\}, m \in \{1,2\}, T \in \{3,5,8\}$ across 4 representative family projects) offline first:

```bash
PYTHONPATH=src:. python experiments/scripts/run_p4_4.py --dry-run
```

Then run live generation & evaluation with resume and budget guard:

```bash
docker run --rm --env-file .env -v "$(pwd):/repo" -w /repo -e PYTHONPATH=/repo/src \
  pymutroute-runner:py311 \
  python -u /repo/experiments/scripts/run_p4_4.py \
  --seeds 42 --total-budget-cap 5.00
```

Outputs: `results/summary/rq3_ablation.csv`, `results/summary/rq3_sensitivity.csv`, and `paper/figures/rq3_sensitivity_heatmap.svg`.

### 4.5. P4.5 — C2 Equivalent Mutant Ground-Truth Sampling & Evaluation

Draw a deterministic 180-mutant stratified sample across `eq_filter:*` logs and evaluate precision/recall/F1 (plus Cohen's $\kappa$ when both Rater-1 and Rater-2 CSVs are provided):

```bash
PYTHONPATH=src:. python experiments/labels/label_mutants.py sample \
  --results-dir results/p4_1/full/seed_42 --size 180 --seed 42 \
  --out experiments/labels/mutants_sample_180.csv

# Single-rater preliminary evaluation
PYTHONPATH=src:. python experiments/labels/label_mutants.py evaluate \
  experiments/labels/mutants_labeled_rater1.csv \
  --out-csv results/summary/c2_filter_prf_prelim.csv

# Inter-rater evaluation once Rater-2 completes a copy of experiments/labels/mutants_sample_180.csv
PYTHONPATH=src:. python experiments/labels/label_mutants.py evaluate \
  experiments/labels/mutants_labeled_rater1.csv \
  --secondary-csv experiments/labels/mutants_rater2.csv \
  --out-csv results/summary/c2_filter_prf.csv
```

### 4.6. P4.6 — RQ4 Failure & Robustness Report

Empirical breakdown of failure modes across all 300 MultiFileTest runs, 26 BugsInPy bugs, and 180 C2 manual labels is stored in `results/summary/rq4_failures.md`.

### 4.7. P4.8 & P4.9 — Offline Predictive Router & AST Test-Smell Audit (3-Seed Traces)

```bash
# P4.8: Train & 7-fold Leave-One-Family-Out CV XGBoost pre-router across 3 seeds (1,056 symbols)
PYTHONPATH=src:. python experiments/scripts/train_predictive_router.py \
  --seeds 42 1337 2026 \
  --target phase_a_fail --scale-pos-weight auto --calibrate \
  --pareto-out results/summary/trizone_pareto.csv \
  --out-model results/models/predictive_router.json \
  --out-csv results/summary/rq_predictive_router.csv \
  --features-out results/models/symbol_features.json

# P4.9: Audit AST test smells across all 300 generated test suites
PYTHONPATH=src:. python experiments/scripts/audit_smells.py \
  --seeds 42 1337 2026 \
  --out-csv results/summary/smells_all.csv \
  --summary-csv results/summary/smells_summary.csv

# Rebuild & verify cryptographic checksums
python scripts/build_replication_manifest.py --verify
```

---

## 5. Compiling Paper & Running Dashboard

```bash
# Compile IEEE paper (requires TeX Live / pdflatex + bibtex)
cd paper && pdflatex main && bibtex main && pdflatex main && pdflatex main

# Launch interactive Streamlit results explorer
streamlit run src/pymutroute/dashboard/app.py
```
