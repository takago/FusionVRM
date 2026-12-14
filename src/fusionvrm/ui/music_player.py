"""Managed local music playback. Independent of speech and animation."""
import html
import json
import threading
from collections import deque
from pathlib import Path
from fusionvrm.media.music_display import display_options
from PySide6.QtCore import QObject, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput


def lyrics_html(title, lyrics, truncated=False, display_css=''):
    css = display_options({'display_css': display_css})['display_css']
    return ('<!doctype html><html lang="ja"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;">'
            '<style>html,body{background:transparent;color:#fff;font-family:sans-serif;}'
            'main{background:transparent;padding:.5em}'
            'h1{font-size:1.2em;margin-top:0;color:#fff;text-shadow:0 2px 8px #000}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;color:#fff;line-height:1.5;text-shadow:0 2px 8px #000;column-width:18em;column-count:3;column-gap:2em;column-fill:balance}'
            + css + '</style><main><h1>'+html.escape(title)+'</h1>'
            + ('<p>途中まで生成された楽曲です．</p>' if truncated else '')
            + '<pre>'+html.escape(lyrics)+'</pre></main></html>')


class MusicPlayer(QObject):
    def __init__(self, owner):
        super().__init__(owner); self.owner = owner
        self.player = QMediaPlayer(self); self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output); self.output.setVolume(.75)
        self.queue = deque(maxlen=32); self.current = None
        self.playing = threading.Event()  # safe to read from transport thread
        self.paused = False; self.resume_requested = False
        self.queue_display = {}; self.board_tracks = {}; self.current_display = display_options({})
        self.player.mediaStatusChanged.connect(self.status)
        self.player.errorOccurred.connect(self.error)

    def enqueue(self, row, board_id=1, display_css=''):
        display = display_options(dict(board_id=board_id, display_css=display_css))
        path = Path(row.get('result') or ''); ident = row['id']
        if not (path.is_absolute() and path.name == 'song.flac' and path.parent.name == ident and
                path.parent.parent.name == 'music' and path.is_file() and not path.is_symlink() and not path.parent.is_symlink()):
            raise ValueError('楽曲ファイルがありません')
        if self.current == path:
            # A play request for the active track can relocate/restyle the page without restarting audio.
            if display != self.current_display:
                old = self.current_display['board_id']
                if old != display['board_id']:
                    self.owner.ensure_board().music_state(path.parent.name, 'stopped', board_id=old)
                self.current_display = display
                self._show_lyrics(); self._publish()
            return
        if path in self.queue:
            self.queue_display[path] = display; return
        if len(self.queue) == self.queue.maxlen: self.queue_display.pop(self.queue[0], None)
        self.queue.append(path); self.queue_display[path] = display

    def _show_lyrics(self):
        path = self.current.with_name('song.json')
        title, lyrics, truncated = 'オリジナル曲', '', False
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 256 * 1024:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                title = str(data.get('title', title))[:200]
                lyrics = str(data.get('lyrics', ''))[:12000]
                truncated = data.get('truncated') is True
        number = self.current_display['board_id']
        self.owner.ensure_board().music_html(lyrics_html(title, lyrics, truncated, self.current_display['display_css']), self.current.parent.name, board_id=number)
        self.board_tracks[number] = (self.current, dict(self.current_display))

    def _publish(self):
        board = getattr(self.owner, 'board', None)
        if board is None: return
        motion_on, motion_available = self.owner.ctl.music_motion_options()
        for number, (path, display) in self.board_tracks.items():
            if self.current == path and self.current_display['board_id'] == number:
                state = 'waiting' if self.resume_requested else 'paused' if self.paused else 'playing'
            elif path in self.queue and self.queue_display.get(path, {}).get('board_id') == number:
                state = 'waiting'
            else: state = 'stopped'
            board.music_state(path.parent.name, state, board_id=number, motion_on=motion_on, motion_available=motion_available)

    def _clear_playing(self):
        self.playing.clear()
        self.owner.ctl.set_music_playback(False)

    def pause(self):
        if self.current is None or self.paused: return
        self.paused = True; self.resume_requested = False
        try:
            self.player.pause()
            self._clear_playing()
            self._publish()
        except Exception: self.error()

    def resume(self):
        if self.current is not None and self.paused:
            self.resume_requested = True; self._publish()

    def board_control(self, ident, action, board_id=1):
        # IPC checks the page revision; only the song associated with this slot is controllable.
        item = self.board_tracks.get(board_id)
        if item is None or item[0].parent.name != ident: return
        path, display = item
        active = self.current == path and self.current_display['board_id'] == board_id
        queued = path in self.queue and self.queue_display.get(path, {}).get('board_id') == board_id
        if action in ('motion_on','motion_off'):
            self.owner.ctl.set_music_motion(action=='motion_on');self._publish();return
        if action == 'stop':
            if active: self.stop()
            elif queued:
                self.queue.remove(path); self.queue_display.pop(path, None); self._publish()
        elif action == 'pause':
            if active:
                if self.resume_requested:
                    self.resume_requested = False; self._publish()
                else: self.pause()
            elif queued:
                self.queue.remove(path); self.queue_display.pop(path, None); self._publish()
        elif action == 'play':
            if active and self.paused: self.resume()
            elif self.current is None:
                if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
                    self.owner.ctl.dispatch.emit(dict(op='show_message', text='楽曲ファイルがありません', duration=3., style='normal'))
                    return
                if path in self.queue: self.queue.remove(path)
                elif len(self.queue) == self.queue.maxlen: self.queue_display.pop(self.queue[-1], None)
                self.queue.appendleft(path); self.queue_display[path] = display; self._publish()

    def tick(self, busy=False):
        if self.owner.quitting: return
        if self.current is not None:
            if self.paused:
                if not self.resume_requested or busy: return
                self.paused = False; self.resume_requested = False
                try:
                    self.playing.set(); self.owner.ctl.set_music_playback(True)
                    self.player.play(); self._publish()
                except Exception: self.error()
            return
        if busy or not self.queue: return
        self.current = self.queue.popleft(); self.current_display = self.queue_display.pop(self.current, display_options({})); self.playing.set()
        self.paused = False; self.resume_requested = False
        try:
            self.owner.ctl.set_music_playback(True)
            try: self._show_lyrics()
            except Exception: pass  # board failure must not prevent playback
            self.player.setSource(QUrl.fromLocalFile(str(self.current)))
            if self.current is not None: self.player.play(); self._publish()
        except Exception: self.error()

    def status(self, status):
        if self.current is not None and status in (QMediaPlayer.MediaStatus.EndOfMedia, QMediaPlayer.MediaStatus.InvalidMedia):
            if status == QMediaPlayer.MediaStatus.InvalidMedia: self.error()
            else: self.finish()

    def error(self, *_):
        if self.current is None: return
        self.finish(); self.owner.ctl.dispatch.emit(dict(op='show_message', text='楽曲を再生できません', duration=3., style='normal'))

    def finish(self):
        was_playing = self.current is not None
        self.current = None; self.paused = False; self.resume_requested = False
        try:
            self.player.stop(); self.player.setSource(QUrl())
        finally:
            try:
                if was_playing: self._clear_playing()
                else: self.playing.clear()
            finally: self._publish()

    def stop(self):
        self.queue.clear(); self.queue_display.clear(); self.finish()
