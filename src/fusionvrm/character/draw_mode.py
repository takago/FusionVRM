"""Experimental avatar draw scheduler selection, read once on startup."""
import os


def draw_mode(value=None):
    if value is None:
        value = os.environ.get('FUSIONVRM_DRAW_MODE', '')
    return 'timer' if value.strip().lower() == 'timer' else 'raf'
