"""Local PortAudio diagnostics using the same streams as realtime chat."""
import time
import queue
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QPushButton,QProgressBar,QComboBox,QPlainTextEdit
from fusionvrm.audio.realtime_audio import AudioIO,device_info,choose_format,pcm

class AudioDeviceTest(QDialog):
    def __init__(self,parent,mic,speaker):
        super().__init__(parent);self.setWindowTitle('音声デバイステスト（sounddevice）');self.resize(620,440)
        self.mic=mic;self.speaker=speaker;self.audio=None
        layout=QVBoxLayout(self);self.mode=QComboBox()
        for label,value in [('自動選択（通常の会話と同じ）','auto'),('Realtime形式（24kHz / 1ch）','realtime'),('デバイス既定周波数','native')]:self.mode.addItem(label,value)
        layout.addWidget(self.mode)
        for label,dev,capture in [('マイク',mic,True),('スピーカー',speaker,False)]:
            try:
                info=device_info(dev,capture);s=f"{label}：{info['name']} / 既定 {info['default_samplerate']:.0f} Hz"
                try:s+=f' / 自動選択 {choose_format(dev,capture)}'
                except Exception as e:s+=' / '+str(e)
            except Exception as e:s=f'{label}：{e}'
            w=QLabel(s);w.setWordWrap(True);layout.addWidget(w)
        self.level=QProgressBar();self.level.setFormat('マイク入力ピーク %p%');layout.addWidget(self.level)
        self.mic_button=QPushButton('マイクテスト（10秒）');self.speaker_button=QPushButton('スピーカーテスト（440Hz・2秒）');self.stop_button=QPushButton('停止')
        for w in (self.mic_button,self.speaker_button,self.stop_button):layout.addWidget(w)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);layout.addWidget(self.log)
        self.timer=QTimer(self);self.timer.setInterval(20);self.timer.timeout.connect(self.tick)
        self.mic_button.clicked.connect(lambda:self.start_test(True));self.speaker_button.clicked.connect(lambda:self.start_test(False));self.stop_button.clicked.connect(self.stop_test);self.finished.connect(lambda _:self.stop_test());self.stop_button.setEnabled(False)
    def start_test(self,capture):
        self.stop_test();self.capture=capture;self.received=0;self.peak=0
        try:
            self.audio=AudioIO(self.mic,self.speaker,capture=capture,playback=not capture,mode=self.mode.currentData())
            self.log.appendPlainText(f'開始：{self.audio.in_fmt or self.audio.out_fmt} / PCM16')
            if not capture:
                t=np.arange(48000)/24000;self.audio.write(pcm(3900*np.sin(2*np.pi*440*t)*np.minimum(1,np.minimum(t,2-t)*40)))
            self.audio.start();self.deadline=time.monotonic()+(10 if capture else 8)
            self.mic_button.setEnabled(False);self.speaker_button.setEnabled(False);self.mode.setEnabled(False);self.stop_button.setEnabled(True);self.timer.start()
        except Exception as e:self.log.appendPlainText('エラー：'+str(e));self.stop_test()
    def tick(self):
        try:
            self.audio.check()
            while True:
                try:self.log.appendPlainText(self.audio.notes.get_nowait())
                except queue.Empty:break
            if self.capture:
                raw=self.audio.read();self.received+=len(raw)
                if raw:
                    peak=float(np.max(np.abs(np.frombuffer(raw,dtype='<i2').astype(np.float32))))/32768;self.peak=max(self.peak,peak);self.level.setValue(round(peak*100))
                if time.monotonic()>=self.deadline:
                    self.log.appendPlainText(f'終了：変換後 {self.received} bytes / 最大ピーク {self.peak:.1%}');self.stop_test()
            elif not self.audio.state()[0]:
                self.log.appendPlainText('再生データ送出完了．音が聞こえたか確認してください．');self.stop_test()
            elif time.monotonic()>=self.deadline:raise RuntimeError('再生タイムアウト')
        except Exception as e:self.log.appendPlainText('エラー：'+str(e));self.stop_test()
    def stop_test(self):
        self.timer.stop()
        if self.audio:
            try:self.audio.close()
            except Exception as e:self.log.appendPlainText('停止エラー：'+str(e))
            self.audio=None
        self.level.setValue(0);self.mic_button.setEnabled(True);self.speaker_button.setEnabled(True);self.mode.setEnabled(True);self.stop_button.setEnabled(False)
