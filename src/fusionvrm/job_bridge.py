"""Application facade for asyncjob: configuration and integration boundaries."""
import os
import shutil
import stat
import threading
import uuid
from pathlib import Path

from asyncjob import AsyncJobManager, JobError, JsonHistory
from fusionvrm.media.client import (
    settings, validate, generate, MediaError, IMAGE_EXT, VIDEO_EXT, MAX_IMAGE, MAX_VIDEO,
)
from fusionvrm.media.workspace import session_temp
from fusionvrm.media.catalog import MediaCatalog
from fusionvrm.media.history import load_history, history_projection, public_status, MAX_HISTORY_ROWS
from fusionvrm.job_adapters import SubmissionPolicy, register_builtin


class TaskManager:
    def __init__(self, data_dir, raw=None, llm=None, callback=None, generator=generate):
        # Shared reentrant lock keeps reference snapshots and job publication atomic.
        self.cv = threading.RLock()
        self.data = Path(data_dir)
        self.data.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.session = uuid.uuid4().hex
        self.temp = self.temp_lock = self.temp_error = None
        try:
            self.temp, self.temp_lock = session_temp()
        except (OSError, MediaError):
            self.temp_error = '一時フォルダを確保できません（再起動・権限確認が必要）'
        self.catalog = MediaCatalog(self.cv)
        self.generator = generator
        self.cfg_error = None
        self.config_revision = 0
        try:
            self.cfg = validate(settings(raw, llm))
        except (ValueError, TypeError, JobError):
            self.cfg = settings({}, {})
            self._disable_generation('生成設定を確認してください')
        try:
            self.prepare_output(self.cfg)
        except OSError:
            self._disable_generation('生成物フォルダを作成できません．保存先・権限を確認してください')
        self.history = self.data / 'tasks' / f'history-{self.session}.json'
        self.errors = []
        self.old_rows = load_history(self.history.parent)
        self.catalog.restore(reversed(self.old_rows))
        if self.temp_error:
            self._disable_generation(self.temp_error)
        store = JsonHistory(self.history, project=history_projection, on_error=self._history_error)
        self.engine = AsyncJobManager(callback, lock=self.cv, store=store)
        self._policies = register_builtin(self, self.engine) if self.temp else {}

    def _disable_generation(self, message):
        self.cfg.update(enabled=False, music_external_enabled=False)
        self.cfg_error = message

    def register_motion(self, tm):
        if self.temp:
            from fusionvrm.job_adapters.motion import register_motion
            register_motion(self, tm, self.engine)

    def submit_job(self, request):
        return self._submit(request)

    def _submit(self, request, *, private=None):
        if self.temp_error:
            raise MediaError(self.temp_error)
        with self.cv:
            # Application defaults are registered with adapters, not inferred by the engine.
            policy = SubmissionPolicy()
            if isinstance(request, dict):
                name = request.get('executor')
                if isinstance(name, str):
                    policy = self._policies.get(name, policy)
                if policy.timeout_setting and isinstance(request.get('options', {}), dict):
                    opts = dict(request.get('options', {}))
                    opts.setdefault('timeout', self.cfg[policy.timeout_setting])
                    request = {**request, 'options': opts}
            row = self.engine.submit_job(request, private=private)
            if policy.track_media:
                self.catalog.track(row['id'])
            return row

    def executor_names(self):
        return self.engine.executor_names()

    def get_status(self, ident):
        return self.engine.get_status(ident)

    def get_result(self, ident):
        return self.engine.get_result(ident)

    def subscribe(self, callback):
        return self.engine.subscribe(callback)

    def cancel(self, ident):
        return self.engine.cancel(ident)

    def cancel_group(self, group):
        return self.engine.cancel_group(group)

    def is_current(self, ident, group):
        return self.engine.is_current(ident, group)

    def configure(self, raw, llm=None):
        if self.temp_error and isinstance(raw, dict) and (raw.get('enabled') or raw.get('music_external_enabled')):
            raise MediaError(self.temp_error)
        cfg = settings(raw, llm)
        validate(cfg)
        self.prepare_output(cfg)
        with self.cv:
            self.cfg = cfg
            self.config_revision += 1
            self.cfg_error = None
            self.engine.wake()

    def output_dir(self):
        with self.cv:
            return self.output_root(self.cfg)

    def output_root(self, cfg):
        return Path(cfg['output_dir']).expanduser() if cfg['output_dir'] else self.data / 'generated'

    def prepare_output(self, cfg):
        root = self.output_root(cfg)
        for folder in ('images', 'videos', 'music', 'motions', 'photos'):
            (root / folder).mkdir(parents=True, exist_ok=True, mode=0o700)
        return root

    def snapshot(self):
        return self.engine.snapshot()

    def history_rows(self):
        rows = self.engine.snapshot(limit=MAX_HISTORY_ROWS)
        return rows + [dict(row) for row in self.old_rows[:MAX_HISTORY_ROWS-len(rows)]]

    def has_active(self, kind):
        return self.engine.has_active(kind)

    def count(self):
        return self.engine.count()

    def _history_error(self):
        self.errors.append('タスク履歴の保存失敗')
        self.errors = self.errors[-10:]

    def download_music(self, url, *, title="外部楽曲", lyrics="", display=None):
        # Keep expiring access URLs out of persistent arguments and events.
        return self._submit({'executor': 'music_download',
                             'arguments': {'title': title, 'lyrics': lyrics},
                             'context': {'action': 'play_music', 'announce': True, **(display or {})}},
                            private={'url': url})

    def submit_mcp_music(self, server, args, *, title, autoplay, display):
        return self._submit({'executor':'music_mcp',
                             'arguments':{'title':title,'lyrics':args.get('lyrics','')},
                             'context':{'action':'play_music' if autoplay else 'none','announce':True,**display}},
                            private={'server':server,'remote_args':args})

    def import_files(self, paths, *, remote_token=None):
        results = []
        for path in paths:
            path = Path(path)
            ext = path.suffix.lower()
            if ext not in IMAGE_EXT | VIDEO_EXT:
                continue
            # Open immediately so renames/deletion after drop do not change the source.
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            source = os.fdopen(fd, 'rb')
            try:
                info = os.fstat(source.fileno())
                limit = MAX_IMAGE if ext in IMAGE_EXT else MAX_VIDEO
                if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
                    raise MediaError('ファイル形式またはサイズが未対応です')
                kind = 'import_image' if ext in IMAGE_EXT else 'import_video'
                args = {'remote_token': remote_token} if remote_token else {}
                row = self._submit({'executor': kind, 'arguments': args},
                                   private={'source': (path.name, source, limit, info.st_size)})
                results.append(row)
            except JobError as exc:
                source.close()
                raise MediaError(str(exc)) from None
            except BaseException:
                source.close()
                raise
        return results

    @property
    def current_board(self):
        return self.catalog.current_board

    def list_media(self):
        return self.catalog.list_media()

    def resolve(self, ident, kind=None):
        return self.catalog.resolve(ident, kind)

    def set_board(self, ident):
        self.catalog.set_board(ident)

    def submit(self, kind, prompt, reference_ids=(), context='', job_context=None, options=None):
        """Legacy convenience wrapper; new code uses submit_job."""
        if kind not in ('image', 'edit', 'video'):
            raise MediaError('生成指示が不正です')
        try:
            return self.submit_job({
                'executor': kind,
                'arguments': {'prompt': prompt, 'reference_ids': list(reference_ids), 'context': context},
                'options': options or {}, 'context': job_context or {},
            })
        except JobError as exc:
            raise MediaError(str(exc)) from None

    def status(self, ident):
        with self.cv:
            try:
                row = self.get_status(ident)
            except JobError:
                row = next((r for r in self.old_rows if r['id'] == ident), None)
            if row is None:
                raise MediaError('タスクIDが見つかりません')
            return public_status(row)

    def close(self, timeout=5):
        if not self.engine.close(timeout):
            return False
        if self.temp:
            shutil.rmtree(self.temp, ignore_errors=True)
        if self.temp_lock is not None:
            os.close(self.temp_lock)
            self.temp_lock = None
        return not self.temp or not self.temp.exists()
