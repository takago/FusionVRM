"""Managed local music playback. Independent of speech and animation."""
import html
import json
import threading
from collections import deque
from pathlib import Path
from fusionvrm.media.music_display import display_options
from PySide6.QtCore import QObject, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput


def lyrics_html(title, lyrics, truncated=False, display_css='', visual_html=''):
    css = display_options({'display_css': display_css})['display_css']
    # The generated fragment has an opaque origin and no parent DOM or IPC access.
    child = ('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
             'content="default-src \x27none\x27; script-src \x27unsafe-inline\x27; style-src \x27unsafe-inline\x27; '
             'img-src data:; connect-src \x27none\x27; frame-src \x27none\x27; form-action \x27none\x27; base-uri \x27none\x27">'
             '<style>html,body{margin:0;background:transparent;overflow:hidden;color:white}</style>'
             '<script>addEventListener("error",()=>parent.postMessage({type:"fusionvrm.visualError"},"*"));addEventListener("unhandledrejection",()=>parent.postMessage({type:"fusionvrm.visualError"},"*"));</script>'+visual_html)
    visual = ('<iframe id="visual" sandbox="allow-scripts" referrerpolicy="no-referrer" title="楽曲演出" srcdoc="'+html.escape(child,quote=True)+'"></iframe>') if visual_html else ''
    return ('<!doctype html><html lang="ja"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;; script-src &#39;unsafe-inline&#39;; frame-src about: data:; img-src data:; connect-src &#39;none&#39;; form-action &#39;none&#39;; base-uri &#39;none&#39;">'
            '<style>html,body{background:transparent;color:#fff;font-family:sans-serif;}'
            'main{background:transparent;padding:.5em;position:relative;z-index:1}'
            'h1{font-size:1.2em;margin-top:0;color:#fff;text-shadow:0 2px 8px #000}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;color:#fff;line-height:1.5;text-shadow:0 2px 8px #000;column-width:18em;column-count:3;column-gap:2em;column-fill:balance}'
            '#visual{position:fixed;inset:0;width:100%;height:100%;z-index:0;border:0;background:transparent;pointer-events:none}#visual[hidden]{display:none!important}'
            + css + 'pre{display:block!important;visibility:visible!important;opacity:1!important}</style>' + visual + '<main><h1>'+html.escape(title)+'</h1>'
            + ('<p>途中まで生成された楽曲です．</p>' if truncated else '')
            + '<pre>'+html.escape(lyrics)+'</pre>'
            + '</main>'
            + "<script>\nconst vf=document.getElementById('visual');\nwindow.addEventListener('message',e=>{if(vf&&e.source===vf.contentWindow&&e.data&&e.data.type==='fusionvrm.visualError')vf.hidden=true;});\nwindow.fusionMusicFrame=d=>{if(vf&&!vf.hidden)vf.contentWindow.postMessage(d,'*');};\n</script></html>")


