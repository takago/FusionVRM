"""Initial view settings and their normalization, independent of Qt."""
from fusionvrm.core.numbers import bounded_float


def initial_view(config):
    view = {"framing": "full", "zoom": 1., "yaw": 0., "pitch": 0.,
            "idle": "natural", "idle_strength": 100, "idle_motion": "",
            "input_shape": True, "auto_width": True, **config.get("view", {})}
    view['input_shape'] = True
    return view


def normalize_view(view, safe_view=False):
    if safe_view:
        view.update(framing="full", zoom=1., yaw=0., pitch=0., auto_width=False,
                    input_shape=False, width=420, height=680)
    for key, lo, hi in [('yaw', 0, 360), ('pitch', -89.9, 89.9)]:
        view[key] = bounded_float(view[key], 0., lo, hi)
    if view['framing'] not in ('full', 'upper', 'bust', 'face'):
        view['framing'] = 'full'
    view['zoom'] = bounded_float(view['zoom'], 1., .5, 2.)
    if view['idle'] not in ('still', 'natural', 'custom'):
        view['idle'] = 'natural'
    try:
        view['idle_strength'] = max(0, min(100, int(view['idle_strength'])))
    except (ValueError, TypeError):
        view['idle_strength'] = 100
