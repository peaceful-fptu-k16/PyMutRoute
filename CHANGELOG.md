# Changelog

All notable changes to **PyMutRoute** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-22

Roadmap v2.0 upgrade (`feat/roadmap-v2`) building on completed Phase 4–5 empirical evaluation (`P4.1–P4.9`, `P5.1–P5.5`: 300/300 MultiFileTest runs, 26/26 BugsInPy bugs, 180-mutant C2 audit, live P4.4/P4.8/P4.9, thesis VI/EN, and 5 venue packages; total verified live spend through v0.1.0: `$14.9636 / $50.00`).

### Fixed

- **Mutation & Sandbox Integrity (`V2.0`):** Fixed `mutmut results` timeout false-kills via `MutationRunResult.aborted`, rejected `NaN`/`Infinity` confidence values in C2 Stage 2, isolated `mutmut` into temporary workspace copies with process-group termination (`start_new_session=True` + `os.killpg(..., SIGKILL)`) and `PYTHONHASHSEED=0`, expanded `_sanitize_env`, added budget checks inside the C2 loop, and preserved Phase A progress on `ModelClientError`.
- **Predictive Router Feature Extraction (`V2.3.1`):** Added `textwrap.dedent()` in `extract_ast_features()` so indented class methods parse accurately, and precomputed symbol features (`precompute_symbol_features`, `allow_disk_fallback=False`) to eliminate disk I/O inside `decide()`.
- **RegressionGate Safety (`V2.3.4`):** Moved the `cand_smells >= base_smells` check ahead of baseline `runner.run()` and wrapped candidate execution in `try/except` rollback.
- **Reproducibility & Portability (`V2.5`):** Added root `LICENSE` (MIT) and `.gitattributes` (LF), normalized CRLF CSVs and stripped UTF-8 BOM from `mutants_rater2.csv`, removed tracked `pynguin-report/` and duplicate `mutants_rater2_template.csv`, un-ignored `results/models/*.json`, fixed `results/MANIFEST.sha256` verification (`58/58` verified artifacts on disk), removed hardcoded machine paths across `.agents/` and `paper/submissions/README.md`, and added `/winfonts/` fallback to Liberation fonts in XeTeX preambles.
- **Hot-Path Loop Hardening & Benchmark Runner Parity (`V2.3.5`):** Added direct `MUTANT_UNDER_TEST` pytest verification inside `MutationSession.verify_mutants()` bypassing `mutmut 3.8.1`'s stale `mutmut-stats.json`/`.meta` cache (with safe exit-code 4/5 fallback); parallelized `mutmut show` with accurate `MutationRunResult.show_s` telemetry; stopped Phase B C2 scanning early once `max_mutants` actionable mutants are found; skipped `coverage json` export on failing pytest runs and added `-p no:cacheprovider`; skipped duplicate and coverage-regressing Phase B candidates before `mutmut`; carried forward LLM tier across hard Phase B batches and stopped blind zero-kill LLM retries; scoped Phase A coverage patience and `build_coverage_prompt()` to the target symbol; removed the `round_index == 0` guard on `PredictiveRouterPolicy.cost_weight`; switched `pipeline.py` parallel execution to symbol-level `ThreadPoolExecutor`; enabled HTTP keep-alive pooling (`max_keepalive_connections=4, keepalive_expiry=15.0`) and stat-keyed file SHA-256 memoization in `CachedEquivalenceFilter`; and upgraded `experiments/scripts/run_p4_1.py` with all `v2_*`/`pure_llm`/`predictive` methods, shared `v0.2.0` cache/semaphore/precomputed-feature runtime, `.wall_clock.json` true wall-clock `elapsed_s`, `TimingBreakdown` columns/summary, and LF CSV output.

### Added