class MusicPlayer(QObject):
    def __init__(self, owner):
        super().__init__(owner); self.owner = owner
        self.player = QMediaPlayer(self); self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output); self.output.setVolume(.75)
        self.queue = deque(maxlen=32); self.current = None; self.last_ended = None
        self.playing = threading.Event()  # safe to read from transport thread
        self.paused = False; self.resume_requested = False
        self.queue_display = {}; self.board_tracks = {}; self.current_display = display_options({})
        self.player.mediaStatusChanged.connect(self.status)
        self.player.errorOccurred.connect(self.error)
        self.analysis = {}
        self.buffer_output = None
        try:
            from PySide6.QtMultimedia import QAudioBufferOutput
            self.buffer_output=QAudioBufferOutput(self)
            self.buffer_output.audioBufferReceived.connect(self.audio_buffer)
            self.player.setAudioBufferOutput(self.buffer_output)
        except (ImportError, AttributeError, TypeError, RuntimeError):
            self.buffer_output=None
        try:
            from PySide6.QtCore import QTimer
            self.visual_timer=QTimer(self);self.visual_timer.setInterval(50)
            self.visual_timer.timeout.connect(self.publish_frame);self.visual_timer.start()
        except ImportError:pass

    def audio_buffer(self, buffer):
        if self.current is None or self.paused:return
        try:
            from fusionvrm.media.music_analysis import analyze_pcm
            fmt=buffer.format()
            if not buffer.isValid():self.analysis={};return
            if buffer.isValid():
                self.analysis=analyze_pcm(bytes(buffer.constData() if hasattr(buffer,'constData') else buffer.data()),fmt.sampleFormat().name,fmt.channelCount(),fmt.sampleRate())
        except (ValueError,TypeError,AttributeError,RuntimeError,BufferError):self.analysis={}

    def publish_frame(self):
        if self.current is None:return
        board=getattr(self.owner,'board',None)
        if board is None:return
        try:
            active=self.playing.is_set() and not self.paused
            data={'type':'fusionvrm.music','position':max(0,self.player.position())/1000,'duration':max(0,self.player.duration())/1000,'playing':active,'seekable':bool(self.player.isSeekable()),'volume':float(self.output.volume()),'rms':0.,'spectrum':[0.]*32,'waveform':[0.]*64,'analysis_available':False}
            if active:data.update(self.analysis)
            board.music_frame(self.current.parent.name,data,board_id=self.current_display['board_id'])
        except (AttributeError,TypeError,RuntimeError,ValueError):pass


    def enqueue(self, row, board_id=1, display_css='', visual_html=None):
        display = display_options(dict(board_id=board_id, display_css=display_css))
        from fusionvrm.media.music_library import music_path
        path = music_path(row)
        # A replay without a new design reuses the saved one. Never load symlinks.
        design=path.with_name('display.json')
        if visual_html is None and not display_css:
            try:
                if design.is_file() and not design.is_symlink() and design.stat().st_size<160*1024:
                    saved=json.loads(design.read_text(encoding='utf-8'));display=display_options({**saved,'board_id':board_id})
            except (OSError,ValueError,TypeError):pass
        elif visual_html is not None:display=display_options({**display,'visual_html':visual_html})
        if visual_html is not None or display_css:
            try:
                from tempfile import NamedTemporaryFile
                import os
                with NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,prefix='.display-',delete=False) as f:
                    temp=f.name;json.dump({k:v for k,v in display.items() if k!='board_id'},f,ensure_ascii=False)
                os.replace(temp,design)
            except OSError:pass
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

    def play_selected(self, row, *, restart=False):
        """Explicit selection takes priority, without deleting other queued work."""
        from fusionvrm.media.music_library import music_path
        path = music_path(row)
        if self.last_ended and self.last_ended[0]==path:self.last_ended=None
        if self.current == path and not restart:
            if self.paused:self.resume()
            return
        board_id=self.current_display['board_id'] if self.current==path else self.queue_display.get(path,{}).get('board_id',1)
        if self.current == path:self.finish()
        self.enqueue(row,board_id=board_id)
        # enqueue performs the existing validation and restores the saved board design.
        self.queue.remove(path);self.queue.appendleft(path)
        if self.current is not None:self.finish()

    def stop_track(self, ident):
        """Stop the selected track only, not unrelated music jobs or queue entries."""
        for path in tuple(self.queue):
            if path.parent.name == ident:
                self.queue.remove(path);self.queue_display.pop(path,None)
        if self.current is not None and self.current.parent.name == ident:self.finish()
        else:self._publish()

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
        self.owner.ensure_board().music_html(lyrics_html(title, lyrics, truncated, self.current_display['display_css'], self.current_display.get('visual_html','')), self.current.parent.name, board_id=number)
        self.board_tracks[number] = (self.current, dict(self.current_display))

    def _publish(self):
        board = getattr(self.owner, 'board', None)
        if board is None: return
        for number, (path, display) in self.board_tracks.items():
            if self.current == path and self.current_display['board_id'] == number:
                state = 'waiting' if self.resume_requested else 'paused' if self.paused else 'playing'
            elif path in self.queue and self.queue_display.get(path, {}).get('board_id') == number:
                state = 'waiting'
            else: state = 'stopped'
            board.music_state(path.parent.name, state, board_id=number)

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
        if isinstance(action,str) and action.startswith('seek:'):
            value=action[5:]
            if active and value.isascii() and value.isdigit() and len(value)<=7 and self.player.isSeekable():
                self.analysis={};self.player.setPosition(min(int(value),max(0,self.player.duration())))
            return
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
        director=getattr(self.owner,'ai_director',None)
        if director is not None and director.music_start_blocked(self.queue[0]):return
        self.analysis={}
        self.current = self.queue.popleft(); self.current_display = self.queue_display.pop(self.current, display_options({})); self.playing.set()
        self.paused = False; self.resume_requested = False
        if self.last_ended and self.last_ended[0]==self.current:self.last_ended=None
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
            else:
                try:self.last_ended=(self.current,max(0,self.player.position(),self.player.duration())/1000)
                except (TypeError,RuntimeError):self.last_ended=None
                ended=self.current
                self.finish()
                director=getattr(self.owner,'ai_director',None)
                if director is not None:director.music_finished(ended)

    def hide_lyrics(self,path):
        board=getattr(self.owner,'board',None)
        if board is not None:
            for number,(shown,_) in self.board_tracks.items():
                if shown==path:board.hide_music(path.parent.name,board_id=number)

    def error(self, *_):
        if self.current is None: return
        self.finish(); self.owner.ctl.dispatch.emit(dict(op='show_message', text='楽曲を再生できません', duration=3., style='normal'))

    def finish(self):
        was_playing = self.current is not None
        self.analysis={}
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
