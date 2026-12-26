# Chapter 5: Experimental Setup and Empirical Evaluation

This chapter presents the experimental setup, infrastructure configuration, and unified empirical evaluation of **PyMutRoute** answering Research Questions **RQ1–RQ4** across a single cohesive architecture: (i) **300 multi-seed MultiFileTest runs** (20 multi-file Python repositories $\times$ 5 methods $\times$ 3 seeds `{42, 1337, 2026}`, spanning 1,056 symbol checkpoints per PyMutRoute configuration), (ii) **26 verified real-world BugsInPy regressions**, (iii) **66 unified same-hardware Google Colab L4 ablation runs** across 6 core repositories (`seed=42`, 84 symbols), (iv) **three-tier C2 equivalent-mutant filter auditing** (180 gold offline mutants, 60-run live telemetry over 27,546 mutants, and a 164-mutant blind human audit), and (v) **AST test-smell auditing across all 300 generated suites**. All summary tables trace directly to `results/summary/`.

---

## 5.1. Experimental Setup and Execution Infrastructure

### 5.1.1. Benchmarks: MultiFileTest and BugsInPy

To prevent single-benchmark bias, evaluation combines two complementary Python benchmarks:

1. **MultiFileTest (`ProjectTest`) `[cite: wang2026multifiletest]`:** All **20 multi-file Python repositories** (commit `a893144b017c`, 122 source files, 13,092 LOC, averaging 6.10 files and 654.60 LOC per repository), exercising relative imports, package layouts, and cross-file mocking. Because 9/20 projects derive from `rlcard`, 5/20 belong to `stock`/`structly`, and `thefuzz` forks `fuzzywuzzy`, every effectiveness and cost metric is reported across **three scopes**: all **20 repositories** ($n=60$), **7 independent project families** (`family_rlcard` [9], `family_stock` [5], `family_fuzz` [2], `keras_preprocessing`, `slugify`, `svm`, `tree`), and the **symmetric 19-repository subset excluding `doudizhu`** ($n=57$), whose `doudizhu/utils.py` reads `././jsondata/card_type.json` at import time.
2. **BugsInPy `[cite: widyasari2020bugsinpy]`:** From 46 screened candidates (commit `11c5f1eea954`), **26 reproducible bugs** were verified across 6 open-source projects (`PySnooper`: 1, `tqdm`: 6, `youtube-dl`: 6, `thefuck`: 4, `httpie`: 3, `black`: 6), including multi-file fixes (`tqdm#2`, `httpie#2`). Following a regression-testing protocol `[cite: zhao2026correlation]`, each tool generates tests against the *fixed* commit and executes them against the *buggy* commit; a bug is detected *iff* the suite passes on fixed and fails on buggy.

### 5.1.2. Baselines, Model Tiers, and Statistical Protocol

We compare **five methods** under identical isolated evaluation:

- **Pynguin `0.48.0` `[cite: lukasczyk2022pynguin]`:** Search-based Python baseline executed inside CPU Docker (120 s/module budget, \$0 API cost).
- **CoverUp `0.6.3` `[cite: pizzorno2025coverup]`:** Coverage-guided multi-file Python SOTA calling `deepseek-v4-pro` directly with `pytest-cov` feedback.
- **Pure-SLM (`7B`):** Local `Qwen2.5-Coder-7B-Instruct` `[cite: hui2024qwen25coder]` served via Ollama on Google Colab L4 (`OLLAMA_NUM_PARALLEL=6`, \$0 API cost).
- **Pure-LLM:** Frontier `deepseek-v4-pro` executed through PyMutRoute's parallel engine with SLM and C2 disabled.
- **PyMutRoute (`Full` — C1 + C2 + C3):** Token-budgeted C1 slicing (`max_context_tokens=4096`), two-stage C2 filter (5 AST rules + Rule~6 Bytecode TCE + 4 Hard Non-Equivalent Veto Guards + *counterexample-first* SLM at threshold `0.85` with `CachedEquivalenceFilter`), C3 cascaded routing $(k=2, m=1, T=5)$, bounded parallelism (`W=6`), isolated `MutationSession`, batch mutant killing (`B=3`), and adaptive early stopping.

Every test-generation configuration runs **$N=3$ independent seeds** (`{42, 1337, 2026}`, `temperature = 0.2` for generation/repair and `0.0` for C2 classification). All coverage and mutation evaluations (`mutmut 3.8.1`, `mutate_only_covered_lines = true`, `not_checked = 0`) run inside network-isolated Docker containers (`--network=none`, image `pymutroute-bench:py311`). Pairwise comparisons use two-sided **Wilcoxon signed-rank tests** ($\alpha = 0.05$) with **Holm–Bonferroni** adjustment ($m=4$ baselines) and **Vargha–Delaney $\hat{A}_{12}$** effect sizes ($|\hat{A}_{12} - 0.5|$: *small* $\ge 0.06$, *medium* $\ge 0.14$, *large* $\ge 0.21$). All 66 RQ3 ablation runs (`6` core repos: `slugify`, `blackjack`, `fuzzywuzzy`, `keras_preprocessing`, `stock2`, `svm`; `84` symbols; `seed=42`) execute on the **exact same Colab L4 host** to eliminate hardware confounding.

---

## 5.2. RQ1 Results: Test Effectiveness and Real-Bug Detection

### 5.2.1. MultiFileTest Effectiveness (300 Runs, 3 Scopes)

Table~5.1 reports multi-seed effectiveness across all three evaluation scopes (`results/summary/v2_pure_family_summary.csv`), and Table~5.2 presents paired Wilcoxon tests with Holm–Bonferroni correction and $\hat{A}_{12}$ (`results/summary/v2_pure_stats.csv`).

**Table 5.1:** MultiFileTest effectiveness across 3 scopes (60 runs/method).

