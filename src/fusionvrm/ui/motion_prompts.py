"""Shared playback text for the monitor and the renderer. No pose sampling."""
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from fusionvrm.motion.prompt_label import PromptLabel, japanese_text, translate_prompt


class MotionPrompts(QObject):
    translated = Signal(str, str)

    def __init__(self, ctl, parent):
        super().__init__(parent)
        self.ctl = ctl
        self.translated.connect(self.remember_translation, Qt.QueuedConnection)
        self.translations = {}
        self.translating = None
        self.last = (None, '')
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.refresh)

    def set_enabled(self, enabled):
        if enabled:
            self.timer.start()
            self.refresh()
        else:
            self.timer.stop()
            self.publish(None, '')

    def publish(self, ident, text):
        if self.last != (ident, text):
            self.last = (ident, text)
            self.ctl.dispatch.emit(dict(op='foot_prompt', motion_id=ident, text=text))

    def current(self, state, allow_translation=True):
        ident = state.get('motion_id')
        info = self.ctl.playing_prompt(ident) if ident else None
        if not info:
            info = self.ctl.continuous_motion.playback_info(state.get('motion'))
        return self.display_text(info, allow_translation)

    def refresh(self):
        state = self.ctl.snapshot()
        ident = state.get('motion_id')
        if not ident or not state.get('ready') or not state.get('model') or getattr(self.parent(),'camera_mode',None)=='fps':
            self.publish(None, '')
            return
        display, original = self.current(state)
        # The monitor retains the original for inspection. Never put a
        # translation placeholder or untranslated English under the avatar.
        if display == '日本語に翻訳中…' or not japanese_text(display):
            display = ''
        self.publish(ident if display else None, display)

    def remember_translation(self, original, ja):
        self.translating = None
        if len(self.translations) >= 64:
            self.translations.pop(next(iter(self.translations)))
        # An unavailable backend must not trigger a new request every 100 ms.
        self.translations[original] = (ja, time.monotonic())

    def display_text(self, info, allow_translation=True):
        if isinstance(info, PromptLabel):
            return info.japanese, info.original
        if not info or not isinstance(info, str):
            return '', ''
        if japanese_text(info):
            return info, info
        cached = self.translations.get(info)
        if cached and (cached[0] or time.monotonic()-cached[1] < 30):
            return cached[0] or info, info
        cfg = getattr(self.parent(), 'auto_cfg', None)
        llm = cfg.get('llm', {}) if isinstance(cfg, dict) else {}
        if not llm.get('enabled') or not llm.get('model','').strip():
            return info, info
        if self.translating is None and allow_translation:
            self.translating = info
            settings = dict(llm)
            def translate():
                try:
                    text = translate_prompt(info, settings)
                except Exception:
                    text = ''
                # Only cache the result. The next poll selects the active clip.
                try:
                    self.translated.emit(info, text)
                except RuntimeError:
                    pass  # Window already destroyed.
            threading.Thread(target=translate, daemon=True).start()
        return ('日本語に翻訳中…' if self.translating == info else info), info
