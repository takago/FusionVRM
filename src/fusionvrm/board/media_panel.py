"""Local media with CPU-painted video frames (no native video surface)."""
from pathlib import Path
import sys
from PySide6.QtCore import Qt,QUrl,QTimer,QProcess,QSize
from PySide6.QtGui import QPixmap,QImage
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSlider,QSizePolicy,QFrame
from fusionvrm.board.settings import board_settings
from fusionvrm.board.icons import vector_icon


def clock_text(ms):
    seconds=max(0,int(ms)//1000)
    h,rest=divmod(seconds,3600);m,s=divmod(rest,60)
    return f'{h}:{m:02}:{s:02}' if h else f'{m:02}:{s:02}'


class MediaPanel(QWidget):
    def __init__(self,parent,failed):
        super().__init__(parent)
        self.failed=failed;self.pix=None;self.player=None;self.kind=None;self.pending_source=None
        self.frame_seen=False;self.first_pix=None;self.poster=None;self.duration=0;self.position=0
        self.want_play=False
        self.icons={name:vector_icon(name, "#f0f3fa") for name in ("play","pause","stop","volume","mute")}
        self.icons["repeat"]=vector_icon("repeat", "#e0e4ee", "#a5efdc")
        self.settings=board_settings();self.volume=max(0,min(100,self.settings.value('video/volume',75,type=int)))
        self.muted=self.settings.value('video/muted',False,type=bool)
        self.attach_timer=QTimer(self);self.attach_timer.setSingleShot(True);self.attach_timer.timeout.connect(self.attach_video)
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0);self.root=root
        self.image=QLabel();self.image.setAlignment(Qt.AlignmentFlag.AlignCenter);self.image.setMinimumSize(1,1);self.image.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored);root.addWidget(self.image,1)
        self.image.mousePressEvent=self.image_click
        self.controls=QFrame();self.controls.setObjectName("videoControls");outer=QVBoxLayout(self.controls);outer.setContentsMargins(10,5,10,6);outer.setSpacing(3)
        self.seek=QSlider(Qt.Orientation.Horizontal);self.seek.setRange(0,0);self.seek.sliderMoved.connect(self.seek_to);outer.addWidget(self.seek)
        layout=QHBoxLayout();layout.setContentsMargins(0,0,0,0);layout.setSpacing(4);outer.addLayout(layout)
        self.play=QPushButton();self.play.setIcon(self.icons['play']);self.play.setToolTip('再生／一時停止');self.play.setAccessibleName('再生／一時停止');self.play.setFixedSize(34,32);self.play.setIconSize(QSize(24,24));self.play.clicked.connect(self.toggle);layout.addWidget(self.play)
        self.stop=QPushButton();self.stop.setIcon(self.icons['stop']);self.stop.setToolTip('停止して先頭へ');self.stop.clicked.connect(self.stop_video);layout.addWidget(self.stop)
        self.time=QLabel('00:00 / 00:00');layout.addWidget(self.time);layout.addStretch(1)
        self.repeat=QPushButton();self.repeat.setIcon(self.icons['repeat']);self.repeat.setCheckable(True);self.repeat.setChecked(self.settings.value('video/repeat',False,type=bool));self.repeat.setToolTip('リピート');self.repeat.toggled.connect(self.repeat_changed);layout.addWidget(self.repeat)
        self.mute=QPushButton();self.mute.setToolTip('ミュート切替');self.mute.clicked.connect(self.toggle_mute);layout.addWidget(self.mute)
        self.volume_slider=QSlider(Qt.Orientation.Horizontal);self.volume_slider.setRange(0,100);self.volume_slider.setValue(self.volume);self.volume_slider.setFixedWidth(64);self.volume_slider.setToolTip('音量');self.volume_slider.valueChanged.connect(self.volume_changed);layout.addWidget(self.volume_slider)
        for button in (self.stop,self.repeat,self.mute):
            button.setFixedSize(28,32);button.setIconSize(QSize(20,20))
        for button in (self.play,self.stop,self.repeat,self.mute):
            button.setAccessibleName(button.toolTip());button.setCursor(Qt.CursorShape.PointingHandCursor)
        # Use the board's glass tint rather than an independent dark panel.
        self.controls.setStyleSheet("""
            QFrame#videoControls { background: rgba(24,43,58,48); border: 1px solid rgba(230,240,255,34); border-radius: 7px; }
            QFrame#videoControls QPushButton { background: transparent; border: none; padding: 0; border-radius: 5px; }
            QFrame#videoControls QPushButton:hover { background: rgba(235,242,255,36); }
            QFrame#videoControls QPushButton:pressed { background: rgba(235,242,255,60); }
            QFrame#videoControls QPushButton:checked { background: rgba(165,239,220,32); }
            QFrame#videoControls QPushButton:focus { border: 1px solid rgba(235,242,255,90); }
            QFrame#videoControls QLabel { color: #f0f3fa; font-size: 11px; background: transparent; }
            QFrame#videoControls QSlider::groove:horizontal { height: 3px; background: rgba(235,242,255,65); border-radius: 1px; }
            QFrame#videoControls QSlider::sub-page:horizontal { background: #d7ddec; border-radius: 1px; }
            QFrame#videoControls QSlider::handle:horizontal { background: #f0f3fa; width: 10px; margin: -4px 0; border-radius: 5px; }
            QFrame#videoControls QSlider::handle:horizontal:hover { background: #ffffff; }
        """)
        root.addWidget(self.controls);self.controls.hide();self.update_mute()

    def setup_video(self):
        if self.player:return
        from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput,QVideoSink
        self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio)
        self.sink=QVideoSink(self);self.sink.videoFrameChanged.connect(self.video_frame);self.player.setVideoSink(self.sink)
        self.audio.setVolume(self.volume/100);self.audio.setMuted(self.muted);self.repeat_changed(self.repeat.isChecked())
        self.player.durationChanged.connect(self.duration_changed);self.player.positionChanged.connect(self.position_changed)
        self.player.playbackStateChanged.connect(self.playback_changed);self.player.errorOccurred.connect(self.video_error)
        self.player.mediaStatusChanged.connect(self.media_status)

    def set_media(self,path,kind,name=None):
        path=Path(path)
        if not path.is_file() or (kind=='image' and path.suffix.lower()!='.webp') or (kind=='video' and path.suffix.lower()!='.webm') or kind not in ('image','video'):raise ValueError('未対応のローカルメディア')
        self.clear();self.kind=kind;self.setToolTip((name or path.name)+('（現在の参照画像）' if kind=='image' else ''));self.image.setToolTip(self.toolTip());self.image.show()
        if kind=='image':
            self.pix=QPixmap(str(path))
            if self.pix.isNull():raise ValueError('WebPの読み込み失敗')
            self.rescale();QTimer.singleShot(0,self.rescale)
        else:
            self.setup_video();self.settings.sync();self.want_play=self.settings.value('video/autoplay',True,type=bool)
            self.controls.show();self.image.setText('動画を読み込み中…');self.pending_source=QUrl.fromLocalFile(str(path));self.start_poster(path);self.schedule_video()

    def start_poster(self,path):
        # Decode only one bounded-size frame, without starting playback or audio.
        p=QProcess(self);self.poster=p
        p.setProgram('ffmpeg');p.setArguments(['-nostdin','-v','error','-i',str(path),'-map','0:v:0','-frames:v','1','-vf','scale=1280:720:force_original_aspect_ratio=decrease','-an','-f','image2pipe','-vcodec','png','-threads','1','pipe:1'])
        p.finished.connect(lambda *_:self.poster_finished(p));p.errorOccurred.connect(lambda *_:self.poster_error(p));p.start()
        QTimer.singleShot(10000,lambda:self.poster_timeout(p))
    def poster_timeout(self,p):
        if self.poster is p:self.cancel_poster();print('Board video: preview timeout',file=sys.stderr,flush=True)
    def poster_error(self,p):
        if self.poster is p:
            self.poster=None;p.deleteLater();print('Board video: preview unavailable',file=sys.stderr,flush=True)
    def poster_finished(self,p):
        if self.poster is not p:return
        self.poster=None;data=bytes(p.readAllStandardOutput());p.deleteLater()
        if self.kind!='video':return
        image=QImage.fromData(data,'PNG')
        if not image.isNull():
            self.first_pix=QPixmap.fromImage(image)
            if not self.frame_seen:self.pix=self.first_pix;self.rescale()
            print('Board video: preview decoded',file=sys.stderr,flush=True)
        else:print('Board video: preview decode failed',file=sys.stderr,flush=True)
    def cancel_poster(self):
        p=self.poster;self.poster=None
        if p is not None:p.kill();p.deleteLater()

    def video_frame(self,frame):
        if self.kind!='video' or self.pending_source is not None or not frame.isValid():return
        image=frame.toImage()
        if image.isNull():
            if not self.frame_seen:print('Board video: frame conversion failed',file=sys.stderr,flush=True)
            return
        self.pix=QPixmap.fromImage(image);self.rescale()
        if not self.frame_seen:
            self.frame_seen=True;print('Board video: first painted frame',file=sys.stderr,flush=True)
    def video_error(self,error,message):
        if self.kind=='video':
            self.want_play=False
            print('Board video error:',error.name,message,file=sys.stderr,flush=True)
            if self.pix is None:self.image.setText('動画再生失敗')
            self.failed('動画再生失敗（Qt Multimedia: '+error.name+'）')
    def media_status(self,status):
        if self.kind!='video' or self.pending_source is not None:return
        from PySide6.QtMultimedia import QMediaPlayer
        print('Board video status:',status.name,file=sys.stderr,flush=True)
        if status in (QMediaPlayer.MediaStatus.EndOfMedia,QMediaPlayer.MediaStatus.InvalidMedia):
            self.want_play=False
        elif status in (QMediaPlayer.MediaStatus.LoadedMedia,QMediaPlayer.MediaStatus.BufferedMedia,QMediaPlayer.MediaStatus.BufferingMedia):
            self.schedule_video()
    def maybe_play(self):
        # Only start while visible, and never override a manual pause or stop.
        if self.kind!='video' or not self.want_play or not self.isVisible() or self.pending_source is not None or not self.player:return
        from PySide6.QtMultimedia import QMediaPlayer
        if self.player.mediaStatus() in (QMediaPlayer.MediaStatus.LoadedMedia,QMediaPlayer.MediaStatus.BufferedMedia,QMediaPlayer.MediaStatus.BufferingMedia,QMediaPlayer.MediaStatus.StalledMedia,QMediaPlayer.MediaStatus.EndOfMedia):
            if self.player.playbackState()!=QMediaPlayer.PlaybackState.PlayingState:self.player.play()
    def schedule_video(self):
        if self.kind=='video' and self.isVisible() and (self.pending_source is not None or self.want_play):self.attach_timer.start(0)
    def showEvent(self,event):
        super().showEvent(event);self.schedule_video();self.rescale()
    def hideEvent(self,event):
        self.attach_timer.stop();self.pause();super().hideEvent(event)
    def attach_video(self):
        if self.kind!='video' or not self.isVisible():return
        self.attach_timer.stop()
        if self.pending_source is not None:
            source=self.pending_source;self.pending_source=None;self.player.setSource(source)
            print('Board video output attached (QVideoSink)',file=sys.stderr,flush=True)
        self.maybe_play()
    def rescale(self):
        if self.pix and not self.pix.isNull():self.image.setPixmap(self.pix.scaled(self.image.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
    def resizeEvent(self,event):
        super().resizeEvent(event);self.rescale()
    def image_click(self,event):
        if self.kind=='video' and event.button()==Qt.MouseButton.LeftButton:self.toggle();event.accept()
        else:event.ignore()
    def toggle(self):
        if not self.player or self.kind!='video':return
        self.want_play=not self.want_play
        if self.want_play:
            if self.pending_source is not None:self.attach_video()
            else:self.maybe_play()
        else:self.player.pause()
    def stop_video(self):
        if self.player and self.kind=='video':
            self.want_play=False
            self.player.stop();self.player.setPosition(0);self.position_changed(0)
            if self.first_pix is not None:self.pix=self.first_pix;self.rescale()
    def pause(self):
        # Temporary suspension when hidden: retain the user's playback intent.
        if self.player and self.kind=='video':self.player.pause()
    def seek_to(self,p):
        if self.player and self.kind=='video':self.player.setPosition(p);self.position=p;self.update_time()
    def duration_changed(self,d):
        self.duration=d;self.seek.setRange(0,min(d,2147483647));self.update_time()
    def position_changed(self,p):
        if not self.seek.isSliderDown():self.seek.setValue(min(p,2147483647))
        self.position=p;self.update_time()
    def update_time(self):self.time.setText(f'{clock_text(self.position)} / {clock_text(self.duration)}')
    def playback_changed(self,state):
        from PySide6.QtMultimedia import QMediaPlayer
        self.play.setIcon(self.icons['pause' if state==QMediaPlayer.PlaybackState.PlayingState else 'play'])
    def repeat_changed(self,on):
        if self.player:self.player.setLoops(-1 if on else 1)
        self.settings.setValue('video/repeat',on);self.settings.sync()
    def update_mute(self):self.mute.setIcon(self.icons['mute' if self.muted or self.volume==0 else 'volume'])
    def toggle_mute(self):
        self.muted=not self.muted
        if self.player:self.audio.setMuted(self.muted)
        self.settings.setValue('video/muted',self.muted);self.settings.sync();self.update_mute()
    def volume_changed(self,value):
        self.volume=value
        if self.player:self.audio.setVolume(value/100)
        self.settings.setValue('video/volume',value);self.settings.sync();self.update_mute()
    def clear(self):
        self.kind=None;self.want_play=False;self.attach_timer.stop();self.pending_source=None;self.cancel_poster();self.frame_seen=False;self.first_pix=None
        if self.player:self.player.stop();self.player.setSource(QUrl())
        self.pix=None;self.image.clear();self.controls.hide();self.duration_changed(0);self.position_changed(0)
