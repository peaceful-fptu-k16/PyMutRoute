"""Basic arithmetic operations for the mini_calc fixture project."""

from __future__ import annotations


def add(a: float, b: float) -> float:
    """Return the sum of two numbers."""
    return a + b


def divide(numerator: float, denominator: float) -> float:
    """Divide numerator by denominator, raising ValueError on zero."""
    if denominator == 0:
        raise ValueError("denominator must not be zero")
    return numerator / denominator


def clamp(value: float, low: float, high: float) -> float:
    """Clamp value to the inclusive interval [low, high]."""
    if low > high:
        raise ValueError("low must be <= high")
    if value < low:
        return low
    if value > high:
        return high
    return value
