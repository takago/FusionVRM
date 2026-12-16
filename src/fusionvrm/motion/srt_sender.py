"""Bounded, independently paced SRT video sender for Studio user control.

Camera frames use the existing Vision camera worker (local JPEG IPC only).
Video files are decoded directly by FFmpeg. No Qt or API dependency here.
"""
import os
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

RESOLUTIONS = ((640, 480), (1280, 720), (1920, 1080))


def srt_url(value, latency_ms):
    try:
        u = urlsplit(value.strip())
        if (u.scheme != 'srt' or not u.hostname or not u.port or u.username is not None
                or u.password is not None or u.fragment or u.path not in ('', '/')
                or any(c.isspace() for c in u.netloc)):
            raise ValueError
        options = dict(parse_qsl(u.query, keep_blank_values=True))
    except (ValueError, AttributeError):
        raise ValueError('SRT送信先は srt://ホスト:ポート の形式で指定してください．') from None
    if not 20 <= int(latency_ms) <= 2000:
        raise ValueError('SRT latencyは20～2000 msで指定してください．')
    options.update(mode='caller', latency=str(int(latency_ms)*1000),
                   transtype='live', pkt_size='1316', connect_timeout='8000', timeout='5000000')
    return urlunsplit(('srt', u.netloc, '', urlencode(options), ''))


def encoder_args(encoder, fps):
    common = ['-pix_fmt', 'yuv420p', '-g', str(fps), '-bf', '0',
              '-b:v', '2500k', '-maxrate', '3500k', '-bufsize', '1000k']
    if encoder == 'nvenc':
        return ['-c:v', 'h264_nvenc', '-preset', 'p1', '-tune', 'ull', '-zerolatency', '1'] + common
    return ['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-threads', '2'] + common


def pick_encoder(ffmpeg, requested, resolution, fps):
    if requested not in ('auto', 'nvenc', 'cpu'):
        raise ValueError('不明な映像エンコーダです．')
    w, h = resolution
    for choice in (('nvenc', 'cpu') if requested == 'auto' else (requested,)):
        try:
            # A real encode, rather than checking the advertised encoder list.
            result = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-f', 'lavfi',
                '-i', f'color=s={w}x{h}:r={fps}', '-frames:v', '1',
                *encoder_args(choice, fps), '-f', 'null', '-'],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5)
            if result.returncode == 0:
                return choice
        except subprocess.TimeoutExpired:
            pass
    raise RuntimeError('H.264エンコーダを利用できません（FFmpeg/NVENC/libx264を確認してください）．')


