"""Bounded, timestamped PulseAudio/PipeWire render reference for AEC3.

Only the selected sink monitor is captured. It is never sent to the API.
The worker uses a dedicated parec process, not the lip-sync/VAD monitor.
"""
from collections import deque
import os
import select
import subprocess
import threading
import time

FRAME_SECONDS = .01
MONITOR_LATENCY = .020
CAPTURE_HOLD = .120
MATCH_TOLERANCE = .030
STALE_SECONDS = .350


class ReferenceBuffer:
    def __init__(self):
        self.frames = deque(maxlen=100)
        self.lock = threading.Lock()
        self.last_received = None

    def push(self, stamp, pcm, received):
        with self.lock:
            self.frames.append((stamp, pcm))
            self.last_received = received

    def clear(self):
        with self.lock:
            self.frames.clear()
            self.last_received = None

    def take(self, stamp, now):
        """Consume at most one reference per capture block; never replay stale data."""
        with self.lock:
            if self.last_received is None or now-self.last_received > STALE_SECONDS:
                return None
            while self.frames and self.frames[0][0] < stamp-MATCH_TOLERANCE:
                self.frames.popleft()
            if not self.frames:
                return None
            # Select the closest frame, retaining all later frames for later capture.
            while len(self.frames)>1 and abs(self.frames[1][0]-stamp) < abs(self.frames[0][0]-stamp):
                self.frames.popleft()
            if abs(self.frames[0][0]-stamp)>MATCH_TOLERANCE:
                return None
            return self.frames.popleft()[1]


class MonitorReference:
    def __init__(self, rate, source, note):
        self.rate=rate; self.source=source; self.note=note
        self.buffer=ReferenceBuffer(); self.stop_event=threading.Event()
        self.thread=None

    def start(self):
        self.thread=threading.Thread(target=self._run,name='AEC-monitor',daemon=True)
        self.thread.start()

    def close(self):
        self.stop_event.set()
        if self.thread:self.thread.join(8)
        self.buffer.clear()

    def _run(self):
        while not self.stop_event.is_set():
            self._capture_once()
            if self.stop_event.wait(2):break

    def _capture_once(self):
        from fusionvrm.audio.audio_monitor import resolve_source
        proc=None
        try:
            source=resolve_source(self.source)
            if self.stop_event.is_set():return
            proc=subprocess.Popen(['parec','--raw','--device='+source,'--format=s16le',
                '--rate='+str(self.rate),'--channels=1','--latency-msec=20','--process-time-msec=10'],
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
            self.note('AEC3: PC再生音参照 '+source)
            size=self.rate//100*2; pending=bytearray(); last_stamp=None
            while not self.stop_event.is_set():
                if not select.select([proc.stdout],[],[],.1)[0]:
                    if proc.poll() is not None:raise RuntimeError('parec exited')
                    continue
                chunk=os.read(proc.stdout.fileno(),size*32)
                if not chunk:raise RuntimeError('parec EOF')
                pending.extend(chunk); count=len(pending)//size
                if not count:continue
                now=time.monotonic()
                # Estimate capture timestamps from arrival and requested Pulse latency.
                # Preserve 10ms spacing for bursts; re-anchor on a discontinuity.
                first=now-MONITOR_LATENCY-count*FRAME_SECONDS
                if last_stamp is not None and abs(first-(last_stamp+FRAME_SECONDS))<.050:
                    first=last_stamp+FRAME_SECONDS
                for i in range(count):
                    stamp=first+i*FRAME_SECONDS
                    self.buffer.push(stamp,bytes(pending[i*size:(i+1)*size]),now)
                    last_stamp=stamp
                del pending[:count*size]
        except Exception as exc:
            if not self.stop_event.is_set():self.note('AEC3: PC再生音参照を取得できません: '+str(exc))
        finally:
            self.buffer.clear()
            if proc:
                proc.terminate()
                try:proc.wait(timeout=1)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
                proc.stdout.close()
