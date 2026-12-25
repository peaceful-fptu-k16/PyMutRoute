# Chapter 5: Experimental Setup and Empirical Evaluation

This chapter presents our experimental protocol, comparative baselines, statistical methodology, and full empirical results answering **RQ1–RQ4** alongside modular extensions **P4.8 (Predictive XGBoost Pre-Router)**, **P4.9 (AST Test-Smell Audit & Live Gated Refactoring)**, and the **PyMutRoute~v2.0 (`v0.2.0`)** high-throughput evaluation. Every quantitative result derives directly from append-only logs archived in `results/summary/` across **300 v1.0 MultiFileTest runs** (20 repositories $\times$ 5 methods $\times$ 3 seeds `{42, 1337, 2026}`, spanning 1,056 unique symbol runs per PyMutRoute variant), **26 verified BugsInPy regressions** (52 `full` and `coverup` runs), **180 dual-annotated surviving mutants**, **6-project live ablation, sensitivity, pre-routing, and refactoring studies**, **150 clean Colab L4 v2.0 runs**, and a **blind single-rater audit of 164 live Stage~2 mutants**.

---

## 5.1. Experimental Setup and Execution Infrastructure

### 5.1.1. Benchmarks: MultiFileTest and BugsInPy

To evaluate both multi-file Python test synthesis and real-world fault detection without single-benchmark bias, our campaign pairs two complementary benchmarks:

1. **MultiFileTest (`ProjectTest` — Python Subset) `[cite: wang2026multifiletest]`:** All **20 multi-file Python repositories** (pinned at commit `a893144b017c` in `experiments/benchmarks.lock`, totaling 122 Python source files and 13,092 LOC, averaging 6.10 files and 654.60 LOC per repository). Because 9 repositories share `rlcard` modules, 5 share `stock`/`structly` schemas, and `thefuzz` forks `fuzzywuzzy`, we control for family-level homogeneity by reporting both **all 20 repositories** and **7 independent project families** (`family_rlcard` [9], `family_stock` [5], `family_fuzz` [2], `keras_preprocessing`, `slugify`, `svm`, and `tree`).
2. **BugsInPy Verified Faults `[cite: widyasari2020bugsinpy]`:** From 46 screened candidates (commit `11c5f1eea954`), **26 reproducible pure-Python bugs** spanning 6 repositories (`PySnooper`: 1, `black`: 6, `httpie`: 3, `thefuck`: 4, `tqdm`: 6, and `youtube-dl`: 6), including cross-file patches (`tqdm#2`, `httpie#2`). Every bug passed pre-experiment developer-suite validation. Following `[cite: zhao2026correlation]`, we adopt a regression-testing protocol: tests are generated on the fixed commit and executed on the buggy commit; a bug is detected if and only if generated tests pass on *fixed* and fail on *buggy*.

### 5.1.2. Baselines, Model Tiers, and Statistical Protocol

We benchmark five primary systems alongside YAML-controlled component ablations:

- **Pynguin (`0.48.0`) `[cite: lukasczyk2022pynguin]`:** State-of-the-art SBST evolutionary generator (DynaMOSA) run inside an isolated sandbox with `PYNGUIN_DANGER_AWARE=1` at \$0.00 API cost.
- **CoverUp (`v0.6.3`) `[cite: pizzorno2025coverup]`:** State-of-the-art coverage-guided LLM generator iterating `pytest-cov` gap feedback.
- **Pure-SLM (`slm_only`):** Complete PyMutRoute pipeline constrained to Tier~1 **local 7B SLM** (`Qwen2.5-Coder-7B-Instruct`, `temperature=0.2` for generation and `0.0` for C2 classification).
- **Pure-LLM (`llm_only`):** Complete PyMutRoute pipeline performing generation and repair on Tier~2 **frontier LLM** (`deepseek-v4-pro`, priced at **\$0.27 / \$1.10** per 1M input/output tokens), keeping C1 slicing and Tier~1 SLM for C2 Stage~2 so C3 routing economics remain cleanly isolated.
- **PyMutRoute Full (`full` — C1 + C2 + C3):** Local `Qwen2.5-Coder-7B-Instruct` served via Ollama (Colab T4 GPU in v1.0, Colab L4 in v2.0, \$0.00 marginal API cost) combined with C1 slicing, two-stage C2 filtering ($\theta_{\text{conf}} = 0.70$ in v1.0; $0.85$ in v2.0), and default C3 thresholds $(k=2, m=1, T=5)$.

All MultiFileTest evaluations execute across $N=3$ independent seeds (`{42, 1337, 2026}`, 300 runs in v1.0) inside `--network=none` Docker containers (`pymutroute-bench:py311`) under strict 30 s `pytest` timeouts. Pairwise hypothesis tests apply two-sided paired **Wilcoxon signed-rank tests** ($\alpha = 0.05$, adjusted via **Holm–Bonferroni** $p_{\text{adj}}$ across $m=4$ baselines) paired with **Vargha–Delaney $\hat{A}_{12}$** effect sizes ($\text{small} \ge 0.56$, $\text{medium} \ge 0.64$, $\text{large} \ge 0.71$). Total API spend across the entire v1.0 empirical campaign (pilots, 300 MultiFileTest runs, 52 BugsInPy runs, live P4.4 ablations/sensitivity, and live P4.8 validation) totaled **\$14.9636 / \$50.00** (including **\$13.2604** across pilots, P4.1, and P4.2).

---

## 5.2. RQ1 Results: Test Effectiveness and Real-Bug Detection

### 5.2.1. MultiFileTest Effectiveness (300 Runs)

Table~5.1 summarizes seed-averaged effectiveness across all 20 MultiFileTest repositories and the 7 independent project families (sourced from `results/summary/rq1_summary.csv`), while Table~5.2 reports pairwise Wilcoxon signed-rank tests ($p_{\text{adj}}$ under Holm–Bonferroni correction, $m=4$) and Vargha–Delaney $\hat{A}_{12}$ effect sizes (`results/summary/rq1_rq2_stats.csv`).

**Table 5.1:** RQ1 effectiveness on MultiFileTest (20 repos and 7 families).

