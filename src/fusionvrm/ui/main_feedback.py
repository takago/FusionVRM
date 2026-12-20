"""Publish shared conversation, motion and tray feedback."""
import time
from PySide6.QtGui import QImage, QPixmap, QIcon, QColor
from PySide6.QtWidgets import QApplication
from fusionvrm.core.config_store import ROOT
from fusionvrm.character.character_profiles import active
from fusionvrm.character.touch_reactions import touch_settings
from fusionvrm.character.touch_physics import physics_settings
from fusionvrm.character.stroll_preferences import should_pause_stroll
from fusionvrm.realtime.receive_progress import tray_state, BUSY_PHASES

def refresh_feedback(self):
    self.flush_media_notices()
    session=self.active_realtime();phase=session.progress.phase if session else self.realtime_status_state[0]
    if phase=='error' and time.monotonic()-self.realtime_status_stamp>4:phase=''
    playing=bool(session and session.audio and session.audio.state()[0])
    label=session.progress.receive_label() if session and self.receive_progress_enabled else ''
    can_cancel=bool(self.music_player.playing.is_set() or (session and (phase in BUSY_PHASES or playing)))
    voice=self.realtime_dialog if self.realtime_dialog and self.realtime_dialog.transport else None
    ear=('muted' if voice.mic_muted else 'ready') if voice and voice.ready and voice.capture_worker else ('connecting' if voice and not voice.ready else 'off')
    camera='off';camera_activity=''
    if self.vision and self.vision.camera:
        camera='ready' if self.vision.camera_ready() else 'starting'
        if camera=='starting':camera_activity='カメラ起動確認中'
        if self.vision.capture_request:camera_activity='撮影中'
        elif self.vision.pending and self.vision.pending[1].get('local_camera'):camera_activity='画像受付待ち'
    notices=session.transport.notifications.snapshot() if session and getattr(session.transport,'notifications',None) else ()
    notice=''
    if session and (getattr(session.transport,'notice_active',False) or (playing and getattr(session,'notice_playback',False))):
        notice='🔔 お知らせ中' if playing else '🔔 通知を確認中'
        if notices:notice+=f'（保留{len(notices)}件）'
    elif notices:
        recent=time.monotonic()-getattr(session,'notice_received_at',0)<1.2
        notice=('🔔 通知を受信' if recent else '🔔 通知を保留中')+f'（{len(notices)}件）'
    if hasattr(self,'music_player'):
        self.music_player.tick(bool(playing or (session and (phase in BUSY_PHASES|{'listen','recognize'} or getattr(session,'listening',False) or getattr(session.transport,'notice_active',False) or notices))))
    touch=touch_settings(active(self.config) or {})
    chat=getattr(self,'text_input',None)
    motion_state=self.ctl.snapshot()
    visible=self.isVisible() and not self._tray_hidden
    switching=self.character_switching or self.quitting
    # The last published display phase can outlive a disconnected session.
    # Only a live session may use that phase to inhibit autonomous motion.
    director_active=bool(getattr(self.ctl,'director_active',False))
    motion_phase=phase if session is not None and not director_active else ''
    listening=motion_phase in ('listen','recognize') or bool(session and not director_active and getattr(session,'listening',False))
    # Engine owns its playback exclusion. Modal dialogs and popups inhibit
    # procedural strolling; ordinary chat focus inhibits neither motion mode.
    self.ctl.engine_ui_reasons=[name for name,flag in (
        ('hidden',not visible),('switching',switching),('studio_user',getattr(self,'studio_user',False)),
        ('speaking',playing and not director_active),('listening',listening),('conversation_busy',motion_phase in BUSY_PHASES),
        ('notice_active',bool(session and not director_active and getattr(session.transport,'notice_active',False))),
        ('media_motion',self.media.has_active('motion') and not director_active)) if flag]
    self.ctl.engine_ui_busy=bool(self.ctl.engine_ui_reasons)
    self.ctl.engine_ui_phase=motion_phase
    stroll_blocked=self.ctl.engine_ui_busy or should_pause_stroll(
        dialog=bool(QApplication.activeModalWidget() or QApplication.activePopupWidget()),
        speaking=playing, motion=bool(motion_state.get('motion') or motion_state.get('motion_loading')),
        priority=self.ctl.text_motion.priority_pending() or bool(self.ctl.autonomous and self.ctl.autonomous.motion_blocked()),
        manual=time.monotonic()<self.ctl.manual_until)
    controls=dict(stroll_blocked=stroll_blocked or self.ctl.idle_return.mode()!='off',touch_physics=physics_settings(self.config),touch_enabled=self.touch_enabled,touch_available=self.touch_available(),touch_dwell=round(touch['dwell']*1000),touch_cooldown=round(touch['interval']*1000),board=bool(self.board and self.board.group_active),chat=bool(chat and chat.isVisible()),task_count=self.media.count(),ear=ear,camera=camera,notice=notice if self.realtime_status_enabled else '',activity=(camera_activity or ('接続中' if ear=='connecting' else '')) if self.realtime_status_enabled else '')
    if label!=self._receive_label or can_cancel!=self._can_cancel or controls!=self._controls:
        self._receive_label=label;self._can_cancel=can_cancel;self._controls=controls;self.send_receive_progress()
    state=tray_state(phase,self._tray_hidden,playing,bool(session and session.ready),bool(session and getattr(session,'listening',False)))
    pulse=state=='busy' and int(time.monotonic()*2)%2==0
    key=(state,self._tray_hidden,pulse)
    if key!=self._tray_key:
        self._tray_key=key
        if key not in self._tray_icons:
            from PySide6.QtGui import QPainter,QBrush,QPen
            icon=QIcon(str(ROOT/'assets/fusionvrm.png'))
            image=icon.pixmap(64,64).toImage().convertToFormat(QImage.Format.Format_ARGB32)
            if self._tray_hidden:
                for y in range(image.height()):
                    for x in range(image.width()):
                        c=image.pixelColor(x,y);gray=round(.299*c.red()+.587*c.green()+.114*c.blue());image.setPixelColor(x,y,QColor(gray,gray,gray,c.alpha()))
            color={'busy':'#ffe0a3' if pulse else '#887044','speaking':'#a4edc5','listening':'#b7eeff','error':'#ff9696','connected':'#77bfff'}.get(state)
            if color:
                painter=QPainter(image);painter.setRenderHint(QPainter.RenderHint.Antialiasing);painter.setPen(QPen(QColor('#263849'),2));painter.setBrush(QBrush(QColor(color)));painter.drawEllipse(43,43,18,18);painter.end()
            self._tray_icons[key]=QIcon(QPixmap.fromImage(image))
        self.tray.setIcon(self._tray_icons[key])
    status={'busy':'処理中','speaking':'AI発話中','listening':'音声入力・認識中','error':'エラー','connected':'接続中','idle':'待機','hidden':'待機'}[state]
    if self._tray_hidden:status+='（非表示）'
    tooltip='FusionVRM — '+status
    if label:tooltip+='\n'+label
    if camera=='ready':tooltip+=' / カメラON'
    if tooltip!=self._tray_feedback[2]:self.tray.setToolTip(tooltip)
    self._tray_feedback=(self._tray_icons[key],status,tooltip)
    chat=getattr(self,'text_input',None)
    if chat is not None and chat.isVisible():
        chat.set_tray_feedback(*self._tray_feedback)