| Scope / Method | Pass (%) | Line (%) | Branch (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | 60-Run Cost (\$) | Mean / Med. (min) | MS/1¢ | SLM Share (%) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| *All 20 repositories ($n=60$)* | | | | | | | | | |
| Pynguin (0.48.0) | 46.11 ± 25.80 | 56.34 ± 29.88 | 41.82 ± 32.21 | 8.77 ± 13.47 | 18.70 ± 20.06 | 0.0000 | 4.81 / 3.74 | --- | 0.00 |
| Pure-SLM (7B) | 73.33 ± 33.51 | 21.76 ± 12.92 | 9.16 ± 14.89 | 4.59 ± 3.90 | 45.71 ± 24.87 | 0.0000 | 36.94 / 34.01 | --- | 100.00 |
| CoverUp (v0.6.3) | **98.02 ± 7.44** | 86.11 ± 14.80 | 78.94 ± 20.73 | 57.61 ± 31.74 | 69.27 ± 31.95 | 2.9273 | 8.70 / 6.83 | 11.81 | 0.00 |
| Pure-LLM | 94.82 ± 22.32 | **90.64 ± 22.09** | **85.75 ± 23.57** | **79.85 ± 20.94** | **86.70 ± 20.76** | 3.4963 | 5.24 / 4.97 | 13.70 | 0.00 |
| **PyMutRoute (Full)** | 96.40 ± 14.88 | 87.10 ± 17.05 | 80.29 ± 18.89 | 71.60 ± 15.11 | 83.63 ± 13.43 | **2.6260** | 6.11 / 5.33 | **16.36** | **57.56** |
| *7 independent families ($n=7$)* | | | | | | | | | |
| Pynguin (0.48.0) | 29.14 ± 25.73 | 52.61 ± 36.40 | 43.55 ± 35.53 | 8.70 ± 15.37 | 13.80 ± 20.37 | 0.0000 | 3.80 / 3.68 | --- | 0.00 |
| Pure-SLM (7B) | 59.63 ± 25.92 | 20.31 ± 12.57 | 11.87 ± 12.81 | 5.91 ± 4.54 | 38.96 ± 19.17 | 0.0000 | 30.50 / 36.52 | --- | 100.00 |
| CoverUp (v0.6.3) | 95.10 ± 12.54 | 84.53 ± 13.41 | 79.79 ± 13.15 | 52.70 ± 27.60 | 63.41 ± 31.05 | 0.6685 | 6.12 / 6.36 | 16.55 | 0.00 |
| Pure-LLM | 98.32 ± 4.27 | **94.68 ± 6.18** | **91.33 ± 9.25** | **82.72 ± 5.87** | **88.06 ± 5.56** | 0.9893 | 5.26 / 5.84 | 17.56 | 0.00 |
| **PyMutRoute (Full)** | **98.85 ± 3.00** | 89.48 ± 8.08 | 82.50 ± 9.76 | 72.78 ± 7.61 | 84.09 ± 6.20 | 0.7039 | 5.80 / 5.34 | **21.71** | **56.92** |
| *19 repos excl. `doudizhu` ($n=57$)* | | | | | | | | | |
| Pynguin (0.48.0) | 48.53 ± 24.04 | 59.31 ± 27.51 | 44.02 ± 31.51 | 9.23 ± 13.67 | 19.68 ± 20.11 | 0.0000 | 4.98 / 3.90 | --- | 0.00 |
| Pure-SLM (7B) | 77.19 ± 29.51 | 22.90 ± 12.18 | 9.65 ± 15.14 | 4.83 ± 3.85 | 48.12 ± 23.04 | 0.0000 | 37.22 / 34.40 | --- | 100.00 |
| CoverUp (v0.6.3) | 98.13 ± 7.63 | 88.18 ± 11.85 | 81.78 ± 16.84 | 59.55 ± 31.37 | 69.53 ± 32.80 | 2.3844 | 7.74 / 6.79 | 14.24 | 0.00 |
| Pure-LLM | **99.81 ± 0.54** | **95.41 ± 5.88** | **90.27 ± 12.51** | **84.05 ± 9.48** | **91.26 ± 3.93** | 3.2518 | 5.30 / 5.22 | 14.73 | 0.00 |
| **PyMutRoute (Full)** | 99.72 ± 1.06 | 90.34 ± 9.21 | 83.44 ± 12.90 | 74.32 ± 9.23 | 86.45 ± 4.64 | 2.4823 | 6.16 / 5.35 | **17.07** | **57.90** |

**Table 5.2:** Paired Wilcoxon (Holm $m=4$) and $\hat{A}_{12}$ vs. PyMutRoute.

| Comparison vs. PyMutRoute | Metric | Scope | $\Delta$ (Full $-$ Base) | $p$ ($p_{\text{adj}}$) | $\hat{A}_{12}$ (Mag.) |
| :--- | :--- | :--- | ---: | ---: | ---: |
| Pynguin (0.48.0) | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | +62.83 / +64.08 | <0.001 (<0.001) / 0.016 (0.063) | 0.993 (L) / 1.000 (L) |
| Pure-SLM (7B) | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | +67.01 / +66.87 | <0.001 (<0.001) / 0.016 (0.063) | 1.000 (L) / 1.000 (L) |
| CoverUp (v0.6.3) | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | **+13.99 / +20.08** | 0.105 (0.105) / 0.078 (0.078) | 0.553 (N) / **0.796 (L)** |
| CoverUp (v0.6.3) | Runtime (s/repo) | 20 proj / 60 run | **−155.44 (−29.79%)** | 0.021 (**0.038**) / <0.001 (<0.001) | 0.360 (M) / 0.366 (S) |
| CoverUp (v0.6.3) | Cost (\$/repo) | 20 proj / 7 fam | −0.0050 (−10.29%) | 0.956 (0.956) / 0.813 (0.813) | 0.473 (N) / 0.551 (N) |
| Pure-LLM | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | −8.24 / −9.94 | 0.019 (0.038) / 0.016 (0.063) | 0.225 (L) / 0.163 (L) |
| Pure-LLM | $\text{MS}_{\text{cov}}$ (%) | 20 proj / 7 fam | −3.07 / −3.97 | 0.003 (0.006) / 0.109 (0.219) | 0.218 (L) / 0.286 (L) |
| Pure-LLM | Line Cov (%) | 20 proj / 7 fam | −3.54 / −5.20 | 0.058 (0.117) / 0.016 (0.063) | 0.291 (M) / 0.265 (L) |
| Pure-LLM | Cost (\$/repo) | 20 proj / 7 fam | **−0.0145 (−24.89%)** | <0.001 (**<0.001**) / 0.016 (0.063) | **0.333 (M)** / **0.286 (L)** |
| Pure-LLM | Runtime (s/repo) | 20 proj / 60 run | +51.99 (+16.54%) | 0.011 (0.032) / <0.001 (<0.001) | 0.568 (S) / 0.580 (S) |

*Note: With $n=7$ independent families, the smallest attainable two-sided Wilcoxon $p$-value is $2/2^7 = 0.0156$ ($p_{\text{adj}} = 0.0625$ for $m=4$). Magnitudes: N = negligible, S = small, M = medium, L = large.*

Across all 20 repositories, `PyMutRoute` decisively outperforms **Pynguin** (+62.83 pp $\text{MS}_{\text{all}}$, +30.75 pp line coverage, both $p_{\text{adj}} < 0.001$) and **Pure-SLM** (+67.01 pp $\text{MS}_{\text{all}}$, +65.34 pp line coverage, both $p_{\text{adj}} < 0.001$), confirming that a standalone 7B SLM cannot reliably handle multi-file Python repositories. Relative to **CoverUp**, `PyMutRoute` improves $\text{MS}_{\text{all}}$ by **+13.99 pp** overall (71.60% vs. 57.61%; $p_{\text{adj}} = 0.023$ at run level $n=60$), $\text{MS}_{\text{cov}}$ by **+14.36 pp**, and **+20.08 pp across 7 independent families** (72.78% vs. 52.70%, $\hat{A}_{12}=0.796$ *large*) with less than half the variance (std 15.11% vs. 31.74%), while running **29.79% faster** ($p_{\text{adj}} = 0.0385$) and costing **10.29% less**. On the 19 non-`doudizhu` repositories, `PyMutRoute` achieves **99.72% pass rate**, **90.34% line**, **83.44% branch**, **74.32% $\text{MS}_{\text{all}}$**, and **86.45% $\text{MS}_{\text{cov}}$** with **0/57 harness failures** (vs. 11/57 zero-MS suites for CoverUp). Against `Pure-LLM`, `PyMutRoute` maintains comparable line coverage (−3.54 pp, $p_{\text{adj}} = 0.117$ *ns*) and trades −8.24 pp $\text{MS}_{\text{all}}$ for a **24.89% API cost savings**.

### 5.2.2. Real-World Fault Detection on BugsInPy (26 Bugs)

Table~5.3 compares `PyMutRoute` and `CoverUp` across 26 verified BugsInPy regressions (`results/summary/v2_rq1_bugs.csv` and `v2_rq1_bugs_summary.csv`).

**Table 5.3:** Real-world regression fault detection across 26 verified BugsInPy bugs.

| Project | Bug ID | Symbols | PyMutRoute: Pass (Fixed) / Fail (Buggy) | Detected (Full) | SLM / LLM | Full Cost (\$) | Detected (CoverUp) | Execution Note / Miss Cause |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | :---: | :--- |
| `PySnooper` | #2 | 4 | 48 / 4 | **Yes** | 9 / 8 | 0.0196 | **Yes** (44/11) | Phase A (py3.8: `mutmut` req. ≥3.10) |
| `tqdm` | #1 | 1 | 6 / 1 | **Yes** | 2 / 1 | 0.0011 | **Yes** (7/1) | Phase A (py3.8) |
| `tqdm` | #2 | 2 | 58 / 7 | **Yes** | 4 / 8 | 0.0256 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `tqdm` | #3 | 1 | 59 / 0 | No | 0 / 5 | 0.0195 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `tqdm` | #4 | 1 | 38 / 0 | No | 0 / 4 | 0.0161 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `tqdm` | #7 | 3 | 12 / 0 | No | 4 / 6 | 0.0081 | No | Phase A (py3.8) |
| `tqdm` | #9 | 2 | 5 / 2 | **Yes** | 2 / 4 | 0.0076 | No | Phase A (py3.8); CoverUp `TypeError` |
| `youtube-dl` | #1 | 1 | 5 / 1 | **Yes** | 4 / 2 | 0.0050 | No | Monolith 3,887 LOC; CoverUp timeout |
| `youtube-dl` | #3 | 1 | 4 / 0 | No | 1 / 0 | 0.0000 | No | Monolith 3,826 LOC; log perm. error |
| `youtube-dl` | #4 | 1 | 0 / 0 | No | 2 / 4 | 0.0075 | No | Phase A+B; CoverUp timeout 300 s |
| `youtube-dl` | #5 | 1 | 6 / 0 | No | 2 / 1 | 0.0011 | No | Monolith 2,971 LOC; log perm. error |
| `youtube-dl` | #11 | 1 | 6 / 1 | **Yes** | 2 / 1 | 0.0008 | No | Monolith 5,612 LOC; CoverUp timeout |
| `youtube-dl` | #43 | 1 | 3 / 1 | **Yes** | 1 / 0 | 0.0000 | No | Phase A+B (SLM only); CoverUp timeout |
| `thefuck` | #1 | 1 | 8 / 0 | No | 2 / 1 | 0.0006 | No | Phase A (py3.8) |
| `thefuck` | #2 | 1 | 1 / 0 | No | 4 / 2 | 0.0022 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `thefuck` | #25 | 1 | 1 / 0 | No | 2 / 2 | 0.0009 | No | Phase A (py3.8) |
| `thefuck` | #31 | 1 | 5 / 4 | **Yes** | 2 / 3 | 0.0019 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `httpie` | #1 | 4 | 15 / 11 | **Yes** | 8 / 10 | 0.0080 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `httpie` | #2 | 2 | 21 / 2 | **Yes** | 2 / 4 | 0.0125 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `httpie` | #3 | 1 | 12 / 1 | **Yes** | 4 / 2 | 0.0027 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `black` | #4 | 1 | 13 / 1 | **Yes** | 3 / 3 | 0.0049 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `black` | #5 | 2 | 0 / 0 | No | 2 / 5 | 0.0149 | No | Phase A (py3.8); log perm. error |
| `black` | #7 | 1 | 0 / 0 | No | 0 / 3 | 0.0069 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `black` | #9 | 1 | 5 / 2 | **Yes** | 2 / 1 | 0.0006 | No | Phase A (py3.8); log perm. error |
| `black` | #10 | 1 | 17 / 0 | No | 0 / 6 | 0.0222 | No | Phase A (py3.8); CoverUp timeout 300 s |
| `black` | #13 | 1 | 7 / 0 | No | 4 / 2 | 0.0035 | No | Phase A (py3.8); CoverUp timeout 300 s |
| **TOTAL** | **26** | **39** | --- | **13/26 (50.0%)** | **68 / 88** | **0.1938** | **2/26 (7.7%)** | **CoverUp: \$0.1417 (16 timeouts, 4 perm. err.)** |

`PyMutRoute` detects **13/26 real bugs (50.0%)** at **\$0.1938** total API spend (`68` SLM / `88` LLM calls, **43.6% SLM share**, 82.5 min sequential across isolated Python~3.8/3.11 virtualenvs)—**6.5$\times$ CoverUp** (**2/26 = 7.7%**, \$0.1417). It catches **3/3 (100%)** on `httpie`, **3/6** on `tqdm`, **3/6** on `youtube-dl` (with `youtube-dl#43` solved exclusively by the local 7B SLM at \$0.0000), and **2/6** on `black`. Because 20 bugs run in Python~3.8 (incompatible with `mutmut 3.8.1`) and 4 target `youtube-dl` monoliths (2,971–5,612 LOC), 24/26 ran Phase~A only; CoverUp's low detection stems from 16 container timeouts (300 s) and 4 `/out/coverup.log` permission errors.

> **Answer to RQ1:** Across 60 MultiFileTest runs/method, `PyMutRoute` achieves **96.40% pass rate** (**99.72%** excl. `doudizhu`), **87.10% line coverage**, **71.60% $\text{MS}_{\text{all}}$**, and **83.63% $\text{MS}_{\text{cov}}$**—outperforming CoverUp by **+13.99 pp** (**+20.08 pp** by family, $\hat{A}_{12}=0.796$ *large*), Pynguin by **+62.83 pp**, and Pure-SLM by **+67.01 pp**. On 26 real BugsInPy bugs, it detects **50.0%** vs. CoverUp's **7.7%** (**6.5$\times$**).

---

## 5.3. RQ2 Results: Cost Efficiency, CPU Breakdown, and Pareto Frontier

### 5.3.1. Resource Usage, API Cost, and Pareto Frontier

Table~5.4 and Figure~5.1 compare call volumes, 60-run API expenditure (and normalized spend per 100 LOC over 39,276 cumulative LOC), runtime, and Pareto optimality across all five methods.

**Table 5.4:** RQ2 cost, runtime, and Pareto status on 20 MultiFileTest repos.

| Method ($n=60$) | SLM / LLM | SLM Share | 60-Run Cost (\$) | \$/100 LOC | MS/1¢ | Mean (min) | Med. (min) | Pareto |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Pynguin (0.48.0) | 0 / 0 | 0.0% | 0.0000 | 0.00000 | --- | **4.81** | 3.74 | **Optimal** |
| Pure-SLM (7B) | 4,847 / 0 | 100.0% | 0.0000 | 0.00000 | --- | 36.94 | 34.01 | Dominated |
| CoverUp (v0.6.3) | 0 / 5,895 | 0.0% | 2.9273 | 0.00745 | 11.81 | 8.70 | 6.83 | Dominated |
| **PyMutRoute (Full)** | **2,656 / 1,958** | **57.6%** | **2.6260** | **0.00669** | **16.36** | 6.11 | 5.33 | **Optimal** |
| Pure-LLM | 0 / 2,012 | 0.0% | 3.4963 | 0.00890 | 13.70 | 5.24 | 4.97 | **Optimal** |

*Note: MS/1¢ equals mean $\text{MS}_{\text{all}}$ per \$0.01/repo. Across 7 families, `PyMutRoute` attains **21.71** vs. 17.56 (Pure-LLM) and 16.55 (CoverUp); on 19 non-`doudizhu` repos, **17.07** vs. 14.73 and 14.24.*

By resolving routine generation and repair turns locally on the 7B SLM, `PyMutRoute` offloads **57.56%** of model calls (`2,656` SLM / `1,958` LLM, `1,028` escalations across `1,056` symbol runs; `56.92%` across 7 families). Total 60-run API spending drops from **\$3.4963** (Pure-LLM: \$0.00890/100 LOC) to **\$2.6260** (\$0.8753 per 20-project run; \$0.00669/100 LOC)—a statistically significant **24.89% savings** ($p_{\text{adj}} = 9.54 \times 10^{-5}$, $\hat{A}_{12}=0.333$; run-level $n=60$: $p_{\text{adj}} = 2.0 \times 10^{-8}$; **7/7 families cheaper** at **−28.85%**). On the Pareto frontier (Figure~5.1), **Pynguin**, **PyMutRoute (Full)**, and **Pure-LLM** are non-dominated, while **CoverUp is strictly dominated by `PyMutRoute`** on quality (+13.99 pp $\text{MS}_{\text{all}}$), cost (**−10.29%**), and speed (**29.79% faster**: 6.11 vs. 8.70 min/repo, $p_{\text{adj}} = 0.0385$).

### 5.3.2. Per-Phase Additive CPU Time Breakdown ($n=60$)

Table~5.5 and Figure~5.2 break down cumulative per-phase CPU timers across 60 runs (`results/summary/v2_timing_breakdown.csv`).

**Table 5.5:** Mean additive per-phase CPU time and effective parallel speedup ($n=60$ runs/method).

| Execution Phase | PyMutRoute (s) | Share (%) | Pure-LLM (s) | Share (%) |
| :--- | ---: | ---: | ---: | ---: |
| `phase_a_slm_s` (Phase A SLM gen/repair) | 576.78 | **36.73%** | 0.00 | 0.00% |
| `phase_a_llm_s` (Phase A LLM gen/repair) | 423.87 | **26.99%** | 705.99 | **63.91%** |
| `phase_b_llm_s` (Phase B LLM mutant kill) | 156.82 | 9.99% | 130.03 | 11.77% |
| `mutmut_init_s` (`mutmut` setup) | 139.65 | 8.89% | 142.42 | 12.89% |
| `phase_a_pytest_s` (Phase A sandbox) | 130.55 | 8.31% | 69.53 | 6.29% |
| `mutmut_exec_s` (Mutant execution) | 78.74 | 5.01% | 43.15 | 3.91% |
| `c2_filter_s` + other (`show`, `pb_slm`, `pb_pytest`, `slice`) | 64.07 | 4.07% | 13.59 | 1.22% |
| **Cumulative CPU sum (`cpu_sum_elapsed_s`)** | **1,570.48** | **100.00%** | **1,104.71** | **100.00%** |
| **Wall-clock latency (`wall_total_s`)** | **366.41** | --- | **314.42** | --- |
| **Effective parallel speedup** | **4.29$\times$** | --- | **3.51$\times$** | --- |

*Note: C2 filtering alone (`c2_filter_s`) averages **32.60 s (2.08%)** per repo; `phase_b_slm_s` 3.50 s (0.22%), `phase_b_pytest_s` 17.61 s (1.12%), `mutmut_show_s` 10.26 s (0.65%), and C1 `slice_s` **0.02 s (0.00%)**.*

Bounded symbol-level parallelism (`W=6`) with per-tier semaphores and `CachedEquivalenceFilter` compresses **1,570.48 s** of cumulative CPU work into **366.41 s** wall-clock time (**4.29$\times$** parallel speedup; `Pure-LLM`: 3.51$\times$).

> **Answer to RQ2:** `PyMutRoute` offloads **57.56%** of calls to the local 7B SLM, cutting API spend by **24.89%** vs. Pure-LLM ($p_{\text{adj}} = 9.54 \times 10^{-5}$; **−28.85%** by family) and **10.29%** vs. CoverUp, running **29.79% faster** than CoverUp (6.11 vs. 8.70 min/repo, 4.29$\times$ parallel speedup), and attaining **#1 cost efficiency across all three scopes (16.36 MS/1¢ overall)**.

---

## 5.4. RQ3 Results: Unified Same-Hardware L4 Ablation, Tri-Zone, and C2 Audit

### 5.4.1. Unified Same-Hardware Ablation (66 Colab L4 Runs, `seed=42`)

Table~5.6 and Figure~5.3 unify all **66 controlled runs** on the **same Colab L4 host** (6 core repos, 84 symbols, `seed=42`, Docker `--network=none`; `results/summary/v2_unified_ablation_summary.csv`). Table~5.7 provides per-project details for all 18 component-ablation runs (`results/summary/v2_component_ablation_seed42.csv`).

**Table 5.6:** Unified same-hardware Colab L4 ablation (6 core repos, 84 symbols, `seed=42`, Docker `--network=none`).

| Group | Variant | Pass (%) | Line (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | SLM / LLM | Cost (\$) | $\Delta$Cost | Time (m) | MS/1¢ |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Base | **PyMutRoute (Full)** | 100.0 | 93.06 | 76.43 | 85.05 | 235 / 158 | **0.1780** | 0.0% | 31.31 | **25.76** |
| Component | *w/o C1* (no slicing) | 100.0 | **85.27** | **69.91** | 82.59 | 225 / 189 | 0.2759 | **+55.0%** | 32.62 | 15.20 |
| Component | *w/o C2-S1* (no AST/Veto)$^\dagger$ | 100.0 | 93.94 | 77.20 | 84.34 | 324 / 161 | 0.2501 | **+40.5%** | 36.86 | 18.52 |
| Component | *w/o C2-S2* (raw, no SLM)$^{\dagger\ddagger}$ | 83.3 | 79.06 | 64.24 | 69.79 | 187 / 172 | 0.2760 | **+55.0%** | 35.43 | 13.96 |
| Component | *12-file sens. (excl. `keras`)* | 100.0 | 94.54 | 75.96 | 83.28 | 187 / 172 | 0.2760 | +55.0% | 35.43 | 16.51 |
| Engine | *w/o Parallel* ($W=1$, no cache) | 100.0 | 92.83 | 75.39 | 85.06 | 220 / 168 | 0.1899 | +6.7% | **100.06** | 23.82 |
| Engine | *w/o Batch* ($B=1$) | 100.0 | 95.14 | 77.25 | 83.12 | 235 / 185 | 0.2066 | +16.1% | **40.74** | 22.43 |
| Engine | *w/o Early Stop* | 100.0 | 93.78 | 79.79 | 87.38 | 214 / 196 | 0.2432 | **+36.6%** | **39.60** | 19.69 |
| Engine | *w/o Persistent* | 100.0 | 95.57 | 77.97 | 83.03 | 239 / 160 | 0.1899 | +6.6% | 29.23 | 24.64 |
| Routing | Pure-LLM | 100.0 | 95.23 | **84.52** | **90.14** | 0 / 159 | 0.2685 | +50.8% | **29.04** | 18.89 |
| Routing | Tri-Zone Predictive (all 6) | 100.0 | 88.10 | 72.34 | 85.73 | **99** / 153 | 0.2413 | +35.6% | 30.77 | 17.99 |
| Routing | *excl. `slugify` (5/6 repos)* | 100.0 | 94.89 | **83.48** | 89.81 | 96 / 146 | 0.2307 | +42.2% | 28.81 | 18.09 |

*Note: $^\dagger$One run each incurred 2 transient LLM HTTP retries: retry-adjusted totals are **34.77 min** (+11.0%, minus 125.2 s on `fuzzywuzzy`) for w/o C2-S1 and **33.37 min** (+6.6%, minus 123.6 s on `stock2`) for w/o C2-S2. $^\ddagger$In w/o C2-S2, one unused top-level `import keras` in `test_keras_preprocessing_get_keras_submodule.py` halted Docker collection (0/1); excluding only that file yields 106/106 pass, 92.86% line, 85.54% branch, 70.30% $\text{MS}_{\text{all}}$, and 80.96% $\text{MS}_{\text{cov}}$ (`not_checked=0`).*

**Table 5.7:** Per-project results of all 18 component-ablation runs (6 core repos, `seed=42`, Colab L4).

| Project | Variant | Sym pass/tot | Pass (%) | Line (%) | Branch (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | SLM / LLM | Cost (\$) | Time (s) | Retries (s) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `slugify` | *w/o C1* | 2 / 3 | 100.0 | 90.83 | 81.48 | 80.56 | 86.93 | 7 / 12 | 0.0145 | 260.6 | 0 (0.0) |
| `blackjack` | *w/o C1* | 6 / 6 | 100.0 | 97.95 | 90.91 | 85.87 | 86.58 | 21 / 13 | 0.0184 | 173.7 | 0 (0.0) |
| `fuzzywuzzy` | *w/o C1* | 24 / 29 | 100.0 | 85.67 | 70.19 | 65.85 | 85.12 | 80 / 69 | 0.0927 | 566.8 | 0 (0.0) |
| `keras_prep.` | *w/o C1* | 7 / 13 | 100.0 | **49.71** | 34.34 | **33.25** | 76.36 | 34 / 34 | 0.0615 | 257.1 | 0 (0.0) |
| `stock2` | *w/o C1* | 24 / 28 | 100.0 | 94.09 | 98.08 | 95.02 | 95.70 | 67 / 50 | 0.0735 | 532.6 | 0 (0.0) |
| `svm` | *w/o C1* | 5 / 5 | 100.0 | 93.38 | 84.09 | 58.89 | 64.88 | 16 / 11 | 0.0152 | 166.6 | 0 (0.0) |
| `slugify` | *w/o C2-S1* | 3 / 3 | 100.0 | 90.83 | 85.19 | 78.70 | 86.60 | 21 / 10 | 0.0178 | 298.5 | 0 (0.0) |
| `blackjack` | *w/o C2-S1* | 6 / 6 | 100.0 | 98.97 | 95.45 | 90.49 | 90.98 | 25 / 10 | 0.0187 | 202.5 | 0 (0.0) |
| `fuzzywuzzy` | *w/o C2-S1* | 29 / 29 | 100.0 | 96.95 | 83.65 | 78.68 | 87.37 | 114 / 51 | 0.0756 | 620.5 | 2 (125.2) |
| `keras_prep.` | *w/o C2-S1* | 13 / 13 | 100.0 | 92.29 | 82.53 | 72.07 | 81.42 | 67 / 35 | 0.0688 | 567.5 | 0 (0.0) |
| `stock2` | *w/o C2-S1* | 26 / 28 | 100.0 | 89.03 | 92.31 | 82.92 | 94.33 | 77 / 46 | 0.0572 | 354.1 | 0 (0.0) |
| `svm` | *w/o C2-S1* | 5 / 5 | 100.0 | 95.59 | 84.09 | 60.37 | 65.32 | 20 / 9 | 0.0121 | 168.3 | 0 (0.0) |
| `slugify` | *w/o C2-S2* | 3 / 3 | 100.0 | 89.91 | 83.33 | 77.31 | 87.83 | 8 / 14 | 0.0282 | 367.9 | 0 (0.0) |
| `blackjack` | *w/o C2-S2* | 6 / 6 | 100.0 | 99.49 | 96.97 | 89.13 | 89.13 | 10 / 10 | 0.0147 | 167.8 | 0 (0.0) |
| `fuzzywuzzy` | *w/o C2-S2* | 29 / 29 | 100.0 | 93.90 | 83.65 | 76.79 | 86.54 | 66 / 61 | 0.0920 | 561.2 | 0 (0.0) |
| `keras_prep.` | *w/o C2-S2* | 13 / 13 | **0.0** | 0.00 | 0.00 | 0.00 | 0.00 | 31 / 29 | 0.0597 | 462.6 | 0 (0.0) |
| `stock2` | *w/o C2-S2* | 26 / 28 | 100.0 | 96.20 | 98.08 | 81.49 | 89.11 | 60 / 48 | 0.0674 | 416.2 | 2 (123.6) |
| `svm` | *w/o C2-S2* | 5 / 5 | 100.0 | 94.85 | 84.09 | 60.74 | 66.12 | 12 / 10 | 0.0139 | 150.4 | 0 (0.0) |

Key takeaways:
- **Core Components (C1, C2):** Full **`PyMutRoute`** yields the lowest cost (**\$0.1780**) and highest cost efficiency (**25.76 MS/1¢**) across all 11 variants. Removing **C1 context slicing** triggers the sharpest holistic degradation: passing symbols drop **81/84 → 68/84**, line coverage falls **−7.79 pp** (`keras_preprocessing`: 80.29% → 49.71%), $\text{MS}_{\text{all}}$ drops **−6.52 pp**, LLM calls rise 158 → 189, and API cost surges **+55.0%** (efficiency collapses to 15.20 MS/1¢). Removing **C2-S1/Veto** increases SLM calls **+37.9%** (235 → 324), cost **+40.5%**, and raw time **+17.7%** (retry-adjusted: +11.0%). Removing **C2-S2** raises cost **+55.0%** and raw time **+13.2%** (retry-adjusted: +6.6%), with 12-file sensitivity yielding 75.96% $\text{MS}_{\text{all}}$ (−0.47 pp vs. Full).
- **Execution Engine:** Disabling **parallelism and caching** (`W=1`) inflates runtime **+219.6% (3.20$\times$ slower**: 31.31 → 100.06 min); disabling **batch killing** (`B=1`) slows execution **+30.1%** (+16.1% cost); disabling **adaptive early stopping** slows execution **+26.5%** (+36.6% cost for +3.36 pp $\text{MS}_{\text{all}}$); and disabling persistent `MutationSession` is neutral (−6.7% time, +6.6% cost).

### 5.4.2. Nested LOFO-CV of the *Tri-Zone XGBoost* Pre-Router

Table~5.8 reports strictly nested 7-fold Leave-One-Family-Out cross-validation across all 1,056 MultiFileTest symbols (`results/summary/v2_predictive_router_lofo.csv`).

**Table 5.8:** Seven-fold nested LOFO-CV of the *Tri-Zone XGBoost* pre-router (1,056 symbols).

| Scope / Family | Samples | Pos. Rate | Threshold | ROC-AUC | PR-AUC | Accuracy | F1 | Fixed $T=5$ Acc | SLM Calls Avoided |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Overall LOFO-CV** | 1,056 | 0.9100 | 0.50 | **0.7103** | **0.9620** | **0.9100** | **0.9529** | 0.1780 | **1,861** |
| **Overall LOFO-CV** | 1,056 | 0.9100 | 0.85 | 0.7103 | 0.9620 | 0.8087 | 0.8906 | 0.1780 | 1,583 |
| `family_rlcard` | 498 | 0.8996 | 0.50 | 0.7407 | 0.9636 | 0.8996 | 0.9471 | 0.2269 | 840 |
| `family_stock` | 345 | 0.9101 | 0.50 | 0.7618 | 0.9624 | 0.9101 | 0.9530 | 0.1072 | 628 |
| `family_fuzzy` | 126 | 0.8889 | 0.50 | 0.7487 | 0.9566 | 0.8889 | 0.9412 | 0.2540 | 224 |
| `keras_preprocessing` | 39 | 1.0000 | 0.50 | --- | --- | 1.0000 | 1.0000 | 0.0000 | 78 |
| `tree` / `svm` / `slugify` | 24 / 15 / 9 | 1.0000 | 0.50 | --- | --- | 1.0000 | 1.0000 | 0.125 / 0.200 / 0.000 | 43 / 30 / 18 |

Deployed live at $(\tau_{\text{low}}, \tau_{\text{high}}) = (0.85, 0.92)$ (Table~5.6), Tri-Zone cuts SLM calls by **−57.9%** (235 → 99), slashes `phase_a_slm_s` by **−78.8%** (571.9 → 121.3 s), and remains **10.1% cheaper** than `Pure-LLM` (\$0.2413 vs. \$0.2685). Excluding one stochastic Phase-A miss on `slugify` (16.67%), on **5/6 repos** Tri-Zone reaches **83.48% $\text{MS}_{\text{all}}$**—within 0.72 pp of `Pure-LLM` (84.20%) at **8.5% lower cost**.

### 5.4.3. Three-Tier Audit of the C2 Equivalent Mutant Filter

Table~5.9 audits C2 across (1) offline ablation over **180 dual-annotated gold mutants** (`Rater-1` full context, `Rater-2` line-diff blind; $\kappa = 0.2462$ overall, $\kappa = 0.4773$ on 158 definitive), (2) live **60-run telemetry** (27,546 mutants), and (3) a **blind single-rater audit** (`rater1`) covering all 164 unique `seed_42` Stage-2 queries (`results/summary/v2_c2_filter_audit.csv`, `v2_c2_human_rater1_164.csv`).

**Table 5.9:** Three-tier C2 filter audit: offline ablation (180 gold), live telemetry (60 runs), and blind audit (164 live mutants).

| Audit Layer / Config | Reference | $n$ | TP / FP / TN / FN | Prec. (%) | Rec. (%) | F1 (%) | Acc. (%) | Notes |
| :--- | :--- | ---: | :---: | ---: | ---: | ---: | ---: | :--- |
| No veto ($\theta = 0.70$) | `Rater-1` (full ctx) | 180 | 7 / 14 / 157 / 2 | 33.33 | 77.78 | 46.67 | 91.11 | 7/14 `raise` FPs |
| No veto ($\theta = 0.70$) | `Rater-2` (def.) | 158 | 3 / 14 / 133 / 8 | 17.65 | 27.27 | 21.43 | 86.08 | No Hard Veto |
| No veto ($\theta = 0.70$) | Both agree | 150 | 3 / 13 / 133 / 1 | 18.75 | 75.00 | 30.00 | 90.67 | No Hard Veto |
| **Hard Veto (line, $\theta=0.85$)** | `Rater-1` (full ctx) | 180 | 7 / 5 / 166 / 2 | **58.33** | 77.78 | 66.67 | 96.11 | 9/14 FPs cut; 0 eq vetoed |
| Hard Veto (line, $\theta=0.85$) | `Rater-2` (def.) | 158 | 3 / 5 / 142 / 8 | 37.50 | 27.27 | 31.58 | 91.77 | 0/9 true eq vetoed |
| Hard Veto (line, $\theta=0.85$) | Both agree | 150 | 3 / 4 / 142 / 1 | 42.86 | 75.00 | 54.55 | 96.67 | 0/9 true eq vetoed |
| **Hard Veto (AST, $\theta=0.85$)** | `Rater-1` (full ctx) | 180 | 7 / 4 / 167 / 2 | **63.64** | 77.78 | **70.00** | **96.67** | 10/14 `raise` FPs cut |
| Hard Veto (AST, $\theta=0.85$) | `Rater-2` (def.) | 158 | 3 / 4 / 143 / 8 | 42.86 | 27.27 | 33.33 | 92.41 | Multi-line `raise` AST |
| Hard Veto (AST, $\theta=0.85$) | Both agree | 150 | 3 / 3 / 143 / 1 | 50.00 | 75.00 | 60.00 | 97.33 | Multi-line `raise` AST |
| Live 60 runs (27,546) | Runtime log | 549 | --- / **0** / --- / --- | --- | --- | --- | --- | 7 S1; 419 CE-rej; 3 parse err; 0 S2 pos |
| Blind 164 (`seed_42`) | `rater1` (def.) | 135 | 0 / **0** / 113 / 22 | N/A | 0.00 | 0.00 | **83.70** | **100.00% Sp.**; 18/22 CE halluc.; 29 `unsure` |

Hard Non-Equivalent Veto Guards fire on 86/180 (47.8%) gold mutants with **0/9 true equivalents vetoed**, lifting offline precision from **33.33% to 58.33%** (line-level) and **63.64%** (multi-line `raise` AST, 70.00% F1, 96.67% accuracy). Live across 60 runs (27,546 mutants, 24,618 killed, 2,921 surviving), Stage~1 deterministically filters 7 mutants (`gin_rummy`: 5, `tree`: 2), Stage~2 evaluates 549 queries (419 rejected via `counterexample_found`, 3 parse errors), and emits **0/549 false positives**. On the blind 164-mutant audit (113 killable, 22 equivalent, 29 `unsure`), the definitive subset ($n=135$) attains **100.00% Specificity** (113/113), **83.70% NPV/Accuracy**, and Precision `N/A` (0/0), with **18/22 (81.8%) FNs** caused by hallucinated non-differentiating 7B SLM counterexamples and **4/22 (18.2%)** by surface syntax reasoning.

> **Answer to RQ3:** On identical Colab L4 hardware, Full `PyMutRoute` achieves top cost efficiency (**25.76 MS/1¢**). Disabling C1 hurts quality and cost most (−6.52 pp $\text{MS}_{\text{all}}$, +55.0% cost); disabling C2-S1/Veto or C2-S2 raises cost +40.5%/+55.0%; disabling parallelism, batching, or early stopping adds **+219.6% (3.20$\times$)**, **+30.1%**, and **+26.5%** latency. Hard Veto Guards lift offline C2 precision to **58.33%/63.64%** (0 true equivalents vetoed) and deliver **100.00% Specificity** live.

---

## 5.5. RQ4 Results: Robustness, Failure Modes, and AST Test-Smell Audit

Auditing 300 MultiFileTest runs, 1,056 symbol checkpoints, 18 component-ablation suites, and 26 BugsInPy runs highlights **five dominant findings**:

1. **Zero `mutmut` Harness Failures Outside `doudizhu`:** Both `PyMutRoute` and `Pure-LLM` achieve **0/57 zero-MS runs** (`not_checked=0` throughout) across 19 clean repositories, whereas **CoverUp suffers 11/57 zero-MS runs** due to trampoline/flat-module mismatches (`stock` $\times 3$, `structly` $\times 3$, `tree` $\times 3$, `svm/1337`, `gin_rummy/2026`).
2. **Import-Time Relative-Path Fragility:** `doudizhu/utils.py` reads `././jsondata/card_type.json` at import time, breaking 2/3 `PyMutRoute` seeds (`1337` passed 100%, 59.89% $\text{MS}_{\text{all}}$) and 3/3 `Pure-LLM` seeds. Similarly, one unused top-level `import keras` (present on Colab, absent in Docker) blocked collection of 12 otherwise 100%-passing `keras_preprocessing` files under *w/o C2-S2*.
3. **Dynamic Python Constructs:** `PyMutRoute` resolves **1,004/1,056 symbols (95.08%)**, vs. 1,017/1,056 (96.31%) for Pure-LLM and only 123/1,056 (11.65%) for Pure-SLM. The 52 unresolved symbols cluster in descriptor/metaclass invariants (`structly`, `stock*`) and stateful game-judge logic (`gin_rummy`).
4. **Unverified SLM Counterexamples in C2 Stage~2:** 18/22 blind-audit FNs stem from hallucinated 7B SLM counterexamples, motivating executable counterexample verification.
5. **Legacy Python~3.8 and Monolith Limits (BugsInPy):** 20/26 BugsInPy bugs ran Python~3.8 (incompatible with `mutmut 3.8.1`) and 4/26 targeted 2.9k–5.6k LOC `youtube-dl` monoliths, limiting Phase~B to 2/26 bugs.

### 5.5.1. AST Test-Smell Audit (300 Generated Suites)

To assess maintainability beyond coverage and mutation `[cite: ouedraogo2026testsmells]`, `src/pymutroute/smells/detector.py` audits seven Python AST test smells across all **300 MultiFileTest suites** (60/method; combined from `results/summary/v2_smells_summary.csv` and `smells_summary.csv` in Table~5.10).

**Table 5.10:** AST test-smell density across all 300 MultiFileTest suites (60 suites/method).

| Method ($n=60$) | Files | Tests | Total Smells | Smells/Test | Magic Num. | Assert. Roul. | Eager Test | Cond. Logic | Sens. Eq. | Dup. Assert | Mystery Guest |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pynguin (0.48.0) | 224 | 1,528 | 2,362 | 1.5458 | 1,584 | 561 | 217 | 0 | 0 | 0 | **0** |
| CoverUp (v0.6.3) | 1,604 | 3,137 | 4,615 | 1.4712 | 1,770 | 1,753 | 572 | 348 | 132 | 40 | **0** |
| Pure-SLM (7B) | 123 | 773 | 499 | 0.6455 | 247 | 136 | 12 | 25 | 78 | 1 | **0** |
| Pure-LLM | 1,017 | 9,367 | 8,759 | **0.9351** | 2,899 | 3,436 | 1,248 | 789 | 347 | 40 | **0** |
| **PyMutRoute (Full)** | **1,004** | **6,527** | **6,818** | **1.0446** | **2,993** | **2,253** | **653** | **533** | **363** | **23** | **0** |

`PyMutRoute` records **1.0446 smells/test** (6,818 smells / 6,527 tests, **0 *Mystery Guest*** thanks to C1 context isolation)—**29.0% lower than CoverUp** (1.4712) and **32.4% lower than Pynguin** (1.5458), comparable to `Pure-LLM` (0.9351). Pure-SLM posts lower density (0.6455) solely because it emits trivial stubs (773 tests, 4.59% $\text{MS}_{\text{all}}$).

> **Answer to RQ4:** `PyMutRoute` eliminates `mutmut` harness failures outside `doudizhu` (**0/57** vs. 11/57 for CoverUp) and resolves **95.08%** of symbols. Residual gaps center on relative-path imports, hallucinated SLM counterexamples, and Python~3.8 limits in BugsInPy. Test-smell density reaches **1.0446 smells/test** (**−29.0%** vs. CoverUp, **−32.4%** vs. Pynguin, **0 *Mystery Guest***).

---

## 5.6. Threats to Validity

- **Internal Validity:** LLM stochasticity is controlled via `temperature = 0.2 / 0.0` and $N=3$ seeds on the main benchmark; the 10 RQ3 ablation variants execute at a single seed (`seed=42`), so small $\pm 1$–$2$ pp shifts merit cautious interpretation. Two component runs (*w/o C2-S1* on `fuzzywuzzy` and *w/o C2-S2* on `stock2`) incurred 2 transient HTTP retries (both raw and retry-adjusted times reported), and the unused `import keras` in *w/o C2-S2* on `keras_preprocessing` is reported alongside its 12-file sensitivity.
- **External Validity:** MultiFileTest exhibits family clustering (`rlcard`, `stock`/`structly`); we mitigate homogeneity bias by reporting 20-repo, 7-family, and 19-repo subsets alongside 26 BugsInPy bugs. `PyMutRoute`/`Pure-LLM` ran on Colab L4 GPUs while `CoverUp`/`Pynguin` ran on CPU Docker; all 66 RQ3 ablations shared the exact same L4 host.
- **Construct Validity:** Synthetic `mutmut 3.8.1` operators omit certain real faults and require Python $\ge 3.10$ (restricting BugsInPy Phase~B to 2/26 bugs); we complement mutation score with real-bug regression detection `[cite: zhao2026correlation]` and AST test-smell auditing `[cite: ouedraogo2026testsmells]`. The offline 180-mutant C2 benchmark used dual raters ($\kappa = 0.2462 / 0.4773$), whereas the live 164-mutant blind audit used a single rater (`rater1`) and saw zero live Stage-2 positives; the full-context sheet `v2_mutants_sample_164_context.csv` is openly released for independent replication.
