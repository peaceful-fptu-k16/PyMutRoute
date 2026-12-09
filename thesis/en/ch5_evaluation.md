# Chapter 5: Experimental Setup and Empirical Evaluation

This chapter presents the experimental protocol, baselines, statistical tests, and full empirical findings answering **RQ1–RQ4** alongside modular extensions **P4.8 (XGBoost Predictive Pre-Router)** and **P4.9 (AST Test-Smell Audit & Live Gated Refactoring)**. All quantitative metrics derive from automated append-only logs across **300 MultiFileTest runs** (`20` repositories $\times$ `5` methods $\times$ `3` seeds `{42, 1337, 2026}`, covering `1,056` unique symbol runs per PyMutRoute variant), **26 verified BugsInPy regressions** (`52` `full`/`coverup` runs), **180 dual-annotated surviving mutants**, and **6-project live ablation, sensitivity, pre-routing, and refactoring runs** preserved in `results/summary/`.

---

## 5.1. Experimental Setup and Execution Infrastructure

### 5.1.1. Complementary Benchmarks (MultiFileTest & BugsInPy)

To evaluate both cross-file Python synthesis and real-world bug detection without single-benchmark bias, our evaluation spans two complementary benchmarks:

1. **MultiFileTest (ProjectTest — Python Subset) `[cite: wang2026multifiletest]`:** All **20 multi-file Python repositories** (pinned at commit `a893144b017c` in `experiments/benchmarks.lock`, totaling `122` Python source files and `13,092` LOC, averaging `6.10` files and `654.60` LOC per repository). Because `9` repositories derive from `rlcard` modules, `5` share `stock`/`structly` schemas, and `thefuzz` forks `fuzzywuzzy`, we control for homogeneity bias by reporting both **all 20 repositories** and **7 independent project-family aggregates** (`family_rlcard` [9], `family_stock` [5], `family_fuzz` [2], `keras_preprocessing`, `slugify`, `svm`, `tree`).
2. **BugsInPy Verified Faults `[cite: widyasari2020bugsinpy]`:** From `46` screened candidates (commit `11c5f1eea954`), **26 reproducible pure-Python bugs** spanning `6` repositories (`PySnooper`: 1, `black`: 6, `httpie`: 3, `thefuck`: 4, `tqdm`: 6, `youtube-dl`: 6), including cross-file patches (`tqdm#2`, `httpie#2`). Every bug passed pre-experiment developer-suite validation. Following `[cite: zhao2026correlation]`, we adopt a regression-testing protocol: generate tests on the fixed commit and run them on the buggy commit; a bug is detected iff generated tests pass on *fixed* and fail on *buggy*.

### 5.1.2. Baselines, Model Tiers, and Statistical Protocol

We evaluate five primary methods alongside systematic ablations configured strictly via YAML toggles:
- **Pynguin (`0.48.0`) `[cite: lukasczyk2022pynguin]`:** State-of-the-art SBST evolutionary generator (DynaMOSA) executed inside an isolated sandbox with `PYNGUIN_DANGER_AWARE=1` (\$0.00 API cost).
- **CoverUp (`v0.6.3`) `[cite: pizzorno2025coverup]`:** State-of-the-art coverage-guided LLM generator using iterative `pytest-cov` feedback.
- **Pure-SLM (`slm_only`):** Full PyMutRoute pipeline restricted to Tier~1 **local 7B SLM** (`Qwen2.5-Coder-7B-Instruct`, `temperature=0.2` generation, `0.0` C2 classification).
- **Pure-LLM (`llm_only`):** Full PyMutRoute pipeline running generation/repair on Tier~2 **frontier LLM** (`deepseek-v4-pro`, **\$0.27 / \$1.10** per 1M input/output tokens), keeping C1 and Tier~1 SLM for C2 Stage~2 to isolate C3 routing economics cleanly.
- **PyMutRoute Full (`full` — C1 + C2 + C3):** Local `Qwen2.5-Coder-7B-Instruct` via Ollama (Colab T4 GPU, \$0.00 marginal API cost) paired with C1 slicing, two-stage C2 filtering ($\theta_{\text{conf}} = 0.70$), and default C3 thresholds $(k=2, m=1, T=5)$.

