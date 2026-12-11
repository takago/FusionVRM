"""Experimental upper-body contact physics preferences."""
from fusionvrm.core.numbers import bounded_float


def physics_settings(config):
    raw = config.get('touch_physics', {})
    if not isinstance(raw, dict):
        raw = {}
    return dict(enabled=raw.get('enabled') is True,
                force=bounded_float(raw.get('force'), 10., 5., 150.),
                softness=bounded_float(raw.get('softness'), -2.7, -5., -1.5),
                damping=bounded_float(raw.get('damping'), .04, .01, .15))
