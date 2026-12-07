from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QComboBox,QCheckBox,QDoubleSpinBox,QSpinBox,QPushButton,QLabel,QProgressBar)
import threading
from fusionvrm.audio.audio_monitor import sources, download_model

class MonitorDialog(QDialog):
    downloaded=Signal(str)
    def __init__(self, window):
        super().__init__(window); self.window=window; self.setWindowTitle('音声連動設定'); self.resize(490,300)
        layout=QVBoxLayout(self); form=QFormLayout(); layout.addLayout(form)
        cfg=window.audio_cfg
        self.mode=QComboBox()
        for label,key in [('PC再生音声','monitor'),('外部WebSocket','websocket'),('無効','off')]: self.mode.addItem(label,key)
        self.mode.setCurrentIndex(self.mode.findData(cfg['mode'])); form.addRow('入力方式',self.mode)
        self.source=QComboBox(); form.addRow('監視対象',self.source); self.refresh(cfg['source'])
        refresh=QPushButton('デバイス一覧を更新'); refresh.clicked.connect(lambda:self.refresh(self.source.currentData())); layout.addWidget(refresh)
        self.vad=QCheckBox('Silero VAD（CPU / ONNX）'); self.vad.setChecked(cfg['vad']); form.addRow(self.vad)
        self.threshold=QDoubleSpinBox(); self.threshold.setRange(.1,.95); self.threshold.setSingleStep(.05); self.threshold.setValue(cfg['threshold']); form.addRow('VAD閾値',self.threshold)
        self.gain=QDoubleSpinBox(); self.gain.setRange(.5,30); self.gain.setValue(cfg['gain']); form.addRow('口パク感度',self.gain)
        self.hold=QSpinBox(); self.hold.setRange(0,500); self.hold.setValue(cfg['hold_ms']); form.addRow('発話保持 (ms)',self.hold)
        self.level=QProgressBar(); self.prob=QProgressBar(); form.addRow('口パク指令',self.level); form.addRow('発話確率（VAD OFF時100%）',self.prob)
        self.status=QLabel(window.monitor_status); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.fetch=QPushButton('Silero VADモデルを取得'); self.fetch.clicked.connect(self.download); layout.addWidget(self.fetch)
        b=QPushButton('適用・保存'); b.clicked.connect(self.apply); layout.addWidget(b)
        self.downloaded.connect(self.on_downloaded)
    def refresh(self,selected):
        self.source.clear(); self.source.addItem('デフォルト出力（自動追従）','default')
        try:
            for s in sources(): self.source.addItem(s,s)
        except Exception: pass
        if selected and self.source.findData(selected)<0: self.source.addItem(selected,selected)
        self.source.setCurrentIndex(max(0,self.source.findData(selected)))
    def apply(self):
        try: self.window.apply_audio(dict(mode=self.mode.currentData(),source=self.source.currentData(),vad=self.vad.isChecked(),threshold=self.threshold.value(),gain=self.gain.value(),hold_ms=self.hold.value()))
        except Exception as e: self.status.setText(str(e))
    def download(self):
        self.fetch.setEnabled(False)
        def work():
            try: download_model(); msg='モデル取得成功．適用を押してください．'
            except Exception as e: msg='取得失敗: '+str(e)
            self.downloaded.emit(msg)
        threading.Thread(target=work,daemon=True).start()
    def on_downloaded(self,msg): self.fetch.setEnabled(True); self.status.setText(msg)