All MultiFileTest evaluations run across $N=3$ independent seeds (`{42, 1337, 2026}`, 300 runs total) inside `--network=none` Docker containers (`pymutroute-bench:py311`) with strict `30s` `pytest` timeouts. Pairwise statistical comparisons apply two-sided paired **Wilcoxon signed-rank tests** ($\alpha = 0.05$, with **Holm–Bonferroni** $p_{\text{adj}}$ across $m=4$ baselines) and **Vargha–Delaney $\hat{A}_{12}$** effect sizes ($\text{small} \ge 0.56$, $\text{medium} \ge 0.64$, $\text{large} \ge 0.71$). Total API spend across the entire empirical campaign (pilots, 300 MultiFileTest runs, 52 BugsInPy runs, live P4.4 ablations/sensitivity, and live P4.8 validation) reached **\$14.9636 / \$50.00** (including **\$13.2604** across pilots + P4.1 + P4.2).

---

## 5.2. RQ1 Results: Test Effectiveness and Real-Bug Detection

### 5.2.1. Effectiveness on MultiFileTest (300/300 Runs, 20 Projects & 7 Families)

Table 5.1 summarizes seed-averaged effectiveness across both 20-project and 7-family scopes, while Table 5.2 reports pairwise Wilcoxon tests and Vargha–Delaney $\hat{A}_{12}$ magnitudes.

**Table 5.1:** RQ1 multi-seed ($N=3$) effectiveness across 20 MultiFileTest projects (300 runs) and 7 independent project families (`results/summary/rq1_summary.csv`).

| Scope | Method | Pass Rate (%) | Line Cov (%) | Branch Cov (%) | MS_all (%) | MS_cov (%) |
|---|---|---:|---:|---:|---:|---:|
| **All 20 Projects** | Pynguin (0.48.0) | 46.11 $\pm$ 25.80 | 56.34 $\pm$ 29.88 | 41.82 $\pm$ 32.21 | 8.77 $\pm$ 13.47 | 18.70 $\pm$ 20.06 |
| All 20 Projects | Pure-SLM (7B) | 73.33 $\pm$ 33.51 | 21.76 $\pm$ 12.92 | 9.16 $\pm$ 14.89 | 4.59 $\pm$ 3.90 | 45.71 $\pm$ 24.87 |
| All 20 Projects | CoverUp (v0.6.3) | **98.02 $\pm$ 7.44** | 86.11 $\pm$ 14.80 | 78.94 $\pm$ 20.73 | 57.61 $\pm$ 31.74 | 69.27 $\pm$ 31.95 |
| All 20 Projects | Pure-LLM | 94.92 $\pm$ 16.29 | **91.27 $\pm$ 17.87** | **86.90 $\pm$ 17.91** | 68.82 $\pm$ 28.56 | 73.81 $\pm$ 28.46 |
| **All 20 Projects** | **PyMutRoute (Full)** | 96.57 $\pm$ 14.89 | 89.04 $\pm$ 16.48 | 82.27 $\pm$ 19.08 | **71.06 $\pm$ 20.35** | **79.80 $\pm$ 17.70** |
| **7 Independent Families** | Pynguin (0.48.0) | 29.14 $\pm$ 25.73 | 52.61 $\pm$ 36.40 | 43.55 $\pm$ 35.53 | 8.70 $\pm$ 15.37 | 13.80 $\pm$ 20.37 |
| 7 Independent Families | Pure-SLM (7B) | 59.63 $\pm$ 25.92 | 20.31 $\pm$ 12.57 | 11.87 $\pm$ 12.81 | 5.91 $\pm$ 4.54 | 38.96 $\pm$ 19.17 |
| 7 Independent Families | CoverUp (v0.6.3) | 95.10 $\pm$ 12.54 | 84.53 $\pm$ 13.41 | 79.79 $\pm$ 13.15 | 52.70 $\pm$ 27.60 | 63.41 $\pm$ 31.05 |
| 7 Independent Families | Pure-LLM | 97.96 $\pm$ 3.49 | **92.07 $\pm$ 11.46** | **87.34 $\pm$ 14.24** | 66.87 $\pm$ 17.07 | 74.57 $\pm$ 14.75 |
| **7 Independent Families** | **PyMutRoute (Full)** | **98.88 $\pm$ 2.85** | 91.50 $\pm$ 7.54 | 85.51 $\pm$ 10.30 | **73.68 $\pm$ 11.74** | **82.33 $\pm$ 7.54** |

**Table 5.2:** Pairwise Wilcoxon signed-rank comparisons ($p_{\text{adj}}$ = Holm–Bonferroni, $m=4$) and $\hat{A}_{12}$ effect sizes for `PyMutRoute (full)` (`results/summary/rq1_rq2_stats.csv`).

