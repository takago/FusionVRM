from PySide6.QtWidgets import QDialog, QVBoxLayout, QFormLayout, QDoubleSpinBox, QLabel, QDialogButtonBox
from fusionvrm.character.touch_physics import physics_settings


class TouchPhysicsSettings(QDialog):
    def __init__(self, owner, config):
        super().__init__(owner)
        self.setWindowTitle('マウス接触反応（揺れ）設定')
        self.resize(420, 230)
        layout = QVBoxLayout(self)
        hint = QLabel('実験的な物理演算機能です．上半身に触れるか，その上でマウスを動かすと短い一定外力を加えます．静止すると元の姿勢へ戻ります．マウス速度には依存しません．歩行・VRMA再生中は無効です．柔軟性は数値が大きいほど柔らかくなります．')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        form = QFormLayout()
        layout.addLayout(form)
        self.fields = {}
        values = physics_settings(config)
        for name, label, lo, hi, step, decimals, suffix in [
            ('force', '外力', 5., 150., 5., 0, ' N'),
            ('softness', '柔軟性（log10）', -5., -1.5, .1, 1, ''),
            ('damping', '減衰', .01, .15, .005, 3, ''),
        ]:
            field = QDoubleSpinBox(); field.setDecimals(decimals); field.setRange(lo, hi)
            field.setSingleStep(step); field.setSuffix(suffix); field.setValue(values[name])
            form.addRow(label, field); self.fields[name] = field
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.RestoreDefaults)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(self.defaults)
        layout.addWidget(buttons)
    def defaults(self):
        defaults = physics_settings({})
        for name, field in self.fields.items(): field.setValue(defaults[name])
    def options(self):
        return {name: field.value() for name, field in self.fields.items()}