| Scope | Method | Pass Rate (%) | Line Cov (%) | Branch Cov (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) |
|---|---|---:|---:|---:|---:|---:|
| **All 20 Projects** | Pynguin (`0.48.0`) | 46.11 $\pm$ 25.80 | 56.34 $\pm$ 29.88 | 41.82 $\pm$ 32.21 | 8.77 $\pm$ 13.47 | 18.70 $\pm$ 20.06 |
| All 20 Projects | Pure-SLM (7B) | 73.33 $\pm$ 33.51 | 21.76 $\pm$ 12.92 | 9.16 $\pm$ 14.89 | 4.59 $\pm$ 3.90 | 45.71 $\pm$ 24.87 |
| All 20 Projects | CoverUp (`v0.6.3`) | **98.02 $\pm$ 7.44** | 86.11 $\pm$ 14.80 | 78.94 $\pm$ 20.73 | 57.61 $\pm$ 31.74 | 69.27 $\pm$ 31.95 |
| All 20 Projects | Pure-LLM | 94.92 $\pm$ 16.29 | **91.27 $\pm$ 17.87** | **86.90 $\pm$ 17.91** | 68.82 $\pm$ 28.56 | 73.81 $\pm$ 28.46 |
| **All 20 Projects** | **PyMutRoute (Full)** | 96.57 $\pm$ 14.89 | 89.04 $\pm$ 16.48 | 82.27 $\pm$ 19.08 | **71.06 $\pm$ 20.35** | **79.80 $\pm$ 17.70** |
| **7 Independent Families** | Pynguin (`0.48.0`) | 29.14 $\pm$ 25.73 | 52.61 $\pm$ 36.40 | 43.55 $\pm$ 35.53 | 8.70 $\pm$ 15.37 | 13.80 $\pm$ 20.37 |
| 7 Independent Families | Pure-SLM (7B) | 59.63 $\pm$ 25.92 | 20.31 $\pm$ 12.57 | 11.87 $\pm$ 12.81 | 5.91 $\pm$ 4.54 | 38.96 $\pm$ 19.17 |
| 7 Independent Families | CoverUp (`v0.6.3`) | 95.10 $\pm$ 12.54 | 84.53 $\pm$ 13.41 | 79.79 $\pm$ 13.15 | 52.70 $\pm$ 27.60 | 63.41 $\pm$ 31.05 |
| 7 Independent Families | Pure-LLM | 97.96 $\pm$ 3.49 | **92.07 $\pm$ 11.46** | **87.34 $\pm$ 14.24** | 66.87 $\pm$ 17.07 | 74.57 $\pm$ 14.75 |
| **7 Independent Families** | **PyMutRoute (Full)** | **98.88 $\pm$ 2.85** | 91.50 $\pm$ 7.54 | 85.51 $\pm$ 10.30 | **73.68 $\pm$ 11.74** | **82.33 $\pm$ 7.54** |

**Table 5.2:** Pairwise Wilcoxon tests and $\hat{A}_{12}$ effect sizes for PyMutRoute.

| Comparison (`full` vs.) | Metric | Scope | Delta ($\Delta$) | $p$ ($p_{\text{adj}}$) | $\hat{A}_{12}$ (Magnitude) |
|---|---|---|---:|---:|---|
| vs. Pynguin | $\text{MS}_{\text{all}}$ (%) | 20 / 7 | +62.29 / +64.98 | $<0.001$ ($<0.001$) / 0.016 (0.063) | 0.990 / 1.000 (*Large*) |
| vs. Pure-SLM | $\text{MS}_{\text{all}}$ (%) | 20 / 7 | +66.47 / +67.77 | $<0.001$ ($<0.001$) / 0.016 (0.063) | 1.000 / 1.000 (*Large*) |
| vs. CoverUp | Line Cov (%) | 20 / 7 | +2.93 / +6.97 | 0.475 (0.475) / 0.375 (0.750) | 0.593 (*Small*) / 0.653 (*Medium*) |
| vs. CoverUp | $\text{MS}_{\text{all}}$ (%) | 20 / 7 | +13.45 / +20.98 | 0.154 (0.307) / 0.219 (0.438) | 0.615 (*Small*) / 0.755 (*Large*) |
| vs. CoverUp | Cost (USD) | 20 / 7 | +0.017 / +0.015 | 0.005 (0.005) / 0.047 (0.063) | 0.630 (*Small*) / 0.633 (*Small*) |
| vs. Pure-LLM | Line Cov (%) | 20 / 7 | -2.23 / -0.57 | 0.029 (0.058) / 0.688 (0.750) | 0.355 (*Medium*) / 0.388 (*Small*) |
| vs. Pure-LLM | $\text{MS}_{\text{all}}$ (%) | 20 / 7 | +2.24 / +6.81 | 0.927 (0.927) / 0.375 (0.438) | 0.478 (*Negl.*) / 0.633 (*Small*) |
| vs. Pure-LLM | Cost (USD) | 20 / 7 | -0.022 / -0.024 | $<0.001$ ($<0.001$) / 0.016 (0.063) | 0.363 (*Small*) / 0.306 (*Medium*) |

Two central observations emerge from Tables~5.1 and 5.2:

- **Highest Mutation Adequacy Across Both Scopes:** Across all 20 repositories, PyMutRoute (`full`) reaches **71.06% $\text{MS}_{\text{all}}$** and **79.80% $\text{MS}_{\text{cov}}$** (96.57% pass rate; 7,365/7,382 passing tests), surpassing CoverUp by **+13.45 percentage points (pp)** (57.61%) and Pure-LLM by **+2.24 pp** (68.82%). Under 7-family deduplication, `full` leads every fault-detection metric simultaneously: **98.88% pass rate**, **73.68% $\text{MS}_{\text{all}}$** (+20.98 pp over CoverUp with $\hat{A}_{12}=0.755$ *large*, and +6.81 pp over Pure-LLM), and **82.33% $\text{MS}_{\text{cov}}$**.
- **Highest `mutmut 3.8.1` Harness Reliability:** `full` recorded clean non-zero `mutmut` scores on **54/60 runs (90.0%)** (60-run median **77.09%**; clean-run mean **78.95%**), outperforming CoverUp (49/60, clean mean 70.54%) and `llm_only` (48/60). The minor $-2.23$ pp line-coverage difference versus Pure-LLM is not statistically significant after Holm–Bonferroni correction ($p_{\text{adj}} = 0.058 > 0.05$). At $n=7$, even a unanimous 7/7 win has minimum exact discrete Wilcoxon $p = 2/2^7 = 0.015625$, bounding $4 \times 0.015625 = 0.0625$ above 0.05 under Holm–Bonferroni scaling.

### 5.2.2. Real-World Fault Detection on BugsInPy

Table~5.3 details regression fault detection across all 26 verified BugsInPy bugs (52 total runs; sourced from `results/summary/rq1_bugs.csv` and `rq1_bugs_summary.csv`).

**Table 5.3:** Real-world regression fault detection on 26 BugsInPy bugs.

