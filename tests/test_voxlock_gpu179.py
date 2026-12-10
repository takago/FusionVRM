import ctypes
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pytest
from fusionvrm.audio import voxlock_gpu as gpu
from fusionvrm.audio import voxlock_cuda_worker as worker


class FakeDriver:
    def __init__(self, version, count=1):self.version=version;self.count=count
    def cuInit(self, flags):return 0
    def cuDriverGetVersion(self, ptr):ptr._obj.value=self.version;return 0
    def cuDeviceGetCount(self, ptr):ptr._obj.value=self.count;return 0


@pytest.mark.parametrize('version,count,expected', [(13000,1,13),(12080,1,12),(12070,1,None),(13000,0,None)])
def test_detection(version,count,expected):
    with patch.object(ctypes,'CDLL',return_value=FakeDriver(version,count)):
        assert gpu.detect_cuda()==expected


def test_no_driver_no_install(tmp_path):
    with patch.object(gpu,'detect_cuda',return_value=None),patch.object(gpu,'_run') as run:
        assert not gpu.setup_gpu(root=tmp_path/'gpu')
        run.assert_not_called()
        with pytest.raises(RuntimeError):gpu.setup_gpu('cuda',root=tmp_path/'gpu')


def test_setup_probe_and_reuse(tmp_path):
    calls=[]
    def fake(cmd,timeout):
        calls.append(list(map(str,cmd)))
        if '-m' in cmd and 'venv' in cmd:
            d=Path(cmd[-1]);(d/'bin').mkdir();(d/'bin/python').touch()
    with patch.object(gpu,'detect_cuda',return_value=13),patch.object(gpu,'_run',side_effect=fake):
        assert gpu.setup_gpu(root=tmp_path)
        python=gpu.runtime_python(tmp_path);assert python is not None
        assert any('onnxruntime-gpu[cuda,cudnn]>=1.27,<2' in c for c in calls)
        assert any('--no-deps' in c and 'voxlock==1.3.1' in c for c in calls)
        assert '--probe' in calls[-1]
        calls.clear();assert gpu.setup_gpu(root=tmp_path);assert len(calls)==1
        assert not gpu.setup_gpu('cpu',root=tmp_path);assert gpu.runtime_python(tmp_path) is None
        assert gpu.setup_gpu(root=tmp_path);assert gpu.runtime_python(tmp_path)==python


def test_failed_probe_never_activates(tmp_path):
    def fake(cmd,timeout):
        if '--probe' in cmd:raise subprocess.CalledProcessError(1,cmd)
        if 'venv' in cmd:
            d=Path(cmd[-1]);(d/'bin').mkdir();(d/'bin/python').touch()
    with patch.object(gpu,'detect_cuda',return_value=12),patch.object(gpu,'_run',side_effect=fake):
        assert not gpu.setup_gpu(root=tmp_path)
        assert gpu.runtime_python(tmp_path) is None
        assert not list(tmp_path.glob('cuda12-*'))
        with pytest.raises(RuntimeError):gpu.setup_gpu('cuda',root=tmp_path)


def test_gpu_pipe_roundtrip_and_reset(tmp_path):
    # Exercise a real subprocess and binary transport without requiring CUDA.
    script=tmp_path/'fake.py'
    script.write_text('''import sys,struct\nr=sys.stdin.buffer;w=sys.stdout.buffer\nw.write(b'OK\\n');w.flush()\nwhile True:\n c=r.read(1)\n if not c:break\n if c==b'R':w.write(b'OK\\n')\n elif c==b'P':\n  b=r.read(2560);w.write(struct.pack('<I',640)+b)\n else:raise RuntimeError()\n w.flush()\n''')
    with patch.object(gpu,'WORKER',script):
        stream=gpu.CUDAStream(sys.executable,tmp_path/'unused.wav')
        try:
            x=np.arange(640,dtype=np.float32)
            np.testing.assert_array_equal(stream.push(x),x)
            assert stream.reset() is stream
            np.testing.assert_array_equal(stream.push(x),x)
        finally:stream.close()
        assert stream.proc.poll() is not None


def test_gpu_pipe_init_failure(tmp_path):
    script=tmp_path/'bad.py';script.write_text('raise SystemExit(1)')
    with patch.object(gpu,'WORKER',script):
        with pytest.raises(RuntimeError):gpu.CUDAStream(sys.executable,tmp_path/'unused.wav')


def test_gpu_model_config_explicit_provider(tmp_path,monkeypatch):
    import types
    sessions=[]
    class Options:
        def add_session_config_entry(self,*a):pass
    class Session:
        def __init__(self,path,opts,providers):self.providers=providers;sessions.append(self)
        def disable_fallback(self):pass
        def get_providers(self):return ['CUDAExecutionProvider','CPUExecutionProvider']
        def get_inputs(self):return [types.SimpleNamespace(name='h',shape=[1,2,3])]
    class Model:pass
    ort=types.SimpleNamespace(preload_dlls=lambda **k:None,get_available_providers=lambda:['CUDAExecutionProvider'],SessionOptions=Options,InferenceSession=Session)
    vox=types.SimpleNamespace(__version__='1.3.1',download=lambda p:tmp_path,VoxLock=Model,core=types.SimpleNamespace(PRECISIONS={'fp32':('enroll','chunk')}))
    monkeypatch.setitem(sys.modules,'onnxruntime',ort);monkeypatch.setitem(sys.modules,'voxlock',vox)
    model=worker.make_model(0)
    assert model.state==(1,2,3) and len(sessions)==2
    assert all(s.providers[0][0]=='CUDAExecutionProvider' for s in sessions)
    monkeypatch.setattr(Session,'get_providers',lambda self:['CPUExecutionProvider'])
    with pytest.raises(RuntimeError,match='fell back'):worker.make_model(0)


@pytest.mark.parametrize('mode,available,broken,expected',[
    ('auto',False,False,'CPU / INT8'),('auto',True,True,'CPU / INT8'),
    ('auto',True,False,'CUDA:2 / FP32'),('cpu',True,False,'CPU / INT8'),
    ('cuda',False,False,None),('cuda',True,True,None)])
def test_worker_device_selection(mode,available,broken,expected,monkeypatch):
    from types import SimpleNamespace
    from fusionvrm.audio import voice_isolation as vi
    ready=[];closed=[];used=[]
    class GPU:
        def __init__(self,python,path,device):
            used.append(device)
            if broken:raise RuntimeError('test failure')
            self.proc=SimpleNamespace(pid=2345)
        def reset(self):return self
        def close(self):closed.append(True)
    class CPU:
        def __init__(self,**kwargs):assert kwargs=={'precision':'int8','threads':1}
        def stream(self,sample):return object()
    monkeypatch.setitem(sys.modules,'voxlock',SimpleNamespace(load_audio=lambda p:np.zeros(48000),VoxLock=CPU))
    monkeypatch.setattr(gpu,'runtime_python',lambda:Path('/mock/python') if available else None)
    monkeypatch.setattr(gpu,'CUDAStream',GPU)
    vi._worker(Path('/mock/voice'),None,None,SimpleNamespace(cancel_join_thread=lambda:None),SimpleNamespace(value=True),SimpleNamespace(send=ready.append,close=lambda:None),[0.]*10,SimpleNamespace(value=0),0,.64,mode,2)
    if expected is None:assert ready[0][0]=='error'
    else:assert ready[0][0]=='ready' and ready[0][1]['backend']==expected
    if expected=='CUDA:2 / FP32':assert closed and ready[0][1]['gpu_pid']==2345
    if mode=='cpu':assert not used