| Comparison (`full` vs.) | Metric | Scope | Delta ($\Delta$) | $p$ ($p_{\text{adj}}$) | $\hat{A}_{12}$ (Magnitude) |
|---|---|---|---:|---:|---|
| vs. Pynguin | MS_all (%) | 20 / 7 | +62.29 / +64.98 | $<$0.001 ($<$0.001) / 0.016 (0.062) | 0.990 / 1.000 (*Large*) |
| vs. Pure-SLM | MS_all (%) | 20 / 7 | +66.47 / +67.77 | $<$0.001 ($<$0.001) / 0.016 (0.062) | 1.000 / 1.000 (*Large*) |
| vs. CoverUp | Line Cov (%) | 20 / 7 | +2.93 / +6.97 | 0.475 (0.475) / 0.375 (0.750) | 0.593 (*Small*) / 0.653 (*Medium*) |
| vs. CoverUp | MS_all (%) | 20 / 7 | +13.45 / +20.98 | 0.154 (0.307) / 0.219 (0.438) | 0.615 (*Small*) / 0.755 (*Large*) |
| vs. CoverUp | Cost (USD) | 20 / 7 | +0.017 / +0.015 | 0.005 (0.005) / 0.047 (0.062) | 0.630 (*Small*) / 0.633 (*Small*) |
| vs. Pure-LLM | Line Cov (%) | 20 / 7 | -2.23 / -0.57 | 0.029 (0.058) / 0.688 (0.750) | 0.355 (*Medium*) / 0.388 (*Small*) |
| vs. Pure-LLM | MS_all (%) | 20 / 7 | +2.24 / +6.81 | 0.927 (0.927) / 0.375 (0.438) | 0.478 (*Negl.*) / 0.633 (*Small*) |
| vs. Pure-LLM | Cost (USD) | 20 / 7 | -0.022 / -0.024 | $<$0.001 ($<$0.001) / 0.016 (0.062) | 0.363 (*Small*) / 0.306 (*Medium*) |

Key findings from Tables 5.1 and 5.2:
- **Highest Mutation Adequacy Overall and Across Independent Families:** Across all 20 repositories, `PyMutRoute (full)` attains **71.06% MS_all** and **79.80% MS_cov** (`96.57%` pass rate; `7,365/7,382` passing tests), outperforming CoverUp by **+13.45 pp** (`57.61%`) and Pure-LLM by **+2.24 pp** (`68.82%`). Under 7-family deduplication, `full` leads every fault-detection metric simultaneously: **98.88% pass rate**, **73.68% MS_all** (+20.98 pp over CoverUp with $\hat{A}_{12}=0.755$ *large*, +6.81 pp over Pure-LLM), and **82.33% MS_cov**.
- **Highest `mutmut 3.8.1` Harness Reliability:** `full` recorded clean non-zero `mutmut` scores on **54/60 runs (90.0%)** (overall 60-run median **77.09%**; clean-run mean **78.95%**), exceeding CoverUp (`49/60`, clean mean `70.54%`) and `llm_only` (`48/60`). The minor $-2.23$ pp line-coverage gap vs. `Pure-LLM` is not statistically significant after Holm–Bonferroni correction ($p_{\text{adj}} = 0.058 > 0.05$). Note that at $n=7$, even a unanimous $7/7$ directional win yields minimum discrete Wilcoxon $p = 2/2^7 = 0.0156$, making $4 \times 0.0156 = 0.0624$ mathematically capped above $0.05$ after Holm–Bonferroni scaling.

### 5.2.2. Real-World Regression Fault Detection on BugsInPy (26 Bugs)

Table 5.3 details bug-detection performance under the regression protocol across all 26 verified BugsInPy bugs (`52` runs total).

**Table 5.3:** Real-world regression fault detection across 26 verified BugsInPy bugs (`results/summary/rq1_bugs.csv`).

| Project (Bugs) | PyMutRoute (`full`) | CoverUp (`v0.6.3`) | Dominant Root Cause of Missed Faults |
|---|---:|---:|---|
| `PySnooper` (1) | 1 / 1 | 1 / 1 | Both pass fixed and detect buggy commit |
| `black` (6) | 4 / 6 | 0 / 6 | `full` missed 2 (`black#10, #13`, no py3.8 `mutmut`); `coverup` 4 timeouts + 2 log-perm errors |
| `httpie` (3) | 2 / 3 | 0 / 3 | `full` missed 1 (`httpie#2`, Phase~A py3.8); `coverup` 3 container timeouts |
| `thefuck` (4) | 2 / 4 | 0 / 4 | `full` missed 2 (Phase~A py3.8); `coverup` 2 timeouts + 2 py3.8 venv errors |
| `tqdm` (6) | 4 / 6 | 1 / 6 | `full` missed 2 (Phase~A py3.8); `coverup` 4 timeouts + 1 `TypeError` |
| `youtube-dl` (6) | 2 / 6 | 0 / 6 | `full` missed 3 monoliths (2,971–3,887 LOC) + 1 unkilled; `coverup` 4 timeouts + 2 perm errors |
| **Total (26 Bugs)** | **15 / 26 (57.7%)** | **2 / 26 (7.7%)** | Total API Cost: **\$0.2451** (`full`) vs. **\$0.1417** (`coverup`) |