- **Timing Telemetry & Clean Baseline (`V2.0`):** Added `TimingBreakdown` to `AgentResult`, `per_symbol.csv`, `metrics.json["timing"]`, `PipelineReport.timing`, and Streamlit Dashboard Overview; added `experiments/configs/pure_llm.yaml` (`stage1_enabled: false`, `stage2_enabled: false`).
- **Persistent/Incremental Mutation & Batch Killing (`V2.1`, ADR-0006):** Added `MutationConfig`, `MutationSession` (single temp workspace copy, diff cache, incremental `covered_lines` skip), `group_mutants_for_batch()`, `build_batch_mutant_kill_prompt()`, and partial-kill carryover (`batch_size=3` default).
- **C2 Precision Upgrades & Caching (`V2.2`):** Restricted Stage-1 `_is_pure_expr` to conservative AST nodes, added Rule 6 bytecode TCE and `check_non_equivalent_veto` hard guards, upgraded Stage 2 to counterexample-first prompting with `confidence_threshold=0.85` and `self_consistency_passes`, and added thread-safe `CachedEquivalenceFilter`.
- **Cost-Aware Tri-Zone Predictive Router v2 (`V2.3.1`, ADR-0007):** Added Platt scaling (`calibration_a`, `calibration_b`) on `JsonTreeEnsemble`, Tri-Zone routing (`low_threshold`, `threshold`, `cost_weight`), and `--target phase_a_fail`, `--scale-pos-weight auto`, `--calibrate`, and `--pareto-out` in `train_predictive_router.py`.
- **Adaptive Early Stopping, File-Grouped Parallelism & Parity (`V2.3.2–V2.3.4`, ADR-0008):** Added Phase A/B adaptive early stopping in `BudgetConfig`, `ExecutionConfig` (`max_workers`, per-tier semaphores, caching, optional `enable_smell_refactor`), CLI flags (`--mode predictive`, `--predictive-model`, `--predictive-threshold`, `--workers`, `--batch-mutants`, `--enable-smell-refactor`), and `action.yml` parity (`env: PMR_RUN_DIR`).
- **Holm–Bonferroni Statistics & v2 Ablation Suite (`V2.4.1`):** Implemented `holm_bonferroni()` in `experiments/analysis/stats.py`, emitted `p_adj` and `significant_adj_005` in `rq1_rq2_stats.{csv,tex,md}`, added 6 `experiments/configs/v2_*.yaml` configs, and created `experiments/v2_benchmark_candidates.md` (8 candidate repos for `n=15` families).
- **Hardened CI & Repo Verification (`V2.5`):** Expanded `.github/workflows/ci.yml` (`feat/*`, Python `3.11`/`3.12`, `ruff format --check`, manifest check, `python -m build`) and `scripts/verify_repo.py` (`LICENSE`, `.gitattributes`, `.agents/` portability, reverse ROADMAP/card sync, manifest entry existence).

### Empirical Evaluation (`V2.4.2–V2.4.3`, 2026-12-23)

- **Main v2.0 Benchmark (`120/120` clean runs on Colab L4 `12 vCPU`, `--network=none` Docker eval):** Across 20 `ProjectTest` repositories × 3 seeds (`42, 1337, 2026`) with `0` retries and `0` `not_checked` mutants, `v2_full` achieved **`6.11 min/repo`** (`-90.34%` / `10.35×` faster than `v1_full`, Holm-adjusted `p_adj=7.64e-6`, `A12=0.000`), **`$2.6260`** internal API cost (`-24.89%` vs. `v2_pure_llm`, `p_adj=9.54e-5`; `-33.24%` vs. `v1_full`; `-49.95%` vs. `v1_llm_only`), **`71.60%` `MS_all`** (`74.07%` excl. `doudizhu 0%`), **`83.63%` `MS_cov`**, and highest cost efficiency (**`16.36 MS_all% / $0.01`**). Per-phase timing analysis showed `phase_a_slm_s` accounted for `36.73%` of `v2_full` CPU time (`4.29×` effective parallel speedup).
- **Nested-LOFO Predictive Router v2 (`1,056` symbols):** Re-trained `XGBClassifier` with strictly nested inner-LOFO Platt calibration (`ROC-AUC=0.7103`, `PR-AUC=0.9620`; per-family AUCs `0.7407–0.7618`), exported 7 leak-free fold models (`results/models/predictive_router_lofo_*.json`), and calibrated Tri-Zone thresholds to `(0.85, 0.92)` (`16.2%/24.4%/59.4%` global split; `0` wasted escalations on core `seed=42`).
- **Package 2 Speed Ablation & Live LOFO Predictive Tri-Zone (`30/30` clean runs, 6 core repos, `seed=42`):** Measured `no_parallel` (`+219.6%` wall time, `3.20×` slower), `no_batch` (`+30.1%` time, `+16.1%` cost, `mutmut_exec_s` `3.24×`), `no_early_stop` (`+26.5%` time, `+36.6%` cost, `+3.36 pp` `MS_all`), `no_persistent` (neutral on `mutmut 3.8`: `-6.7%` time, `+6.6%` cost), and `v2_predictive_trizone` (`-57.9%` SLM calls, `-78.8%` `phase_a_slm_s`, `-10.1%` cost vs. `pure_llm`, `83.48%` `MS_all` on `5/6` repos excluding `slugify` Phase-A outlier).
- **Reproducible v2.0 Deliverables:** Added `experiments/analysis/run_v2_analysis.py`, `experiments/scripts/analyze_v2_timing_breakdown.py`, `scripts/colab_v2_ablation_runner.ipynb`, `results/summary/v2_*.csv`, `8` LaTeX tables (`paper/tables/v2_*.tex`), `8` Markdown tables (`thesis/tables/v2_*.md`), `3` SVG figures (`paper/figures/v2_*.svg`), and GVHD report (`docs/reports/0004-v2-benchmark-ablation-report.md`). All `58/58` v1.0 `results/MANIFEST.sha256` checksums remain untouched and verified.

