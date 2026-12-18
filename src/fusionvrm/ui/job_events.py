"""GUI-thread completion policies. No worker, network or Qt dependency here.

Window forwards its queued signal to dispatch(). New executors register a
handler; they do not require a branch in Window or changes to asyncjob.
"""
import shutil
from pathlib import Path

from asyncjob import JobError, TERMINAL
from fusionvrm.realtime.events import CompletionOutbox
from fusionvrm.realtime.receive_progress import BUSY_PHASES



class JobEventDispatcher:
    def __init__(self, window, outbox=None):
        self.window = window
        self.outbox = outbox if outbox is not None else CompletionOutbox()
        self._handlers = {}
        for kind in ('image', 'edit', 'video', 'import_image', 'import_video'):
            self.register(kind, self._media)
        self.register('music', self._music)
        self.register('music_download', self._music)
        self.register('music_mcp', self._music)
        self.register('motion', self._motion)

    def register(self, executor, handler):
        """handler(event, row) runs on the GUI thread; names are local code only."""
        if executor in self._handlers:
            raise ValueError(f'handler already registered: {executor}')
        self._handlers[executor] = handler

    def dispatch(self, event):
        w = self.window
        if w.quitting or event['status'] not in TERMINAL:
            return
        try:
            row = w.media.get_status(event['job_id'])
        except JobError:
            return
        handler = self._handlers.get(event['executor'])
        if handler is None or row['state'] != event['status'] or row['kind'] != event['executor']:
            return
        # A handler may request UI work but cannot invoke arbitrary model actions.
        try:
            handler(event, row)
        finally:
            w.refresh_feedback()

    def _message(self, text, *, quiet_when_busy=False):
        w = self.window
        if quiet_when_busy:
            session = w.active_realtime()
            if session and (session.progress.phase in BUSY_PHASES | {'listen', 'recognize', 'error'}
                            or getattr(session, 'listening', False)):
                return
        w.ctl.dispatch.emit(dict(op='show_message', text=text, duration=3., style='normal'))

    def _notice(self, row, source, text):
        self.outbox.add(dict(source=source, message=text, priority='normal',
                             dedup_key=row['id'], expires_in=3600))

    def _motion(self, event, row):
        w = self.window
        ctx = event.get('context', {})
        current = w.media.is_current(row['id'], 'body_motion')
        if row['state'] == 'completed' and ctx.get('action') == 'play_motion':
            result = event['result']
            path = Path(result['artifacts'][0]['path'])
            temporary = not result.get('saved', False)

            def discard():
                if temporary:
                    shutil.rmtree(w.media.temp / row['id'], ignore_errors=True)

            if result.get('streamed'):
                discard()
                return
            if not current or ctx.get('model') != w.ctl.snapshot().get('model'):
                discard()
                return
            try:
                future = w.ctl.submit('motion', async_motion_job=row['id'], url=path.as_uri(),
                                      motion_prompt=row.get('prompt'),
                                      name=result['name'], loop=False, fade=.6, speed=1.)
                future.add_done_callback(lambda _: discard())
            except Exception:
                discard()
        elif row['state'] == 'failed' and current:
            self._message('モーション生成に失敗しました')

    def _music(self, event, row):
        ctx = event.get('context', {})
        state = row['state']
        if state == 'completed' and ctx.get('action') == 'play_music':
            self.window.on_music_request({'action': 'play', 'id': row['id'], **{k:ctx[k] for k in ('board_id','display_css','visual_html') if k in ctx}})
        title = (event.get('result') or {}).get('title', '') if state == 'completed' else ''
        truncated = (event.get('result') or {}).get('truncated', False) if state == 'completed' else False
        text = ('楽曲生成が完了しました' + ('（途中まで）' if truncated else '')) if state == 'completed' else ('楽曲生成を中止しました' if state == 'cancelled' else '楽曲生成に失敗しました')
        if row['kind'] == 'music_download':
            text = {'completed': '楽曲の保存が完了しました', 'cancelled': '楽曲の取得を中止しました', 'failed': '楽曲の取得に失敗しました'}.get(state, text)
        self._message(text)
        if ctx.get('announce', True):
            self._notice(row, 'music-task', text + ('．曲名：'+title if title else ''))

    def _can_show(self, imported):
        w = self.window
        board = w.board
        if board and board.remote_token:
            return False
        if imported:
            return True
        return (w.media.cfg['auto_show'] and not w._tray_hidden and
                (not board or not board.desired_visible or board.source_kind == 'empty' or
                 (board.source_kind == 'media' and board.media_type == 'image')))

    def _media(self, event, row):
        w = self.window
        state = row['state']
        imported = row['kind'].startswith('import_')
        token = row.get('remote_token')
        if token:
            if not w.board:return
            if token == w.board.remote_token:w.board.remote_completed(row, token)
            elif not (hasattr(w.board,'layer_remote_completed') and w.board.layer_remote_completed(row,token)):return
        elif state == 'completed' and self._can_show(imported):
            w.show_media(row['media_id'])

        if state == 'completed':
            text = '素材を受け取りました' if imported else row['title'] + 'が完了しました'
        elif state == 'failed':
            text = row['title'] + 'に失敗しました'
        else:
            text = row['title'] + 'を中止しました'
        self._message(text, quiet_when_busy=True)
        if not imported and state != 'cancelled' and event.get('context', {}).get('announce', w.media.cfg['notify']):
            suffix = '．生成物フォルダで確認できます．' if state == 'completed' else '．タスク履歴で確認してください．'
            self._notice(row, 'media-task', text + suffix)

    def flush_notices(self):
        dialog = self.window.realtime_dialog
        queue = dialog.transport.notifications if dialog and dialog.ready and dialog.transport and dialog.transport.notifications else None
        self.outbox.flush(queue)
