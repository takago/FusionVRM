"""Local stage sound. Kept out of the Realtime speech and lip-sync queues."""
from fusionvrm.core.paths import RESOURCES


class FootstepSound:
    def __init__(self, parent):
        self.parent = parent
        self.effect = None
        self.failed = False

    def play(self, volume):
        if self.failed or not 0 < volume <= 100:
            return
        try:
            if self.effect is None:
                from PySide6.QtCore import QUrl
                from PySide6.QtMultimedia import QSoundEffect
                self.effect = QSoundEffect(self.parent)
                self.effect.setSource(QUrl.fromLocalFile(str(RESOURCES / 'assets' / 'footstep.wav')))
            self.effect.setVolume(volume / 100)
            self.effect.play()
        except Exception as exc:
            self.failed = True
            print('Stage footstep sound: ' + type(exc).__name__, flush=True)

    def stop(self):
        if self.effect is not None:
            self.effect.stop()
