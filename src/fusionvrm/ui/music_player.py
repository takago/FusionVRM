"""Managed local music playback. Independent of speech and animation."""
import html
import json
import threading
from collections import deque
from pathlib import Path
from PySide6.QtCore import QObject, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput


def lyrics_html(title, lyrics, truncated=False):
    return ('<!doctype html><html lang="ja"><meta charset="utf-8">'
            '<style>html,body{background:transparent;color:white;font-family:sans-serif;}'
            'main{padding:1.2em;background:#18232cbb;border-radius:12px;}'
            'h1{font-size:1.6em;margin-top:0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.7}</style>'
            '<main><h1>'+html.escape(title)+'</h1>'
            + ('<p>途中まで生成された楽曲です．</p>' if truncated else '')
            + '<pre>'+html.escape(lyrics)+'</pre></main></html>')


class MusicPlayer(QObject):
    def __init__(self, owner):
        super().__init__(owner); self.owner = owner
        self.player = QMediaPlayer(self); self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output); self.output.setVolume(.75)
        self.queue = deque(maxlen=32); self.current = None
        self.playing = threading.Event()  # safe to read from transport thread
        self.paused = False; self.resume_requested = False; self.board_track = None
        self.player.mediaStatusChanged.connect(self.status)
        self.player.errorOccurred.connect(self.error)

    def enqueue(self, row):
        path = Path(row.get('result') or ''); ident = row['id']
        if not (path.is_absolute() and path.name == 'song.flac' and path.parent.name == ident and
                path.parent.parent.name == 'music' and path.is_file() and not path.is_symlink() and not path.parent.is_symlink()):
            raise ValueError('楽曲ファイルがありません')
        if self.current == path or path in self.queue: return
        self.queue.append(path)

    def _show_lyrics(self):
        path = self.current.with_name('song.json')
        title, lyrics, truncated = 'オリジナル曲', '', False
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 256 * 1024:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                title = str(data.get('title', title))[:200]
                lyrics = str(data.get('lyrics', ''))[:12000]
                truncated = data.get('truncated') is True
        self.board_track = self.current
        self.owner.ensure_board().music_html(lyrics_html(title, lyrics, truncated), self.current.parent.name)

    def _publish(self):
        board = getattr(self.owner, 'board', None)
        if board is None or self.board_track is None: return
        state = ('waiting' if self.resume_requested else 'paused' if self.paused else 'playing') if self.current == self.board_track else ('waiting' if self.board_track in self.queue else 'stopped')
        board.music_state(self.board_track.parent.name, state)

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

    def board_control(self, ident, action):
        # The displayed song, never an arbitrary path or a stale board action.
        if self.board_track is None or self.board_track.parent.name != ident: return
        if action == 'stop':
            if self.current == self.board_track or self.current is None: self.stop()
        elif action == 'pause':
            if self.current == self.board_track:
                if self.resume_requested:
                    self.resume_requested = False; self._publish()
                else: self.pause()
            elif self.current is None and self.board_track in self.queue:
                self.queue.remove(self.board_track); self._publish()
        elif action == 'play':
            if self.current == self.board_track and self.paused:
                self.resume()
            elif self.current is None:
                if not self.board_track.is_file() or self.board_track.is_symlink() or self.board_track.parent.is_symlink():
                    self.owner.ctl.dispatch.emit(dict(op='show_message', text='楽曲ファイルがありません', duration=3., style='normal'))
                    return
                if self.board_track in self.queue: self.queue.remove(self.board_track)
                self.queue.appendleft(self.board_track); self._publish()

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
        self.current = self.queue.popleft(); self.playing.set()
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
        self.queue.clear(); self.finish()
