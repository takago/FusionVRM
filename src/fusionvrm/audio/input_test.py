"""Local diagnostic recording. No Realtime transport or automatic file writes."""
import time
import queue
import wave
import threading
import numpy as np
from fusionvrm.audio.realtime_audio import AudioIO, pcm, RATE
from fusionvrm.audio.voice_isolation import VoiceIsolation
from fusionvrm.audio.audio_monitor import Silero

MAX_SECONDS = 30
STAGES = ('mic', 'aec', 'vox', 'vad')


def peak(raw):
    x=np.frombuffer(raw,dtype='<i2').astype(np.float32)
    return float(np.max(np.abs(x)))/32768 if len(x) else 0.


def save_wav(path, raw):
    with wave.open(str(path), 'wb') as w:
        w.setparams((1,2,RATE,0,'NONE','not compressed'))
        w.writeframes(raw)


class LocalVad:
    """Silero diagnostic, not a clone of the gateway's server VAD.

    32 ms decisions, sample-index clock, consecutive speech/silence duration.
    Segments use the 24 kHz output timeline with pre-roll, not the raw mic.
    """
    FRAME=768
    def __init__(self, threshold=.5, start_ms=160, end_ms=400, prefix_ms=300, model=None):
        self.model=model if model is not None else Silero()
        self.threshold=threshold;self.start_frames=max(1,(start_ms+31)//32)
        self.end_frames=max(1,(end_ms+31)//32);self.prefix=round(prefix_ms*RATE/1000)
        self.pending=bytearray();self.source=bytearray();self.samples=0;self.high=0;self.low=0
        self.active=False;self.begin=0;self.ranges=[];self.probabilities=[];self.prob=0.
    def feed(self,raw):
        self.source.extend(raw);self.pending.extend(raw)
        size=self.FRAME*2
        while len(self.pending)>=size:
            frame=bytes(self.pending[:size]);del self.pending[:size]
            # Each 24 kHz frame is 32 ms. Use fixed-size 16 kHz input; retain state.
            x=np.frombuffer(frame,dtype='<i2').astype(np.float32)
            # The ratio is exactly 3:2; positions 0..766.5 fit this frame.
            p=np.arange(512)*1.5;i=p.astype(int);f=p-i
            self.prob=float(self.model(pcm(x[i]*(1-f)+x[i+1]*f)))
            self.probabilities.append(self.prob);self.samples+=self.FRAME
            if not self.active:
                self.high=self.high+1 if self.prob>=self.threshold else 0
                if self.high>=self.start_frames:
                    floor=self.ranges[-1][1] if self.ranges else 0
                    self.begin=max(floor,self.samples-self.high*self.FRAME-self.prefix)
                    self.active=True;self.low=0
            else:
                self.low=0 if self.prob>=self.threshold else self.low+1
                if self.low>=self.end_frames:
                    self.ranges.append((self.begin,self.samples));self.active=False;self.high=0
    def intervals(self):
        return self.ranges+([(self.begin,len(self.source)//2)] if self.active else [])
    def speech(self):
        return b''.join(self.source[a*2:b*2] for a,b in self.intervals())


class InputTest:
    """Worker-owned audio and filter; callback used only to deliver diagnostics."""
    def __init__(self,mic,speaker,cfg,update,finished,replay=None,reference=None,seconds=MAX_SECONDS):
        self.mic=mic;self.speaker=speaker;self.cfg=dict(cfg);self.update=update;self.finished=finished;self.replay=replay
        self.reference=reference;self.seconds=min(MAX_SECONDS,max(1,seconds));self.stop_event=threading.Event();self.thread=threading.Thread(target=self.run,daemon=True,name='input-test')
    def start(self):self.thread.start()
    def stop(self):self.stop_event.set()
    def run(self):
        audio=None;vox=None;vad=None;error='';notes=[];data={k:bytearray() for k in STAGES};metrics={};start=time.monotonic();cpu=time.process_time();last=0.;levels={k:0. for k in STAGES}
        cap=MAX_SECONDS*RATE*2;reference_sent=False;reference_end=None
        def store(k,raw):
            raw=raw[:max(0,cap-len(data[k]))];data[k].extend(raw)
            if raw:levels[k]=peak(raw)
        def filtered(raw):
            store('vox',raw)
            if vad and raw:vad.feed(raw)
        def progress():
            self.update(dict(levels=levels.copy(),seconds=len(data['aec'])/(RATE*2),prob=vad.prob if vad else None,active=vad.active if vad else False,queue=vox.inq.qsize() if vox else 0,preview=bytes(data['mic'][-RATE*2:]),reference_started=reference_sent,reference_done=reference_end is not None and time.monotonic()>=reference_end))
        try:
            if self.cfg['voxlock']:
                options=dict(device=self.cfg.get('voxlock_device','auto'),gpu_index=self.cfg.get('voxlock_gpu_index',0))
                if self.cfg.get('enrollment_path'):options['path']=self.cfg['enrollment_path']
                vox=VoiceIsolation(max_age=None,**options) if self.replay is not None else VoiceIsolation(**options)
            if self.cfg['local_vad']:vad=LocalVad(self.cfg['threshold'],self.cfg['speech_start_ms'],self.cfg['silence_duration_ms'],self.cfg['prefix_padding_ms'])
            if self.stop_event.is_set():return
            start=time.monotonic();cpu=time.process_time()
            if self.replay is None:
                audio=AudioIO(self.mic,self.speaker,capture=True,playback=self.cfg['aec'] or bool(self.reference),aec=self.cfg['aec'],aec_delay=self.cfg['aec_delay'],aec_monitor=self.cfg['aec_monitor'],aec_monitor_source=self.cfg['aec_monitor_source'].strip() or 'default',mic_gain=self.cfg.get('mic_gain',1.0),speaker_gain=self.cfg.get('speaker_gain',1.0))
                audio.capture_tap=lambda raw:store('mic',raw);audio.start();start=time.monotonic();progress()
                if self.reference:notes.append('試験参照音声：録音開始約1秒後に再生')
                while not self.stop_event.is_set() and len(data['aec'])<cap and time.monotonic()-start<self.seconds:
                    if self.reference and not reference_sent and time.monotonic()-start>=1:
                        audio.write(self.reference);reference_sent=True
                    if reference_sent and reference_end is None and not audio.state()[0]:
                        reference_end=time.monotonic()+max(0.,audio.output_latency())
                    audio.check();raw=audio.read();store('aec',raw)
                    filtered(vox.process(raw) if vox else raw)
                    while True:
                        try:
                            if len(notes)<100:notes.append(audio.notes.get_nowait())
                            else:audio.notes.get_nowait()
                        except queue.Empty:break
                    now=time.monotonic()
                    if now-last>=.1:progress();last=now
                    self.stop_event.wait(.02)
                audio.close();audio=None
            else:
                # Replay the exact saved microphone/AEC stage; cannot recompute AEC without reference.
                data['mic'].extend(self.replay['mic'][:cap]);source=self.replay['aec'] if self.cfg['aec'] else self.replay['mic']
                for pos in range(0,min(cap,len(source)),1920):
                    if self.stop_event.is_set():break
                    raw=source[pos:pos+1920];store('aec',raw);filtered(vox.process(raw) if vox else raw)
                    if vox:
                        # Pace the same streaming worker without overfilling its bounded queue.
                        while vox.pending_work>1 and not self.stop_event.is_set():
                            filtered(vox.process(b''));time.sleep(.005)
                    now=time.monotonic()
                    if now-last>=.1:progress();last=now
            if vox:
                # Drain completed chunks, without padding/flush (same streaming path as chat).
                deadline=time.monotonic()+2
                while time.monotonic()<deadline:
                    filtered(vox.process(b''))
                    if not vox.pending_work and time.monotonic()>deadline-1.5:
                        time.sleep(.02);filtered(vox.process(b''));break
                    time.sleep(.01)
                d=vox.diagnostics()
                metrics.update(vox_backend=d['backend'],vox_gpu_pid=d['gpu_pid'],vox_cpu_seconds=vox.cpu_seconds,vox_calls=vox.calls,vox_mean_ms=d['mean_ms'],vox_max_ms=d['max_ms'],vox_queue_ms=d['queue_ms'],vox_ipc_ms=d['ipc_ms'],vox_input_drop=d['input_drop_seconds'],vox_output_drop=d['output_drop_seconds'])
            if vad:data['vad'].extend(vad.speech())
        except Exception as exc:error=str(exc)
        finally:
            if audio:audio.close()
            if vox:vox.close()
            elapsed=max(.001,time.monotonic()-start);metrics.update(cpu_percent=100*(time.process_time()-cpu)/elapsed,elapsed=elapsed)
            self.finished(dict(audio={k:bytes(v) for k,v in data.items()},ranges=vad.intervals() if vad else [],probabilities=vad.probabilities if vad else [],metrics=metrics,notes=notes,error=error,mic_gain=self.cfg.get('mic_gain',1.0),aec=self.cfg['aec'],vox=self.cfg['voxlock'],local_vad=self.cfg['local_vad'],replay=self.replay is not None))
