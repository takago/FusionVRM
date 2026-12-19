"""Studio bridge commands and native gamepad routing on the Qt GUI thread."""
import json
import math
import time
from pathlib import Path
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from fusionvrm.character.view_geometry import DEFAULT_ASPECTS
from fusionvrm.character.stroll_preferences import stroll_options
from fusionvrm.realtime.receive_progress import BUSY_PHASES


def sync_stage_pad_timer(self):
    if self.walk_mode or self.config.get('desktop_gamepad',True):
        if not self.stage_pad_timer.isActive():self.stage_pad_timer.start()
    else:
        self.stage_pad_timer.stop()
        self.stage_gamepad.close()
        self._stage_pad=None;self._stage_pad_sent=0.
        self.ctl.dispatch.emit({'op':'stage_pad','pad':None,'paused':True})
def poll_stage_pad(self):
    if self.quitting:return
    if not self.walk_mode and not self.config.get('desktop_gamepad',True):
        if self._stage_pad is not None:
            self.stage_gamepad.close();self._stage_pad=None
            self.ctl.dispatch.emit({'op':'stage_pad','pad':None,'paused':True})
        return
    if not self.ctl.snapshot().get('ready'):return
    pad=self.stage_gamepad.poll()
    # Chat is non-modal and does not own the native gamepad.
    paused=bool(not self.isVisible() or QApplication.activeModalWidget() or QApplication.activePopupWidget())
    state=(pad,self.stage_gamepad.status,paused)
    now=time.monotonic()
    if state!=self._stage_pad or now-self._stage_pad_sent>=.25:
        if self._stage_pad is None or self._stage_pad[1]!=state[1]:print('Stage gamepad:',state[1],flush=True)
        if pad and now-getattr(self,'_stage_pad_log',0.)>=1. and (self._stage_pad is None or pad!=self._stage_pad[0]):
            print('Stage gamepad input:',state[1], 'axes=',[round(x,3) for x in pad['axes']], 'buttons=',[i for i,b in enumerate(pad['buttons']) if b], 'events=',pad.get('events',0),'paused=',paused,flush=True);self._stage_pad_log=now
        self._stage_pad=state;self._stage_pad_sent=now
        self.ctl.dispatch.emit({'op':'stage_pad','pad':pad,'status':state[1],'paused':paused})
def stage_action(self,op,value):
    if self.quitting:return
    if op=='mode':
        # Explicit target is idempotent if duplicate bridge messages arrive.
        if value not in ('stage','desktop') or not self.desktop_stage:return
        # Chat focus does not block gamepad controls; modal dialogs and popups do.
        if not self.isVisible() or QApplication.activeModalWidget() or QApplication.activePopupWidget():return
        enabled=value=='stage'
        if enabled and not self.config.get('desktop_gamepad',True):return
        if enabled!=self.walk_mode:self.set_walk_mode(enabled)
        return
    if op=='camera_mode':
        self.set_camera_mode(value)
        return
    if op=='reset_projection':
        if not self._projection_offset.isNull():
            self._projection_offset=QPoint()
            self.send_view()
        return
    if op=='desktop_camera':
        if not self.walk_mode and not self.config.get('desktop_gamepad',True):return
        try:
            v=json.loads(value);yaw,pitch,zoom=(float(v[k]) for k in ('yaw','pitch','zoom'))
            if not all(math.isfinite(x) for x in (yaw,pitch,zoom)):return
        except (ValueError,TypeError,KeyError,OverflowError):return
        self.view_cfg.update(yaw=yaw%360,pitch=max(-89.9,min(89.9,pitch)),zoom=max(.5,min(2.,zoom)))
        if v.get('framing') in DEFAULT_ASPECTS:self.view_cfg['framing']=v['framing']
        self.save_timer.start(400)
        return
    if not self.walk_mode and op not in ('manual','options','capture'):return
    if op=='studio_owner' and value in ('agent','user'):self.set_studio_user(value=='user')
    elif op=='studio_motion':self.open_motion_control()
    elif op=='studio_stop':self.stop_studio_motion()
    elif op=='exit':self.set_walk_mode(False)
    elif op=='stop':
        if self.studio_user:self.stop_studio_motion()
        else:self.ctl.submit('stop')
    elif op=='manual':
        if self.studio_user and self.motion_control and self.motion_control.job:
            self.motion_control.stop(leave=True,stop_body=False)
        continuous=getattr(self.ctl,'continuous_motion',None)
        if continuous:continuous.cancel()
        self.ctl.manual_until=time.monotonic()+self.ctl.manual_seconds
        self.ctl.manual_origin="stage_manual"
        self.ctl.idle_return.invalidate()
        self.media.cancel_group('body_motion')
        if self.ctl.autonomous:self.ctl.autonomous.user_motion.cancel()
    elif op=='footstep':
        try:volume=float(value)
        except (TypeError,ValueError):return
        if not math.isfinite(volume) or not self.isVisible():return
        # Keep cues out of the TTS queue and avoid contaminating an
        # active recognition/response or music playback.
        session=self.active_realtime()
        if self.music_player.playing.is_set():return
        if session and (getattr(session,'listening',False) or session.progress.phase in BUSY_PHASES|{'listen','recognize'} or (session.audio and session.audio.state()[0])):return
        self.footstep_sound.play(volume)
    elif op=='options':
        try:
            options=json.loads(value)
            if not isinstance(options,dict) or len(value)>16384:return
            self.config['stage_options']={**options,**stroll_options(options)};self.save_timer.start(400)
        except (ValueError,TypeError):return
    elif op=='board':
        self.open_board_menu()
    elif op=='chat':
        self.toggle_stage_chat()
    elif op=='settings':
        self.menu(None)
    elif op=='image':
        name,_=QFileDialog.getOpenFileName(self,'ステージ背景画像を選択',str(Path.home()),'画像 (*.png *.jpg *.jpeg *.webp *.bmp)')
        if name:
            self.config['stage_options']={**self.config.get('stage_options',{}),'background':'image','image':Path(name).resolve().as_uri()};self.send_view();self.save_view()
    elif op=='capture':
        try:
            from fusionvrm.character.capture_storage import save_photo_pair
            paths=save_photo_pair(self.media.output_dir(),value)
            self.ctl.dispatch.emit(dict(op='show_message',text='写真2枚を保存: '+paths[0].parent.name,duration=3.,style='normal'))
        except (OSError,ValueError,TypeError) as e:QMessageBox.warning(self,'撮影',str(e))
