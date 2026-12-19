"""Finite, bounded configuration numbers."""
import math


def bounded_float(value, default, low, high):
    try:
        number = float(value)
        return max(low, min(high, number)) if math.isfinite(number) else default
    except (TypeError, ValueError, OverflowError):
        return default


def is_number_in_range(value, low, high):
    """Strict numeric input (no coercion or clamping)."""
    return type(value) in (int, float) and low <= value <= high and math.isfinite(value)
