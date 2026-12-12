"""PortAudio streams, lossless playback FIFO and stateful sample-rate conversion."""
import threading
import queue
import time
from collections import deque
from fusionvrm.audio.echo_reference import MonitorReference, CAPTURE_HOLD
import numpy as np
from fusionvrm.audio.playback_ledger import PlaybackLedger

RATE = 24000

def devices(capture):
    import sounddevice as sd
    field = 'max_input_channels' if capture else 'max_output_channels'
    apis = sd.query_hostapis()
    return [(f"{d['name']} [{apis[d['hostapi']]['name']}]", i) for i,d in enumerate(sd.query_devices()) if d[field]>0]

def device_info(device, capture):
    import sounddevice as sd
    return sd.query_devices(device, 'input' if capture else 'output')

def choose_format(device, capture, mode='auto'):
    import sounddevice as sd
    info=device_info(device,capture)
    check=sd.check_input_settings if capture else sd.check_output_settings
    channels=int(info['max_input_channels' if capture else 'max_output_channels'])
    native=int(info['default_samplerate'])
    candidates=[(RATE,1)] if mode=='realtime' else [(native,1),(native,min(2,channels))] if mode=='native' else [(RATE,1),(native,1),(native,min(2,channels)),(48000,1),(44100,1)]
    errors=[]
    for rate,ch in dict.fromkeys(candidates):
        try:
            check(device=device,channels=ch,dtype='int16',samplerate=rate)
            return rate,ch
        except Exception as e:errors.append(f'{rate}Hz/{ch}ch: {e}')
    raise RuntimeError(f"{info['name']}: "+'; '.join(errors))