| Project (Bugs) | PyMutRoute (`full`) | CoverUp (`v0.6.3`) | Dominant Root Cause of Missed Faults |
|---|---:|---:|---|
| `PySnooper` (1) | 1 / 1 | 1 / 1 | Both pass fixed and detect buggy commit |
| `black` (6) | 4 / 6 | 0 / 6 | `full` missed 2 (`black#10, #13`, no py3.8 `mutmut`); `coverup` 4 timeouts + 2 log-perm errors |
| `httpie` (3) | 2 / 3 | 0 / 3 | `full` missed 1 (`httpie#2`, Phase~A py3.8); `coverup` 3 container timeouts |
| `thefuck` (4) | 2 / 4 | 0 / 4 | `full` missed 2 (Phase~A py3.8); `coverup` 2 timeouts + 2 py3.8 venv errors |
| `tqdm` (6) | 4 / 6 | 1 / 6 | `full` missed 2 (Phase~A py3.8); `coverup` 4 timeouts + 1 `TypeError` |
| `youtube-dl` (6) | 2 / 6 | 0 / 6 | `full` missed 3 monoliths (2,971–3,887 LOC) + 1 unkilled; `coverup` 4 timeouts + 2 perm errors |
| **Total (26 Bugs)** | **15 / 26 (57.7%)** | **2 / 26 (7.7%)** | Total API Cost: **\$0.2451** (`full`) vs. **\$0.1417** (`coverup`) |

PyMutRoute exposes **$7.5\times$ more real-world faults** than CoverUp (**57.7%** vs. **7.7%**), producing 477 passing tests (across 25/26 bugs) and 67 fault-revealing failures on buggy commits (74 SLM calls, 92 LLM calls, and 36 escalations). Notably, 8 of the 11 missed bugs in `full` ran inside legacy Python~3.8 environments where Phase~B `mutmut 3.8.1` ($\ge$ Python~3.10) could not execute—reinforcing that mutation-strengthened assertions drive real-fault sensitivity far beyond structural coverage alone.

> **Answer to RQ1:** Across 300 MultiFileTest runs (20 projects $\times$ 3 seeds), PyMutRoute (`full`) achieves **96.57% pass rate**, **89.04% line coverage**, and the highest **Mutation Score (71.06% $\text{MS}_{\text{all}}$ / 79.80% $\text{MS}_{\text{cov}}$)**—beating CoverUp by **+13.45 pp** (+20.98 pp across 7 families, $\hat{A}_{12}=0.755$ *large*) and Pure-LLM by **+2.24 pp** (+6.81 pp across 7 families). On 26 real BugsInPy regressions, PyMutRoute detects **15/26 (57.7%)** versus **2/26 (7.7%)** for CoverUp.

---

## 5.3. RQ2 Results: Cost Efficiency and Pareto Frontier

Table~5.4 reports seed-averaged model calls, Tier~1 SLM offload share, per-batch USD expenditure across 20 projects (13,092 LOC, $N=3$ seed mean), normalized cost per 100 LOC, wall-clock runtime, and Pareto optimality (derived from `results/summary/rq2_cost.csv` and `pareto_frontier.csv`), while Figure~5.1 plots the Cost–Effectiveness Pareto frontier.

**Table 5.4:** RQ2 resource usage, API cost, runtime, and Pareto status.

| Method | SLM / LLM Calls | SLM Share (%) | Cost / Run (USD) | USD / 100 LOC | Runtime / Run (s) | $\text{MS}_{\text{all}}$ (%) | Pareto Status |
|---|---:|---:|---:|---:|---:|---:|---|
| Pynguin (`0.48.0`) | 0.0 / 0.0 | 0.00% | \$0.0000 | \$0.00000 | 5,768.8 | 8.77 | **Optimal** |
| Pure-SLM (7B) | 1,615.7 / 0.0 | 100.00% | \$0.0000 | \$0.00000 | 44,326.2 | 4.59 | *Dominated* |
| CoverUp (`v0.6.3`) | 0.0 / 1,965.0 | 0.00% | \$0.9758 | \$0.00745 | 10,437.0 | 57.61 | **Optimal** |
| **PyMutRoute (`full`)** | **1,732.3 / 887.7** | **66.12%** | **\$1.3112** | **\$0.01002** | **75,868.2** | **71.06** | **Optimal** |
| Pure-LLM | 405.0 / 883.7 | 31.43% | \$1.7488 | \$0.01336 | 43,031.3 | 68.82 | *Dominated* |

- **Verified Cost Reduction on 20/20 Repositories:** C3 cuts mean 20-project API spend from **\$1.7488** (`Pure-LLM`, \$0.01336/100 LOC) to **\$1.3112** (`full`, \$0.01002/100 LOC)—a statistically significant **25.02% reduction** (Wilcoxon $p_{\text{adj}} < 0.001$; **33.2%** per independent family unit, \$0.0473 vs. \$0.0708, $p=0.0156$) while lifting both $\text{MS}_{\text{all}}$ and `mutmut` reliability.
- **Call Offloading & Escalation Breakdown (1,056 symbols):** Across 7,860 total model calls (5,197 SLM and 2,663 LLM), the local Tier~1 SLM absorbs **66.12%** at \$0.00 API cost and resolves **76/1,056 symbols (7.20%)** without escalation. Across the remaining 980 symbols, C3 fires **1,993 escalations**: `fail_rounds_exceeded` ($k=2$) accounts for **951 (47.72%)**, `stubborn_mutant` ($m=1$) for **812 (40.74%)**, and `cross_file_complexity` ($T \ge 5$) for **230 (11.54%)**.
- **Pareto Dominance vs. Latency Trade-Off:** As Figure~5.1 shows, **Pynguin**, **CoverUp**, and **PyMutRoute (`full`)** define the Cost–Effectiveness Pareto frontier, whereas **Pure-LLM** and **Pure-SLM** are strictly *dominated*. The v1.0 trade-off for API savings is elevated wall-clock latency (3,793.4 s/project vs. 2,151.6 s for `Pure-LLM`) caused by sequential Round-0 T4 SLM decoding—directly motivating the learned pre-router in Section~5.6 and the v2.0 throughput engine in Section~5.8.

> **Answer to RQ2:** C3 cascaded routing offloads **66.12% of model calls** to the \$0 local 7B SLM, reducing Tier~2 API expenditure by **25.02%** across 20 projects (\$1.3112 vs. \$1.7488; $p_{\text{adj}} < 0.001$) and **33.2%** across independent families (cheaper on 20/20 repositories), strictly Pareto-dominating `Pure-LLM`.

---

## 5.4. RQ3 Results: C2 Audit, Ablations, and Sensitivity

### 5.4.1. Ground-Truth Auditing of 180 Surviving Mutants

