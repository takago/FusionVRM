"""Optional fixed-enrollment VoxLock filter, off the GUI and audio callbacks."""
import os
import queue
import tempfile
import threading
import time
import wave
from pathlib import Path
import numpy as np
from fusionvrm.core.paths import DATA_DIR
from fusionvrm.audio.realtime_audio import Resampler, pcm, choose_format

SAMPLE = DATA_DIR / 'voice' / 'enrollment.wav'


def save_sample(raw, path=SAMPLE):
    x = np.asarray(raw, dtype=np.float32).reshape(-1)
    if len(x) < 48000 or not np.isfinite(x).all() or np.sqrt(np.mean(x*x)) < .003:
        raise ValueError('3秒以上の明瞭な発声を登録してください．')
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix='.wav')
    try:
        with os.fdopen(fd, 'wb') as f:
            with wave.open(f, 'wb') as w:
                w.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                w.writeframes(pcm(x*32768))
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def record_sample(device, seconds=5):
    import sounddevice as sd
    rate, channels = choose_format(device, True, 'native')
    with sd.RawInputStream(device=device, samplerate=rate, channels=channels, dtype='int16') as s:
        chunks = []
        for remaining in range(rate*seconds, 0, -max(1,rate//10)):
            raw, overflow = s.read(min(remaining,max(1,rate//10)))
            if overflow: raise RuntimeError('録音が途切れました．再登録してください．')
            chunks.append(bytes(raw))
    raw = b''.join(chunks)
    x = np.frombuffer(raw, dtype='<i2').reshape(-1, channels).astype(np.float32).mean(axis=1)/32768
    return Resampler(rate, 16000).process(x)


class VoiceIsolation:
    """24kHz PCM in/out; 40ms model batches. Fail closed on error/backlog."""
    def __init__(self, path=SAMPLE, factory=None):
        if factory is None:
            import voxlock
            sample = voxlock.load_audio(str(path))
            if len(sample)<48000: raise ValueError('登録音声が短すぎます')
            model = voxlock.VoxLock(precision='int8', threads=1)
            self.stream = model.stream(sample)
        else: self.stream = factory()
        self.inq = queue.Queue(16)
        self.outq = queue.Queue(16)
        self.stop_event = threading.Event()
        self.error = None
        self.calls=0;self.inference_seconds=0.;self.max_inference_seconds=0.
        self.down = Resampler(24000,16000)
        self.up = Resampler(16000,24000)
        self.thread = threading.Thread(target=self._run, daemon=True, name='voxlock')
        self.thread.start()

    def _run(self):
        pending = np.empty(0, np.float32)
        try:
            while not self.stop_event.is_set():
                try: raw = self.inq.get(timeout=.05)
                except queue.Empty: continue
                pending = np.concatenate((pending,self.down.process(np.frombuffer(raw,dtype='<i2'))/32768))
                while len(pending)>=640 and not self.stop_event.is_set():
                    started=time.perf_counter()
                    y = np.asarray(self.stream.push(pending[:640]),dtype=np.float32).reshape(-1)
                    elapsed=time.perf_counter()-started
                    self.calls+=1;self.inference_seconds+=elapsed;self.max_inference_seconds=max(self.max_inference_seconds,elapsed)
                    pending = pending[640:]
                    if not np.isfinite(y).all(): raise RuntimeError('invalid model output')
                    if len(y): self.outq.put_nowait(pcm(self.up.process(y)*32768))
        except Exception as e:
            self.error = RuntimeError('VoxLock: '+str(e or '音声キュー満杯'))
            self.stop_event.set()

    def process(self, raw):
        if self.error: raise self.error
        if raw:
            try: self.inq.put_nowait(raw)
            except queue.Full: raise RuntimeError('VoxLock: 処理が追いつきません．会話を停止します．')
        chunks=[]
        while True:
            try: chunks.append(self.outq.get_nowait())
            except queue.Empty: break
        return b''.join(chunks)

    def diagnostics(self):
        return dict(input=self.inq.qsize(),output=self.outq.qsize(),mean_ms=1000*self.inference_seconds/max(1,self.calls),max_ms=1000*self.max_inference_seconds)

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=1)
