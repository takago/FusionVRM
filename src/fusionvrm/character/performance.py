"""Optional renderer controls; environment only, no saved configuration changes."""
import os
from fusionvrm.core.numbers import bounded_float


def renderer_performance(environ=None):
    env = os.environ if environ is None else environ

    def fps(key, default):
        value = bounded_float(env.get(key), default, 0, 240)
        return 0 if value == 0 else max(10, round(value))

    return dict(
        idle_fps=fps('FUSIONVRM_IDLE_FPS', 30),
        active_fps=fps('FUSIONVRM_ACTIVE_FPS', 60),
        render_scale=bounded_float(env.get('FUSIONVRM_RENDER_SCALE'), 1, .5, 1),
        log=str(env.get('FUSIONVRM_PERF_LOG', '')).lower() in ('1', 'true', 'yes', 'on'),
    )
