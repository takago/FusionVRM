"""Desktop-accessible settings for the same stroll policy as the stage bar."""
from PySide6.QtWidgets import (QDialog, QFormLayout, QCheckBox, QDoubleSpinBox,
                               QSpinBox, QDialogButtonBox, QLabel)
from fusionvrm.character.stroll_preferences import stroll_options


class StrollSettings(QDialog):
    def __init__(self, parent, raw):
        super().__init__(parent)
        self.setWindowTitle('自由散歩設定')
        opts = stroll_options(raw)
        form = QFormLayout(self)
        note = QLabel('待機中に自動で散歩します．会話・手動操作・モーション再生を優先します．')
        note.setWordWrap(True)
        form.addRow(note)
        self.fields = {}
        for key, label in [('stroll', '自由散歩'), ('strollLook', '休憩中に周囲を見回す'),
                           ('strollRemarks', '休憩中に頭上にひとこと表示')]:
            box = QCheckBox(); box.setChecked(opts[key]); self.fields[key] = box
            form.addRow(label, box)
        for key, label, low, high, step, suffix in [
            ('strollSpeed', '歩行速度', .3, 1.2, .1, ' m/s'),
            ('strollRadius', '散歩範囲（半径）', .5, 8, .5, ' m'),
            ('strollRestMin', '最短休憩時間', 1, 60, 1, ' 秒'),
            ('strollRestMax', '最長休憩時間', 1, 60, 1, ' 秒')]:
            box = QDoubleSpinBox() if step < 1 else QSpinBox()
            if step < 1: box.setDecimals(1)
            box.setRange(low, high); box.setSingleStep(step); box.setSuffix(suffix)
            box.setValue(opts[key] if step < 1 else round(opts[key]))
            self.fields[key] = box; form.addRow(label, box)
        self.fields['strollRestMin'].valueChanged.connect(lambda v: self.fields['strollRestMax'].setMinimum(v))
        self.fields['strollRestMax'].setMinimum(self.fields['strollRestMin'].value())
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); form.addRow(buttons)

    def options(self):
        return stroll_options({key: field.isChecked() if isinstance(field, QCheckBox) else field.value()
                               for key, field in self.fields.items()})
