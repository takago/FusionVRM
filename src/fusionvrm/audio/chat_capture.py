"""Session-owned capture pump. No Qt objects are accessed by this worker."""
import threading
import time


class ChatCapture:
    def __init__(self, audio, isolation, transport, mute_playback=False):
        self.audio, self.isolation, self.transport = audio, isolation, transport
        self.mute_playback = mute_playback
        self.ready = threading.Event()
        self.stop_event = threading.Event()
        self.error = None
        self.mute_lock=threading.Lock()
        self.mute_generation=0
        self.muted=threading.Event()
        self.thread = threading.Thread(target=self.run, name='realtime-capture', daemon=True)

    def set_muted(self, muted):
        with self.mute_lock:
            if muted:self.muted.set()
            self.audio.capture_muted=muted
            self.mute_generation+=1
            self.transport.set_mic_muted(muted)
            if not muted:self.muted.clear()


    def start(self):
        self.thread.start()

    def run(self):
        pending = bytearray()
        generation=self.mute_generation
        resume_at=0
        try:
            while not self.stop_event.is_set():
                self.audio.check()
                raw = self.audio.read()
                if generation!=self.mute_generation:
                    generation=self.mute_generation;pending.clear();resume_at=time.monotonic()+.5
                    if self.isolation is not None:self.isolation.discard_pending()
                if self.muted.is_set() or time.monotonic()<resume_at:
                    # Keep DSP timing alive with silence, never pass muted speech into VoxLock.
                    if self.isolation is not None:self.isolation.process(bytes(len(raw)))
                    pending.clear();self.stop_event.wait(.01);continue
                if self.isolation is not None:
                    raw = self.isolation.process(raw)
                if generation!=self.mute_generation or self.muted.is_set() or not self.ready.is_set():
                    pending.clear()
                else:
                    if self.mute_playback and self.audio.state()[0]:
                        raw = bytes(len(raw))
                    pending.extend(raw)
                    while len(pending) >= 1536 and not self.stop_event.is_set() and generation==self.mute_generation and not self.muted.is_set():
                        with self.mute_lock:
                            if generation!=self.mute_generation or self.muted.is_set():
                                pending.clear();break
                            self.transport.audio(bytes(pending[:1536]))
                        del pending[:1536]
                self.stop_event.wait(.01)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            self.transport.stop()

    def close(self):
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(timeout=2)
        return not self.thread.is_alive()
