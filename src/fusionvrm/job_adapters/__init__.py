"""Built-in executor registration. No changes to the generic engine are needed."""
from dataclasses import dataclass


@dataclass(frozen=True)
class SubmissionPolicy:
    timeout_setting: str | None = None
    track_media: bool = False


def register_builtin(bridge, jobs):
    from .image import ImageAdapter
    from .video import VideoAdapter
    from .music import register_music

    jobs.add_lane('media', 4, lambda: max(1, min(4, int(bridge.cfg['parallel']))))
    policy = SubmissionPolicy('timeout', track_media=True)
    policies = {}
    for adapter in (ImageAdapter(bridge), VideoAdapter(bridge)):
        for name in adapter.register(jobs):
            policies[name] = policy
    register_music(bridge, jobs)
    policies['music'] = SubmissionPolicy('music_timeout')
    policies['music_mcp'] = SubmissionPolicy('music_timeout')
    policies['music_download'] = SubmissionPolicy('music_timeout')
    return policies
