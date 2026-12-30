"""Cross-file statistical helpers calling functions from mini_calc.ops."""

from __future__ import annotations

from collections.abc import Sequence

from mini_calc.ops import add, clamp, divide


def mean(values: Sequence[float]) -> float:
    """Compute the arithmetic mean of a non-empty sequence."""
    if not values:
        raise ValueError("values must not be empty")
    total = 0.0
    for item in values:
        total = add(total, item)
    return divide(total, float(len(values)))


def weighted_average(values: Sequence[float], weights: Sequence[float]) -> float:
    """Compute the weighted average of values using matching positive weights."""
    if len(values) != len(weights) or not values:
        raise ValueError("values and weights must have the same non-zero length")
    weighted_sum = 0.0
    weight_total = 0.0
    for val, weight in zip(values, weights, strict=True):
        if weight < 0:
            raise ValueError("weights must be non-negative")
        weighted_sum = add(weighted_sum, val * weight)
        weight_total = add(weight_total, weight)
    return divide(weighted_sum, weight_total)


def summarize(values: Sequence[float], low: float = 0.0, high: float = 100.0) -> dict[str, float]:
    """Return raw and clamped mean for a sequence of values."""
    avg = mean(values)
    return {
        "mean": avg,
        "clamped_mean": clamp(avg, low, high),
    }
