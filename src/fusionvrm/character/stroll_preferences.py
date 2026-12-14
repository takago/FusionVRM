"""Shared, bounded preferences for idle walking; no Qt dependency."""
import math

DEFAULTS = dict(stroll=False, strollSpeed=.5, strollRadius=3.,
                strollRestMin=3., strollRestMax=15., strollLook=True, strollRemarks=True)


def stroll_options(raw=None):
    raw = raw if isinstance(raw, dict) else {}
    result = dict(DEFAULTS)
    for key, low, high in (('strollSpeed', .3, 1.2), ('strollRadius', .5, 8),
                           ('strollRestMin', 1, 60), ('strollRestMax', 1, 60)):
        try:
            value = float(raw.get(key, DEFAULTS[key]))
            if math.isfinite(value):
                result[key] = min(high, max(low, value))
        except (TypeError, ValueError, OverflowError):
            pass
    result['strollRestMin'], result['strollRestMax'] = sorted((result['strollRestMin'], result['strollRestMax']))
    result['stroll'] = raw.get('stroll') is True
    result['strollLook'] = raw.get('strollLook') is not False
    result['strollRemarks'] = raw.get('strollRemarks') is not False
    return result


def should_pause_stroll(*, visible=True, switching=False, dialog=False,
                        speaking=False, listening=False, busy=False, motion=False,
                        priority=False, manual=False):
    return bool(not visible or switching or dialog or speaking or listening or
                busy or motion or priority or manual)
