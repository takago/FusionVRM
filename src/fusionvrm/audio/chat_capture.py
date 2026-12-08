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
        self.thread = threading.Thread(target=self.run, name='realtime-capture', daemon=True)

    def start(self):
        self.thread.start()

    def run(self):
        pending = bytearray()
        try:
            while not self.stop_event.is_set():
                self.audio.check()
                raw = self.audio.read()
                if self.isolation is not None:
                    raw = self.isolation.process(raw)
                if not self.ready.is_set():
                    pending.clear()
                else:
                    if self.mute_playback and self.audio.state()[0]:
                        raw = bytes(len(raw))
                    pending.extend(raw)
                    while len(pending) >= 1536 and not self.stop_event.is_set():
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
