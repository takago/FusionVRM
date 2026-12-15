"""Opt-in diagnostics for the continuous music worker, separate from motion assets."""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from fusionvrm import __version__
from fusionvrm.core.paths import STATE_DIR, create_private
from fusionvrm.motion.music_dance import posture


class MusicLog:
    """One private directory per run. Only the worker writes here, never the UI."""
    @classmethod
    def open(cls, session):
        if session.owner != 'music' or os.getenv('FUSIONVRM_MUSIC_LOG') != '1':
            return None
        log = cls()
        log.started = time.monotonic()
        log.index = 0
        log.enabled = True
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        log.path = STATE_DIR / 'music-motion' / f'{stamp}-{session.token}'
        try:
            log.path.mkdir(mode=0o700, parents=True)
            if not create_private(log.path / 'events.jsonl', b''):
                raise FileExistsError()
            log.record('start', version=__version__, prompt=session.prompt,
                       chunk_seconds=session.chunk_duration)
            if log.enabled:
                print(f'[music-log] {log.path}', file=sys.stderr, flush=True)
        except (OSError, UnicodeError) as exc:
            log.disable(exc)
        return log

    def disable(self, exc):
        self.enabled = False
        try:
            print(f'[music-log] recording disabled ({type(exc).__name__})',
                  file=sys.stderr, flush=True)
        except (OSError, UnicodeError):
            pass

    def record(self, event, **fields):
        if not self.enabled:
            return
        try:
            row = dict(event=event, seconds=round(time.monotonic()-self.started, 4),
                       index=self.index, **fields)
            line = json.dumps(row, ensure_ascii=False, allow_nan=False)
            with (self.path / 'events.jsonl').open('a', encoding='utf-8') as out:
                out.write(line+'\n')
        except (OSError, TypeError, ValueError) as exc:
            self.disable(exc)

    def request(self, payload, dance=None):
        self.index += 1
        # Only allow generation fields. Never serialize settings, headers or URLs.
        keys = ('model', 'input', 'duration', 'steps', 'seed', 'low_latency', 'stream',
                'response_format', 'initialPose', 'targetPose', 'continuous', 'segments')
        self.record('request', dance=dance, request={k: payload[k] for k in keys if k in payload})

    def generated(self, result, pose, duration):
        if not self.enabled:
            return
        name = f'{self.index:04d}.vrma'
        try:
            # Complete the copy before the renderer's load callback removes the preview.
            if not create_private(self.path / name, Path(result['path']).read_bytes()):
                raise FileExistsError()
            self.record('generated', file=name, duration=duration,
                        generation_seconds=result['elapsed'], next_pose=pose, **posture(pose))
        except (OSError, KeyError, TypeError, ValueError) as exc:
            self.disable(exc)
