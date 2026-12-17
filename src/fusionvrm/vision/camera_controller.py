"""Headless camera controller; camera permission follows validated device readiness."""
import time
from PySide6.QtCore import QObject,QTimer,QSettings,QUrl
from PySide6.QtGui import QImage
from fusionvrm.core.paths import CONFIG_DIR,RESOURCES
from fusionvrm.vision.capture_sound import capture_pcm
from fusionvrm.vision.protocol import attachment_event
from fusionvrm.vision.camera_ipc import CameraProcess
from fusionvrm.vision.camera_health import CameraHealth
from fusionvrm.vision.camera_settings import profile_key

def camera_devices():
    """Enumerate device IDs without starting a camera or opening a window."""
    from PySide6.QtMultimedia import QMediaDevices
    from fusionvrm.vision.camera_settings import linux_devices,device_path
    devices={bytes(d.id()).hex():d.description() for d in QMediaDevices.videoInputs()}
    for key,label in linux_devices():devices.setdefault(key,label)
    return [(key,label+(' — '+device_path(key) if device_path(key) and device_path(key) not in label else '')) for key,label in devices.items()]


def preferred_camera(settings):
    devices=camera_devices()
    saved=str(settings.value('camera_id','') or '')
    identity=str(settings.value('camera_identity','') or '')
    if identity.startswith('/dev/v4l/'):
        for key,_ in devices:
            if profile_key(key)==identity:return key
        raise ValueError('選択済みのカメラがありません．メニューから選択してください')
    if saved:
        if any(key==saved for key,_ in devices):return saved
        raise ValueError('選択済みのカメラがありません．メニューから選択してください')
    from PySide6.QtMultimedia import QMediaDevices
    default=QMediaDevices.defaultVideoInput()
    key=bytes(default.id()).hex() if not default.isNull() else ''
    if any(i==key for i,_ in devices):return key
    if devices:return devices[0][0]
    raise ValueError('カメラがありません')


def decode_capture(header,data):
    if QImage.fromData(data).isNull():raise ValueError('Invalid camera frame')
    return header,attachment_event(data,'image/jpeg')

