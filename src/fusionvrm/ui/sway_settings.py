"""Shared camera sway settings for desktop and stage."""
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel
from fusionvrm.character.sway_preferences import sway_options


class SwaySettings(QDialog):
    def __init__(self, parent, raw):
        super().__init__(parent)
        self.setWindowTitle('カメラの自動ヨー揺らぎ')
        opts = sway_options(raw)
        form = QFormLayout(self)
        self.enabled = QCheckBox('待機中にカメラを左右にゆっくり旋回する')
        self.enabled.setChecked(opts['enabled'])
        self.stage = QCheckBox('スタジオモードでも有効にする')
        self.stage.setChecked(opts['stage'])
        form.addRow(self.enabled)
        form.addRow(self.stage)
        self.degrees = QDoubleSpinBox()
        self.period = QDoubleSpinBox()
        for field, key, label, low, high, suffix in (
                (self.degrees, 'degrees', '最大角度（左右それぞれ）', .1, 20., ' °'),
                (self.period, 'period', '基本周期', 2., 60., ' 秒')):
            field.setDecimals(1)
            field.setRange(low, high)
            field.setSingleStep(.5)
            field.setSuffix(suffix)
            field.setValue(opts[key])
            form.addRow(label, field)
        for field in (self.stage, self.degrees, self.period):
            field.setEnabled(self.enabled.isChecked())
            self.enabled.toggled.connect(field.setEnabled)
        note = QLabel('追従の設定にかかわらず，自由散歩の休憩中も動作します．'
                      '歩行，モーション再生，カメラ操作中は揺らぎを抑えます．')
        note.setWordWrap(True)
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def options(self):
        return dict(enabled=self.enabled.isChecked(), stage=self.stage.isChecked(),
                    degrees=self.degrees.value(), period=self.period.value())
