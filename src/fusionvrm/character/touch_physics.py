"""Experimental upper-body contact physics preferences."""
import math


def physics_settings(config):
    raw = config.get('touch_physics', {})
    if not isinstance(raw, dict):
        raw = {}
    def number(key, default, low, high):
        try:
            value = float(raw.get(key, default))
            return max(low, min(high, value)) if math.isfinite(value) else default
        except (TypeError, ValueError):
            return default
    return dict(enabled=raw.get('enabled') is True,
                force=number('force', 10., 5., 150.),
                softness=number('softness', -2.7, -5., -1.5),
                damping=number('damping', .04, .01, .15))
