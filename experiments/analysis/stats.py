"""Pure-Python statistical tests and classification metrics for PyMutRoute Phase 4.

Implements:
- Wilcoxon signed-rank test (exact DP for small untied samples, tie-corrected normal
  approximation otherwise)
- Holm-Bonferroni step-down multiple-testing p-value adjustment
- Vargha-Delaney A12 nonparametric effect size
- Binary classification Precision / Recall / F1 / Accuracy
- Cohen's kappa inter-rater agreement
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class WilcoxonResult:
    """Result of a two-sided paired Wilcoxon signed-rank test."""

    statistic: float
    p_value: float
    n_nonzero: int
    significant: bool
    method: str


@dataclass(frozen=True)
class VarghaDelaneyResult:
    """Result of Vargha-Delaney A12 stochastic superiority effect size."""

    a12: float
    magnitude: str


@dataclass(frozen=True)
class ClassificationMetrics:
    """Binary classification metrics for equivalent mutant filtering."""

    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1: float
    accuracy: float


@dataclass(frozen=True)
class CohenKappaResult:
    """Inter-rater agreement summary using Cohen's kappa."""

    kappa: float
    observed_agreement: float
    expected_agreement: float
    interpretation: str
    n_items: int


def mean_std(values: Sequence[float]) -> tuple[float, float]:
    """Return ``(mean, sample_std)`` with Bessel correction when ``len(values) >= 2``."""
    if not values:
        raise ValueError("values must not be empty")
    n = len(values)
    mu = sum(values) / n
    if n < 2:
        return mu, 0.0
    var = sum((v - mu) ** 2 for v in values) / (n - 1)
    return mu, math.sqrt(var)


def _rank_with_ties(abs_values: Sequence[float]) -> tuple[list[float], list[int]]:
    """Assign 1-based average ranks to ``abs_values`` and return tie group sizes."""
    indexed = sorted(enumerate(abs_values), key=lambda pair: pair[1])
    ranks = [0.0] * len(abs_values)
    tie_sizes: list[int] = []

    i = 0
    n = len(indexed)
    while i < n:
        j = i + 1
        while j < n and indexed[j][1] == indexed[i][1]:
            j += 1
        avg_rank = 0.5 * ((i + 1) + j)
        for k in range(i, j):
            ranks[indexed[k][0]] = avg_rank
        group_size = j - i
        if group_size > 1:
            tie_sizes.append(group_size)
        i = j

    return ranks, tie_sizes


def _exact_wilcoxon_two_sided_p(n: int, w_stat: int) -> float:
    """Compute exact two-sided p-value for untied Wilcoxon signed-rank statistic."""
    max_sum = n * (n + 1) // 2
    dp = [0] * (max_sum + 1)
    dp[0] = 1
    for rank in range(1, n + 1):
        for s in range(max_sum, rank - 1, -1):
            dp[s] += dp[s - rank]

    total = 1 << n
    tail_count = sum(dp[s] for s in range(min(w_stat, max_sum) + 1))
    return min(1.0, (2.0 * tail_count) / total)


def wilcoxon_signed_rank(
    x: Sequence[float],
    y: Sequence[float],
    *,
    alpha: float = 0.05,
    exact_threshold: int = 20,
) -> WilcoxonResult:
    """Run a two-sided paired Wilcoxon signed-rank test on ``x`` vs ``y``.

    Zero differences (``x_i == y_i``) are excluded following the Pratt/Wilcoxon
    standard convention. Exact DP p-values are computed when ``n_nonzero <= exact_threshold``
    and no ties exist in ``|x_i - y_i|``; otherwise a continuity- and tie-corrected
    normal approximation is used.
    """
    if len(x) != len(y):
        raise ValueError(f"Paired samples must have equal length ({len(x)} != {len(y)})")
    if not x:
        raise ValueError("Samples must not be empty")

    diffs = [a - b for a, b in zip(x, y, strict=True) if a != b]
    n = len(diffs)
    if n == 0:
        return WilcoxonResult(
            statistic=0.0,
            p_value=1.0,
            n_nonzero=0,
            significant=False,
            method="exact",
        )

    abs_diffs = [abs(d) for d in diffs]
    ranks, tie_sizes = _rank_with_ties(abs_diffs)

    w_plus = sum(r for d, r in zip(diffs, ranks, strict=True) if d > 0.0)
    w_minus = sum(r for d, r in zip(diffs, ranks, strict=True) if d < 0.0)
    w_stat = min(w_plus, w_minus)

    if not tie_sizes and n <= exact_threshold:
        p_val = _exact_wilcoxon_two_sided_p(n, round(w_stat))
        method = "exact"
    else:
        mean_w = n * (n + 1) / 4.0
        tie_corr = sum(t * (t * t - 1) for t in tie_sizes) / 48.0
        var_w = (n * (n + 1) * (2 * n + 1) / 24.0) - tie_corr
        if var_w <= 0.0:
            p_val = 1.0
        else:
            z = (abs(w_stat - mean_w) - 0.5) / math.sqrt(var_w)
            z = max(0.0, z)
            p_val = min(1.0, math.erfc(z / math.sqrt(2.0)))
        method = "approx"

    return WilcoxonResult(
        statistic=round(w_stat, 6),
        p_value=round(p_val, 8),
        n_nonzero=n,
        significant=p_val < alpha,
        method=method,
    )


