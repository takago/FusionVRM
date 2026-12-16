"""Qt camera child; no GUI window, audio, or LLM connection."""
import os
import socket
import sys
import threading
import time
from datetime import datetime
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
    device = next((d for d in QMediaDevices.videoInputs() if bytes(d.id()).hex()==device_id),None)
    if device is None:raise RuntimeError('Camera device unavailable')
    latest=LatestFrame();native=None;camera=None;session=None;sink=None;reader=None
    stopped=threading.Event();failed=threading.Event()
    device_path=os.fsdecode(bytes(device.id()))
    if device_path.startswith('/dev/video'):
        try:
            from fusionvrm.vision.v4l2 import V4L2Camera
            native=V4L2Camera(device_path)
        except (OSError,RuntimeError,ValueError) as exc:
            print('Vision: V4L2 direct unavailable; Qt fallback: '+str(exc),flush=True)
    backend='V4L2' if native else 'Qt Multimedia'
    print('Vision camera backend: '+backend,flush=True)
    if native:
        def drain():
            try:
                while not stopped.is_set():
                    frame=native.read()
                    if frame:latest.publish(*frame)
            except Exception as exc:
                print('Vision capture error: '+str(exc),flush=True);failed.set();latest.close()
        reader=threading.Thread(target=drain,daemon=True);reader.start()
    else:
        camera=QCamera(device);session=QMediaCaptureSession();sink=QVideoSink()
        session.setCamera(camera);session.setVideoSink(sink)
        # Qt fallback: no application FIFO. Driver buffer draining is opaque.
        from PySide6.QtMultimedia import QVideoFrame
        def frame_arrived(frame):
            now=time.monotonic_ns()
            if frame.isValid():latest.publish(QVideoFrame(frame),datetime.now().strftime('%Y-%m-%d %H:%M:%S'),now)
        sink.videoFrameChanged.connect(frame_arrived, Qt.ConnectionType.DirectConnection)
        camera.errorOccurred.connect(lambda *_:app.quit())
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
                    send_packet(conn,*camera_reply(cmd,sample,backend,encode_capture))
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
    timer=QTimer();timer.timeout.connect(lambda:app.quit() if os.getppid()!=int(parent) or failed.is_set() else None);timer.start(500)
    if camera:camera.start()
    try:return app.exec()
    finally:
        stopped.set();latest.close();listener.close()
        if camera:camera.stop()
        if reader:reader.join(timeout=.6)
        if native and not reader.is_alive():native.close()

if __name__=='__main__':sys.exit(main())
