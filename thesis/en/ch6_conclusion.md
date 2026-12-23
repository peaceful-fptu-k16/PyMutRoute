# Chapter 6: Conclusion and Future Work

This final chapter synthesizes the scientific and engineering outcomes of this Master of Software Engineering thesis on **PyMutRoute (`v0.1.0`)**, reviews remaining system limitations transparently, and outlines concrete avenues for future research.

---

## 6.1. Summary of Contributions and Empirical Findings

This thesis designed, implemented, packaged, and empirically validated **PyMutRoute (`v0.1.0`)**, an open-source, cost-aware framework for automated multi-file Python unit test generation built around three mutually reinforcing technical contributions:
1. **C1 — Token-Budgeted Cross-File AST & Call-Graph Slicing (`slicer/`):** Indexes multi-file packages (`flat` and `src/` layouts), resolves relative imports and cycle-guarded `__init__.py` re-exports, compacts 1–2 hop callees cleanly within a deterministic token budget, and scores structural `cross_file_complexity` before truncation.
2. **C2 — Precision-First Two-Stage Equivalent Mutant Filter (`mutation/`):** Decouples semantic filtering from `mutmut`'s `mutate_only_covered_lines` infrastructure option by uniting five zero-cost, Python-type-preserving AST rules (Stage~1) with a conservative `temperature = 0.0` local SLM classifier (Stage~2).
3. **C3 — Execution-Guided Cascaded SLM–LLM Routing & Budget Guard (`router/`, `agent/`):** Defaults generation and repair to a free local 7B SLM and escalates to a frontier LLM strictly upon deterministic `pytest`/`mutmut` signals ($k$ consecutive failures, $m$ stubborn mutant rounds, or cross-file complexity $T$), bounded by a hard USD cap.

As a complete Software Engineering artifact, **PyMutRoute `v0.1.0`** packages verified `.whl` / `.tar.gz` distributions alongside three user interfaces (Typer CLI, Composite GitHub Action for PR checks, and a 4-tab Streamlit Web Dashboard), scales cleanly to **38 typed Python modules** (incorporating `PredictiveRouterPolicy` for P4.8 and `TestSmellRefactorer` with `RegressionGate` for P4.9), and passes strict `ruff`, `mypy --strict`, `verify_repo.py`, `pytest`, and SHA-256 replication checks (`results/MANIFEST.sha256`).

