# Blind Dual-Rater Labeling Guide for C2 Equivalent Mutant Auditing

This guide documents the independent blind annotation protocol used by two raters (`rater1`, `rater2`) to evaluate **164 live surviving mutants** sampled from the C2 Stage-2 audit (`seed=42`).

## 1. Files
| File | Description |
|---|---|
| `v2_blind_rater1.csv` | Independent blind labels from Rater 1 (model predictions hidden during annotation) |
| `v2_blind_rater2.csv` | Independent blind labels from Rater 2 (model predictions and Rater 1 labels hidden during annotation) |
| `v2_mutants_sample_164_context.csv` | Full mutant context paired with archived C2 Stage-2 predictions (opened only after locking both rater files) |
| `v3_c2_disagreements_26.csv` | All 26 rater disagreements (23 involving `unsure`, 3 direct `equivalent`/`killable` conflicts inspected in source) |
| `mutants_sample_180.csv` | Offline 180-mutant benchmark used for Hard Non-Equivalent Veto Guard counterfactual evaluation |
| `mutants_labeled_rater1.csv`, `mutants_rater2.csv` | Independent labels for the offline 180-mutant benchmark |

## 2. Three-Class Labeling Convention
| Label | Definition |
|---|---|
| `equivalent` | No valid input or program state produces an observable difference (return value, mutated state, exception type/message, or observable side effects). |
| `killable` | At least one valid input or state triggers an observable behavioral difference, even if the current test suite does not yet assert it. |
| `unsure` | Context is insufficient to determine equivalence reliably. |

## 3. Hard Non-Equivalent Veto Patterns
Before assigning `equivalent`, verify the mutant does not modify:
1. **`None` or constant swaps** (e.g., `None` <-> `""`/`0`/`False`, boundary flips `<` <-> `<=`).
2. **Exception messages or types** inside `raise ...Error("...")`.
3. **Dictionary keys or business-logic string literals**.
4. **Default parameter values** in function signatures.

## 4. Reproducing Agreement Metrics
```bash
PYTHONPATH=src:. .venv/bin/python experiments/scripts/audit_c2_v2.py \
  --v2-human-csv experiments/labels/v2_blind_rater1.csv \
  --v2-human-rater2-csv experiments/labels/v2_blind_rater2.csv \
  --out-csv results/reproduced_tables/v2_c2_filter_audit.csv \
  --dual-rater-out-csv results/reproduced_tables/v3_c2_dual_rater_audit.csv
```
