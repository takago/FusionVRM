"""Visual orbit preferences, independent of walk and camera tracking."""
from fusionvrm.core.numbers import is_number_in_range


def sway_options(raw=None):
    data = raw if isinstance(raw, dict) else {}

    def number(key, default, low, high):
        value = data.get(key)
        if not is_number_in_range(value, low, high):
            return default
        return float(value)

    return dict(enabled=data.get('enabled') is not False, stage=data.get('stage') is True,
                degrees=number('degrees', 6., .1, 20.), period=number('period', 10., 2., 60.))