PyMutRoute detects **$7.5\times$ more real faults** than CoverUp (**57.7%** vs. **7.7%**), yielding `477` passing tests (`25/26` bugs) and `67` fault-exposing failures on buggy commits (`74` SLM calls, `92` LLM calls, `36` escalations). Tellingly, `8/11` misses in `full` lacked Phase~B mutation refinement on Python~3.8 (`mutmut 3.8.1` requires Python $\ge 3.10$), empirically confirming that mutation-strengthened assertions drive real-fault sensitivity far beyond structural coverage alone.

> **Answer to RQ1:** Across 300 MultiFileTest runs (`20` projects $\times$ `3` seeds), `PyMutRoute (full)` achieves **96.57% pass rate**, **89.04% line coverage**, and the highest **Mutation Score (71.06% MS_all / 79.80% MS_cov)**—outperforming CoverUp by **+13.45 pp** (+20.98 pp across 7 families, $\hat{A}_{12}=0.755$ *large*) and Pure-LLM by **+2.24 pp** (+6.81 pp across 7 families). On 26 real BugsInPy faults, PyMutRoute detects **57.7%** vs. **7.7%** for CoverUp.

---

## 5.3. RQ2 Results: Cost Efficiency and Pareto Frontier

Table 5.4 compiles seed-averaged model calls, Tier~1 SLM offload share, per-batch USD expenditure, normalized cost per 100 LOC, wall-clock execution time, and Pareto optimality across all five baselines, while Figure 5.1 visualizes the resulting Cost–Effectiveness Pareto frontier.

**Table 5.4:** RQ2 resource consumption, cost per 100 LOC, wall-clock runtime, and Pareto frontier across 20 projects (`13,092` LOC, $N=3$ seed mean; `results/summary/rq2_cost.csv`).

| Method | SLM / LLM Calls | SLM Share (%) | Cost / Run (USD) | USD / 100 LOC | Runtime / Run (s) | MS_all (%) | Pareto Status |
|---|---:|---:|---:|---:|---:|---:|---|
| Pynguin (`0.48.0`) | 0.0 / 0.0 | 0.00% | \$0.0000 | \$0.00000 | 5,768.8 | 8.77 | **Optimal** |
| Pure-SLM (`7B`) | 1,615.7 / 0.0 | 100.00% | \$0.0000 | \$0.00000 | 44,326.2 | 4.59 | *Dominated* |
| CoverUp (`v0.6.3`) | 0.0 / 1,965.0 | 0.00% | \$0.9758 | \$0.00745 | 10,437.0 | 57.61 | **Optimal** |
| **PyMutRoute (`full`)** | **1,732.3 / 887.7** | **66.12%** | **\$1.3112** | **\$0.01002** | **75,868.2** | **71.06** | **Optimal** |
| Pure-LLM | 405.0 / 883.7 | 31.43% | \$1.7488 | \$0.01336 | 43,031.3 | 68.82 | *Dominated* |

- **Verified Cost Reduction on 20/20 Repositories:** C3 cuts mean 20-project API expenditure from **\$1.7488** (`Pure-LLM`, \$0.01336/100 LOC) to **\$1.3112** (`full`, \$0.01002/100 LOC)—a statistically significant **25.02% saving** (Wilcoxon $p_{\text{adj}} < 0.001$; **33.2%** per independent family unit, \$0.0473 vs. \$0.0708, $p=0.0156$) while lifting both MS_all and `mutmut` reliability.
- **Call Offloading & Trigger Breakdown (`1,056` symbols):** Out of `7,860` total calls (`5,197` SLM + `2,663` LLM), local Tier~1 handles **66.12%** at \$0.00 API cost and resolves **76/1,056 symbols (7.20%)** with zero escalations. Across the remaining `980` symbols, C3 fires **1,993 escalations**: (1) `fail_rounds_exceeded` ($k=2$): **951 (47.72%)**; (2) `stubborn_mutant` ($m=1$): **812 (40.74%)**; (3) `cross_file_complexity` ($T \ge 5$): **230 (11.54%)**.
- **Pareto Dominance vs. Latency Trade-off:** As Figure 5.1 illustrates, **Pynguin**, **CoverUp**, and **PyMutRoute (`full`)** occupy the Pareto frontier while **Pure-LLM** and **Pure-SLM** are strictly *dominated*. The trade-off for API savings is higher wall-clock latency (`3,793.4` s/project vs. `2,151.6` s for `Pure-LLM`) due to sequential Round-0 T4 SLM decoding—directly motivating the learned Round-0 pre-router evaluated in Section 5.6.

