"""Studio user-mode transport. No agent session or Qt GUI dependency."""
import io
import json
import mimetypes
import os
import select
import shutil
import subprocess
import time
import wave
from pathlib import Path
from urllib.request import Request

from fusionvrm.motion.motion_api import generation_url
from fusionvrm.network.backend_http import read_backend
from fusionvrm.network.system_proxy import resolve_proxy

MAX_AUDIO = 16 * 1024**2
MAX_VRMA = 64 * 1024**2


class Cancelled(RuntimeError):
    pass


class DirectAPI:
    def __init__(self, settings, key):
        self.base = generation_url(settings['endpoint']).rsplit('/', 1)[0]
        self.key = key.strip()
        self.timeout = float(settings['timeout'])

    def request(self, suffix, *, method='GET', data=None, headers=None, limit=2*1024**2, timeout=None):
        headers = dict(headers or {})
        if self.key:
            headers['Authorization'] = 'Bearer ' + self.key
        result = read_backend(Request(self.base + suffix, data=data, headers=headers, method=method),
                              timeout=timeout or self.timeout, limit=limit, label='VRM-Motion-Engine')
        if len(result) > limit:
            raise ValueError('サーバの応答が大きすぎます．')
        return result

    def json(self, suffix, *, method='GET', body=None, timeout=10):
        data = json.dumps(body).encode() if body is not None else None
        return json.loads(self.request(suffix, method=method, data=data,
                                       headers={'Content-Type': 'application/json'}, timeout=timeout))

    def voice_plan(self, data, filename):
        import httpx
        if not data or len(data) > MAX_AUDIO:
            raise ValueError('音声ファイルは16 MiB以下にしてください．')
        if not self.json('/voice/status').get('configured'):
            raise ValueError('Motion EngineのVoiceバックエンドが無効です．')
        form = httpx.Request('POST', self.base+'/voice/prepare', files={
            'file': (Path(filename).name, data, mimetypes.guess_type(filename)[0] or 'application/octet-stream')})
        return json.loads(self.request('/voice/prepare', method='POST', data=form.read(),
            headers={'Content-Type': form.headers['content-type']}))

    def camera_socket(self, capture_id):
        from websockets.sync.client import connect
        url = 'ws' + self.base[4:] + '/captures/' + capture_id + '/camera'
        proxy, _ = resolve_proxy(url)
        if isinstance(proxy,str) and '://' not in proxy:
            proxy = 'http://' + proxy
        headers = {'Authorization': 'Bearer ' + self.key} if self.key else {}
        return connect(url, additional_headers=headers, proxy=proxy,
                       open_timeout=8, close_timeout=2, max_size=2*1024**2)


def read_audio(path):
    with Path(path).open('rb') as f:
        data = f.read(MAX_AUDIO+1)
    if len(data)>MAX_AUDIO:
        raise ValueError('音声ファイルは16 MiB以下にしてください．')
    return data