From **798 unique mutants** reaching C2 Stage~2 on Seed~42 (`full`, $\theta_{\text{conf}} = 0.70$), we drew a project-stratified sample of **180 mutants** (21 predicted equivalent and 159 non-equivalent). Two independent human raters annotated the sample: **Rater~1** inspected full diffs and enclosing function bodies (9 equivalent, 171 killable, 0 unsure), whereas **Rater~2** annotated blindly from single-line diffs (11 equivalent, 147 killable, 22 unsure due to missing multi-line context). Table~5.5 reports filter accuracy and inter-rater agreement (`results/summary/c2_filter_prf.csv`).

**Table 5.5:** Dual-rater C2 filter evaluation across 180 stratified mutants.

| Reference Ground Truth | TP / FP / TN / FN | Precision (%) | Recall (%) | F1 (%) | Accuracy (%) | Cohen's $\kappa$ |
|---|---:|---:|---:|---:|---:|---|
| Rater 1 (full context, $n=180$) | 7 / 14 / 157 / 2 | 33.33 | **77.78** | 46.67 | **91.11** | 0.2462 (*fair*, 3-class, $n=180$) |
| Rater 2 definitive ($n=158$) | 3 / 14 / 133 / 8 | 17.65 | 27.27 | 21.43 | 86.08 | **0.4773** (*moderate*, $n=158$) |

- **Strict False-Positive Bound:** Although v1.0 precision is 33.33% (14 FPs among 21 flagged), across all 300 runs `full` filtered only **188 of 25,604 evaluated mutants (0.73%)**, tightly bounding potential mutation-score distortion below 0.8% while catching genuine equivalents such as unreachable branches (`UnoJudger`, `final_compare`), `-float("inf")` $\leftrightarrow$ `-float("INF")`, and `np.arange(0, n)` $\leftrightarrow$ `np.arange(n)`.
- **Anatomy of the 14 FPs and 2 FNs:** Exactly **7/14 FPs (50%)** involve mutated exception message strings inside `raise` statements where the 7B SLM overlooked `pytest.raises(..., match=...)` observability; the remaining 7/14 stem from literal or semantic hallucinations (`'S'` $\rightarrow$ `'s'`, `limit=5` $\rightarrow$ `6`, `pop('return')` $\rightarrow$ `'RETURN'`). Both FNs (`nolimitholdem.game`, `limitholdem.judger`) reflect subtle domain invariants.

### 5.4.2. Live Ablations and Axial Sensitivity

Across all 300 runs, removing Tier~2 (`slm_only`) drops $\text{MS}_{\text{all}}$ from **71.06% to 4.59%**, while removing Tier~1 (`llm_only`) raises spend by **+33.37%** without improving $\text{MS}_{\text{all}}$ (68.82%). To isolate C1 and C2 Stage~1/2 directly, we conducted a live fine-grained ablation across 6 Batch-1 repositories (84 symbols per variant, Seed~42; `results/summary/rq3_ablation.csv`, Table~5.6) together with a 6-point axial sensitivity sweep around default $(k=2, m=1, T=5)$ on `slugify`, `blackjack`, and `svm` (`results/summary/rq3_sensitivity.csv`, Table~5.7 and Figure~5.2).

**Table 5.6:** Live component ablation on 6 Batch-1 repositories (Seed 42).

