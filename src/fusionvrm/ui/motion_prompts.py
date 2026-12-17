"""Shared playback text for the monitor and the renderer. No pose sampling."""
from PySide6.QtCore import QObject, QTimer
from fusionvrm.motion.prompt_label import PromptLabel


class MotionPrompts(QObject):
    def __init__(self, ctl, parent):
        super().__init__(parent)
        self.ctl = ctl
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
        # Display the supplied user-language prompt as-is. The Engine owns translation.
        self.publish(ident if display else None, display)

    def display_text(self, info, allow_translation=True):
        if isinstance(info, PromptLabel):
            return info.japanese, info.original
        if isinstance(info, str):
            return info, info
        return '', ''
