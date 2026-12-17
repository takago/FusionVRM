"""Qt camera child; no GUI window, audio, or LLM connection."""
import os
import json
import signal
import socket
import sys
import threading
import time
from datetime import datetime
from collections import deque
from fusionvrm.vision.camera_ipc import LatestFrame, send_packet, receive_packet, MAX_FRAME


def camera_reply(command, sample, backend, encode_capture):
    """Validate the frame locally; only a capture needs encoded image bytes."""
    seq, ns, stamp, frame = sample
    image = frame.toImage()
    if image.isNull():
        raise ValueError('Invalid camera frame')
    data = b''
    if command in ('CAPTURE','FRAME'):
        image, data = encode_capture(image, stamp if command=='CAPTURE' else None)
    return dict(ok=True, sequence=seq, acquired_ns=ns, stamp=stamp,
                width=image.width(), height=image.height(), backend=backend), data


def main():
    from PySide6.QtCore import Qt, QTimer, QBuffer, QIODevice, QRectF
    from PySide6.QtGui import QGuiApplication, QPainter
    from PySide6.QtMultimedia import QCamera, QMediaDevices, QMediaCaptureSession, QVideoSink
    from fusionvrm.vision.timestamp import draw_timestamp
    def encode_capture(image, stamp):
        limit = 1280
        if max(image.width(), image.height()) > limit:
            image = image.scaled(limit, limit, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        if stamp is not None:
            painter = QPainter(image)
            draw_timestamp(painter, QRectF(image.rect()), stamp)
            painter.end()
        for quality in (90, 70, 50):
            buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if image.save(buf, 'JPEG', quality):
                data = bytes(buf.data())
                if len(data) <= MAX_FRAME:
                    return image, data
        raise ValueError('Camera frame exceeds size limit')

    path, device_id, parent = sys.argv[1:4]
    app = QGuiApplication([sys.argv[0]])
    from fusionvrm.vision.camera_settings import (device_path, normalize, parse_formats, ctl, auto_mode, backend_order, apply_controls)
    device = next((d for d in QMediaDevices.videoInputs() if bytes(d.id()).hex()==device_id),None)
    devpath=device_path(device_id)
    if device is None and not devpath:raise RuntimeError('Camera device unavailable')
    profile=normalize(json.loads(os.environ.get('FUSIONVRM_CAMERA_PROFILE','{}')))
    selected=profile['mode'];mode=selected
    if devpath and mode is None:
        try:mode=auto_mode(parse_formats(ctl(devpath,'--list-formats-ext')))
        except Exception as exc:print('Camera capability discovery: '+str(exc),flush=True)
    if devpath and profile['controls']:
        for error in apply_controls(devpath,profile['controls']):print('Camera control: '+error,flush=True)
    candidates=iter(backend_order(profile['backend'],devpath,mode))
    latest=LatestFrame();native=None;camera=None;session=None;sink=None;reader=None
    stopped=threading.Event();failed=threading.Event();quit_requested=threading.Event()
    signal.signal(signal.SIGTERM,lambda *_:quit_requested.set())
    backend='starting';started=time.monotonic();last_valid=0.;run_stop=None
    actual_mode=None;frame_times=deque(maxlen=120);frame_lock=threading.Lock();last_check=0.
    def publish(frame,stamp,ns):
        nonlocal last_valid,last_check
        now=time.monotonic()
        # Validate periodically, not on every high-resolution frame. An open
        # device producing corrupt images must not suppress fallback forever.
        if not last_valid or now-last_check>=.5:
            last_check=now
            if frame.toImage().isNull():
                failed.set();return
        last_valid=now
        with frame_lock:frame_times.append(now)
        latest.publish(frame,stamp,ns)
    def stop_backend():
        nonlocal native,camera,session,sink,reader,run_stop
        if run_stop:run_stop.set()
        if camera:camera.stop()
        if reader:reader.join(timeout=.7)
        if reader and reader.is_alive():
            raise RuntimeError('Camera reader did not stop; restart capture')
        if native:native.close()
        native=camera=session=sink=reader=run_stop=None
        with latest.condition:latest.frame=None
    def next_backend():
        nonlocal native,camera,session,sink,reader,run_stop,backend,started,last_valid,actual_mode
        stop_backend();last_valid=0.
        with frame_lock:frame_times.clear()
        failed.clear()
        for kind in candidates:
            try:
                backend={'v4l2':'V4L2','ffmpeg':'FFmpeg','qt':'Qt Multimedia'}[kind]
                started=time.monotonic();actual_mode=mode
                if kind=='v4l2':
                    from fusionvrm.vision.v4l2 import V4L2Camera
                    native=V4L2Camera(devpath,mode)
                    actual_mode=dict(format=native.format.to_bytes(4,'little').decode(),width=native.width,height=native.height,fps=native.fps)
                elif kind=='ffmpeg':
                    from fusionvrm.vision.ffmpeg_camera import FFmpegCamera
                    # Auto fallback may let FFmpeg negotiate independently, as ffplay does.
                    actual_mode=selected
                    native=FFmpegCamera(devpath,selected)
                else:
                    if device is None:raise RuntimeError('Qt camera unavailable')
                    camera=QCamera(device);session=QMediaCaptureSession();sink=QVideoSink()
                    if selected:
                        names={'MJPG':'Format_Jpeg','YUYV':'Format_YUYV','NV12':'Format_NV12','UYVY':'Format_UYVY','YU12':'Format_YUV420P'}
                        formats=[f for f in device.videoFormats() if f.resolution().width()==selected['width'] and f.resolution().height()==selected['height'] and f.pixelFormat().name==names.get(selected['format']) and f.minFrameRate()<=selected['fps']+.1 and f.maxFrameRate()>=selected['fps']-.1]
                        if not formats:raise RuntimeError('Qt does not expose the selected camera mode')
                        camera.setCameraFormat(formats[0])
                    actual_mode=None # Qt does not guarantee the requested FPS.
                    session.setCamera(camera);session.setVideoSink(sink)
                    from PySide6.QtMultimedia import QVideoFrame
                    def frame_arrived(frame):
                        if frame.isValid():publish(QVideoFrame(frame),datetime.now().strftime('%Y-%m-%d %H:%M:%S'),time.monotonic_ns())
                    sink.videoFrameChanged.connect(frame_arrived, Qt.ConnectionType.DirectConnection)
                    camera.errorOccurred.connect(lambda *_:failed.set());camera.start()
                if native:
                    run_stop=threading.Event()
                    def drain(source=native,done=run_stop):
                        try:
                            while not done.is_set() and not stopped.is_set():
                                frame=source.read()
                                if frame and not done.is_set():publish(*frame)
                        except Exception as exc:
                            if not done.is_set():print('Vision capture error: '+str(exc),flush=True);failed.set()
                    reader=threading.Thread(target=drain,daemon=True);reader.start()
                print('Vision camera backend: '+backend,flush=True);return True
            except Exception as exc:
                print('Vision '+kind+' unavailable: '+str(exc),flush=True);stop_backend()
        return False
    listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    listener.bind(path);os.chmod(path,0o600);listener.listen(4);listener.settimeout(.2)
    slots=threading.BoundedSemaphore(2)
    def handle(conn):
        try:
            with conn:
                conn.settimeout(2.5)
                try:
                    request,_=receive_packet(conn);cmd=request.get('command')
                    if cmd not in ('PROBE','CAPTURE','FRAME'):raise ValueError('Unknown camera command')
                    capture=cmd=='CAPTURE'
                    after=max(time.monotonic_ns(),int(request.get('requested_ns',0))) if capture else None
                    sample=latest.get(after_ns=after,after_seq=int(request.get('after_seq',0)),timeout=1.8 if capture else .3)
                    header,data=camera_reply(cmd,sample,backend,encode_capture)
                    if actual_mode:header['mode']=actual_mode
                    with frame_lock:times=list(frame_times)
                    if len(times)>1 and times[-1]>times[0]:header['measured_fps']=round((len(times)-1)/(times[-1]-times[0]),1)
                    send_packet(conn,header,data)
                except Exception as exc:
                    try:send_packet(conn,dict(ok=False,error=str(exc)[:200]))
                    except OSError:pass
        finally:slots.release()
    def accept():
        while not latest.closed:
            try:conn,_=listener.accept()
            except socket.timeout:continue
            except OSError:return
            if not slots.acquire(blocking=False):conn.close();continue
            threading.Thread(target=handle,args=(conn,),daemon=True).start()
    threading.Thread(target=accept,daemon=True).start()
    def health_tick():
        if quit_requested.is_set() or os.getppid()!=int(parent):app.quit();return
        if failed.is_set() or time.monotonic()-(last_valid or started)>3.5:
            print('Vision camera fallback: '+backend,flush=True)
            try:
                if not next_backend():app.quit()
            except Exception as exc:
                print('Vision fallback failed: '+str(exc),flush=True);app.quit()
    timer=QTimer();timer.timeout.connect(health_tick);timer.start(200)
    try:
        if not next_backend():return 1
        return app.exec()
    finally:
        stopped.set();latest.close();listener.close();stop_backend()

if __name__=='__main__':sys.exit(main())
