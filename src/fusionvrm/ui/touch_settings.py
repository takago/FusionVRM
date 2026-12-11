from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QPlainTextEdit,QLabel,QDialogButtonBox,QScrollArea,QWidget,QComboBox,QDoubleSpinBox,QCheckBox
from fusionvrm.character.touch_reactions import REGIONS,phrases,touch_settings

class TouchSettings(QDialog):
    def __init__(self,owner,profile):
        super().__init__(owner);self.setWindowTitle('マウス接触反応（音声）設定 — '+profile.get('name',''));self.resize(520,680)
        layout=QVBoxLayout(self);settings=touch_settings(profile);options=QFormLayout();layout.addLayout(options)
        self.mode=QComboBox()
        for label,value in [('登録済みセリフ','fixed'),('AIによるリアルタイム生成','ai'),('混合（固定／AIをランダム選択）','mixed')]:self.mode.addItem(label,value)
        self.mode.setCurrentIndex(self.mode.findData(settings['mode']));options.addRow('セリフ生成方式',self.mode)
        self.dwell=QDoubleSpinBox();self.dwell.setRange(.1,2.);self.dwell.setSingleStep(.1);self.dwell.setDecimals(1);self.dwell.setSuffix(' 秒');self.dwell.setValue(settings['dwell']);options.addRow('接触判定時間',self.dwell)
        self.interval=QDoubleSpinBox();self.interval.setRange(0.,30.);self.interval.setSingleStep(.5);self.interval.setDecimals(1);self.interval.setSuffix(' 秒');self.interval.setValue(settings['interval']);options.addRow('最小発話間隔',self.interval)
        self.context=QCheckBox('直前の会話内容をAI反応に反映');self.context.setChecked(settings['context']);layout.addWidget(self.context)
        self.mode.currentIndexChanged.connect(lambda *_:self.context.setEnabled(self.mode.currentData()!='fixed'));self.context.setEnabled(self.mode.currentData()!='fixed')
        hint=QLabel('1行につき1つのセリフ．AI生成では参考例になります．空欄の部位はどの方式でも反応しません．接続中のRealtime音声で発話します．');hint.setWordWrap(True);layout.addWidget(hint)
        scroll=QScrollArea();scroll.setWidgetResizable(True);layout.addWidget(scroll);body=QWidget();form=QFormLayout(body);scroll.setWidget(body);self.fields={}
        for region,(label,_,_) in REGIONS.items():
            edit=QPlainTextEdit('\n'.join(phrases(profile,region)));edit.setFixedHeight(62);form.addRow(label,edit);self.fields[region]=edit
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
    def reactions(self):
        return {region:[s.strip()[:120] for s in edit.toPlainText().splitlines() if s.strip()][:20] for region,edit in self.fields.items()}

    def options(self):
        return {'mode':self.mode.currentData(),'dwell':self.dwell.value(),'interval':self.interval.value(),'context':self.context.isChecked()}
