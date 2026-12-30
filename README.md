# PyMutRoute: Cost-Aware Multi-File Python Unit Test Generation via Execution-Guided Small-to-Large Language Model Routing

Anonymous replication package providing the source code, pinned benchmark definitions, archived empirical outputs, human equivalence annotations, SHA-256 integrity manifest, and verification scripts required to audit and reproduce all reported results.

---

## Quick Offline Verification (No GPU or API Keys Required)

```bash
make install      # Create .venv and install package + dev dependencies
make verify       # Run ruff lint, mypy --strict, offline pytest (285 tests), and SHA-256 check
make reproduce    # Run Steps 0-7 end-to-end and verify Tables 2 and 4-11
```

All generated reproduction outputs are written to `results/reproduced_tables/` (gitignored) so tracked archived CSVs remain untouched.

---

## Step-by-Step Verification and Reproduction Guide

| Step | Input Data | Script / Command | Generated Output | Paper Artifact |
| :--- | :--- | :--- | :--- | :--- |
| **Step 0** | `results/MANIFEST.sha256`, `tests/` | `python scripts/build_replication_manifest.py --verify && pytest -q` | SHA-256 verification report + offline test suite (includes `test_lofo_project_families_zero_leakage`) | Section 4.4 (Reproducibility & Zero-Leakage) |
| **Step 1** | `results/summary/rq1.csv`, `v2_rq1.csv`, `v3_coverup_mft_l4.csv`, `v3_coverup_mft_l4_timing.csv`, `v2_rq1_bugs.csv`, `v3_coverup_bugs.csv` | `python -m experiments.analysis.run_v3_analysis --summary-dir results/reproduced_tables/work_summary --tables-dir results/reproduced_tables` | `v3_rq1_summary.csv`, `v3_rq1_stats.csv`, `v3_rq1_bugs.csv`, `v3_rq1_bugs_summary.csv`, `v3_rq1_mft.tex`, `v3_rq1_bugs.tex` | **Tables 4, 5, 6** (RQ1 MultiFileTest 5 scopes, Wilcoxon/Holm–Bonferroni, BugsInPy 26 regressions) |
| **Step 2** | `results/summary/v2_timing_breakdown.csv`, `v2_rq1_summary.csv`, `v2_rq1.csv`, `src/pymutroute/models/pricing.py` | `python -m experiments.analysis.analyze_tco --out-csv results/reproduced_tables/v3_tco_sensitivity.csv --out-tex results/reproduced_tables/v3_tco_sensitivity.tex --out-md results/reproduced_tables/v3_tco_sensitivity.md` | 45-row `v3_tco_sensitivity.csv` + LaTeX/Markdown tables | **Table 7** (RQ2 TCO Sensitivity & Break-Even) |
| **Step 3** | `results/summary/v2_component_ablation_seed42.csv`, `v3_component_ablation_eval_s1337_2026.csv`, `v3_component_ablation_tokens.csv` | Executed inside `run_v3_analysis.py` *(or `analyze_ablation_tokens.py` on raw JSONL runs)* | `v3_component_ablation_3seed_full.csv`, `v3_component_ablation_3seed_summary.csv`, `v3_component_ablation_3seed.tex` (`+40.20%`, `2.02x` tokens) | **Table 8** (RQ3 3-Seed Component Ablation, 72 runs) |
| **Step 4** | `results/summary/v3_c1_token_audit.csv`, `v3_c1_token_audit_per_symbol.csv` *(live: 20 MultiFileTest repos)* | Verified in `scripts/reproduce_all.py` *(live: `python -m experiments.scripts.audit_c1_token_estimator --dataset-root third_party/ProjectTest/dataset/Python`)* | `4.111 chars/token`, `9.59%` mean relative error, `0/352` overflows | **Table 2** (C1 Token Estimator vs. Qwen2.5-Coder-7B BPE) |
| **Step 5** | `results/models/v2_symbol_features.json`, `results/models/predictive_router_lofo_*.json`, `results/summary/v2_predictive_router_lofo.csv` | Verified in `scripts/reproduce_all.py` *(live retrain: `python -m experiments.scripts.train_predictive_router --features results/models/v2_symbol_features.json --lofo`)* | `v2_predictive_router_lofo.csv` (`0.7103` ROC-AUC, `0.9620` PR-AUC, `1,861` bypassed Round-0 calls) | **Table 9** (Nested 7-Fold LOFO-CV Pre-Router) |
| **Step 6** | `experiments/labels/mutants_sample_180.csv`, `mutants_labeled_rater1.csv`, `mutants_rater2.csv`, `v2_blind_rater1.csv`, `v2_blind_rater2.csv`, `v3_c2_disagreements_26.csv` | `python -m experiments.scripts.audit_c2_v2 --out-csv results/reproduced_tables/v2_c2_filter_audit.csv --dual-rater-out-csv results/reproduced_tables/v3_c2_dual_rater_audit.csv` | Counterfactual offline precision (`58.33%`/`63.64%`) + dual-rater agreement ($\kappa_{\text{3-class}}=0.6395$, $\kappa_{\text{def}}=0.9167$, `0/0/109/20`) | **Table 10** (C2 Equivalent Mutant Guard & Blind Audit) |
| **Step 7** | `results/summary/smells_all.csv`, `v2_smells_all.csv`, `v3_coverup_mft_l4_smells_all.csv` | Executed inside `run_v3_analysis.py` *(live: `experiments/scripts/audit_smells.py`)* | `v3_smells_summary.csv`, `v3_smells.tex` (`1.0446` vs. `1.4900` smells/test, `0` Mystery Guest) | **Table 11** (RQ4 AST Test-Smell Audit) |
| **All-in-One** | All archived inputs above | `make reproduce` (`PYTHONPATH=src:. .venv/bin/python scripts/reproduce_all.py`) | Executes Steps 0–7 and asserts exact agreement with every reported metric | **Tables 2 and 4–11** |
| **Step 8 (Optional Live)** | `experiments/benchmarks.lock`, `experiments/bugs/selected_bugs.csv`, `.env` | `bash experiments/scripts/fetch_benchmarks.sh` + `experiments/scripts/run_p4_1.py` / `run_p4_2.py` or `scripts/colab_emse_runner.ipynb` | Full live re-execution on Colab L4 (`12 vCPU`) with your own API endpoint | End-to-end live replication |

