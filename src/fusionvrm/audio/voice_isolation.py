"""Optional fixed-enrollment VoxLock filter, off the GUI and audio callbacks."""
import os
import queue
import tempfile
import multiprocessing as mp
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


# 24 kHz mono PCM16, one IPC message per 40 ms of input.
FRAME_BYTES = 1920
FRAME_SECONDS = .040
QUEUE_FRAMES = 24
MAX_AGE = .640
STALL_TIMEOUT = 5.0
# Worker-owned shared counters (the parent only reads these).
CALLS, INFERENCE, MAX_INFERENCE, CPU, FINISHED, INPUT_DROP, OUTPUT_DROP, MAX_WAIT, MAX_ROUNDTRIP, BUSY = range(10)


def _expired(stamp, max_age):
    return max_age is not None and time.monotonic()-stamp > max_age


def _worker(path, factory, inq, outq, stop, status, stats, epoch, parent_pid, max_age):
    # Never initialize the native model in the GUI process or fork a live Qt runtime.
    outq.cancel_join_thread()
    try:
        if factory is None:
            import voxlock
            sample = voxlock.load_audio(str(path))
            if len(sample)<48000: raise ValueError('登録音声が短すぎます')
            model = voxlock.VoxLock(precision='int8', threads=1)
            make_stream = lambda: model.stream(sample)
        else:
            make_stream = factory
        stream = make_stream()
        down, up = Resampler(24000,16000), Resampler(16000,24000)
        pending = np.empty(0,np.float32)
        active_epoch = 0
        status.send(('ready',''))
        cpu_start=time.process_time()
        while not stop.value and os.getppid()==parent_pid:
            try: gen,stamp,raw=inq.get(timeout=.05)
            except queue.Empty: continue
            stats[MAX_WAIT]=max(stats[MAX_WAIT],time.monotonic()-stamp)
            try:
                if gen != epoch.value or _expired(stamp,max_age):
                    stats[INPUT_DROP]+=1
                    continue
                stats[BUSY]=time.monotonic()
                if gen!=active_epoch:
                    # A mute/unmute boundary must not expose buffered pre-mute speech.
                    stream=make_stream();down.reset();up.reset()
                    pending=np.empty(0,np.float32);active_epoch=gen
                pending=np.concatenate((pending,down.process(np.frombuffer(raw,dtype='<i2'))/32768))
                while len(pending)>=640 and not stop.value:
                    started=time.perf_counter()
                    y=np.asarray(stream.push(pending[:640]),dtype=np.float32).reshape(-1)
                    elapsed=time.perf_counter()-started
                    stats[CALLS]+=1;stats[INFERENCE]+=elapsed;stats[MAX_INFERENCE]=max(stats[MAX_INFERENCE],elapsed)
                    pending=pending[640:]
                    if not np.isfinite(y).all():raise RuntimeError('invalid model output')
                    if len(y):
                        result=pcm(up.process(y)*32768)
                        stats[MAX_ROUNDTRIP]=max(stats[MAX_ROUNDTRIP],time.monotonic()-stamp)
                        if gen!=epoch.value or _expired(stamp,max_age):
                            stats[OUTPUT_DROP]+=len(result)/48000
                            continue
                        try:outq.put_nowait((gen,stamp,result))
                        except queue.Full:
                            # A slow consumer must not kill the model worker.
                            stats[OUTPUT_DROP]+=len(result)/48000
            finally:
                stats[FINISHED]+=1;stats[CPU]=time.process_time()-cpu_start;stats[BUSY]=0
    except Exception as e:
        try:status.send(('error',str(e) or type(e).__name__))
        except (OSError,EOFError):pass
    finally:
        status.close()


