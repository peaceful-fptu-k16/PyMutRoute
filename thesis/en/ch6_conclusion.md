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
- **Verified Filter Quality, Live Ablations, and Extensions:** C2 achieves **91.11% accuracy** and **77.78% recall** ($\kappa = 0.4773$ definitive) while bounding filtered mutants to `0.73%` (`188 / 25,604`). Live P4.4 ablations prove disabling C1 raises spend **+24.6%** and latency **+83.1%**, disabling C2 Stage~1 slows runs **+68.6%**, disabling C2 Stage~2 cuts filtered equivalents **-86.4%**, and $(2, 1, 5)$ minimizes runtime (`3,090.7s`). Learned Round-0 pre-routing (`P4.8`) attains **95.36% LOFO-CV accuracy** and cuts live runtime **20.6%** (`76.2%` fewer SLM calls), while `TestSmellRefactorer` (`P4.9`) removes **-7.89%** test smells (`621 -> 572`) at **\$0.0000 API spend** with zero quality regressions.

---

## 6.2. Remaining Limitations

1. **Sequential SLM Tier-1 Latency:** Default *SLM-first* cascaded routing incurs longer wall-clock execution (`3,793.4s` vs. `2,151.6s` for `Pure-LLM`) because Tier~1 alone solves `11.65%` of MultiFileTest symbols end-to-end before triggering escalation.
2. **Exception-Message False Positives in C2 Stage~2:** Half (`7/14`) of Stage-2 false positives stem from `raise` exception string mutations tested by `pytest.raises(..., match=...)`, contributing to `33.33%` precision despite the `0.73%` global volume cap.
3. **Infrastructure Bounds of `mutmut 3.8.1`:** Legacy Python~3.8 virtualenvs cannot execute Phase~B `mutmut`, multi-thousand-line monoliths (`youtube-dl`) exceed file-level mutation budgets, and merged suites exhibit occasional trampoline clean-run stalls (`4/60` `full`, fewer than `9/60` `Pure-LLM`).

---

## 6.3. Directions for Future Research

1. **Conservative `raise`-Literal Guard in C2 Stage~1:** Flagging string literal perturbations inside `raise`, `warnings.warn`, and default parameter literals as immediately *killable* before Stage~2 eliminates 50% of observed false positives at zero cost.
2. **Function-Scoped Mutation Slicing:** Restricting `mutmut` instrumentation strictly to target function AST spans will scale Phase~B cleanly onto large monolithic files such as `youtube-dl`.
3. **Budget-Adaptive Hybrid Routing (C3 + P4.8):** Training a joint cost-and-latency controller blending cascaded C3 (**\$1.3112** minimum API spend) with `PredictiveRouterPolicy` (`-20.6%` live runtime) under per-pipeline SLA targets.
