"""Bounded request/reply IPC for the independent camera process."""
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

MAX_FRAME = 2 * 1024 * 1024
MAX_HEADER = 8192


def read_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError('camera socket closed')
        data.extend(chunk)
    return bytes(data)


def send_packet(sock, header, payload=b''):
    header = dict(header, size=len(payload))
    raw = json.dumps(header, separators=(',', ':')).encode()
    if len(raw) > MAX_HEADER or len(payload) > MAX_FRAME:
        raise ValueError('camera packet too large')
    sock.sendall(struct.pack('!I', len(raw)) + raw + payload)


def receive_packet(sock):
    n = struct.unpack('!I', read_exact(sock, 4))[0]
    if not 0 < n <= MAX_HEADER:
        raise ValueError('invalid camera header')
    header = json.loads(read_exact(sock, n))
    size = header.get('size')
    if not isinstance(size, int) or not 0 <= size <= MAX_FRAME:
        raise ValueError('invalid camera payload size')
    return header, read_exact(sock, size)


class LatestFrame:
    """Single-slot mailbox; producers never wait for consumers to process frames."""
    def __init__(self):
        self.condition = threading.Condition()
        self.frame = None
        self.sequence = 0
        self.closed = False

    def publish(self, image, stamp, acquired_ns):
        with self.condition:
            self.sequence += 1
            self.frame = (self.sequence, acquired_ns, stamp, image)
            self.condition.notify_all()

    def get(self, *, after_ns=None, after_seq=0, timeout=2.0):
        deadline = time.monotonic() + timeout
        with self.condition:
            while not self.closed:
                frame = self.frame
                if frame and frame[0] > after_seq and (after_ns is None or frame[1] > after_ns) and time.monotonic_ns()-frame[1] < 500_000_000:
                    return frame
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('No fresh camera frame')
                self.condition.wait(remaining)
            raise RuntimeError('Camera stopped')

    def close(self):
        with self.condition:
            self.closed = True
            self.frame = None
            self.condition.notify_all()


class CameraProcess:
    """GUI-side handle. All socket operations and process shutdown run off GUI thread."""
    def __init__(self, device_id, profile=None):
        root = os.environ.get('XDG_RUNTIME_DIR')
        if not root or not os.path.isdir(root):root = None
        self.directory = tempfile.TemporaryDirectory(prefix='fusionvrm-camera-', dir=root)
        self.path = os.path.join(self.directory.name, 'camera.sock')
        env = dict(os.environ)
        # main.py adds src to sys.path without installing the package.
        env['PYTHONPATH']=str(Path(__file__).resolve().parents[2])+(os.pathsep+env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
        if profile is None:
            from fusionvrm.vision.camera_settings import load_profile
            profile=load_profile(device_id)
        env['FUSIONVRM_CAMERA_PROFILE']=json.dumps(profile)
        self.process = subprocess.Popen([sys.executable, '-m', 'fusionvrm.vision.camera_worker', self.path, device_id, str(os.getpid())], env=env, stdin=subprocess.DEVNULL, start_new_session=True)
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='vision-ipc')
        self.closed = threading.Event()

    def request(self, command, *, transform=None, **args):
        if self.closed.is_set():raise RuntimeError('Camera stopped')
        if command=='CAPTURE':args['requested_ns']=time.monotonic_ns()
        def work():
            result=self._request(command,args)
            return transform(*result) if transform else result
        return self.executor.submit(work)

    def _request(self, command, args):
        deadline = time.monotonic()+2.5
        while not self.closed.is_set():
            if self.process.poll() is not None:raise RuntimeError('Camera process exited')
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(max(.01, deadline-time.monotonic()))
                try:s.connect(self.path)
                except (FileNotFoundError, ConnectionRefusedError):
                    if time.monotonic() >= deadline:raise TimeoutError('Camera startup timeout')
                    time.sleep(.03);continue
                send_packet(s, dict(command=command, **args))
                header,data=receive_packet(s)
                if not header.get('ok'):raise RuntimeError(header.get('error','Camera request failed'))
                return header,data
        raise RuntimeError('Camera stopped')

    def close(self, wait=False):
        if self.closed.is_set():return
        self.closed.set()
        self.executor.shutdown(wait=False,cancel_futures=True)
        if self.process.poll() is None:
            try:self.process.terminate()
            except ProcessLookupError:pass
        def reap():
            try:self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                import signal
                try:os.killpg(self.process.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                self.process.wait()
            finally:self.directory.cleanup()
        if wait:reap()
        else:threading.Thread(target=reap, daemon=True).start()
