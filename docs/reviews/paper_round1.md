# Simulated Peer Review — Round 1 (`paper/`, P5.2)

- **Target Venue / Format:** IEEE Conference Track (APSEC / ASE / SANER style, double-blind, 10–12 pages)
- **Reviewer Roster:**
  - **Reviewer 1 (R1):** Empirical SE Methodology & Statistical Rigor
  - **Reviewer 2 (R2):** Automated Test Generation, Mutation Testing & LLM Systems
  - **Reviewer 3 (R3):** Artifact Reproducibility, Presentation & Double-Blind Compliance

---

## Summary of Issues Found

| ID | Severity | Reviewer | Location | Issue & Action Required |
|---|---|---|---|---|
| **M1** | 🔴 Major | R1 | `paper/sections/setup.tex`, `results.tex` (`tab:rq1_stats`) | `setup.tex` promises Holm–Bonferroni multiple-comparison adjustment, yet `tab:rq1_stats` reports only unadjusted Wilcoxon $p$-values. Applying Holm–Bonferroni ($m=4$ baselines/metric) reveals that `Full vs. Pure-LLM` Line Cov ($p=0.0289 \rightarrow p_{\text{adj}}=0.0578$) and Branch Cov ($p=0.0304 \rightarrow p_{\text{adj}}=0.0608$) are **not** significant, while Cost savings ($p_{\text{adj}} < 0.001$) remain significant; furthermore, at $n=7$ families, the smallest possible two-sided Wilcoxon $p=2/2^7=0.0156$ means $4 \times 0.0156 = 0.0624$ cannot mathematically clear $0.05$ under Holm–Bonferroni even with $7/7$ unanimous directional wins. Report $p_{\text{adj}}$ explicitly and explain the $n=7$ power ceiling. |
| **M2** | 🔴 Major | R2 | `paper/sections/results.tex` (RQ3 / C2) | With C2 Stage 1+2 Precision = $33.33\%$ ($14$ FPs out of $21$ predicted equivalents), a reader will worry that skipping $2/3$ of C2-filtered mutants degrades Mutation Score. Quantify the actual filtering footprint on our 300-run corpus (`188` filtered out of `25,604` killed+survived mutants = **$0.73\%$**) to prove that the worst-case MS impact is strictly bounded below $<0.8\%$. |
| **M3** | 🟠 Minor | R1, R2 | `paper/sections/results.tex` (RQ1, RQ2) | Cross-check `RQ1` discussion of `mutmut` non-zero runs (`54/60`, `48/60`, `49/60`) and explicitly frame the `Full` vs. `Pure-LLM` wall-clock latency trade-off (`3,793.4s` vs. `2,151.6s` mean per project run, motivating P4.8 predictive routing). |
| **M4** | 🟠 Minor | R3 | `paper/sections/setup.tex`, `results.tex` | Avoid vague "offline automated test suite" wording; report exact verified repo check details (`verify_repo.py`, `ruff`, `mypy`, `pytest` passing offline checks) and confirm zero local username/path leaks across `paper/*.tex`. Clarify `pareto.svg` visualization in `REPRODUCE.md` alongside Table~\ref{tab:rq2_pareto}. |
| **M5** | 🟠 Minor | R3 | Structural LaTeX audit | Ensure all `\ref{...}` targets match `lst:motivating` and all BibTeX `\cite{...}` keys resolve cleanly with zero unexpanded `\pmrtodo` or Markdown artifacts. |

---

## Detailed Reviewer Reports

### Reviewer 1 — Empirical SE Methodology & Statistical Rigor (Weak Accept pending M1, M3)
- **🟢 Strengths:** Multi-seed ($N=3$) evaluation over 300 runs; explicit 7-family deduplication (`FAMILY_7_UNITS`) to control `rlcard` and `stock*` homogeneity bias; transparent retention of `0%` MS runs from `mutmut` instrumentation and `doudizhu` path issues rather than cherry-picking; combined multi-file benchmark + 26 verified real BugsInPy bugs.
- **🔴 M1 (Holm–Bonferroni & Power):** Section `setup.tex` cites Holm–Bonferroni adjustment, so Table~\ref{tab:rq1_stats} must display adjusted $p$-values (or explicitly state $p_{\text{adj}}$ results) and avoid overstating unadjusted $p=0.029$/$0.030$ coverage differences or $p=0.047$ family-cost differences. Note explicitly why $n=7$ paired units yield a floor of $p=0.0156$ ($p_{\text{adj}}=0.0624$ at $m=4$).
- **🟠 M3 (Latency Reporting):** Section `setup.tex` promises wall-clock latency in RQ2; add mean runtime per run (`Full` `3,793s`, `Pure-LLM` `2,152s`, `CoverUp` `522s`) to Table~\ref{tab:rq2_pareto} / prose so the latency trade-off of local 7B inference + `mutmut` loops is transparent and directly motivates P4.8.

### Reviewer 2 — Mutation Testing & LLM Systems (Weak Accept pending M2, M3)
- **🟢 Strengths:** Clean synergy between C1 (cross-file slicing), C2 (decoupled from `mutate_only_covered_lines`), and C3 (execution-guided cascading). BugsInPy differential (`57.7%` vs `7.7%`) strongly supports Phase B mutation-guided oracles over pure coverage. Offline P4.8 LOFO CV and P4.9 AST smell audit add meaningful architectural depth.
- **🔴 M2 (C2 Precision Risk):** Precision of $33.33\%$ looks low in isolation. Quantify that C2 filters only $188$ mutants across $1{,}056$ symbol runs ($<0.8\%$ of evaluated mutants), and emphasize that C2 Recall ($77.78\%$) prevents wasted escalation loops while the FP analysis directly yields an AST rule patch (`raise` literals).

### Reviewer 3 — Artifact, Presentation & Double-Blind Check (Accept pending M4, M5)
- **🟢 Strengths:** Well-organized IEEE structure, honest Threats to Validity (distinguishing executed 300-run evaluation from pre-configured live P4.4/P4.8/P4.9 extensions), double-blind clean title/author block and zero host-path leaks found in source `.tex`.
- **🟠 M4 & M5:** Report concrete repo quality metrics in Section~\ref{sec:infrastructure}, list exact runtime in Table~\ref{tab:rq2_pareto}, and confirm every cross-reference (`\ref`/`\cite`) passes an automated LaTeX verifier.
