"""Shared character-side Realtime turn handling (no Qt or audio dependency)."""
import struct
from fusionvrm.audio.lipsync import mouth_level


class RealtimeCharacter:
    def __init__(self, window):
        self.window = window
        self.active = False
        self.text = ''
        self.submitted = ''

    def start(self):
        if self.active:
            return
        self.active = True
        self.window.ctl.set_local_lipsync(True)
        self.window.autonomy.set_realtime(True)

    def stop(self):
        if not self.active:
            return
        self.active = False
        self.text = self.submitted = ''
        self.window.autonomy.set_realtime(False)
        self.window.ctl.set_local_lipsync(False)

    def boundary(self):
        if self.active:
            self.text = self.submitted = ''
            self.window.autonomy.realtime_boundary()

    def user(self, text, *, interrupt=True, source='STT', explicit_motion=True):
        if not self.active or not text.strip():
            return
        self.window.autonomy.log(f'{source} (Realtime / User): {text}')
        if interrupt:
            self.boundary()
        if explicit_motion:self.window.autonomy.user_motion.feed(text)

    def delta(self, text):
        if not self.active or not text:
            return
        self.text = (self.text + text)[-4000:]
        # Submit coherent cumulative text at sentence boundaries, rather than
        # sending individual token fragments to the motion classifier.
        if any(c in text for c in '。！？．!?\n'):
            self.flush()

    def flush(self):
        if self.active and self.text.strip() and self.text != self.submitted:
            self.submitted = self.text
            self.window.autonomy.feed_realtime_text(self.text)

    def mouth(self, level):
        if self.active:
            sample = max(0, min(32767, round(level * 32767)))
            self.window.ctl.local_mouth(mouth_level(struct.pack('<h', sample)))