def command(ffmpeg, url, encoder, resolution, fps, path=None):
    w, h = resolution
    args = [ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-progress', 'pipe:1', '-stats_period', '0.5', '-nostats']
    if path is None:
        args += ['-f', 'image2pipe', '-framerate', str(fps), '-vcodec', 'mjpeg',
                 '-probesize', '32', '-analyzeduration', '0', '-i', 'pipe:0']
    else:
        args += ['-re', '-protocol_whitelist', 'file,pipe', '-i', str(Path(path).resolve(strict=True))]
    args += ['-map', '0:v:0', '-an', '-sn', '-dn', '-t', '300', '-filter_threads', '1',
             '-vf', f'fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2',
             *encoder_args(encoder, fps), '-flush_packets', '1', '-muxdelay', '0',
             '-muxpreload', '0', '-f', 'mpegts', url]
    return args


class SRTSender:
    """One owned FFmpeg process; sender never waits for a Pose API request."""
    def __init__(self, *, url, latency_ms, encoder, resolution, fps, frames_factory=None, path=None):
        if (frames_factory is None) == (path is None):
            raise ValueError('カメラまたは動画ファイルを1つ指定してください．')
        if resolution not in RESOLUTIONS or not 5 <= fps <= 30:
            raise ValueError('映像解像度またはFPSが不正です．')
        self.url = srt_url(url, latency_ms)
        self.latency_ms = latency_ms
        self.ffmpeg = shutil.which('ffmpeg')
        if not self.ffmpeg:
            raise RuntimeError('SRT送信にはFFmpegが必要です（sudo apt install ffmpeg）．')
        self.requested = encoder
        self.resolution, self.fps = resolution, fps
        self.frames_factory, self.path = frames_factory, path
        self.stop = threading.Event()
        self.done = threading.Event()
        self.thread = None
        self.error = None
        self.encoder = None
        self.sent_frames = 0
        self.sent_fps = 0.0

    def prepare(self):
        self.encoder = pick_encoder(self.ffmpeg, self.requested, self.resolution, self.fps)

    def start(self):
        if self.thread is not None or self.encoder is None:
            raise RuntimeError('SRT送信の初期化状態が不正です．')
        self.thread = threading.Thread(target=self._run, daemon=True, name='studio-srt')
        self.thread.start()

    def _check(self):
        if self.stop.is_set():
            raise InterruptedError

    def _progress(self, stream):
        last_n, last_t = 0, time.monotonic()
        try:
            for line in stream:
                key, _, value = line.decode('ascii', errors='ignore').strip().partition('=')
                if key == 'frame':
                    try:self.sent_frames = int(value)
                    except ValueError:pass
                elif key == 'progress':
                    now = time.monotonic()
                    self.sent_fps = max(0., (self.sent_frames-last_n)/max(.001, now-last_t))
                    last_n, last_t = self.sent_frames, now
        except (OSError, ValueError):
            pass

    def _write(self, p, data):
        # A stalled connection must not block stopping or queue more camera frames.
        fd = p.stdin.fileno()
        view = memoryview(data)
        deadline = time.monotonic()+12
        while view:
            self._check()
            if p.poll() is not None:
                raise RuntimeError('SRT送信が終了しました．送信先・UDPポート・暗号化設定を確認してください．')
            if time.monotonic() > deadline:
                raise TimeoutError('SRT送信がタイムアウトしました．')
            if not select.select([], [fd], [], .1)[1]:
                continue
            try: view = view[os.write(fd, view):]
            except BlockingIOError:continue
            except BrokenPipeError:
                raise RuntimeError('SRT接続または映像エンコードに失敗しました．') from None

    def _run(self):
        p = frames = reader = None
        try:
            self._check()
            args = command(self.ffmpeg, self.url, self.encoder, self.resolution, self.fps, self.path)
            p = subprocess.Popen(args, stdin=subprocess.PIPE if self.frames_factory else subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            reader = threading.Thread(target=self._progress, args=(p.stdout,), daemon=True)
            reader.start()
            if self.frames_factory:
                os.set_blocking(p.stdin.fileno(), False)
                frames = self.frames_factory(self._check)
                # Pull only the latest camera frame, at most once per target interval.
                for jpeg in frames:
                    self._check()
                    tick = time.monotonic()
                    self._write(p, jpeg)
                    if self.stop.wait(max(0., 1/self.fps-(time.monotonic()-tick))):break
                if not self.stop.is_set():
                    raise RuntimeError('カメラ映像が終了しました．')
            else:
                while p.poll() is None:
                    self._check()
                    self.stop.wait(.1)
                if p.returncode != 0:
                    raise RuntimeError('SRT送信に失敗しました．動画・送信先・UDPポートを確認してください．')
        except InterruptedError:
            pass
        except Exception as exc:
            if not self.stop.is_set():self.error = exc
        finally:
            if frames is not None:
                try:frames.close()
                except Exception:pass
            if p is not None:
                if p.poll() is None:
                    p.terminate()
                    try:p.wait(timeout=2)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
                if p.stdin:p.stdin.close()
                if reader:reader.join(timeout=1)
                p.stdout.close()
            self.done.set()

    def raise_if_failed(self):
        if self.error is not None:raise self.error

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=7)
            if self.thread.is_alive():
                raise RuntimeError('SRT送信の終了処理がタイムアウトしました．')