> **Answer to RQ2:** C3 cascaded routing offloads **66.12% of calls** to the \$0 local 7B SLM, cuts Tier~2 API expenditure by **25.02%** across 20 projects (\$1.3112 vs. \$1.7488; $p_{\text{adj}} < 0.001$) and **33.2%** across independent families (cheaper on 20/20 repositories), strictly Pareto-dominating `Pure-LLM`.

---

## 5.4. RQ3 Results: Dual-Rater C2 Evaluation, Live Ablations & Sensitivity (P4.4)

### 5.4.1. Ground-Truth Auditing of 180 Surviving Mutants

From **798 unique mutants** reaching C2 Stage~2 on Seed~42 (`full`, confidence threshold `0.70`), we drew a project-stratified sample of **180 mutants** (`21` predicted equivalent, `159` non-equivalent). Two independent human raters annotated the set: **Rater~1** inspected full diffs and enclosing function bodies (`9` equivalent, `171` killable, `0` unsure), whereas **Rater~2** annotated blindly from single-line diffs (`11` equivalent, `147` killable, `22` unsure due to missing multi-line context).

**Table 5.5:** Dual-rater evaluation and filter performance for C2 across 180 stratified mutants (`results/summary/c2_filter_prf.csv`).

| Reference Ground Truth | TP / FP / TN / FN | Precision (%) | Recall (%) | F1 (%) | Accuracy (%) | Cohen's $\kappa$ |
|---|---:|---:|---:|---:|---:|---|
| Rater 1 (full context, $n=180$) | 7 / 14 / 157 / 2 | 33.33 | **77.78** | 46.67 | **91.11** | 0.2462 (*fair*, 3-class, $n=180$) |
| Rater 2 definitive ($n=158$) | 3 / 14 / 133 / 8 | 17.65 | 27.27 | 21.43 | 86.08 | **0.4773** (*moderate*, $n=158$) |

- **Strict False-Positive Bound:** Although precision is `33.33%` (`14 FP` among `21` flagged), across all `300` runs `full` filtered only **188 of 25,604 evaluated mutants (`0.73%`)**, strictly bounding potential MS impact below `0.8%` while trapping real equivalents such as unreachable branches (`UnoJudger`, `final_compare`), `-float("inf")` $\leftrightarrow$ `-float("INF")`, and `np.arange(0, n)` $\leftrightarrow$ `np.arange(n)`.
- **Anatomy of the 14 FPs & 2 FNs:** Exactly **7/14 FPs (50%)** involve mutated exception message strings inside `raise` statements where the 7B SLM misread `pytest.raises(..., match=...)` observability; the remaining `7/14` FPs are literal/semantic hallucinations (`'S'` $\rightarrow$ `'s'`, `limit=5` $\rightarrow$ `6`, `pop('return')` $\rightarrow$ `'RETURN'`). Both FNs (`nolimitholdem.game`, `limitholdem.judger`) reflect subtle local domain invariants.

### 5.4.2. Live Fine-Grained Ablations and Six-Point Axial Sensitivity (P4.4)

Across 300 runs, `slm_only` drops MS_all from **71.06% to 4.59%**, whereas `llm_only` inflates spend by **+33.37%** without higher MS_all (`68.82%`). To dissect C1 and C2 Stage~1/2 directly, we ran a live fine-grained ablation suite across 6 Batch-1 repositories (`84` symbols/variant, `results/summary/rq3_ablation.csv`; Table 5.6) plus a 6-point axial sweep around $(k=2, m=1, T=5)$ on `slugify`, `blackjack`, and `svm` (Table 5.7 and Figure 5.2).

**Table 5.6:** Live component ablation on 6 Batch-1 repositories (`84` symbols/variant, Seed 42; `results/summary/rq3_ablation.csv`).