Across the entire empirical campaign (**300 MultiFileTest runs**, **26 verified BugsInPy bugs**, **180 dual-annotated surviving mutants**, and **6-project live P4.4/P4.8/P4.9 evaluations** within **\$14.9636 / \$50.00** API spend):
- **Superior Fault-Detection Adequacy:** `PyMutRoute (full)` achieves **96.57% pass rate**, **89.04% line coverage**, and the highest **Mutation Score (71.06% MS_all / 79.80% MS_cov)**—outperforming CoverUp by **+13.45 pp** (`57.61%`) and Pure-LLM by **+2.24 pp** (`68.82%`). Under 7-family deduplication, `full` leads both pass rate (**98.88%**) and MS_all (**73.68%**, +20.98 pp vs. CoverUp with $\hat{A}_{12}=0.755$ *large*). On 26 real BugsInPy faults, PyMutRoute detects **15/26 (57.7%)**—$7.5\times$ CoverUp's **2/26 (7.7%)**.
- **Statistically Significant Cost Efficiency & Pareto Optimality:** C3 offloads **66.12% of calls** to the \$0 local 7B SLM, cutting Tier~2 expenditure by **25.02%** across 20 projects (\$1.3112 vs. \$1.7488; Wilcoxon $p_{\text{adj}} < 0.001$; **33.2%** across independent families) and strictly Pareto-dominating `Pure-LLM`.
- **Verified Filter Quality, Live Ablations, and Extensions:** C2 v1.0 achieves **91.11% accuracy** and **77.78% recall** ($\kappa = 0.4773$ definitive) while bounding filtered mutants to `0.73%` (`188 / 25,604`). Live P4.4 ablations prove disabling C1 raises spend **+24.6%** and latency **+83.1%**, disabling C2 Stage~1 slows runs **+68.6%**, disabling C2 Stage~2 cuts filtered equivalents **-86.4%**, and $(2, 1, 5)$ minimizes runtime (`3,090.7s`). Learned Round-0 pre-routing (`P4.8`) attains **95.36% LOFO-CV accuracy** and cuts live runtime **20.6%** (`76.2%` fewer SLM calls), while `TestSmellRefactorer` (`P4.9`) removes **-7.89%** test smells (`621 -> 572`) at **\$0.0000 API spend** with zero quality regressions.
- **PyMutRoute v2.0 Breakthrough (`v0.2.0`, 150/150 Clean Colab L4 Runs):** Across **120 clean main runs** (`0` retries, `0` `not_checked`), `v2_full` cuts mean latency by **-90.34% (10.35×**: `63.22 → 6.11` min/repo, $p_{\text{adj}} = 7.64 \times 10^{-6}$, $\hat{A}_{12}=0.000$), saves **-24.89%** total API spend vs. `v2_pure_llm` (`\$2.6260` vs. `\$3.4963`, $p_{\text{adj}} = 9.54 \times 10^{-5}$) and **-33.24%** vs. `v1_full`, and achieves the highest cost efficiency (**16.36 MS/1¢** at `71.60%` MS_all, `83.63%` MS_cov). Same-hardware Package~2 ablations (**30 clean runs**, 6 core repos) isolate bounded parallelism + caching (**3.20×**), batch killing `B=3` (**+30.1%** latency if disabled), and adaptive early stopping (**+26.5%** latency, **+36.6%** cost if disabled), while persistent sessions remain neutral on `mutmut 3.8`; nested-LOFO **Tri-Zone `(0.85, 0.92)`** cuts SLM calls **-57.9%**, slashes `phase_a_slm_s` **-78.8%**, and reaches `83.48%` MS_all across 5/6 non-outlier repos. C2 v2 Hard Non-Equivalent Veto Guards raise counterfactual precision on the 180 gold mutants from **33.33% → 58.33%** (**63.64%** with multi-line `raise` context, `0` added FN) and emit **0/549** live Stage-2 FPs across `27,546` mutants.

---

## 6.2. Remaining Limitations

1. **Cost–Quality Trade-off and Outlier Sensitivity:** Although `v2_full` saves `24.89%` API cost and leads `MS/1¢`, `v2_pure_llm` finishes `52.0s` faster (`+16.54%`) and attains `+8.25 pp` higher MS_all ($p_{\text{adj}} = 0.0769$ *ns* at `n=20`; significant at `n=60`), while `v2_predictive_trizone` experienced a single Phase-A miss on `slugify` (`16.67%`).
2. **Stage-2 Conservatism in C2 v2:** Counterexample-first prompting eliminated live Stage-2 FPs (`0/549`) while sharply reducing Stage-2 semantic recall, and counterfactual auditing on v1.0's 180 gold mutants does not replace fresh human dual-rater annotation.
3. **Infrastructure Bounds of `mutmut 3.8.1` and Relative Paths:** Legacy Python~3.8 virtualenvs cannot run Phase~B `mutmut`, monolith files (`youtube-dl`) exceed file-level mutation budgets, and `doudizhu`'s relative JSON path triggers `FileNotFoundError` on `2/3` seeds.

---

## 6.3. Directions for Future Research

1. **Human Dual-Rater Re-Annotation & Precision–Recall Calibration:** Annotate the released context-rich sheet (`experiments/labels/v2_mutants_sample_164_context.csv`) with two independent raters and relax Stage-2 prompting carefully to recover true semantic equivalents without reintroducing FPs.
2. **Function-Scoped Mutation Slicing:** Restrict `mutmut` instrumentation strictly to target function AST spans to scale Phase~B onto large monoliths such as `youtube-dl`.
3. **Benchmark Expansion (`n ≥ 12` Independent Families) & Cross-Model Validation:** Onboard the candidate repositories listed in `experiments/v2_benchmark_candidates.md`, re-run `CoverUp`/`BugsInPy` on `v0.2.0`, and validate across additional LLM/SLM model families.
