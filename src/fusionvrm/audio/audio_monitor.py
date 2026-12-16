"""Capture a PulseAudio/PipeWire monitor source without changing system routing."""
import os
import select
import subprocess
import threading
import time
import urllib.request
from fusionvrm.audio.lipsync import mouth_level

from fusionvrm.core.paths import DATA_DIR as ROOT
MODEL = ROOT / 'models' / 'silero_vad.onnx'
MODEL_URL = 'https://raw.githubusercontent.com/snakers4/silero-vad/v6.2.1/src/silero_vad/data/silero_vad.onnx'
LICENSE_URL = 'https://raw.githubusercontent.com/snakers4/silero-vad/v6.2.1/LICENSE'
DEFAULTS = dict(mode='monitor', source='default', vad=True, threshold=.5, gain=7., hold_ms=96)
FRAME = 1024 # 512 PCM16 samples at 16 kHz

def settings(raw):
    s = {**DEFAULTS, **(raw or {})}
    if s['mode'] not in ('monitor','websocket','off'): raise ValueError('invalid input mode')
    if not isinstance(s['source'], str): raise ValueError('invalid source')
    if not .1 <= float(s['threshold']) <= .95 or not .5 <= float(s['gain']) <= 30 or not 0 <= int(s['hold_ms']) <= 500: raise ValueError('invalid audio settings')
    return s

def pactl(*args):
    return subprocess.check_output(['pactl', *args], timeout=3, text=True, stderr=subprocess.PIPE).strip()

def sources():
    return [p[1] for line in pactl('list','short','sources').splitlines() if len(p:=line.split())>=2 and p[1].endswith('.monitor')]

def resolve_source(source):
    available = sources()
    if source == 'default': source = pactl('get-default-sink') + '.monitor'
    if source not in available: raise RuntimeError('モニターソースが見つかりません: '+source)
    return source

def download_model():
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL.with_suffix('.tmp')
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=30) as r:
            data = r.read(10*1024*1024+1)
        if not 100000 < len(data) <= 10*1024*1024: raise ValueError('unexpected model size')
        tmp.write_bytes(data)
        Silero(tmp) # validate before installing
        with urllib.request.urlopen(LICENSE_URL, timeout=30) as r:
            license_data = r.read(65537)
        if not 0 < len(license_data) <= 65536 or b'MIT License' not in license_data:
            raise ValueError('unexpected Silero license content')
        (MODEL.parent / 'LICENSE.silero-vad.txt').write_bytes(license_data)
        os.replace(tmp, MODEL)
    finally: tmp.unlink(missing_ok=True)
    return MODEL

class Silero:
    def __init__(self, path=MODEL):
        import numpy as np
        import onnxruntime as ort
        self.np=np
        opts=ort.SessionOptions(); opts.intra_op_num_threads=1; opts.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(path),sess_options=opts,providers=['CPUExecutionProvider'])
        self.reset()
    def reset(self):
        self.state=self.np.zeros((2,1,128),dtype=self.np.float32); self.context=self.np.zeros((1,64),dtype=self.np.float32)
    def __call__(self, pcm):
        np=self.np
        x=np.frombuffer(pcm,dtype='<i2').astype(np.float32).reshape(1,512)/32768
        inp=np.concatenate((self.context,x),axis=1)
        out,self.state=self.session.run(None,dict(input=inp,state=self.state,sr=np.array(16000,dtype=np.int64)))
        self.context=inp[:,-64:].copy()
        return float(out.item())

class Gate:
    def __init__(self, threshold, hold_ms):
        self.threshold=threshold; self.hold=hold_ms/1000; self.until=0.; self.active=False
    def update(self, probability, now):
        if probability >= (max(.05,self.threshold-.15) if self.active else self.threshold): self.until=now+self.hold; self.active=True
        elif now>=self.until: self.active=False
        return self.active

class Monitor:
    def __init__(self, output, status, on_pcm=None, on_reset=None):
        self.on_pcm=on_pcm;self.on_reset=on_reset;self.output=output; self.status=status; self.stop_event=threading.Event(); self.thread=None
    def stop(self):
        self.stop_event.set()
        if self.thread: self.thread.join(9)
        if self.thread and self.thread.is_alive(): raise RuntimeError('monitor worker did not stop')
        self.thread=None
    def start(self, cfg):
        self.stop(); self.stop_event=threading.Event()
        if cfg['mode']!='monitor': return
        self.thread=threading.Thread(target=self.run,args=(dict(cfg),),daemon=True); self.thread.start()
    def run(self,cfg):
        while not self.stop_event.is_set():
            proc=None
            try:
                if cfg['vad'] and not MODEL.is_file(): raise RuntimeError('Sileroモデル未取得：音声連動設定から取得してください')
                vad=Silero() if cfg['vad'] else None
                source=resolve_source(cfg['source']); gate=Gate(float(cfg['threshold']),int(cfg['hold_ms']))
                proc=subprocess.Popen(['parec','--raw','--device='+source,'--format=s16le','--rate=16000','--channels=1','--latency-msec=40'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
                self.status('監視中: '+source); pending=bytearray(); check=time.monotonic()+2; last=time.monotonic()
                while not self.stop_event.is_set():
                    now=time.monotonic()
                    if now>=check:
                        check=now+2
                        if resolve_source(cfg['source'])!=source: break
                    if not select.select([proc.stdout],[],[],.1)[0]:
                        if now-last>1: self.output(0,0)
                        if proc.poll() is not None: raise RuntimeError('parec exited')
                        continue
                    chunk=os.read(proc.stdout.fileno(),FRAME-len(pending))
                    if not chunk: raise RuntimeError('parec EOF')
                    pending.extend(chunk)
                    if len(pending)<FRAME: continue
                    pcm=bytes(pending); pending.clear(); last=time.monotonic()
                    prob=vad(pcm) if vad else 1.
                    active=gate.update(prob,last) if vad else False
                    level=mouth_level(pcm,float(cfg['gain'])) if not vad or active else 0.
                    if self.on_pcm:self.on_pcm(pcm,active,last)
                    self.output(level,prob)
            except Exception as exc:
                self.status('監視停止: '+str(exc))
            finally:
                if self.on_reset:self.on_reset()
                if proc:
                    proc.terminate()
                    try: proc.wait(timeout=1)
                    except subprocess.TimeoutExpired: proc.kill(); proc.wait()
                    proc.stdout.close()
                self.output(0,0)
            self.stop_event.wait(2)
