"""Standalone model worker, executed by the isolated CUDA venv's Python.

The binary pipe carries one 640-sample float32 frame at a time. No audio is
stored or transmitted outside the machine. The existing IPC worker owns DSP.
"""
import argparse
import ctypes
import json
import os
import struct
import sys
import tempfile
from pathlib import Path


def make_model(device, profile=False):
    import onnxruntime as ort
    import voxlock
    from voxlock import core
    if voxlock.__version__ != '1.3.1':
        raise RuntimeError('unsupported VoxLock CUDA adapter version')
    ort.preload_dlls(directory='')
    if 'CUDAExecutionProvider' not in ort.get_available_providers():
        raise RuntimeError('CUDA provider unavailable')
    directory = voxlock.download('fp32')
    # VoxLock 1.3.1 exposes no providers parameter. Construct its two sessions
    # explicitly, preserving its own Stream and enrollment implementation.
    model = voxlock.VoxLock.__new__(voxlock.VoxLock)
    for attr, name in zip(('enroll', 'chunk'), core.PRECISIONS['fp32']):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        options.add_session_config_entry('session.inter_op.allow_spinning', '0')
        if profile and attr == 'chunk':
            options.enable_profiling = True
            options.profile_file_prefix = str(Path(tempfile.gettempdir()) / f'fusionvrm-voxlock-{os.getpid()}')
        session = ort.InferenceSession(str(directory / (name + '.onnx')), options,
            providers=[('CUDAExecutionProvider', {'device_id': str(device), 'cudnn_conv_algo_search': 'HEURISTIC'}), 'CPUExecutionProvider'])
        session.disable_fallback()
        if 'CUDAExecutionProvider' not in session.get_providers():
            raise RuntimeError('CUDA initialization fell back to CPU')
        setattr(model, attr, session)
    model.state = tuple(next(i.shape for i in model.chunk.get_inputs() if i.name == 'h'))
    return model


def warm(model, sample):
    import numpy as np
    stream = model.stream(sample)
    for _ in range(5):
        y = stream.push(np.zeros(640, dtype=np.float32))
        if not np.isfinite(y).all():
            raise RuntimeError('invalid CUDA inference output')
    if len(y) == 0 or 'CUDAExecutionProvider' not in model.chunk.get_providers():
        raise RuntimeError('CUDA streaming probe failed')


def probe(device):
    import numpy as np
    model = make_model(device, profile=True)
    try:
        warm(model, (0.1*np.sin(np.arange(48000)*2*np.pi*220/16000)).astype(np.float32))
    finally:
        profile = Path(model.chunk.end_profiling())
        try:
            events = json.loads(profile.read_text())
        finally:
            profile.unlink(missing_ok=True)
    if not any(e.get('cat') == 'Node' and e.get('args', {}).get('provider') == 'CUDAExecutionProvider' for e in events):
        raise RuntimeError('no CUDA kernels observed in streaming probe')


def read_exact(pipe, n):
    data = bytearray()
    while len(data) < n:
        part = pipe.read(n-len(data))
        if not part:
            raise EOFError
        data.extend(part)
    return bytes(data)


def write_all(pipe, data):
    data = memoryview(data)
    while data:
        n = pipe.write(data)
        if not n:raise EOFError
        data = data[n:]


def serve(device, path, parent):
    # Prevent native stdout messages from corrupting the binary protocol.
    output = os.fdopen(os.dup(1), 'wb', buffering=0)
    os.dup2(2, 1)
    # Linux: terminate if the supervising IPC worker is killed during inference.
    if os.getppid() != parent or parent == 1:
        return
    if ctypes.CDLL(None).prctl(1, 15, 0, 0, 0) != 0 or os.getppid() != parent:
        raise RuntimeError('parent supervision unavailable')
    import numpy as np
    import voxlock
    model = make_model(device)
    sample = voxlock.load_audio(path)
    if len(sample) < 48000:
        raise ValueError('enrollment too short')
    warm(model, sample)
    stream = model.stream(sample)
    write_all(output, b'OK\n')
    source = sys.stdin.buffer
    try:
        while True:
            command = read_exact(source, 1)
            if command == b'Q':
                return
            if command == b'R':
                stream = model.stream(sample)
                write_all(output, b'OK\n')
                continue
            if command != b'P':
                raise RuntimeError('invalid audio command')
            x = np.frombuffer(read_exact(source, 2560), dtype='<f4')
            y = np.asarray(stream.push(x), dtype='<f4').reshape(-1)
            if len(y) > 4096 or not np.isfinite(y).all():
                raise RuntimeError('invalid output')
            write_all(output, struct.pack('<I', len(y)) + y.tobytes())
    except EOFError:
        return
    finally:
        output.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--device', type=int, default=0)
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--sample')
    parser.add_argument('--parent', type=int)
    args = parser.parse_args()
    if args.probe:
        probe(args.device)
        print('CUDA streaming probe: OK')
    elif args.sample:
        serve(args.device, args.sample, args.parent)
    else:
        parser.error('sample required')
