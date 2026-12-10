"""Optional isolated CUDA runtime; CPU VoxLock dependencies remain untouched."""
import ctypes
import fcntl
import json
import os
import re
import shutil
import struct
import select
import time
import subprocess
import sys
import tempfile
from pathlib import Path
from fusionvrm.core.paths import DATA_DIR

ROOT = DATA_DIR / 'voxlock-gpu'
WORKER = Path(__file__).with_name('voxlock_cuda_worker.py')
RUNTIME_REVISION = 1


def detect_cuda():
    """Driver API reports its supported CUDA version, not the installed toolkit."""
    try:
        lib = ctypes.CDLL('libcuda.so.1')
        version, count = ctypes.c_int(), ctypes.c_int()
        if lib.cuInit(0) or lib.cuDriverGetVersion(ctypes.byref(version)) or lib.cuDeviceGetCount(ctypes.byref(count)) or count.value < 1:
            return None
        if version.value >= 13000:
            return 13
        if version.value >= 12080:
            return 12
    except (OSError, AttributeError):
        pass
    return None


def gpu_requirement(major):
    return 'onnxruntime-gpu[cuda,cudnn]>=1.27,<2' if major == 13 else 'onnxruntime-gpu[cuda,cudnn]>=1.21,<1.27'


def runtime_python(root=ROOT, *, ignore_disabled=False):
    if not ignore_disabled and (root/'cpu-only').exists():return None
    try:
        record = json.loads((root/'runtime.json').read_text())
        name = record['directory']
        if record['revision'] != RUNTIME_REVISION or not re.fullmatch(r'cuda(?:12|13)-[a-zA-Z0-9_-]+', name):
            return None
        python = root/name/'bin/python'
        return python if python.is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _env():
    env = os.environ.copy()
    for key in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV'):
        env.pop(key, None)
    return env


def _run(cmd, timeout):
    subprocess.run([str(x) for x in cmd], check=True, timeout=timeout, env=_env())


def setup_gpu(mode='auto', root=ROOT):
    """Provision only from an explicit setup command, never during conversation."""
    if mode not in ('auto', 'cpu', 'cuda'):
        raise ValueError('VoxLock device must be auto, cpu or cuda')
    if mode == 'cpu':
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        (root/'cpu-only').touch(mode=0o600)
        print('VoxLock: CPU環境を維持します．')
        return False
    major = detect_cuda()
    if major is None:
        if mode == 'cuda':
            raise RuntimeError('CUDA 12.8以上対応のNVIDIAドライバ/GPUが見つかりません')
        if root.is_dir():(root/'cpu-only').touch(mode=0o600)
        print('VoxLock: 対応GPUなし，CPU版を使用します．')
        return False
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root/'setup.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = runtime_python(root, ignore_disabled=True)
        if previous and previous.parent.parent.name.startswith(f'cuda{major}-'):
            try:
                _run([previous, '-I', WORKER, '--probe'], 120)
                (root/'cpu-only').unlink(missing_ok=True)
                print('VoxLock: 既存CUDA環境の試験推論成功．')
                return True
            except (OSError, subprocess.SubprocessError):
                print('VoxLock: 既存CUDA環境の試験失敗，新しい環境を構築します．')
        directory = Path(tempfile.mkdtemp(prefix=f'cuda{major}-', dir=root))
        try:
            _run([sys.executable, '-m', 'venv', directory], 120)
            python = directory/'bin/python'
            _run([python, '-m', 'pip', 'install', gpu_requirement(major), 'numpy>=1.26,<3', 'huggingface_hub>=0.20', 'soundfile>=0.12', 'soxr>=0.3'], 1200)
            # Upstream declares CPU onnxruntime as a dependency. Do not install
            # it beside onnxruntime-gpu; install the other dependencies above.
            _run([python, '-m', 'pip', 'install', '--no-deps', 'voxlock==1.3.1'], 120)
            _run([python, '-I', WORKER, '--probe'], 120)
            tmp = root/'runtime.json.tmp'
            tmp.write_text(json.dumps({'revision': RUNTIME_REVISION, 'directory': directory.name}))
            os.replace(tmp, root/'runtime.json')
            (root/'cpu-only').unlink(missing_ok=True)
            print(f'VoxLock: CUDA {major} / FP32 の試験推論成功．')
            return True
        except (OSError, subprocess.SubprocessError) as exc:
            shutil.rmtree(directory, ignore_errors=True)
            if mode == 'cuda':
                raise RuntimeError('CUDA環境の構築・試験推論に失敗しました') from exc
            (root/'cpu-only').touch(mode=0o600)
            print('VoxLock: CUDA環境の構築・試験推論に失敗しました．CPU版を使用できます．', file=sys.stderr)
            return False


class CUDAStream:
    """Proxy used only inside the existing multiprocessing VoxLock worker."""
    def __init__(self, python, path, device=0):
        env = _env();env['HF_HUB_OFFLINE']='1'
        self.proc = subprocess.Popen([str(python), '-I', str(WORKER), '--device', str(device), '--sample', str(path), '--parent', str(os.getpid())],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, bufsize=0)
        try:
            self._ok(timeout=20)
        except BaseException:
            self.close()
            raise

    def _read(self, n, timeout=None):
        out = bytearray()
        deadline = time.monotonic()+timeout if timeout is not None else None
        while len(out) < n:
            if deadline is not None and not select.select([self.proc.stdout], [], [], max(0,deadline-time.monotonic()))[0]:
                raise RuntimeError('VoxLock CUDA startup timeout')
            part = self.proc.stdout.read(n-len(out))
            if not part:
                raise RuntimeError('VoxLock CUDA worker exited')
            out.extend(part)
        return bytes(out)

    def _ok(self, timeout=None):
        if self._read(3, timeout) != b'OK\n':
            raise RuntimeError('VoxLock CUDA worker protocol error')

    def reset(self):
        self.proc.stdin.write(b'R')
        self._ok()
        return self

    def push(self, frame):
        import numpy as np
        frame = np.asarray(frame, dtype='<f4').reshape(-1)
        if len(frame) != 640:
            raise ValueError('expected 640 samples')
        payload = memoryview(b'P'+frame.tobytes())
        while payload:
            sent = self.proc.stdin.write(payload)
            if not sent:raise RuntimeError('VoxLock CUDA worker pipe closed')
            payload = payload[sent:]
        n, = struct.unpack('<I', self._read(4))
        if n > 4096:
            raise RuntimeError('VoxLock CUDA invalid frame length')
        return np.frombuffer(self._read(n*4), dtype='<f4')

    def close(self):
        try:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=.5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:self.proc.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    self.proc.kill();self.proc.wait()
        finally:
            self.proc.stdout.close()