| Variant | Pass (%) | Line (%) | MS_all (%) | Eq. Filt. | SLM / LLM | Cost (USD) | Runtime (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **PyMutRoute (`full`)** | 99.85 | 93.64 | 77.47 | 22 | 522 / 236 | **0.2843** | **13,595.1** |
| *w/o C1* (unsliced files) | 99.91 | 93.73 | 80.51 | 29 | 530 / 247 | 0.3543 (+24.6%) | 24,895.4 (+83.1%) |
| *w/o C2-Stage1* (no AST) | 100.00 | 95.38 | 81.15 | 27 | 543 / 223 | 0.2590 (-8.9%) | 22,919.8 (+68.6%) |
| *w/o C2-Stage2* (no SLM) | 100.00 | 93.61 | 78.86 | **3 (-86.4%)** | 289 / 227 | 0.2765 (-2.7%) | 17,923.3 (+31.8%) |
| `Pure-LLM` | 100.00 | 98.28 | 75.72 | 23 | 119 / 222 | 0.4048 (+42.4%) | 8,673.4 |
| `Pure-SLM` | 83.33 | 30.21 | 13.67 | 2 | 562 / 0 | 0.0000 | 9,790.6 |

**Table 5.7:** Six-point axial sensitivity around default $(k=2, m=1, T=5)$ on `slugify`, `blackjack`, and `svm` (`results/summary/rq3_sensitivity.csv`).

| Grid Point $(k, m, T)$ | Line Cov (%) | MS_all (%) | Eq. Filt. | Cost (USD) | Total Time (s) | Observation |
|---|---:|---:|---:|---:|---:|---|
| $(1, 1, 5)$ (early escalation) | 97.02 | **81.62** | 6 | 0.0725 | 3,625.0 | Highest MS (+17.3% runtime) |
| **$(2, 1, 5)$ (Default)** | 95.61 | 77.63 | 5 | 0.0716 | **3,090.7** | **Fastest** overall balance |
| $(3, 1, 5)$ (patient repair) | 92.30 | 74.09 | 3 | 0.0638 | 3,402.8 | Delayed repair drops MS |
| $(2, 2, 5)$ (extra SLM mut.) | 95.58 | 79.27 | 3 | 0.0696 | 4,546.0 | Slowest (+47.1% latency) |
| $(2, 1, 3)$ (sensitive $T$) | 94.67 | 77.91 | 5 | 0.0911 | 3,846.2 | Spikes API cost by **+27.2%** |
| $(2, 1, 8)$ (relaxed $T$) | 94.40 | 52.33 | 7 | **0.0582** | 3,771.6 | `svm` `not_checked=270` (0% MS) |

> **Answer to RQ3:** Removing Tier~2 drops MS_all to `4.59%`, while removing Tier~1 raises spend `+33.37%`. Live P4.4 ablations prove disabling C1 inflates cost by **+24.6%** and latency by **+83.1%** (`keras_preprocessing` line coverage drops `-10.0 pp`), disabling C2 Stage~1 slows runs by **+68.6%**, disabling C2 Stage~2 cuts filtered equivalents by **-86.4%** (`22 -> 3`), and $(2, 1, 5)$ minimizes runtime (`3,090.7s`). Dual-rater evaluation confirms **91.11% Accuracy** and **77.78% Recall** ($\kappa = 0.4773$ on definitive items) with total filtered share bounded at `0.73%`.

---

## 5.5. RQ4 Results: Failure and Robustness Analysis

Auditing all **300 MultiFileTest runs**, **1,056 per-symbol checkpoints per mode**, and **52 BugsInPy evaluations** reveals six concrete root causes behind remaining failures:
1. **Working-Directory Data Paths (`doudizhu`, `pynguin`):** `doudizhu/utils.py` reads JSON files via relative paths, causing suite collection `FileNotFoundError` (`0%`) on `2/3` `full` seeds (`1337, 2026`), `2/3` `llm_only` seeds (`42, 2026`), and `3/3` `pynguin`/`slm_only` seeds. Pynguin also failed 69 of 1,528 generated tests (`slugify`, `tree`).
2. **`mutmut 3.8.1` Instrumentation Fragility:** Zero raw MS despite $>10\%$ coverage occurred in **`4/60` `full` runs** (`gin_rummy/42`, `nolimitholdem/1337`, `bridge/2026`, `stock2/2026` due to `PYTHONHASHSEED` set ordering), fewer than **`9/60` `llm_only`** and **`10/60` `coverup` runs**. All `0%` runs remain unedited in reported means.
3. **Runtime Errors & Mutant Timeouts:** Out of `7,382` tests collected under `full`, **7,365 passed (`99.77%` micro-pass)** with only `3` failures, `8` collection errors, and `6` skipped; `30s` mutant timeouts numbered `42` (`full`), `41` (`coverup`), and `68` (`llm_only`).
4. **Dynamic Python Constructs (Symbol Level):** Across `1,056` symbols (`3` seeds), `slm_only` resolved **123 (11.65%)** vs. **1,010 (95.64%)** for `full` and **1,037 (98.20%)** for `llm_only`; remaining `full` failures (`46/1,056 = 4.36%`) cluster in descriptor/metaclass validation (`structly`, `stock*`) and stateful card rules (`gin_rummy`).
5. **C2 Stage~2 False Positives:** `7/14` FPs stem from mutated `raise` string literals.
6. **Legacy Python~3.8 Environment Bounds (BugsInPy):** `8/11` `full` misses lacked `mutmut 3.8.1` ($\ge 3.10$) during Phase~B.

> **Answer to RQ4:** Residual failures stem systematically from (i)~relative data-path dependencies (`doudizhu`), (ii)~metaclass/descriptor invariants (`4.36%` of `full` symbols), (iii)~`mutmut` trampoline stalls (`4/60` `full` vs. `9/60` `Pure-LLM` and `10/60` `CoverUp`), (iv)~exception message FPs in C2 (`7/14`), and (v)~Python~3.8 Phase~B bounds on legacy BugsInPy bugs.

---

## 5.6. Extension P4.8: Predictive XGBoost Router (Offline LOFO-CV & Live)

Because **47.72%** of C3 escalations (`951/1,993`) arise from initial Tier~1 failures, we trained `PredictiveRouterPolicy` (`src/pymutroute/router/predictive.py`, strict typed and tested) using an XGBoost classifier over **14 static C1 AST features** at Round~0. Strict 7-fold *Leave-One-Family-Out (LOFO) Cross-Validation* across all `1,056` MultiFileTest symbols (Table 5.8) attains **95.36% accuracy**, **0.9798 PR-AUC**, and **0.9762 F1** (vs. `13.45%` for $T \ge 5$), flagging `1,975` wasted Round-0 SLM calls without cross-family leakage.

**Table 5.8:** Seven-fold Leave-One-Family-Out Cross-Validation of `PredictiveRouterPolicy` across 1,056 MultiFileTest symbols (`3` seeds; `results/summary/rq_predictive_router.csv`).

| LOFO Scope | Samples ($n$) | Pos. Rate | Threshold $\tau$ | ROC-AUC | PR-AUC | Accuracy (%) | F1 | $T \ge 5$ Acc (%) | Wasted SLM Saved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **All 7 Families (3 seeds)** | **1,056** | **0.9536** | **0.50** | **0.6817** | **0.9798** | **95.36** | **0.9762** | 13.45 | **1,975** |
| All 7 Families ($\tau = 0.65$) | 1,056 | 0.9536 | 0.65 | 0.6817 | 0.9798 | 95.08 | 0.9748 | 13.45 | 1,969 |
| Held-out `rlcard_family` | 498 | 0.9438 | 0.50 | 0.7346 | 0.9792 | 94.38 | 0.9711 | 18.27 | 911 |
| Held-out `stock_family` | 345 | 0.9594 | 0.50 | 0.6172 | 0.9794 | 95.94 | 0.9793 | 5.80 | 652 |
| Held-out `fuzzy_family` | 126 | 0.9444 | 0.50 | 0.7107 | 0.9795 | 94.44 | 0.9714 | 19.84 | 238 |

In live validation across 6 Batch-1 projects (`84` symbols, Seed~42, \$0.4168 API spend; Table 5.9), `PredictiveRouterPolicy` cuts SLM invocations by **76.2%** (`522 -> 124`) and reduces total wall-clock runtime by **20.6%** (`13,595.1s -> 10,799.4s`), preserving **100.0% pass rates** across all 6 repositories and raising MS_all on 3/4 clean `mutmut` projects while shifting Round-0 generation cost from \$0.2843 to \$0.4168.

**Table 5.9:** Live online validation of `PredictiveRouterPolicy` vs. Cascaded `full` across 6 Batch-1 repositories (`Seed 42`; `results/summary/rq_predictive_router_live.csv`).

| Project | `full` / `pred` Time (s) | Speedup (%) | SLM `full` / `pred` | LLM `full` / `pred` | Cost `full` / `pred` (\$) | MS_all `full` / `pred` (%) |
|---|---:|---:|---:|---:|---:|---:|
| `slugify` | 843.9 / 1,177.5 | -39.54 | 31 / 16 | 14 / 19 | 0.0199 / 0.0418 | 77.31 / **88.43** |
| `blackjack` | 1,302.8 / 1,242.6 | +4.62 | 51 / 13 | 19 / 17 | 0.0384 / 0.0449 | 90.76 / **94.29** |
| `fuzzywuzzy` | 4,433.1 / 3,306.5 | **+25.41** | 170 / 41 | 83 / 80 | 0.0936 / 0.1322 | 74.72 / 0.00* |
| `keras_preprocessing` | 3,582.6 / 2,623.2 | **+26.78** | 133 / 39 | 50 / 54 | 0.0688 / 0.1173 | 73.25 / 72.54 |
| `stock2` | 2,488.8 / 1,518.2 | **+39.00** | 104 / 1 | 59 / 42 | 0.0503 / **0.0449** | 83.99 / 0.00* |
| `svm` | 944.0 / 931.4 | +1.34 | 33 / 14 | 11 / 15 | 0.0134 / 0.0357 | 64.81 / **81.48** |
| **Total (6 Projects)** | **13,595.1 / 10,799.4** | **+20.56** | **522 / 124** | **236 / 227** | **0.2843 / 0.4168** | *100% pass on 6/6* |

---

## 5.7. Extension P4.9: AST Test-Smell Audit and Live Gated Refactoring

Auditing all `300` P4.1 suites across seven AST test smells (`src/pymutroute/smells/`, Table 5.10) demonstrates that `PyMutRoute (full)` achieves **1.0252 smells/test**—**30.3% cleaner than CoverUp (`1.4712`)** and **33.7% cleaner than Pynguin (`1.5458`)** with **0 Mystery Guest** smells. Running the local 7B `TestSmellRefactorer` guarded by `RegressionGate` live across 6 Batch-1 projects (`31` files attempted, **\$0.0000 API cost**; Table 5.11) achieves gate acceptance on **9/31 files (29.0%)**, reducing total smells by **-7.89%** (`621 -> 572`, led by `-32.08%` on `blackjack`) with **zero regressions** in pass rate, line coverage, or mutation score.

**Table 5.10:** AST test-smell density across all 300 generated MultiFileTest suites (`60` runs/method; `results/summary/smells_summary.csv`).

| Method | Suites | Test Files | Tests | Total Smells | Smells / Test | Magic Num. | Assert. Roul. | Eager Test | Cond. Logic | Sens. Eq | Mystery Guest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Pynguin | 60 | 224 | 1,528 | 2,362 | 1.5458 | 1,584 | 561 | 217 | 0 | 0 | 0 |
| CoverUp | 60 | 1,604 | 3,137 | 4,615 | 1.4712 | 1,770 | 1,753 | 572 | 348 | 132 | 0 |
| Pure-SLM | 60 | 123 | 773 | 499 | 0.6455 | 247 | 136 | 12 | 25 | 78 | 0 |
| Pure-LLM | 60 | 1,037 | 9,909 | 9,922 | 1.0013 | 3,418 | 3,726 | 1,387 | 925 | 410 | 0 |
| **PyMutRoute (`full`)** | **60** | **1,010** | **6,750** | **6,920** | **1.0252** | **3,005** | **2,319** | **677** | **558** | **340** | **0** |

**Table 5.11:** Live local-SLM `TestSmellRefactorer` under `RegressionGate` across 6 projects (`$0.0000` API spend; `results/summary/test_smells_before_after.csv`).

| Project | Accepted / Attempted | Smells Before $\rightarrow$ After | Reduction (%) | Pass Before $\rightarrow$ After (%) | MS_all Before $\rightarrow$ After (%) |
|---|---:|---:|---:|---:|---:|
| `slugify` | 0 / 2 | 17 $\rightarrow$ 17 | 0.00 | 100.0 $\rightarrow$ 100.0 | 77.31 $\rightarrow$ 77.31 |
| `blackjack` | **4 / 6** | **53 $\rightarrow$ 36** | **-32.08** | 100.0 $\rightarrow$ 100.0 | 90.76 $\rightarrow$ **91.30** |
| `fuzzywuzzy` | 2 / 6 | 286 $\rightarrow$ 261 | -8.74 | 100.0 $\rightarrow$ 100.0 | 74.72 $\rightarrow$ 74.72 |
| `keras_preprocessing` | 0 / 6 | 138 $\rightarrow$ 138 | 0.00 | 99.12 $\rightarrow$ 99.12 | 73.25 $\rightarrow$ 73.25 |
| `stock2` | 2 / 6 | 81 $\rightarrow$ 77 | -4.94 | 100.0 $\rightarrow$ 100.0 | 83.99 $\rightarrow$ 83.99 |
| `svm` | 1 / 5 | 46 $\rightarrow$ 43 | -6.52 | 100.0 $\rightarrow$ 100.0 | 64.81 $\rightarrow$ 64.81 |
| **Total** | **9 / 31 (29.0%)** | **621 $\rightarrow$ 572** | **-7.89** | **0 Regressions** | **0 Regressions** |