class VoiceSegmenter:
    """Bounded, sample-clock VAD endpointing for 32 ms PCM16 / 16 kHz frames."""
    def __init__(self, threshold=.5, start_ms=96, silence_ms=480, prefix_ms=320, max_seconds=30):
        from collections import deque
        self.threshold=threshold
        self.start_frames=max(1,(start_ms+31)//32)
        self.end_frames=max(1,(silence_ms+31)//32)
        self.max_frames=max(self.start_frames,int(max_seconds*1000/32))
        self.prefix=deque(maxlen=self.start_frames+max(0,(prefix_ms+31)//32))
        self.blocks=[];self.high=0;self.low=0;self.active=False

    def feed(self, frame, probability):
        if len(frame)!=1024:raise ValueError('Expected 32 ms of 16 kHz PCM16')
        if not self.active:
            self.prefix.append(frame)
            self.high=self.high+1 if probability>=self.threshold else 0
            if self.high<self.start_frames:return None
            self.active=True;self.blocks=list(self.prefix);self.prefix.clear()
        else:
            self.blocks.append(frame)
            self.low=self.low+1 if probability<self.threshold else 0
        if self.low>=self.end_frames or len(self.blocks)>=self.max_frames:
            raw=b''.join(self.blocks[:self.max_frames])
            self.blocks.clear();self.prefix.clear();self.active=False;self.high=0;self.low=0
            return raw
        return None


def voice_wav(raw):
    result=io.BytesIO()
    with wave.open(result,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(raw)
    return result.getvalue()


def camera_frames(device, check):
    from fusionvrm.vision.camera_ipc import CameraProcess
    camera=CameraProcess(device)
    seq=0;last=time.monotonic()
    try:
        while True:
            check()
            try:header, jpeg = camera.request('FRAME',after_seq=seq).result(timeout=4)
            except (TimeoutError,RuntimeError,OSError):
                if camera.process.poll() is not None or time.monotonic()-last>20:raise
                continue
            last=time.monotonic();seq=header['sequence']
            yield jpeg
    finally:
        camera.close()


def video_frames(path, fps, check):
    """Read a local video at bounded frame size; no shell or network URLs."""
    from PIL import Image
    path=Path(path).resolve(strict=True)
    if not shutil.which('ffmpeg'):raise RuntimeError('動画ファイル入力にはffmpegが必要です（sudo apt install ffmpeg）．')
    size=640*480*3
    p=subprocess.Popen(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe',
        '-i',str(path),'-an','-sn','-dn','-t','300','-vf',f'fps={fps},scale=640:480:force_original_aspect_ratio=decrease,pad=640:480:(ow-iw)/2:(oh-ih)/2',
        '-pix_fmt','rgb24','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        fd=p.stdout.fileno()
        while True:
            data=bytearray();deadline=time.monotonic()+15
            while len(data)<size:
                check()
                if time.monotonic()>deadline:raise TimeoutError('動画読み込みタイムアウト')
                if not select.select([fd],[],[],.1)[0]:continue
                part=os.read(fd,min(size-len(data),65536))
                if not part:
                    if data or p.wait(timeout=2)!=0:raise ValueError('動画を読み込めませんでした．')
                    return
                data.extend(part)
            out=io.BytesIO();Image.frombytes('RGB',(640,480),bytes(data)).save(out,'JPEG',quality=80)
            yield out.getvalue()
    finally:
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=2)
            except subprocess.TimeoutExpired:p.kill();p.wait()
        p.stdout.close()


def capture(api, source, fps, frames, finish, check, pose, status, *, sender=None, root_motion=False, pose_fields=None):
    """Own only a session created here. Never stop another client's capture."""
    health=api.json('/captures/health')
    if not health.get('ready'):raise RuntimeError('Videoバックエンドが準備できていません．')
    if sender is not None and health.get('sources') is not None and source not in health['sources']:
        raise ValueError('Motion Engineに指定したSRTソースがありません．CAPTURE_SOURCESを確認してください．')
    current=api.json('/captures/current')
    if current and current.get('state') in ('waiting','running'):
        raise RuntimeError('サーバで別のキャプチャが実行中です．')
    check()
    session=api.json('/captures',method='POST',body={'source':source,'fps':fps,'chunk_duration':.5,
        'root_motion':bool(root_motion),'record':True,'max_duration':300,'preview':False,**(pose_fields() if pose_fields else {})})
    ident=session['id']
    if not isinstance(ident,str) or len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident):
        raise ValueError('キャプチャIDが不正です．')
    suffix='/captures/'+ident
    last_status=0.;last_frame=None
    def follow():
        nonlocal last_status,last_frame
        check()
        s=api.json(suffix+'/pose',timeout=5)
        check()
        n=s.get('frames')
        if not finish.is_set() and s.get('rotations') and (sender is None or n is None or n!=last_frame):
            pose(s);last_frame=n
        if time.monotonic()-last_status>=.5:
            last_status=time.monotonic()
            if sender is not None:
                label='SRT接続・映像待機中' if s.get('state')=='waiting' else 'SRT映像処理中'
                status(f"{label}：送信 {sender.sent_fps:.1f} FPS / 姿勢 {float(s.get('fps') or 0):.1f} FPS（{s.get('frames',0)} フレーム）")
            else:status(f"映像処理中：姿勢 {s.get('frames',0)} フレーム")
        if s.get('state')=='failed':raise RuntimeError('サーバの映像処理に失敗しました．')
        return s.get('state') in ('waiting','running')
    try:
        check()
        if sender is not None:
            if not finish.is_set():
                sender.start()
                tail_deadline=None
                while not finish.is_set():
                    check();sender.raise_if_failed()
                    if not follow():break
                    if sender.done.is_set():
                        sender.raise_if_failed()
                        # Allow the SRT receiver to consume the last buffered file frames.
                        if tail_deadline is None:tail_deadline=time.monotonic()+max(.5,sender.latency_ms/1000+.3)
                        if time.monotonic()>=tail_deadline:break
                    finish.wait(1/fps)
        elif frames is not None:
            with api.camera_socket(ident) as ws:
                if json.loads(ws.recv(timeout=6)).get('type')!='ready':raise RuntimeError('カメラ認証に失敗しました．')
                for jpeg in frames:
                    check()
                    if finish.is_set():break
                    tick=time.monotonic()
                    ws.send(jpeg)
                    if json.loads(ws.recv(timeout=6)).get('type')!='ack':raise RuntimeError('映像ACKを取得できませんでした．')
                    if not follow():break
                    finish.wait(max(0,1/fps-(time.monotonic()-tick)))
        else:
            while not finish.is_set() and follow():finish.wait(1/fps)
    finally:
        try:
            if sender is not None:sender.close()
            if frames is not None:frames.close()
        finally:
            api.json(suffix+'/stop',method='POST',timeout=10)
    check()
    # Stop can be asynchronous; do not download a recording before it is ready.
    for _ in range(40):
        check();s=api.json(suffix,timeout=5)
        if s.get('recorded'):
            return api.request(suffix+'/file',limit=MAX_VRMA,timeout=30)
        if s.get('state')=='failed':break
        time.sleep(.25)
    return None
