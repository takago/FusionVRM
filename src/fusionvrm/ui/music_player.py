"""Qt playback controller for managed music results, with vocal-only lip sync."""
import json
import math
from collections import deque
from pathlib import Path
from PySide6.QtCore import QObject, QUrl, QTimer
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput


class MusicPlayer(QObject):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.player=QMediaPlayer(self);self.output=QAudioOutput(self)
        self.player.setAudioOutput(self.output);self.output.setVolume(.75)
        self.queue=deque(maxlen=32);self.current=None;self.levels=[];self.paused=False
        self.mouth_timer=QTimer(self);self.mouth_timer.setInterval(20);self.mouth_timer.timeout.connect(self.mouth_tick)
        self.player.mediaStatusChanged.connect(self.status);self.player.errorOccurred.connect(self.error)

    def enqueue(self,row):
        # History is local, but do not execute arbitrary files from a result.
        path=Path(row.get('result') or '');ident=row['id']
        if not (path.is_absolute() and path.name=='song.flac' and path.parent.name==ident and path.parent.parent.name=='music' and path.is_file() and not path.is_symlink() and not path.parent.is_symlink()):
            raise ValueError('楽曲ファイルがありません')
        if self.current==path or path in self.queue:return
        self.queue.append(path)

    def tick(self,busy=False):
        if self.owner.quitting:return
        if self.current is not None:
            if busy:
                if not self.paused:
                    self.paused=True;self.mouth_timer.stop();self.player.pause();self.owner.ctl.set_music_lipsync(False)
                return
            if self.paused:
                self.paused=False;self.owner.ctl.set_music_lipsync(True);self.player.play();self.mouth_timer.start()
            return
        if busy or not self.queue:return
        self.current=self.queue.popleft();self.levels=[];self.paused=False
        try:
            p=self.current.with_name('mouth.json')
            if p.is_file() and not p.is_symlink() and p.stat().st_size<=512*1024:
                data=json.loads(p.read_text(encoding='utf-8'))
                if isinstance(data,list) and len(data)<=18500 and all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in data):self.levels=data
            self.owner.ctl.set_music_lipsync(True)
            self.player.setSource(QUrl.fromLocalFile(str(self.current)));self.player.play();self.mouth_timer.start()
        except Exception:self.error()

    def mouth_tick(self):
        if self.current is not None and not self.paused:
            i=max(0,self.player.position()//20)
            self.owner.ctl.music_mouth(self.levels[i] if i<len(self.levels) else 0.)

    def status(self,status):
        if self.current is not None and status in (QMediaPlayer.MediaStatus.EndOfMedia,QMediaPlayer.MediaStatus.InvalidMedia):
            if status==QMediaPlayer.MediaStatus.InvalidMedia:self.error()
            else:self.finish()

    def error(self,*_):
        if self.current is None:return
        self.finish();self.owner.ctl.dispatch.emit(dict(op='show_message',text='楽曲を再生できません',duration=3.,style='normal'))

    def finish(self):
        active=self.current is not None;self.mouth_timer.stop();self.current=None;self.levels=[];self.paused=False;self.player.stop();self.player.setSource(QUrl())
        if active:self.owner.ctl.set_music_lipsync(False)

    def stop(self):
        self.queue.clear();self.finish()