def vargha_delaney_a12(x: Sequence[float], y: Sequence[float]) -> VarghaDelaneyResult:
    """Compute Vargha-Delaney A12 effect size (probability that ``x`` outperforms ``y``).

    Magnitude thresholds follow Vargha & Delaney (2000):
    - ``|A12 - 0.5| < 0.06``: negligible
    - ``< 0.14``: small
    - ``< 0.21``: medium
    - ``>= 0.21``: large
    """
    if not x or not y:
        raise ValueError("Both x and y must be non-empty")

    wins = 0.0
    for xi in x:
        for yj in y:
            if xi > yj:
                wins += 1.0
            elif xi == yj:
                wins += 0.5

    a12 = wins / (len(x) * len(y))
    delta = abs(a12 - 0.5)
    if delta < 0.06:
        magnitude = "negligible"
    elif delta < 0.14:
        magnitude = "small"
    elif delta < 0.21:
        magnitude = "medium"
    else:
        magnitude = "large"

    return VarghaDelaneyResult(a12=round(a12, 6), magnitude=magnitude)


def classification_metrics(
    y_true: Sequence[str | bool],
    y_pred: Sequence[str | bool],
    *,
    positive_label: str | bool = "equivalent",
) -> ClassificationMetrics:
    """Compute binary Precision, Recall, F1, and Accuracy for ``positive_label``."""
    if len(y_true) != len(y_pred):
        raise ValueError(f"Label sequences must have equal length ({len(y_true)} != {len(y_pred)})")
    if not y_true:
        raise ValueError("Label sequences must not be empty")

    tp = fp = tn = fn = 0
    for truth, pred in zip(y_true, y_pred, strict=True):
        is_true_pos = truth == positive_label
        is_pred_pos = pred == positive_label
        if is_true_pos and is_pred_pos:
            tp += 1
        elif not is_true_pos and is_pred_pos:
            fp += 1
        elif not is_true_pos and not is_pred_pos:
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0.0 else 0.0
    accuracy = (tp + tn) / len(y_true)

    return ClassificationMetrics(
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=round(precision, 6),
        recall=round(recall, 6),
        f1=round(f1, 6),
        accuracy=round(accuracy, 6),
    )


def _interpret_kappa(kappa: float) -> str:
    """Interpret Cohen's kappa using Landis & Koch (1977) bands."""
    if kappa < 0.0:
        return "poor"
    if kappa <= 0.20:
        return "slight"
    if kappa <= 0.40:
        return "fair"
    if kappa <= 0.60:
        return "moderate"
    if kappa <= 0.80:
        return "substantial"
    return "almost_perfect"


def cohens_kappa(rater1: Sequence[str], rater2: Sequence[str]) -> CohenKappaResult:
    """Compute unweighted Cohen's kappa for two sequences of categorical labels."""
    if len(rater1) != len(rater2):
        raise ValueError(f"Rater sequences must have equal length ({len(rater1)} != {len(rater2)})")
    n = len(rater1)
    if n == 0:
        raise ValueError("Rater sequences must not be empty")

    agree = sum(1 for a, b in zip(rater1, rater2, strict=True) if a == b)
    p_o = agree / n

    c1 = Counter(rater1)
    c2 = Counter(rater2)
    categories = set(c1) | set(c2)
    p_e = sum((c1[cat] / n) * (c2[cat] / n) for cat in categories)

    if math.isclose(1.0 - p_e, 0.0, abs_tol=1e-12):
        kappa = 1.0 if math.isclose(p_o, 1.0, abs_tol=1e-12) else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    return CohenKappaResult(
        kappa=round(kappa, 6),
        observed_agreement=round(p_o, 6),
        expected_agreement=round(p_e, 6),
        interpretation=_interpret_kappa(kappa),
        n_items=n,
    )


def holm_bonferroni(p_values: Sequence[float]) -> list[float]:
    """Apply Holm-Bonferroni step-down adjustment to a family of p-values.

    Enforces monotonicity across sorted ranks and clamps outputs to ``[0.0, 1.0]``.
    """
    m = len(p_values)
    if m == 0:
        return []
    for idx, p in enumerate(p_values):
        if not math.isfinite(p) or not (0.0 <= p <= 1.0):
            raise ValueError(f"p-value at index {idx} must be finite in [0.0, 1.0], got {p}")

    indexed = sorted(enumerate(p_values), key=lambda pair: (pair[1], pair[0]))
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p_val) in enumerate(indexed):
        scaled = (m - rank) * p_val
        running_max = max(running_max, scaled)
        adjusted[orig_idx] = round(min(1.0, running_max), 8)
    return adjusted


__all__ = [
    "ClassificationMetrics",
    "CohenKappaResult",
    "VarghaDelaneyResult",
    "WilcoxonResult",
    "classification_metrics",
    "cohens_kappa",
    "holm_bonferroni",
    "mean_std",
    "vargha_delaney_a12",
    "wilcoxon_signed_rank",
]