---

## Repository Layout

```text
.
├── src/pymutroute/          # Core framework (C1 slicer, C2 filter, C3 router, engine, CLI, smells)
├── tests/                   # 285 offline unit/integration tests (incl. LOFO zero-leakage test)
├── configs/                 # Default framework configuration YAML
├── experiments/
│   ├── benchmarks.lock      # Pinned commit SHAs for MultiFileTest and BugsInPy
│   ├── bugs/                # 26 verified BugsInPy regression definitions and checkout script
│   ├── configs/             # Experiment and ablation YAML toggles
│   ├── docker/              # Network-isolated benchmark Dockerfile (pymutroute-bench:py311)
│   ├── baselines/           # CoverUp and Pynguin runner wrappers
│   ├── labels/              # 180-mutant offline benchmark & 164-mutant blind dual-rater sheets
│   ├── analysis/            # Statistical tests, Pareto frontier, TCO, and Table 2/4-11 generators
│   └── scripts/             # Live benchmark harnesses and C1/C2/smell/router audit scripts
├── results/
│   ├── MANIFEST.sha256      # Cryptographic SHA-256 manifest of archived replication files
│   ├── models/              # Serialized nested-LOFO XGBoost models & extracted AST features
│   └── summary/             # Archived CSV summaries from all reported experiments
├── scripts/
│   ├── build_replication_manifest.py
│   ├── reproduce_all.py     # One-command offline verification for Steps 0-7
│   └── colab_emse_runner.ipynb  # Optional anonymized Colab L4 live runner
├── action.yml               # Composite GitHub Action
├── Makefile
└── pyproject.toml
```

---

## Optional Live Environment Setup (`.env`)

Copy `.env.example` to `.env` (gitignored) and provide your own inference endpoints and API keys:

```env
PMR_SLM_BASE_URL=http://localhost:11434/v1
PMR_SLM_MODEL=qwen2.5-coder:7b-instruct
PMR_SLM_API_KEY=ollama

PMR_LLM_BASE_URL=<your-openai-compatible-endpoint>
PMR_LLM_MODEL=<your-tier2-model>
PMR_LLM_API_KEY=<your-api-key>
```

For isolated live execution, build the network-disabled Docker image from `experiments/docker/` and fetch pinned benchmarks via `bash experiments/scripts/fetch_benchmarks.sh` (requires `git` and `uv` for Python 3.8 BugsInPy environments).

---

## License

Released under the MIT License (`LICENSE`).
