"""Qt local audio playback and lip-sync test (no external server required)."""
import math
import time
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QBuffer, QByteArray, QIODevice
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices, QAudio
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QPushButton, QFileDialog, QDoubleSpinBox, QSlider, QProgressBar, QComboBox, QCheckBox)
from fusionvrm.audio.lipsync import read_wav, frame_level


class LipSyncTest(QDialog):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle('リップシンクテスト')
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(480, 330)
        self.pcm = b''; self.rate = 24000; self.channels = 1; self.sink = None; self.buffer = None
        self.mode = None; self.started = 0.0
        layout = QVBoxLayout(self)
        self.file_label = QLabel('WAV未選択'); self.file_label.setWordWrap(True)
        row = QHBoxLayout(); row.addWidget(self.file_label, 1)
        b = QPushButton('WAVを選択'); b.clicked.connect(self.choose); row.addWidget(b); layout.addLayout(row)
        form = QFormLayout(); self.device = QComboBox(); self.device.addItem('システム既定', None)
        for dev in QMediaDevices.audioOutputs(): self.device.addItem(dev.description(), dev)
        form.addRow('出力先', self.device)
        self.gain = QDoubleSpinBox(); self.gain.setRange(0.5, 30); self.gain.setValue(7); self.gain.setSingleStep(.5); form.addRow('口パク感度', self.gain)
        self.volume = QSlider(Qt.Orientation.Horizontal); self.volume.setRange(0,100); self.volume.setValue(70); self.volume.valueChanged.connect(self.set_volume); form.addRow('再生音量', self.volume)
        self.mute = QCheckBox('無音で口パクのみ確認'); self.mute.toggled.connect(self.set_volume); form.addRow(self.mute)
        self.manual = QSlider(Qt.Orientation.Horizontal); self.manual.setRange(0,100); self.manual.valueChanged.connect(self.manual_changed); form.addRow('手動開閉（aa）', self.manual)
        self.level = QProgressBar(); self.level.setRange(0,100); form.addRow('口の開き（指令値）', self.level)
        self.progress = QProgressBar(); self.progress.setRange(0,1000); self.progress.setFormat('%p%'); form.addRow('再生進捗', self.progress); layout.addLayout(form)
        row = QHBoxLayout()
        for label, fn in [('再生', self.play), ('自動開閉テスト', self.pulse), ('停止', self.stop)]:
            b = QPushButton(label); b.clicked.connect(fn); row.addWidget(b)
        layout.addLayout(row); self.status = QLabel('WAV再生，手動スライダー，自動開閉を選べます．'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.timer = QTimer(self); self.timer.setInterval(20); self.timer.timeout.connect(self.tick)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, '音声ファイル', '', 'WAV (*.wav *.WAV)')
        if not path: return
        self.stop()
        try: pcm, rate, channels = read_wav(path)
        except Exception as e: self.status.setText('読み込み失敗: '+str(e)); return
        self.pcm, self.rate, self.channels = pcm, rate, channels
        self.file_label.setText(f'{Path(path).name} / {rate} Hz / {channels} ch / {len(pcm)/(rate*channels*2):.2f} 秒')
        self.status.setText('再生できます．')

    def set_volume(self, *_):
        if self.sink: self.sink.setVolume(0.0 if self.mute.isChecked() else self.volume.value()/100)

    def acquire(self):
        state = self.ctl.snapshot()
        if not state.get('ready') or not state.get('model') or 'aa' not in state.get('expressions', []):
            self.status.setText('aa表情に対応するVRMモデルを読み込んでください．'); return False
        self.ctl.set_local_lipsync(True); self.timer.start(); return True

    def output(self, value):
        self.level.setValue(round(value*100)); self.ctl.local_mouth(value)

    def play(self):
        self.stop()
        if not self.pcm: self.status.setText('WAVを選択してください．'); return
        if not self.acquire(): return
        try:
            fmt = QAudioFormat(); fmt.setSampleRate(self.rate); fmt.setChannelCount(self.channels); fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            dev = self.device.currentData() or QMediaDevices.defaultAudioOutput()
            if dev.isNull() or not dev.isFormatSupported(fmt):
                raise ValueError('出力機器がこの音声形式に対応していません．48 kHz PCM16 WAV等に変換してください．')
            self.buffer = QBuffer(self); self.buffer.setData(QByteArray(self.pcm)); self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            self.sink = QAudioSink(dev, fmt, self); self.set_volume(); self.mode = 'wav'; self.sink.start(self.buffer)
            if self.sink.error() != QAudio.Error.NoError: raise RuntimeError(str(self.sink.error()))
            self.status.setText('再生中…')
        except Exception as e: self.stop(); self.status.setText('再生失敗: '+str(e))

    def manual_changed(self, value):
        if self.mode != 'manual':
            self.stop()
            if not self.acquire(): return
            self.mode = 'manual'
            self.manual.blockSignals(True); self.manual.setValue(value); self.manual.blockSignals(False)
        self.output(value/100)
        self.status.setText('手動開閉テスト中')

    def pulse(self):
        self.stop()
        if not self.acquire(): return
        self.mode = 'pulse'; self.started = time.monotonic(); self.status.setText('自動開閉テスト中（5秒）')

    def tick(self):
        if self.mode == 'manual': self.output(self.manual.value()/100)
        elif self.mode == 'pulse':
            elapsed = time.monotonic()-self.started
            if elapsed >= 5: self.stop(); self.status.setText('テスト終了'); return
            self.output((1-math.cos(elapsed*2*math.pi*1.5))/2); self.progress.setValue(int(elapsed/5*1000))
        elif self.mode == 'wav' and self.sink:
            if self.sink.error() != QAudio.Error.NoError:
                error = str(self.sink.error()); self.stop(); self.status.setText('音声出力エラー: '+error); return
            if self.sink.state() == QAudio.State.IdleState:
                self.stop(); self.progress.setValue(1000); self.status.setText('再生終了'); return
            elapsed = self.sink.processedUSecs()
            self.output(frame_level(self.pcm, self.rate, self.channels, elapsed, self.gain.value()))
            self.progress.setValue(min(1000, int(elapsed/1000*self.rate*self.channels*2/len(self.pcm))))

    def stop(self):
        active = self.mode is not None or self.timer.isActive()
        self.timer.stop(); self.mode = None
        if self.sink: self.sink.stop(); self.sink.deleteLater(); self.sink = None
        if self.buffer: self.buffer.close(); self.buffer.deleteLater(); self.buffer = None
        if active: self.ctl.set_local_lipsync(False)
        self.manual.blockSignals(True); self.manual.setValue(0); self.manual.blockSignals(False)
        self.level.setValue(0); self.progress.setValue(0); self.status.setText('停止')

    def closeEvent(self, event):
        self.stop(); super().closeEvent(event)