class Resampler:
    """Streaming linear interpolation with integer phase, preserving chunk boundaries."""
    def __init__(self,src,dst):
        self.src=src
        self.dst=dst
        self.reset()
    def reset(self):self.tail=np.empty(0,dtype=np.float32);self.phase=0
    def process(self,x):
        x=np.asarray(x,dtype=np.float32).reshape(-1)
        if self.src==self.dst:return x
        a=np.concatenate((self.tail,x))
        limit=(len(a)-1)*self.dst
        p=np.arange(self.phase,limit,self.src,dtype=np.int64)
        i=p//self.dst
        f=(p%self.dst)/self.dst
        out=(a[i]*(1-f)+a[i+1]*f).astype(np.float32)
        self.phase+=len(p)*self.src
        drop=min(self.phase//self.dst,max(0,len(a)-1))
        self.tail=a[drop:].copy()
        self.phase-=drop*self.dst
        return out

def pcm(x):return np.clip(np.rint(x),-32768,32767).astype('<i2').tobytes()

def apply_gain(raw, gain):
    if gain == 1.0 or not raw:return raw
    return pcm(np.frombuffer(raw,dtype='<i2').astype(np.float32)*gain)

class PlaybackFIFO:
    """Unbounded PCM chunks; caller holds the AudioIO lock.

    A partial read advances an offset rather than moving the remaining backlog.
    Only the bytes needed by the current output callback are copied.
    """
    def __init__(self):
        self.chunks=deque()
        self.offset=0
        self.size=0
    def __len__(self):return self.size
    def extend(self,data):
        if data:self.chunks.append(data);self.size+=len(data)
    def read(self,n):
        n=min(n,self.size)
        remaining=n
        parts=[]
        while remaining:
            chunk=self.chunks[0]
            take=min(remaining,len(chunk)-self.offset)
            parts.append(chunk[self.offset:self.offset+take])
            remaining-=take
            self.offset+=take
            if self.offset==len(chunk):self.chunks.popleft();self.offset=0
        self.size-=n
        return b''.join(parts)
    def clear(self):
        self.chunks.clear()
        self.offset=0
        self.size=0

class AudioIO:
    def __init__(self,mic=None,speaker=None,*,capture=True,playback=True,mode='auto',aec=False,aec_delay=0,aec_monitor=False,aec_monitor_source='default',mic_gain=1.0,speaker_gain=1.0):
        self.speaker_gain=float(speaker_gain)
        if not np.isfinite(self.speaker_gain) or not 0<=self.speaker_gain<=1:raise ValueError('invalid speaker gain')
        self.mic_gain=float(mic_gain)
        if not np.isfinite(self.mic_gain) or not .1<=self.mic_gain<=8:raise ValueError("invalid microphone gain")
        self.aec=None
        self.duplex=None
        self.aec_delay=aec_delay
        self.reference_hits=0
        self.reference_misses=0
        self.monitor=None
        self.aec_pending=deque(maxlen=128)
        self.reference_mode=None
        self.reference_note_at=0.
        self.lock=threading.Lock()
        self.input=queue.Queue(128)
        self.notes=queue.Queue(64)
        self.pending=PlaybackFIFO()
        self.level=0.
        self.playing=False
        self.source=None
        self.sink=None
        self.ledger=PlaybackLedger()
        self.audio_key=None
        self.played_bytes=0
        self.high_water=0
        self.played_valid=True
        self.in_fmt=choose_format(mic,True,mode) if capture else None
        self.out_fmt=choose_format(speaker,False,mode) if playback else None
        self.down=Resampler(self.in_fmt[0],RATE) if capture else None
        self.up=Resampler(RATE,self.out_fmt[0]) if playback else None
        self.mic=mic
        self.speaker=speaker
        self.capture_tap=None
        self.raw_down=None
        self.capture_muted=False
        if aec:
            if not (capture and playback):raise ValueError('AEC3には入出力の両方が必要です')
            import sounddevice as sd
            try:from pywebrtc_audio import EchoCanceller
            except ImportError as e:raise RuntimeError('AEC3には pip install pywebrtc-audio が必要です') from e
            errors=[]
            for rate in (48000,32000,16000):
                for ic,oc in ((1,1),(1,2),(2,1),(2,2)):
                    try:
                        sd.check_input_settings(device=mic,channels=ic,dtype='int16',samplerate=rate)
                        sd.check_output_settings(device=speaker,channels=oc,dtype='int16',samplerate=rate)
                        self.in_fmt=(rate,ic)
                        self.out_fmt=(rate,oc)
                        break
                    except Exception as e:errors.append(str(e))
                else:continue
                break
            else:raise RuntimeError('AEC3用の共通音声形式がありません: '+str(errors[-1]))
            self.down=Resampler(rate,RATE)
            self.up=Resampler(RATE,rate)
            self.aec=EchoCanceller(sample_rate=rate,num_channels=1,stream_delay_ms=0)
            if aec_monitor:self.monitor=MonitorReference(rate,aec_monitor_source,self.note)

    def note(self,msg):
        try:self.notes.put_nowait(str(msg))
        except queue.Full:pass
    def start(self):
        import sounddevice as sd
        try:
            if self.aec is not None:
                r,ic=self.in_fmt
                _,oc=self.out_fmt
                self.duplex=sd.RawStream(device=(self.mic,self.speaker),samplerate=r,channels=(ic,oc),dtype='int16',blocksize=r//100,latency="high",callback=self.duplex_callback)
                self.duplex.start()
                if self.monitor:self.monitor.start()
                return
            if self.in_fmt:
                r,c=self.in_fmt
                self.source=sd.RawInputStream(device=self.mic,samplerate=r,channels=c,dtype='int16',blocksize=0,callback=self.capture_callback)
                self.source.start()
            if self.out_fmt:
                r,c=self.out_fmt
                self.sink=sd.RawOutputStream(device=self.speaker,samplerate=r,channels=c,dtype='int16',blocksize=0,callback=self.play_callback)
                self.sink.start()
        except Exception:self.close();raise
    def _enqueue_capture(self, packet, overflow_note):
        """Bound latency for live microphone input, never for TTS output."""
        try:
            self.input.put_nowait(packet)
            return
        except queue.Full:
            pass
        try:
            self.input.get_nowait()
        except queue.Empty:
            pass
        try:
            self.input.put_nowait(packet)
        except queue.Full:
            pass
        self.note(overflow_note)

    def capture_callback(self, data, frames, t, status):
        if status:
            self.note('マイク: ' + str(status))
        packet = bytes(len(data)) if getattr(self, 'capture_muted', False) else bytes(data)
        self._enqueue_capture(packet, 'マイク入力キュー満杯: 古い音声を破棄')

    def play_callback(self,data,frames,t,status):
        if status:self.note('スピーカー: '+str(status))
        with self.lock:
            raw=self.pending.read(len(data))
            n=len(raw)
            data[:]=raw+bytes(len(data)-n)
            self.played_bytes+=n
            self.ledger.consume(n//(2*self.out_fmt[1]),True)
            self.playing=bool(n)
            self.level=float(np.sqrt(np.mean(np.frombuffer(raw,dtype='<i2').astype(np.float32)**2)))/32768 if n else 0.
    def duplex_callback(self,indata,outdata,frames,t,status):
        # Use the actual output buffer, including silence, rather than queued TTS.
        self.play_callback(outdata,frames,t,status)
        delay=max(0,min(500,round((t.outputBufferDacTime-t.inputBufferAdcTime)*1000)+self.aec_delay))
        if frames!=self.in_fmt[0]//100:
            self.note('AEC3: unexpected frame size')
            return
        stamp=time.monotonic()+max(-.5,min(0.,t.inputBufferAdcTime-getattr(t,'currentTime',t.inputBufferAdcTime)))
        packet=(bytes(len(indata)) if getattr(self,'capture_muted',False) else bytes(indata),bytes(outdata),delay,stamp)
        self._enqueue_capture(packet, 'AEC3: 古い音声を破棄')

    def _tap_raw(self, samples):
        tap=getattr(self,'capture_tap',None)
        if tap is None:return
        if self.raw_down is None:self.raw_down=Resampler(self.in_fmt[0],RATE)
        tap(apply_gain(pcm(self.raw_down.process(samples)),getattr(self,"mic_gain",1.0)))
    def read(self):
        chunks=[]
        while True:
            try:chunks.append(self.input.get_nowait())
            except queue.Empty:break
        monitor=getattr(self,'monitor',None)
        if self.aec is not None and monitor is not None:
            # Delay only microphone processing, never the PortAudio output callback.
            # The bounded input queue and this short hold permit monitor packets to arrive.
            if len(self.aec_pending)+len(chunks)>self.aec_pending.maxlen:self.note('AEC3: 同期用マイクキュー満杯：古い音声を破棄')
            self.aec_pending.extend(chunks)
            chunks=[]
            now=time.monotonic()
            while self.aec_pending and self.aec_pending[0][3]<=now-CAPTURE_HOLD:
                chunks.append(self.aec_pending.popleft())
        if not chunks:return b''
        if self.aec is not None:
            clean=[]
            raw_frames=[]
            for near,far,delay,stamp in chunks:
                n=np.frombuffer(near,dtype='<i2').reshape(-1,self.in_fmt[1]).astype(np.float32).mean(axis=1).astype(np.int16)
                if getattr(self,'capture_tap',None) is not None:raw_frames.append(n.copy())
                f=np.frombuffer(far,dtype='<i2').reshape(-1,self.out_fmt[1]).astype(np.float32).mean(axis=1).astype(np.int16)
                if monitor is not None:
                    ref=monitor.buffer.take(stamp,time.monotonic())
                    if ref is not None:self.reference_hits=getattr(self,'reference_hits',0)+1
                    else:self.reference_misses=getattr(self,'reference_misses',0)+1
                    mode='monitor' if ref is not None else 'local'
                    now=time.monotonic()
                    if mode!=self.reference_mode and (self.reference_mode is None or now-getattr(self,'reference_note_at',0.)>=2.):
                        self.note('AEC3: '+('PC再生音参照に切替' if ref is not None else 'PC再生音参照なし：従来の自アプリ参照に切替'))
                        self.reference_mode=mode
                        self.reference_note_at=now
                    if ref is not None:
                        # Monitor already contains this application's playback. Do not add far again.
                        f=np.frombuffer(ref,dtype='<i2').copy()
                        delay=max(0,min(500,self.aec_delay))
                self.aec.stream_delay_ms=delay
                clean.append(self.aec.process(n,f))
            if raw_frames:self._tap_raw(np.concatenate(raw_frames))
            return apply_gain(pcm(self.down.process(np.concatenate(clean))),getattr(self,"mic_gain",1.0))
        x=np.frombuffer(b''.join(chunks),dtype='<i2').reshape(-1,self.in_fmt[1]).astype(np.float32).mean(axis=1)
        self._tap_raw(x)
        return apply_gain(pcm(self.down.process(x)),getattr(self,"mic_gain",1.0))
    def write(self,raw,*,response_id=None,item_id=None,content_index=0):
        key=(response_id,item_id,content_index) if response_id and item_id else None
        with self.lock:
            if key!=self.audio_key:
                self.up.reset()
                self.audio_key=key
            x=self.up.process(np.frombuffer(raw,dtype='<i2'))
            data=pcm(np.repeat(x,self.out_fmt[1])*getattr(self,"speaker_gain",1.0))
            frame_bytes=self.out_fmt[1]*2
            # Never evict unplayed output to make room for newly received TTS.
            self.pending.extend(data)
            self.ledger.append(key,len(data)//frame_bytes)
            self.high_water=max(self.high_water,len(self.pending))
    def output_latency(self):
        stream=self.duplex or self.sink
        if stream is None:return 0.
        value=stream.latency
        return float(value[-1] if isinstance(value,(tuple,list)) else value)
    def diagnostics(self):
        with self.lock:
            scale=self.out_fmt[0]*self.out_fmt[1]*2 if self.out_fmt else 1
            return dict(queued_seconds=len(self.pending)/scale, dropped_seconds=0.0, played_ms=self.played_bytes*1000//scale if self.played_valid else None, peak_seconds=self.high_water/scale)
    def item_diagnostics(self):
        with self.lock:return self.ledger.snapshot(self.out_fmt[0])
    def complete_response(self, response_id):
        """Record generation completion independently of queued playback."""
        with self.lock:
            self.ledger.complete_response(response_id)

    def interrupt(self, active_response=None):
        """Atomically snapshot unplayed items and discard the pending PCM."""
        with self.lock:
            active_key=self.audio_key if self.audio_key and self.audio_key[0]==active_response else None
            events=self.ledger.truncations(self.out_fmt[0],active_key)
            self._clear_locked()
            return events
    def reset_played(self):
        with self.lock:
            self.played_valid=not bool(self.pending)
            self.played_bytes=0
    def state(self):
        with self.lock:return bool(self.pending or self.playing),self.level
    def clear(self):
        with self.lock:
            self._clear_locked()
    def _clear_locked(self):
        self.pending.clear()
        self.ledger = PlaybackLedger()
        self.playing = False
        self.level = 0.
        self.up.reset()
        self.audio_key = None
    def check(self):
        for name,s in [('マイク',self.source),('スピーカー',self.sink),('AEC3 duplex',self.duplex)]:
            if s is not None and not s.active:raise RuntimeError(name+'のストリームが停止しました')
    def close(self):
        for name in ('source','sink','duplex'):
            s=getattr(self,name)
            if s is not None:
                try:s.abort()
                except Exception as e:self.note(e)
                try:s.close()
                except Exception as e:self.note(e)
                setattr(self,name,None)
        if getattr(self,'monitor',None) is not None:
            self.monitor.close()
            self.monitor=None
        if hasattr(self,'aec_pending'):self.aec_pending.clear()