class CameraController(QObject):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        CONFIG_DIR.mkdir(parents=True,exist_ok=True)
        self.settings=QSettings(str(CONFIG_DIR/'vision.ini'),QSettings.Format.IniFormat)
        for key in ('capture_sound','model','geometry','opacity','dark','auto_camera'):
            self.settings.remove(key)
        self.settings.sync()
        self.camera=None;self.camera_id=None;self.camera_health=None
        self.next_probe=0.;self.probe_future=None;self.capture_future=None
        self.capture_request=None;self.pending=None
        self.capture_sound=None;self.capture_pcm=capture_pcm()
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.setInterval(67)

    def shutdown(self):
        self.timer.stop();self.stop_camera()

    def toggle_camera(self):
        if self.camera:self.stop_camera();return
        try:self.start_camera(preferred_camera(self.settings))
        except Exception as e:self.camera_failed('カメラを利用できません（'+str(e)+'）')

    def start_camera(self,device_id):
        if self.camera and self.camera_id==device_id and self.camera.process.poll() is None:return
        try:
            if not any(key==device_id for key,_ in camera_devices()):raise ValueError('カメラがありません')
            if self.camera:self.stop_camera()
            self.settings.setValue('camera_identity',profile_key(device_id))
            self.settings.setValue('camera_id',device_id);self.settings.sync()
            self.camera=CameraProcess(device_id);self.camera_id=device_id
            self.camera_health=CameraHealth(time.monotonic(), startup_timeout=20.);self.next_probe=0.
            self.permission_lost=False
            self.timer.start()
            self.owner.camera_permission_changed()
        except Exception as e:self.camera_failed('カメラを利用できません（'+str(e)+'）')

    def camera_ready(self):
        return bool(self.camera and self.camera_health and self.camera.process.poll() is None and self.camera_health.ready(time.monotonic()))

    def camera_failed(self,message):
        self.stop_camera()
        self.owner.ctl.dispatch.emit(dict(op='show_message',text=message,duration=4.,style='normal'))

    def stop_camera(self,wait=False):
        camera,self.camera=self.camera,None
        self.camera_id=None;self.camera_health=None;self.next_probe=0.
        self.owner.camera_permission_changed()
        self.fail_capture('Camera stopped')
        probe,self.probe_future=self.probe_future,None
        if probe:probe.cancel()
        if camera:
            if wait:camera.close(wait=True)
            else:camera.close()
        if not self.pending:self.timer.stop()

    def fail_capture(self,message):
        request,self.capture_request=self.capture_request,None
        f,self.capture_future=self.capture_future,None
        if f:f.cancel()
        if request:
            future,_,_=request
            if not future.done() and future.set_running_or_notify_cancel():future.set_exception(ValueError(message))

    def request_capture(self,future):
        if not self.camera_ready() or self.pending or self.capture_request:raise ValueError('Camera unavailable or busy')
        session=self.owner.active_realtime()
        if not session or not session.ready:raise ValueError('Realtime not connected')
        if self.probe_future:self.probe_future.cancel();self.probe_future=None
        self.capture_future=self.camera.request('CAPTURE',transform=decode_capture)
        self.capture_request=(future,time.monotonic(),session.transport)

    def finish_capture(self):
        future,_,transport=self.capture_request
        self.capture_request=None
        f,self.capture_future=self.capture_future,None
        if future.done() or not future.set_running_or_notify_cancel():return
        try:
            header,event=f.result()
            if not self.camera_health or not self.camera_health.accept(header,True,time.monotonic()):raise ValueError('Invalid or stale camera frame')
            self.play_capture_sound()
            session=self.owner.active_realtime()
            if not session or not session.ready or session.transport is not transport:raise ValueError('Realtime session changed')
            event['local_camera']=True
            self.pending=(transport,event,time.monotonic());future.set_result(event)
        except Exception as e:
            self.pending=None;future.set_exception(e)

    def play_capture_sound(self):
        try:
            session=self.owner.active_realtime()
            audio=getattr(session,'audio',None)
            if audio is not None:
                audio.write(self.capture_pcm)
            else:
                from PySide6.QtMultimedia import QSoundEffect
                if self.capture_sound is None:
                    self.capture_sound=QSoundEffect(self)
                    self.capture_sound.setSource(QUrl.fromLocalFile(str(RESOURCES/'assets'/'vision_pipo.wav')))
                    self.capture_sound.setVolume(.7)
                self.capture_sound.play()
        except Exception as exc:
            print('Vision capture sound: '+type(exc).__name__,flush=True)
    def on_event(self,transport,event):
        if not self.pending or self.pending[0] is not transport:return
        _,request,_=self.pending
        if event.get('type')=='local.camera_attachment' and event.get('event_id')==request['event_id']:
            self.pending=None
            if not self.camera:self.timer.stop()

    def tick(self):
        now=time.monotonic()
        if self.camera and self.camera.process.poll() is not None:
            self.camera_failed('カメラを利用できません（デバイス停止）')
        if self.capture_request:
            future,requested,_=self.capture_request
            if future.cancelled():self.fail_capture('Capture cancelled')
            elif self.capture_future and self.capture_future.done():self.finish_capture()
            elif now-requested>2.8:self.fail_capture('No fresh camera frame')
        if self.probe_future and self.probe_future.done():
            f,self.probe_future=self.probe_future,None
            try:
                header,payload=f.result();health=self.camera_health
                first=health is not None and not health.ready(time.monotonic())
                if health and health.accept(header,header.get('ok') is True and not payload,time.monotonic()):
                    if first:self.permission_lost=False;self.owner.camera_permission_changed()
            except Exception:pass
        if self.camera and self.camera_health.expired(time.monotonic()) and not self.permission_lost:
            self.permission_lost=True;self.owner.camera_permission_changed()
        if self.camera and time.monotonic()-(self.camera_health.last_frame or self.camera_health.started)>=20.:
            self.camera_failed('カメラを利用できません（映像取得タイムアウト）')
        if self.camera and not self.probe_future and not self.capture_request and now>=self.next_probe:
            self.next_probe=now+.5
            try:self.probe_future=self.camera.request('PROBE',after_seq=self.camera_health.sequence)
            except Exception:self.camera_failed('カメラを利用できません（取得失敗）')
        if self.pending:
            session=self.owner.active_realtime()
            if now-self.pending[2]>30 or session is None or session.transport is not self.pending[0]:self.pending=None

        if not self.camera and not self.pending:self.timer.stop()