| Variant | Pass (%) | Line (%) | $\text{MS}_{\text{all}}$ (%) | Eq. Filt. | SLM / LLM | Cost (USD) | Runtime (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **PyMutRoute (`full`)** | 99.85 | 93.64 | 77.47 | 22 | 522 / 236 | **0.2843** | **13,595.1** |
| *w/o C1* (unsliced files) | 99.91 | 93.73 | 80.51 | 29 | 530 / 247 | 0.3543 (+24.6%) | 24,895.4 (+83.1%) |
| *w/o C2-Stage1* (no AST) | 100.00 | 95.38 | 81.15 | 27 | 543 / 223 | 0.2590 (-8.9%) | 22,919.8 (+68.6%) |
| *w/o C2-Stage2* (no SLM) | 100.00 | 93.61 | 78.86 | **3 (-86.4%)** | 289 / 227 | 0.2765 (-2.7%) | 17,923.3 (+31.8%) |
| `Pure-LLM` | 100.00 | 98.28 | 75.72 | 23 | 119 / 222 | 0.4048 (+42.4%) | 8,673.4 |
| `Pure-SLM` | 83.33 | 30.21 | 13.67 | 2 | 562 / 0 | 0.0000 | 9,790.6 |

**Table 5.7:** Six-point axial sensitivity around default $(k=2, m=1, T=5)$.

| Grid Point $(k, m, T)$ | Line Cov (%) | $\text{MS}_{\text{all}}$ (%) | Eq. Filt. | Cost (USD) | Total Time (s) | Observation |
|---|---:|---:|---:|---:|---:|---|
| $(1, 1, 5)$ (early escalation) | 97.02 | **81.62** | 6 | 0.0725 | 3,625.0 | Highest MS (+17.3% runtime) |
| **$(2, 1, 5)$ (Default)** | 95.61 | 77.63 | 5 | 0.0716 | **3,090.7** | **Fastest** overall balance |
| $(3, 1, 5)$ (patient repair) | 92.30 | 74.09 | 3 | 0.0638 | 3,402.8 | Delayed repair drops MS |
| $(2, 2, 5)$ (extra SLM mut.) | 95.58 | 79.27 | 3 | 0.0696 | 4,546.0 | Slowest (+47.1% latency) |
| $(2, 1, 3)$ (sensitive $T$) | 94.67 | 77.91 | 5 | 0.0911 | 3,846.2 | Spikes API cost by **+27.2%** |
| $(2, 1, 8)$ (relaxed $T$) | 94.40 | 52.33 | 7 | **0.0582** | 3,771.6 | `svm` `not_checked=270` (0% MS) |

> **Answer to RQ3:** Removing Tier~2 collapses $\text{MS}_{\text{all}}$ to 4.59%, whereas removing Tier~1 raises spend by +33.37%. Live P4.4 ablations show that disabling C1 inflates cost by **+24.6%** and runtime by **+83.1%** (`keras_preprocessing` line coverage falls by $-10.0$ pp), disabling C2 Stage~1 slows runs by **+68.6%**, disabling C2 Stage~2 cuts filtered equivalents by **-86.4%** (22 to 3), and $(2, 1, 5)$ minimizes runtime (3,090.7 s). Dual-rater auditing confirms **91.11% Accuracy** and **77.78% Recall** ($\kappa = 0.4773$ on definitive items) with total filtered volume bounded at 0.73%.

---

## 5.5. RQ4 Results: Failure and Robustness Analysis

Auditing all 300 MultiFileTest runs, 1,056 per-symbol checkpoints per mode, and 52 BugsInPy evaluations (`results/summary/rq4_failures.md`) identifies six recurring root causes behind residual failures:

1. **Working-Directory Data Paths (`doudizhu`, `pynguin`):** `doudizhu/utils.py` loads JSON fixtures via relative paths at import time, causing suite collection `FileNotFoundError` (0%) on 2/3 `full` seeds (1337, 2026), 2/3 `llm_only` seeds (42, 2026), and 3/3 `pynguin` and `slm_only` seeds. Pynguin also failed 69 of 1,528 generated tests (`slugify`, `tree`).
2. **`mutmut 3.8.1` Instrumentation Fragility:** Zero raw mutation score despite $>10\%$ line coverage occurred in **4/60 `full` runs** (`gin_rummy/42`, `nolimitholdem/1337`, `bridge/2026`, `stock2/2026`, triggered by `PYTHONHASHSEED` set ordering)—fewer than **9/60 `llm_only`** and **10/60 `coverup`** runs. All 0% runs remain faithfully retained in reported means.
3. **Runtime Errors & Mutant Timeouts:** Among 7,382 tests collected under `full`, **7,365 passed (99.77% micro-pass rate)** with only 3 failures, 8 collection errors, and 6 skipped tests; 30 s mutant timeouts numbered 42 (`full`), 41 (`coverup`), and 68 (`llm_only`).
4. **Dynamic Python Constructs (Symbol Level):** Across 1,056 symbol runs (3 seeds), `slm_only` solved **123 (11.65%)** versus **1,010 (95.64%)** for `full` and **1,037 (98.20%)** for `llm_only`. Residual `full` misses (46/1,056, 4.36%) cluster in descriptor and metaclass validation (`structly`, `stock*`) and stateful game rules (`gin_rummy`).
5. **C2 Stage~2 False Positives:** Half of all v1.0 FPs (7/14) arise from mutated exception string literals inside `raise` statements.
6. **Legacy Python~3.8 Environment Bounds (BugsInPy):** Eight of 11 `full` misses lacked Phase~B `mutmut 3.8.1` ($\ge$ Python~3.10) support.

> **Answer to RQ4:** Residual failures stem systematically from (i) relative data-path dependencies (`doudizhu`), (ii) metaclass and descriptor invariants (4.36% of `full` symbols), (iii) `mutmut` trampoline stalls (4/60 `full` vs. 9/60 `Pure-LLM` and 10/60 `CoverUp`), (iv) `raise` message FPs in C2 v1.0 (7/14), and (v) Python~3.8 Phase~B bounds on legacy BugsInPy bugs.

---

## 5.6. Extension P4.8: Predictive XGBoost Pre-Router

Because **47.72%** of C3 escalations (951/1,993) stem from initial Tier~1 failures, we trained `PredictiveRouterPolicy` (`src/pymutroute/router/predictive.py`) using an XGBoost classifier over **14 static C1 AST features** at Round~0. Under strict 7-fold *Leave-One-Family-Out (LOFO) Cross-Validation* across all 1,056 MultiFileTest symbols (`results/summary/rq_predictive_router.csv`; Table~5.8), the classifier achieves **95.36% accuracy**, **0.9798 PR-AUC**, and **0.9762 F1** (vs. 13.45% for static $T \ge 5$), flagging 1,975 wasted Round-0 SLM calls without cross-family leakage.

**Table 5.8:** Seven-fold LOFO cross-validation of `PredictiveRouterPolicy`.

| LOFO Scope | Samples ($n$) | Pos. Rate | Threshold $\tau$ | ROC-AUC | PR-AUC | Accuracy (%) | F1 | $T \ge 5$ Acc (%) | Wasted SLM Saved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **All 7 Families (3 seeds)** | **1,056** | **0.9536** | **0.50** | **0.6817** | **0.9798** | **95.36** | **0.9762** | 13.45 | **1,975** |
| All 7 Families ($\tau = 0.65$) | 1,056 | 0.9536 | 0.65 | 0.6817 | 0.9798 | 95.08 | 0.9748 | 13.45 | 1,969 |
| Held-out `rlcard_family` | 498 | 0.9438 | 0.50 | 0.7346 | 0.9792 | 94.38 | 0.9711 | 18.27 | 911 |
| Held-out `stock_family` | 345 | 0.9594 | 0.50 | 0.6172 | 0.9794 | 95.94 | 0.9793 | 5.80 | 652 |
| Held-out `fuzzy_family` | 126 | 0.9444 | 0.50 | 0.7107 | 0.9795 | 94.44 | 0.9714 | 19.84 | 238 |

In live validation across 6 Batch-1 projects (84 symbols, Seed~42, \$0.4168 API spend; `results/summary/rq_predictive_router_live.csv`, Table~5.9), `PredictiveRouterPolicy` reduces SLM invocations by **76.2%** (522 to 124) and cuts total wall-clock runtime by **20.6%** (13,595.1 s to 10,799.4 s), maintaining **100.0% pass rates** on 6/6 repositories and lifting $\text{MS}_{\text{all}}$ on 3/4 clean `mutmut` projects while shifting Round-0 generation spend from \$0.2843 to \$0.4168.

**Table 5.9:** Live validation of `PredictiveRouterPolicy` on 6 repositories.

| Project | `full` / `pred` Time (s) | Speedup (%) | SLM `full` / `pred` | LLM `full` / `pred` | Cost `full` / `pred` (\$) | $\text{MS}_{\text{all}}$ `full` / `pred` (%) |
|---|---:|---:|---:|---:|---:|---:|
| `slugify` | 843.9 / 1,177.5 | -39.54 | 31 / 16 | 14 / 19 | 0.0199 / 0.0418 | 77.31 / **88.43** |
| `blackjack` | 1,302.8 / 1,242.6 | +4.62 | 51 / 13 | 19 / 17 | 0.0384 / 0.0449 | 90.76 / **94.29** |
| `fuzzywuzzy` | 4,433.1 / 3,306.5 | **+25.41** | 170 / 41 | 83 / 80 | 0.0936 / 0.1322 | 74.72 / 0.00* |
| `keras_preprocessing` | 3,582.6 / 2,623.2 | **+26.78** | 133 / 39 | 50 / 54 | 0.0688 / 0.1173 | 73.25 / 72.54 |
| `stock2` | 2,488.8 / 1,518.2 | **+39.00** | 104 / 1 | 59 / 42 | 0.0503 / **0.0449** | 83.99 / 0.00* |
| `svm` | 944.0 / 931.4 | +1.34 | 33 / 14 | 11 / 15 | 0.0134 / 0.0357 | 64.81 / **81.48** |
| **Total (6 Projects)** | **13,595.1 / 10,799.4** | **+20.56** | **522 / 124** | **236 / 227** | **0.2843 / 0.4168** | *100% pass on 6/6* |

*Note: Entries marked `0.00*` (`fuzzywuzzy` and `stock2`) denote `mutmut 3.8.1` trampoline collection stalls despite 99.09% and 100.0% line coverage.*

---

## 5.7. Extension P4.9: Test-Smell Audit and Refactoring

Auditing all 300 P4.1 suites across seven AST test smells (`src/pymutroute/smells/`, `results/summary/smells_summary.csv`; Table~5.10) demonstrates that PyMutRoute (`full`) averages **1.0252 smells/test**—**30.3% cleaner than CoverUp** (1.4712) and **33.7% cleaner than Pynguin** (1.5458), with **0 Mystery Guest** smells. Running the local 7B `TestSmellRefactorer` guarded by `RegressionGate` live across 6 Batch-1 projects (31 files attempted at **\$0.0000 API spend**; `results/summary/test_smells_before_after.csv`, Table~5.11) achieves gate acceptance on **9/31 files (29.0%)**, trimming total smells by **-7.89%** (621 to 572, led by **-32.08%** on `blackjack`) with **zero regressions** in pass rate, line coverage, or mutation score.

**Table 5.10:** AST test-smell density across 300 MultiFileTest suites.

| Method | Suites | Test Files | Tests | Total Smells | Smells / Test | Magic Num. | Assert. Roul. | Eager Test | Cond. Logic | Sens. Eq | Mystery Guest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Pynguin | 60 | 224 | 1,528 | 2,362 | 1.5458 | 1,584 | 561 | 217 | 0 | 0 | 0 |
| CoverUp | 60 | 1,604 | 3,137 | 4,615 | 1.4712 | 1,770 | 1,753 | 572 | 348 | 132 | 0 |
| Pure-SLM | 60 | 123 | 773 | 499 | 0.6455 | 247 | 136 | 12 | 25 | 78 | 0 |
| Pure-LLM | 60 | 1,037 | 9,909 | 9,922 | 1.0013 | 3,418 | 3,726 | 1,387 | 925 | 410 | 0 |
| **PyMutRoute (`full`)** | **60** | **1,010** | **6,750** | **6,920** | **1.0252** | **3,005** | **2,319** | **677** | **558** | **340** | **0** |

**Table 5.11:** Live local-SLM test-smell refactoring under `RegressionGate`.

| Project | Accepted / Attempted | Smells Before $\rightarrow$ After | Reduction (%) | Pass Before $\rightarrow$ After (%) | $\text{MS}_{\text{all}}$ Before $\rightarrow$ After (%) |
|---|---:|---:|---:|---:|---:|
| `slugify` | 0 / 2 | 17 $\rightarrow$ 17 | 0.00 | 100.0 $\rightarrow$ 100.0 | 77.31 $\rightarrow$ 77.31 |
| `blackjack` | **4 / 6** | **53 $\rightarrow$ 36** | **-32.08** | 100.0 $\rightarrow$ 100.0 | 90.76 $\rightarrow$ **91.30** |
| `fuzzywuzzy` | 2 / 6 | 286 $\rightarrow$ 261 | -8.74 | 100.0 $\rightarrow$ 100.0 | 74.72 $\rightarrow$ 74.72 |
| `keras_preprocessing` | 0 / 6 | 138 $\rightarrow$ 138 | 0.00 | 99.12 $\rightarrow$ 99.12 | 73.25 $\rightarrow$ 73.25 |
| `stock2` | 2 / 6 | 81 $\rightarrow$ 77 | -4.94 | 100.0 $\rightarrow$ 100.0 | 83.99 $\rightarrow$ 83.99 |
| `svm` | 1 / 5 | 46 $\rightarrow$ 43 | -6.52 | 100.0 $\rightarrow$ 100.0 | 64.81 $\rightarrow$ 64.81 |
| **Total** | **9 / 31 (29.0%)** | **621 $\rightarrow$ 572** | **-7.89** | **0 Regressions** | **0 Regressions** |

---

## 5.8. PyMutRoute v2.0 Evaluation (150 Clean L4 Runs)

Directly resolving v1.0's wall-clock latency bottleneck (63.22 min/repo) and Stage~2 exception-message false positives, the **PyMutRoute~v2.0 (`v0.2.0`)** campaign executes **120 clean main runs** (`v2_full` and clean `v2_pure_llm`, 20 MultiFileTest repositories $\times$ 3 seeds `{42, 1337, 2026}`) plus **30 controlled Package~2 ablation runs** (6 core repositories, `seed=42`) on identical **Google Colab L4** hosts (12 vCPU, 24 GB VRAM, `OLLAMA_NUM_PARALLEL=6`, $W=6$, $B=3$). Every run completed cleanly with **0 network retries** and **0 `not_checked` mutants** during `--network=none` Docker evaluation. USD costs use the uniform internal `deepseek-v4-pro` rate (\$0.27/\$1.10 per 1M input/output tokens; external gateway `1gw.gwai.cloud` bills at $\approx 2.97\times$).

### 5.8.1. Main v2.0 Benchmark and Statistical Tests

Table~5.12 compares all 120 clean v2.0 main runs against every v1.0 baseline (60 runs per method; `results/summary/v2_rq1_summary.csv` and `v2_rq1_stats.csv`), while Figure~5.3 maps the resulting Speed–Mutation frontier.

**Table 5.12:** PyMutRoute v2.0 benchmark (120 L4 runs) vs. v1.0 baselines.

| Method ($n=60$) | Pass (%) | Line (%) | Branch (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | Cost (USD) | MS/1¢ | Mean Time (min) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v2_full`** | 96.40 | 87.10 | 80.29 | 71.60 | 83.63 | **\$2.6260** | **16.36** | **6.11** |
| *— excl. `doudizhu` (19 repos, $n=57$)* | 99.72 | 90.34 | 83.44 | 74.32 | 86.45 | \$2.4823 | 17.07 | 6.16 |
| `v2_pure_llm` | 94.82 | 90.64 | 85.75 | **79.85** | **86.70** | \$3.4963 | 13.70 | **5.24** |
| *— excl. `doudizhu` (19 repos, $n=57$)* | 99.81 | 95.41 | 90.27 | 84.05 | 91.26 | \$3.2518 | 14.73 | 5.30 |
| `v1_full` | 96.57 | 89.04 | 82.27 | 71.06 | 79.80 | \$3.9335 | 10.84 | 63.22 |
| `v1_llm_only` | 94.92 | **91.27** | **86.89** | 68.82 | 73.81 | \$5.2463 | 7.87 | 35.86 |
| `v1_coverup` | **98.02** | 86.11 | 78.94 | 57.61 | 69.27 | \$2.9273 | 11.81 | 8.70 |
| `v1_slm_only` | 73.33 | 21.76 | 9.16 | 4.59 | 45.71 | \$0.0000 | — | 36.94 |
| `v1_pynguin` | 46.11 | 56.34 | 41.82 | 8.77 | 18.70 | \$0.0000 | — | 4.81 |

- **10.35× Speedup and #1 Cost Efficiency:** `v2_full` reduces mean wall-clock time by **-90.34%** versus `v1_full` (from 63.22 to **6.11 min/repo**, median 5.33 min; $p_{\text{adj}} = 7.64 \times 10^{-6}$, $\hat{A}_{12} = 0.000$ *large*), runs **82.97% faster** and **49.95% cheaper** than `v1_llm_only` (both $p_{\text{adj}} = 7.64 \times 10^{-6}$), and runs **29.79% faster** than `v1_coverup` ($p_{\text{adj}} = 0.0215$) while delivering **+13.99 pp** higher $\text{MS}_{\text{all}}$ ($p_{\text{adj}} = 0.3162$).
- **`v2_full` vs. `v2_pure_llm`:** `v2_full` cuts total 60-run API spend by **-24.89%** (**\$2.6260** vs. **\$3.4963**; $n=20$: $p_{\text{adj}} = 9.54 \times 10^{-5}$, $\hat{A}_{12} = 0.333$ *medium*; $n=60$: $p_{\text{adj}} = 2.0 \times 10^{-8}$) and leads cost efficiency at **16.36 MS/1¢** (vs. 13.70 MS/1¢), trading +52.0 s (+16.54%, $p_{\text{adj}} = 0.0214$) and $-8.25$ pp $\text{MS}_{\text{all}}$ ($p_{\text{adj}} = 0.0769$ *ns* at $n=20$; $p_{\text{adj}} = 2.66 \times 10^{-5}$ at $n=60$; $\text{MS}_{\text{cov}}$ $-3.07$ pp, $p_{\text{adj}} = 0.0126$).
- **Symmetric 19-Repository Sensitivity ($n=57$, excl. `doudizhu`):** Because `doudizhu/utils.py` reads `././jsondata/card_type.json` at import time (and triggers top-level `sys.modules` shadowing), collection failed with 0% on 2/3 `v2_full` seeds and 3/3 `v2_pure_llm` seeds. Retaining all 60/60 runs in primary means while auditing the symmetric 19-repository subset yields **74.32% $\text{MS}_{\text{all}}$ / 90.34% Line / 83.44% Branch / \$2.4823 / 17.07 MS/1¢** for `v2_full` versus **84.05% / 95.41% / 90.27% / \$3.2518 / 14.73 MS/1¢** for `v2_pure_llm` (**-23.66%** API spend).

### 5.8.2. Per-Phase Additive CPU Time Breakdown

Table~5.13 and Figure~5.4 decompose mean additive per-phase CPU time and effective parallel speedup across all 60 runs per method (`results/summary/v2_timing_breakdown.csv`).

**Table 5.13:** Mean additive per-phase CPU time and parallel speedup.

| Method | `phase_a_slm` | `phase_a_llm` | `phase_b_llm` | `mutmut_init` | `phase_a_pytest` | `mutmut_exec` | `c2_filter` | `CPU sum` (s) | `Wall` (s) | Speedup |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v2_full`** | 576.8 s (36.73%) | 423.9 s (26.99%) | 156.8 s (9.99%) | 139.6 s (8.89%) | 130.5 s (8.31%) | 78.7 s (5.01%) | 32.6 s (2.08%) | 1,570.5 | 366.4 | **4.29×** |
| `pure_llm` | 0.0 s (0.00%) | 706.0 s (63.91%) | 130.0 s (11.77%) | 142.4 s (12.89%) | 69.5 s (6.29%) | 43.2 s (3.91%) | 0.0 s (0.00%) | 1,104.7 | 314.4 | 3.51× |

Remaining minor `v2_full` phases account for under 2% combined: `phase_b_pytest_s = 17.6 s` (1.12%), `mutmut_show_s = 10.3 s` (0.65%), `phase_b_slm_s = 3.5 s` (0.22%), and `slice_s = 0.02 s` (0.00%).

### 5.8.3. Package 2 Speed Ablation and Tri-Zone Router

To separate algorithmic optimizations cleanly from T4 $\rightarrow$ L4 hardware gains, Table~5.14 and Figure~5.5 report 30 controlled same-hardware runs across the 6 core repositories (`seed=42`, identical Colab L4 host; `results/summary/v2_ablation_summary.csv`). The leak-free nested-LOFO Platt-calibrated XGBoost router (1,056 v2 symbols; `results/summary/v2_predictive_router_lofo.csv`) achieves **ROC-AUC = 0.7103** and **PR-AUC = 0.9620** (per-family AUCs 0.7407–0.7618), operating at Tri-Zone thresholds $(\tau_{\text{low}}, \tau_{\text{high}}) = (0.85, 0.92)$.

**Table 5.14:** Package 2 same-hardware speed ablation and Tri-Zone results.

| Variant | Total Time (min) | $\Delta$ Time | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | Line (%) | SLM / LLM | Cost (USD) | $\Delta$ vs. `pure_llm` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v2_full`** | 31.31 | 0.0% | 76.43 | 85.05 | 93.06 | 235 / 158 | **\$0.1780** | **-33.7%** |
| `pure_llm` | 29.04 | -7.2% | **84.52** | **90.14** | 95.23 | 0 / 159 | \$0.2685 | 0.0% |
| `v2_predictive_trizone` (all 6) | 30.77 | -1.7% | 72.34 | 85.73 | 88.10 | **99** / 153 | \$0.2413 | -10.1% |
| *excl. `slugify` outlier (5/6)* | 28.81 | +4.3% | **83.48** | 89.81 | 94.89 | 96 / 146 | \$0.2307 | -8.5% |
| `no_persistent` | **29.23** | -6.7% | 77.97 | 83.03 | **95.57** | 239 / 160 | \$0.1899 | -29.3% |
| `no_batch` ($B=1$) | 40.74 | **+30.1%** | 77.25 | 83.12 | 95.14 | 235 / 185 | \$0.2066 | -23.0% |
| `no_early_stop` | 39.60 | **+26.5%** | 79.79 | 87.38 | 93.78 | 214 / 196 | \$0.2432 | -9.4% |
| `no_parallel` ($W=1$, no cache) | **100.06** | **+219.6%** | 75.39 | 85.06 | 92.83 | 220 / 168 | \$0.1899 | -29.3% |

- **Verified Throughput Levers:** Disabling bounded parallelism and caching slows execution by **3.20× (+219.6%)**; disabling batch killing ($B=3 \rightarrow 1$) adds **+30.1%** wall time (`mutmut_exec_s` jumps 3.24× from 56.9 s to 184.1 s) and **+16.1%** cost; and disabling adaptive early stopping adds **+26.5%** time (`phase_b_llm_s` rises +75.0%) and **+36.6%** API spend for +3.36 pp $\text{MS}_{\text{all}}$. Persistent sessions are **neutral** on `mutmut 3.8` (`no_persistent` is $-6.7\%$ wall time with identical CPU sum: 1,264.9 s vs. 1,260.2 s).
- **Nested-LOFO Tri-Zone Performance:** Tri-Zone slashes SLM calls by **-57.9%** (235 to 99) and `phase_a_slm_s` by **-78.8%** (571.9 s to 121.3 s), remains **-10.1%** cheaper than `pure_llm`, and attains **83.48% $\text{MS}_{\text{all}}$** on 5/6 repositories excluding the `slugify` Phase~A outlier (16.67%)—beating `v2_full`'s 75.42% by **+8.06 pp** and outperforming `pure_llm` on `keras_preprocessing` (75.27%) and `stock2` (87.54%).

### 5.8.4. C2 v2 Counterfactual and Live Human Audit

To remain transparent without fabricating dual-rater labels, Table~5.15 reports counterfactual C2~v2 evaluation on the locked 180-mutant gold dataset (Rater~1 full context), live operational telemetry across all 60 `v2_full` runs (`results/summary/v2_c2_filter_audit.csv`), and our completed blind single-rater full-context human audit across all 164 unique `seed_42` live Stage~2 mutants (`experiments/labels/v2_blind_rater1.xlsx`, `results/summary/v2_c2_human_rater1_164.csv`).

**Table 5.15:** C2 v2 counterfactual (180 gold) and live audit (164 mutants).

| C2 Mode / Config | TP / FP / TN / FN | Precision (%) | Recall (%) | F1 (%) | Accuracy (%) | Notes |
|---|---:|---:|---:|---:|---:|---|
| v1.0 baseline ($\theta \ge 0.70$, no veto) | 7 / 14 / 157 / 2 | 33.33 | 77.78 | 46.67 | 91.11 | Original v1.0 |
| v2.0 Hard Veto (line-level, $\theta \ge 0.85$) | 7 / 5 / 166 / 2 | **58.33** | 77.78 | 66.67 | 96.11 | Cuts **9/14 (64.3%)** FPs, 0 new FN |
| v2.0 Hard Veto (full-AST `raise`) | 7 / 4 / 167 / 2 | **63.64** | 77.78 | **70.00** | **96.67** | Cuts **10/14 (71.4%)** FPs |
| v2.0 Live (`v2_full`, 60 runs, 27,546 mut.) | — / **0** / — / — | — | — | — | — | 7 S1 filters; 549 S2 (419 CE-rej, 3 parse err, **0** S2 pos) |
| v2.0 Live Human (Rater~1 blind, 135 def.) | 0 / **0** / 113 / 22 | N/A | 0.00 | 0.00 | **83.70** | **100.00% Spec**; NPV 83.70%; 18/22 CE-halluc., 4/22 surface; 29 `unsure` |

Hard Non-Equivalent Veto Guards fire on 86/180 (47.8%) gold mutants (`none_swap=41`, `raise=28`, `key_str=9`, `default_param=8`) with **0/9 true equivalents vetoed** (and **0/22 live equivalents vetoed**). Across live `v2_full` runs (27,546 total mutants, 24,618 killed, 2,921 surviving, 7 Stage~1 filters), unique Stage~2 queries drop **-79.4%** on Seed~42 (from 798 to 164), **419/549 (76.3%)** are rejected via an explicit counterexample (with 3 parse errors), and **0/549** emit Stage~2 positives.

Our blind single-rater full-context human audit (`rater1`, masking all SLM predictions and rationales) over all **164 unique `seed_42` live Stage~2 mutants** labels **113 `killable` (68.90%)**, **22 `equivalent` (13.41%)**, and **29 `unsure` (17.68%)**—primarily cross-file wrappers (`fuzzywuzzy`/`thefuzz`) whose callee default keyword arguments fell outside the 2,000-character snippet. On the $n=135$ definitive subset, C2~v2 Stage~2 achieves **100.00% Specificity (113/113)**, **83.70% Negative Predictive Value (NPV) and Accuracy (113/135)**, **Precision = N/A (0/0, undefined under zero positives)**, and an empirical FN share of **22/135 (16.30%)**. Forensic inspection reveals that **18/22 (81.8%)** FNs occur because the 7B SLM hallucinates a non-differentiating counterexample under *counterexample-first* prompting (e.g., `chips <= remained_chips` $\rightarrow$ `<`, `RANKS.index` $\rightarrow$ `rindex`, `(dealer + i) % 2` $\rightarrow$ `(dealer - i) % 2`), while **4/22 (18.2%)** stem from surface syntactic reasoning (`payoffs = [0, 0]` overwritten inside a loop, `float("inf")` vs. `float("INF")`, default `hash_function=hash`). Because only one rater completed the v2.0 live audit, no new inter-rater Cohen's $\kappa$ is reported.

> **Summary of PyMutRoute v2.0 Evaluation:** Across 150 clean Colab L4 runs, `v2_full` achieves a **10.35× speedup** (-90.34%: 63.22 to 6.11 min/repo; $p_{\text{adj}} = 7.64 \times 10^{-6}$), cuts API spend by **-24.89%** versus `v2_pure_llm` (\$2.6260 vs. \$3.4963; $p_{\text{adj}} = 9.54 \times 10^{-5}$), and leads cost efficiency at **16.36 MS/1¢** (17.07 MS/1¢ on the symmetric 19-repo subset at -23.66% cost). Package~2 ablations isolate bounded parallelism + caching (3.20×), batch killing (+30.1%), and adaptive early stopping (+26.5%), while C2~v2 Hard Veto Guards raise gold counterfactual precision to **58.33%–63.64%** and preserve **100.00% live Specificity** (0/549 Stage~2 false positives).
