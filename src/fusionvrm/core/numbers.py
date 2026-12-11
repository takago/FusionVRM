"""Finite, bounded configuration numbers."""
import math


def bounded_float(value, default, low, high):
    try:
        number = float(value)
        return max(low, min(high, number)) if math.isfinite(number) else default
    except (TypeError, ValueError, OverflowError):
        return default