### C2 Audit, SOTA & Manuscript Sync (`V2.2.3`, `V2.6.1`, `V2.6.2`, 2026-12-23)

- **C2 v2 Audit (`V2.2.3`, partial — no fabricated human labels):** Added `experiments/scripts/audit_c2_v2.py` and `results/summary/v2_c2_filter_audit.csv` (+ `paper/tables/v2_c2_filter_audit.tex`, `thesis/tables/v2_c2_filter_audit.md`). Counterfactually re-scoring the 180 Rater-1 gold mutants, Hard Non-Equivalent Veto Guards fire on `86/180` mutants with `0/9` true equivalents vetoed, raising Precision from `33.33%` (`7/14/157/2`) to `58.33%` (`7/5/166/2`, `F1=66.67%`) and `63.64%` with multi-line `raise` AST (`7/4/167/2`, `F1=70.00%`, `Acc=96.67%`). The live audit over 60 `v2_full` runs (`27,546` mutants) records `7` Stage-1 filters, `549` Stage-2 calls (`-79.4%` vs. v1's `798`) and `0` Stage-2 positives. `label_mutants.py` gained `--include-context`/`--confidence-threshold` and the context-rich columns (`context_snippet`, `slm_counterexample`, `slm_reason`); the unlabeled `experiments/labels/v2_mutants_sample_164_context.csv` is ready for a fresh independent dual-rater study.
- **Final SOTA Check (`V2.6.1`):** Locked the Meta ACH DOI (`10.1145/3696630.3728544`, FSE Companion '25), updated `AdverTest` (`arXiv:2602.08146v3`, now including Python/SWE-Rebench), added `chu2026llmutgsurvey`, `bruches2026rmrf`, and `yang2026rada`, and extended `tab:sota` with `Straubinger et al.` and `AdverTest` (`paper/refs.bib`: `37` entries, `0` missing cite keys).
- **Manuscript Sync (`V2.6.2`):** Injected the v2.0 execution engine (`W=6`, `B=3`, adaptive early stop, C2 v2, Tri-Zone `(0.85, 0.92)`), the `120/120` main benchmark, Package 2 ablation, C2 audit tables, and three native pgfplots figures into `paper/main.tex` + `paper/sections/*`, `paper/main_vi.tex`, thesis chapters 3–6 (VI/EN), `scripts/build_thesis_pdf.py` (v0.2.0 cover/abstract and v2 figures after Tables 5.12–5.14; regenerated `thesis/de_an_thac_si.tex` and `thesis/masters_thesis_en.tex`), and `thesis/slides/defense_slides.md` (18 main + 4 backup slides). pgfplots symbolic coordinates now use plain identifiers to avoid `\csname` expansion errors.
- **Symmetric 19-Repo Sensitivity (`PA1+`) & Blind Dual-Rater C2 Kit (2026-12-25):** Added `v2_full_excl_doudizhu_19` (`n=57`, `74.32%` `MS_all`, `90.34%` line, `83.44%` branch, `$2.4823`, `17.07 MS/1¢`) and `v2_pure_llm_excl_doudizhu_19` (`n=57`, `84.05%` `MS_all`, `95.41%` line, `90.27%` branch, `$3.2518`, `14.73 MS/1¢`, `-23.66%` cost) to `run_v2_analysis.py` / `v2_rq1_summary` while keeping all `60/60` runs untouched in primary rows; synced paper EN/VI, thesis VI/EN, slides, `ROADMAP_V2.md`, and report `0004`. Added `BLIND_CSV_FIELDNAMES`, `export_blind_csv()` / `export-blind`, blind-schema preservation in `interactive_label()`, and `--predictions-csv` in `label_mutants.py`, exporting unlabeled `experiments/labels/v2_blind_rater{1,2}.csv` and `experiments/labels/LABELING_GUIDE_V2.md`.

## [0.1.0] - 2026-11-28

First complete software engineering release covering **Phase 0 (Infrastructure)**, **Phase 1 (Survey & Benchmark Setup)**, **Phase 2 (Core Engine — C1/C2/C3)**, and **Phase 3 (Productization & Packaging)**.

### Added

- **Core Types, Config & Reproducibility Logging (Phase 2.1):**
  - Immutable dataclasses (`Symbol`, `CodeContext`, `ExecutionResult`, `CoverageReport`, `Mutant`, `FilterVerdict`, `TaskState`, `Completion`) in `pymutroute.types`.
  - Pydantic v2 configuration schema (`PyMutRouteConfig`) with YAML loading and `PMR_*` environment variable overrides (`pymutroute.config`).
  - Append-only JSONL model call logger (`LLMCallLogger`) recording prompt hashes, tokens, USD costs, and latencies (`pymutroute.logging_utils`).
- **C1 — Cross-File AST & Call-Graph Context Slicing (Phase 2.2):**
  - `RepoSymbolIndex` and `CallGraphSlicer` extracting minimal multi-hop cross-file contexts with token-budget enforcement and structural complexity scoring, plus `WholeFileSlicer` for ablation (`pymutroute.slicer`).
- **Unified Model Clients & Cost Accounting (Phase 2.3):**
  - `OpenAICompatClient` supporting OpenAI-compatible SLM/LLM endpoints with retries, token pricing lookup (`MODEL_PRICING`, `estimate_cost_usd`), and deterministic `FakeModelClient` for offline testing (`pymutroute.models`).
- **C3 — Execution-Guided Cascaded Routing (Phase 2.4):**
  - Strategy-pattern routing policies (`CascadedRoutingPolicy`, `SLMOnlyPolicy`, `LLMOnlyPolicy`) escalating SLM → LLM on consecutive failures (`k`), surviving mutants (`m`), or cross-file complexity (`T`) while enforcing USD budget caps (`pymutroute.router`).
- **Sandboxed Test & Coverage Runner (Phase 2.5):**
  - `PytestSandboxRunner` executing generated tests in isolated subprocesses with timeout protection and `coverage.py` line/branch reporting (`pymutroute.runner`).
- **C2 — Mutation Engine & Two-Stage Equivalent Mutant Filter (Phase 2.6–2.7):**
  - `MutmutEngine` restricting mutation analysis to covered lines.
  - Two-stage equivalent mutant filter combining deterministic AST equivalence rules (Stage 1) and an SLM-based classifier with confidence thresholding (Stage 2) (`pymutroute.mutation`).
- **Test Generation Agent Loop & End-to-End Pipeline (Phase 2.8–2.9):**
  - `TestGenAgent` orchestrating Generate → Execute → Repair → Kill-Mutants rounds with fenced Python code extraction (`pymutroute.agent`).
  - `run_pipeline` wiring C1, C2, C3, runner, and logger, exporting `config.yaml`, `generated_tests/`, `llm_calls.jsonl`, `metrics.json`, and `per_symbol.csv` (`pymutroute.pipeline`).
- **CLI, HTML/Markdown Reports & GitHub Action (Phase 3.1–3.2):**
  - `pymutroute` Typer + Rich CLI (`init`, `run`, `report`, `estimate-cost`) with text, JSON, standalone HTML, and PR-ready Markdown renderers (`pymutroute.cli`).
  - Composite GitHub Action (`action.yml`) and workflow template (`examples/github/pymutroute.yml`) posting PR summary comments and uploading test/report artifacts.
- **Interactive Streamlit Web Dashboard (Phase 3.3):**
  - Pure, strictly typed analytics module (`pymutroute.dashboard.data`) providing `discover_runs`, `load_run_bundle`, `compute_cost_comparison`, and `build_call_graph_mermaid`.
  - Four-tab Streamlit UI (`pymutroute.dashboard.app`): Overview & KPIs, Cost & Routing Analysis, Per-Symbol & Test Browser (with `.py` download), and Call-Graph Explorer.
- **Software Engineering Design & Testing Documentation (Phase 3.4–3.5):**
  - Requirements specification, UML diagrams (`docs/design/`), Architecture Decision Records (`docs/decisions/0001–0005`), wheel packaging (`pyproject.toml` `0.1.0` + `dashboard` extra), and `docs/testing_report.md`.
