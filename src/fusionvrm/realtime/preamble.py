"""Nonblocking GUI-side playback barrier for local tool batches."""
import time

class PlaybackGate:
    def __init__(self):
        self.clear()
    def clear(self):
        self.event=None;self.drained_at=None
    def arm(self,event):
        self.event=event;self.drained_at=None
    def tick(self,audio,now=None):
        if self.event is None:return
        now=time.monotonic() if now is None else now
        if audio is not None and audio.state()[0]:
            self.drained_at=None;return
        if self.drained_at is None:self.drained_at=now
        if now-self.drained_at >= (max(0.,audio.output_latency()) if audio is not None else 0.):
            self.event.set();self.clear()
