"""User-owned Studio input permissions (not part of a Director scene)."""
DEFAULTS = dict(rotate=True, zoom=True, pan=True, move=True, touch=True, director_camera=True, effects_follow=True)


def input_policy(raw=None):
    raw = raw if isinstance(raw, dict) else {}
    return {k: raw[k] if type(raw.get(k)) is bool else default for k, default in DEFAULTS.items()}