class VoiceIsolation:
    """24kHz PCM in/out; 40ms bounded IPC with age-based overload recovery.

    Only filtered audio is ever returned. Temporary backlog is not a fatal
    error; an actual worker failure or a stalled inference remains fail-closed.
    The capture thread owns process()/discard_pending(); GUI reads diagnostics.
    """
    def __init__(self,path=SAMPLE,factory=None,*,max_age=MAX_AGE,stall_timeout=STALL_TIMEOUT):
        ctx=mp.get_context('spawn')
        self.inq=ctx.Queue(QUEUE_FRAMES);self.outq=ctx.Queue(QUEUE_FRAMES)
        self.stop_event=ctx.Value('b',0,lock=False);self.stats=ctx.Array('d',10,lock=False)
        self.epoch=ctx.Value('Q',0,lock=False)
        self.status,tx=ctx.Pipe(duplex=False)
        self._error=None;self.closed=False;self.max_age=max_age;self.stall_timeout=stall_timeout
        self._pending=bytearray();self._pending_at=0.;self._submitted=0;self._input_drop=0;self._output_drop=0.;self._max_ipc=0.
        self._finished_seen=0;self._progress_at=time.monotonic()
        self.worker=ctx.Process(target=_worker,args=(path,factory,self.inq,self.outq,self.stop_event,tx,self.stats,self.epoch,os.getpid(),max_age),daemon=True,name='fusionvrm-voxlock')
        try:
            self.worker.start();tx.close()
            if not self.status.poll(30):raise RuntimeError('VoxLock: 起動タイムアウト')
            try:kind,message=self.status.recv()
            except EOFError:raise RuntimeError('VoxLock: 起動中にワーカーが終了しました') from None
            if kind!='ready':raise RuntimeError('VoxLock: '+message)
        except BaseException:
            tx.close();self.close();raise

    @property
    def error(self):
        if not self._error and not self.closed:
            try:
                if self.status.poll():
                    kind,message=self.status.recv()
                    if kind=='error':self._error=RuntimeError('VoxLock: '+message)
            except (EOFError,OSError):self._error=RuntimeError('VoxLock: ワーカー接続終了')
            if not self._error and not self.worker.is_alive():self._error=RuntimeError('VoxLock: ワーカー異常終了')
            now=time.monotonic();busy=self.stats[BUSY];finished=int(self.stats[FINISHED])
            if finished!=self._finished_seen or not self.pending_work:
                self._finished_seen=finished;self._progress_at=now
            stalled=bool(self.pending_work and now-self._progress_at>self.stall_timeout)
            if not self._error and (stalled or (busy and now-busy>self.stall_timeout)):
                self._error=RuntimeError('VoxLock: 推論が停止しました（タイムアウト）')
        return self._error

    @property
    def calls(self):return int(self.stats[CALLS])
    @property
    def inference_seconds(self):return self.stats[INFERENCE]
    @property
    def max_inference_seconds(self):return self.stats[MAX_INFERENCE]
    @property
    def cpu_seconds(self):return self.stats[CPU]
    @property
    def pending_work(self):return max(0,self._submitted-int(self.stats[FINISHED]))

    def discard_pending(self):
        self.epoch.value+=1
        self._pending.clear();self._pending_at=0.
        self._drain()

    def _drain(self):
        chunks=[]
        while True:
            try:gen,stamp,raw=self.outq.get_nowait()
            except queue.Empty:break
            self._max_ipc=max(self._max_ipc,time.monotonic()-stamp)
            if gen!=self.epoch.value or _expired(stamp,self.max_age):
                self._output_drop+=len(raw)/48000
            else:chunks.append(raw)
        return b''.join(chunks)

    def process(self,raw):
        if self.closed:raise RuntimeError('VoxLock: 停止済み')
        if self.error:raise self.error
        # Drain before enqueueing so output congestion cannot amplify input congestion.
        result=self._drain()
        if self._pending and _expired(self._pending_at,self.max_age):
            self._input_drop+=len(self._pending)/FRAME_BYTES
            self._pending.clear();self._pending_at=0.
        if raw:
            self._pending.extend(raw)
            now=time.monotonic();size=len(self._pending);end=size-size%FRAME_BYTES
            for pos in range(0,end,FRAME_BYTES):
                # AudioIO.read() can return accumulated audio after a scheduler stall.
                stamp=now-(size-pos-FRAME_BYTES)/48000 if self.max_age is not None else now
                if _expired(stamp,self.max_age):self._input_drop+=1;continue
                try:
                    self.inq.put_nowait((self.epoch.value,stamp,bytes(self._pending[pos:pos+FRAME_BYTES])))
                    self._submitted+=1
                except queue.Full:
                    self._input_drop+=1
            del self._pending[:end]
            if end or not self._pending_at:self._pending_at=now if self._pending else 0.
        result+=self._drain()
        if self.error:raise self.error
        return result

    def diagnostics(self):
        return dict(input=self.inq.qsize(),output=self.outq.qsize(),pending=self.pending_work,
                    mean_ms=1000*self.inference_seconds/max(1,self.calls),max_ms=1000*self.max_inference_seconds,
                    queue_ms=1000*self.stats[MAX_WAIT],worker_ms=1000*self.stats[MAX_ROUNDTRIP],ipc_ms=1000*self._max_ipc,
                    input_drop_seconds=FRAME_SECONDS*(self._input_drop+self.stats[INPUT_DROP]),
                    output_drop_seconds=self._output_drop+self.stats[OUTPUT_DROP],pid=self.worker.pid,cpu_seconds=self.cpu_seconds)

    def close(self):
        if self.closed:return
        self.closed=True;self.stop_event.value=1
        if self.worker.pid is not None:
            self.worker.join(timeout=.5)
            if self.worker.is_alive():self.worker.terminate();self.worker.join(timeout=.5)
            if self.worker.is_alive():self.worker.kill();self.worker.join(timeout=.5)
        self.status.close()
        for q in (self.inq,self.outq):q.cancel_join_thread();q.close()
