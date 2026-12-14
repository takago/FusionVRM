"""Non-modal project information dialog shared by both application menus."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from fusionvrm import __version__
from fusionvrm.core.paths import RESOURCES


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('FusionVRMについて')
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setMinimumWidth(410)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        icon_path = str(RESOURCES / 'assets/fusionvrm.png')
        self.setWindowIcon(QIcon(icon_path))
        icon = QLabel()
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setPixmap(QPixmap(icon_path).scaled(80, 80, Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(icon)
        title = QLabel(f'<h2>FusionVRM</h2>Version {__version__}<br>Local-first Embodied AI Desktop Companion')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        info = QLabel('<b>TAKAGO_LAB</b><br>Kanazawa Institute of Technology<br>'
                      'Copyright © 2026 Daisuke TAKAGO<br>License: MIT')
        info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(info)
        links = QLabel('<b>GitHub</b><br><a href="https://github.com/takago/FusionVRM">'
                       'https://github.com/takago/FusionVRM</a><br><br>'
                       '<b>関連プロジェクト</b><br><a href="https://github.com/takago/OpenAI-Compat-Gateway">'
                       'OpenAI-Compat-Gateway</a><br>'
                       '<a href="https://github.com/takago/chronoIris365">'
                       'ChronoIris365</a><br>'
                       '<a href="https://github.com/takago/VRM-Motion-API">VRM-Motion-API</a><br>'
                       '<a href="https://github.com/takago/text-to-vrma">'
                       'Text-to-VRMA（姿勢制約対応Fork）</a><br>'
                       '<a href="https://github.com/Kirakun0328/text-to-vrma">'
                       'Text-to-VRMA（オリジナル）</a><br><br>'
                       '<a href="https://github.com/takago/FusionVRM/blob/main/LICENSE">ライセンス</a> / '
                       '<a href="https://github.com/takago/FusionVRM/blob/main/THIRD_PARTY_NOTICES.md">第三者ライセンス・謝辞</a>')
        links.setTextFormat(Qt.TextFormat.RichText)
        links.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        links.setOpenExternalLinks(True)
        links.setWordWrap(True)
        layout.addWidget(links)
        thanks = QLabel('VRM，Three.js，Qt，Text-to-VRMA，ARDY，three-procedural-locomotion，xpbd-body，VoxLock，Silero VAD，WebRTCなどの開発者の皆様に感謝します．')
        thanks.setWordWrap(True)
        layout.addWidget(thanks)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
