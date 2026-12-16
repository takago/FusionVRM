"""Studio sink for the same 24 kHz PCM capture pump used by Realtime chat."""
import queue
import threading
import numpy as np
from fusionvrm.audio.capture_session import CaptureSession
from fusionvrm.audio.chat_capture import ChatCapture
from fusionvrm.audio.realtime_audio import pcm
from fusionvrm.motion.direct_control import VoiceSegmenter, voice_wav, Cancelled

# Same fixed 32 ms conversion as the existing local input diagnostic.
_POS = np.arange(512) * 1.5
_INDEX = _POS.astype(int)
_FRAC = _POS - _INDEX


def vad_frame(raw):
    if len(raw) != 1536:
        raise ValueError('Expected 32 ms of 24 kHz PCM16')
    x = np.frombuffer(raw, dtype='<i2').astype(np.float32)
    return pcm(x[_INDEX]*(1-_FRAC) + x[_INDEX+1]*_FRAC)


class VoiceSink:
    """Only this sink receives Studio PCM; never a Realtime transport."""
    def __init__(self):
        self.frames = queue.Queue(32)  # about one second, fail rather than splice speech
        self.stopped = threading.Event()
        self.error = None

    def audio(self, raw):
        if self.stopped.is_set():
            return
        try:
            self.frames.put_nowait(raw)
        except queue.Full:
            self.error = '音声処理が間に合いませんでした．再開してください．'
            self.stopped.set()

    def stop(self):
        self.stopped.set()

    def set_mic_muted(self, muted):
        pass  # local sink: no server-side mute command

    def clear(self):
        while True:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                return


class StudioCapture(ChatCapture):
    def __init__(self, session, sink, cfg):
        self.session = session
        super().__init__(session.audio, session.isolation, sink,
                         not cfg['aec'] and cfg['mute_playback'])

    def run(self):
        try:
            super().run()
        finally:
            try:
                self.session.close()
            except Exception as exc:
                self.error = self.error or str(exc)
            finally:
                self.transport.stop()


class DirectVoiceInput:
    """Keep DSP and VoxLock alive across turns; mute during backend inference."""
    def __init__(self, mic, speaker, cfg, vad, stop_event):
        self.mic, self.speaker, self.cfg = mic, speaker, dict(cfg)
        self.vad, self.stop_event = vad, stop_event
        self.sink = VoiceSink()
        self.worker = None
        self.paused = False

    def __enter__(self):
        if self.stop_event.is_set():
            raise Cancelled('停止しました．')
        session = CaptureSession(self.mic, self.speaker, self.cfg, playback=False)
        try:
            if self.stop_event.is_set():
                raise Cancelled('停止しました．')
            self.worker = StudioCapture(session, self.sink, self.cfg)
            self.worker.ready.set()
            self.worker.start()
            if self.stop_event.is_set():
                self.request_stop()
            return self
        except BaseException:
            if self.worker is not None and self.worker.thread.ident is not None:
                self.worker.close()  # worker owns session cleanup
            else:
                session.close()
            raise

    def request_stop(self):
        # May be called on the Qt thread even while HTTP inference is running.
        self.stop_event.set()
        self.sink.stop()
        if self.worker is not None:
            self.worker.stop_event.set()

    def __exit__(self, *exc):
        self.request_stop()
        if self.worker is not None:
            self.worker.close()

    def check(self, check):
        check()
        if self.stop_event.is_set():
            raise Cancelled('停止しました．')
        if self.sink.stopped.is_set():
            raise RuntimeError(self.sink.error or self.worker.error or '音声入力が停止しました．')

    def listen(self, check, status):
        self.check(check)
        resuming = self.paused
        if resuming:
            status('音声入力再開中…')
            self.sink.clear()
            self.worker.set_muted(False)
            self.paused = False
        cfg = self.cfg
        segment = VoiceSegmenter(threshold=float(cfg['threshold']),
                                 start_ms=int(cfg['speech_start_ms']),
                                 silence_ms=int(cfg['silence_duration_ms']),
                                 prefix_ms=int(cfg['prefix_padding_ms']))
        self.vad.reset()
        if not resuming:
            status('発話待機中 — 動作を話しかけてください．')
        while True:
            self.check(check)
            try:
                raw = self.sink.frames.get(timeout=.05)
            except queue.Empty:
                continue
            if resuming:
                status('発話待機中 — 動作を話しかけてください．')
                resuming = False
            frame = vad_frame(raw)
            was_active = segment.active
            speech = segment.feed(frame, self.vad(frame))
            if speech is not None:
                self.check(check)
                self.worker.set_muted(True)
                self.paused = True
                self.sink.clear()
                return voice_wav(speech)
            if segment.active and not was_active:
                status('発話中 — 話し終えると自動生成します．')
