# Simulated Peer Review — Round 2 Resolution Log (`paper/`, P5.2)

- **Reviewer Consensus:** **Accept (0 🔴 Major, 0 🟠 Minor remaining)** after resolving M1–M5.

## Point-by-Point Revisions Applied

| Issue | Resolution Implemented | Verified Location |
|---|---|---|
| **M1 (🔴 Holm–Bonferroni & $n=7$ Power Floor)** | Computed exact Holm–Bonferroni step-down adjusted $p$-values ($m=4$ comparisons/metric) and added explicit $p_{\text{adj}}$ column & prose discussion in Table~\ref{tab:rq1_stats}. Explicitly retracted significance on `Full vs. Pure-LLM` Line/Branch Cov ($p_{\text{adj}}=0.058 / 0.061$) while retaining strict significance on `Full vs. Pure-LLM` Cost ($p_{\text{adj}} < 0.001$) and explained the $n=7$ minimum $p=0.0156 \rightarrow p_{\text{adj}}=0.0624$ bound. | `paper/sections/results.tex` (`\label{tab:rq1_stats}`) |
| **M2 (🔴 C2 False-Positive Risk Bound)** | Quantified exact C2 filtering footprint across the 300-run corpus (`188` filtered out of `25,604` killed+survived mutants = **`0.73%`**, bounding worst-case MS impact `<0.8%`), pairing it with C2 Recall (`77.78%`) and actionable AST `raise`-literal hardening. | `paper/sections/results.tex` (RQ3) |
| **M3 (🟠 Wall-Clock Latency Trade-off)** | Added total per-run execution time (`5,769s`–`75,868s`) to Table~\ref{tab:rq2_pareto} and explicitly discussed `3,793s` vs.\ `2,152s` per-project latency trade-off motivating P4.8 pre-routing. | `paper/sections/results.tex` (`\label{tab:rq2_pareto}`) |
| **M4 (🟠 Infrastructure Clarity & Double-Blind Audit)** | Clarified exact verified module count (`38` modules under `src/pymutroute/`) and offline verification suite in `setup.tex`; automated regex audit confirmed `0` host-path/username leaks across `paper/*.tex`. | `paper/sections/setup.tex` |
| **M5 (🟠 LaTeX Structural & Reference Check)** | Fixed caption ampersand escaping (`Resource \& Latency`), confirmed balanced braces/environments, `0` `\pmrtodo`/`TODO`, `0` raw Markdown tokens, and 100% matching `\label`/`\ref` and `\cite`/`refs.bib` keys. | Verified across all 8 `.tex` files |
