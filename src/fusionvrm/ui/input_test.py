"""Local input diagnostic dialog; no network session is created."""
import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QTimer
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import (QDialog,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QCheckBox,QPushButton,QProgressBar,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QFileDialog,QMessageBox,QTabWidget,QSlider)
from fusionvrm.audio.input_test import InputTest,save_wav,MAX_SECONDS
from fusionvrm.audio.realtime_audio import AudioIO,RATE

LABELS={'mic':'マイク入力','aec':'AEC3処理後','vox':'VoxLock処理後','vad':'VAD抽出音声','gateway':'Gateway送信音声'}

class Waveforms(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.result=None;self.zoom=1;self.offset=0;self.setMinimumHeight(240)
    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),self.palette().base());p.setPen(self.palette().text().color())
        if not self.result:p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'録音後に波形を表示');return
        data=self.result['audio'];keys=[k for k in ('mic','aec','vox','gateway') if k in data];total=max(1,*[len(data[k])//2 for k in keys]);n=max(1,total//self.zoom);offset=min(max(0,total-n),round(self.offset/1000*(total-n)));w=max(1,self.width()-115);left=105;h=(self.height()-23)/(len(keys)+1)
        for j,k in enumerate(keys):
            y=(j+.5)*h;p.setPen(self.palette().text().color());p.drawText(3,int(y),LABELS[k]);p.setPen(QColor('#85919c'));p.drawLine(left,int(y),left+w,int(y))
            x=np.frombuffer(data[k],dtype='<i2').astype(np.float32)/32768
            p.setPen(QPen(QColor(['#64748b','#3b82f6','#0d9488','#8b5cf6'][j]),1))
            for i in range(w):
                a=offset+i*n//w;b=min(len(x),max(a+1,offset+(i+1)*n//w))
                if a>=b:break
                z=x[a:b];p.drawLine(left+i,int(y-z.max()*h*.43),left+i,int(y-z.min()*h*.43))
        y=len(keys)*h;p.setPen(self.palette().text().color());p.drawText(3,int(y+h*.5),'VAD区間')
        for a,b in self.result['ranges']:
            a=max(a,offset);b=min(b,offset+n)
            if b>a:p.fillRect(QRectF(left+(a-offset)/n*w,y+4,(b-a)/n*w,h-8),QColor('#16a34a'))
        for i in range(5):
            p.setPen(self.palette().text().color());p.drawText(int(left+i*w/4)-8,self.height()-3,f'{(offset+n*i/4)/RATE:.2f}s')

class AudioInputTest(QDialog):
    updated=Signal(object);completed=Signal(object)
    def __init__(self,parent,mic,speaker,cfg,realtime=None):
        super().__init__(parent);self.mic=mic;self.speaker=speaker;self.cfg=dict(cfg);self.worker=None;self.result=None;self.original=None;self.player=None
        self.setWindowTitle('音声入力調整・診断');self.resize(940,800)
        outer=QVBoxLayout(self);self.tabs=QTabWidget();outer.addWidget(self.tabs);manual=QWidget();self.tabs.addTab(manual,'手動テスト・波形');layout=QVBoxLayout(manual);layout.addWidget(QLabel('手動テストはローカルSilero．Gateway試験の波形もここに表示します．'))
        row=QHBoxLayout();layout.addLayout(row);self.aec=QCheckBox('AEC3');self.aec.setChecked(cfg['aec']);self.vox=QCheckBox('VoxLock');self.vox.setChecked(cfg['voxlock']);self.vad=QCheckBox('ローカルVAD');self.vad.setChecked(True)
        for x in (self.aec,self.vox,self.vad):row.addWidget(x)
        form=QFormLayout();layout.addLayout(form);self.fields={}
        for k,label,lo,hi in [('threshold','VAD閾値',.01,.99),('speech_start_ms','発話開始 ms',32,1000),('prefix_padding_ms','発話前保持 ms',0,1200),('silence_duration_ms','発話終了 ms',100,3000)]:
            x=QDoubleSpinBox() if k=='threshold' else QSpinBox();x.setRange(lo,hi);x.setValue(cfg[k]);self.fields[k]=x;form.addRow(label,x)
        self.meters={}
        for k in ('mic','aec','vox'):
            x=QProgressBar();x.setRange(0,100);x.setFormat(LABELS[k]+' %p%');layout.addWidget(x);self.meters[k]=x
        self.status=QLabel('待機中');self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();layout.addLayout(row);self.record=QPushButton(f'録音開始（最大{MAX_SECONDS}秒）');self.stop_button=QPushButton('停止');self.replay=QPushButton('同じ録音で再テスト');self.stop_play=QPushButton('試聴停止')
        for x in (self.record,self.stop_button,self.replay,self.stop_play):row.addWidget(x)
        self.record.clicked.connect(lambda:self.start(False));self.replay.clicked.connect(lambda:self.start(True));self.stop_button.clicked.connect(self.stop);self.stop_play.clicked.connect(self.close_player)
        self.wave=Waveforms();layout.addWidget(self.wave)
        row=QHBoxLayout();layout.addLayout(row);row.addWidget(QLabel('拡大倍率'));zoom=QSpinBox();zoom.setRange(1,20);row.addWidget(zoom);row.addWidget(QLabel('表示位置'));offset=QSlider(Qt.Orientation.Horizontal);offset.setRange(0,1000);row.addWidget(offset,1)
        def view():self.wave.zoom=zoom.value();self.wave.offset=offset.value();self.wave.update()
        zoom.valueChanged.connect(view);offset.valueChanged.connect(view)
        self.actions=[]
        for k in LABELS:
            row=QHBoxLayout();layout.addLayout(row);row.addWidget(QLabel(LABELS[k]),1)
            play=QPushButton('試聴');save=QPushButton('WAV保存');row.addWidget(play);row.addWidget(save);self.actions.append((k,play,save));play.clicked.connect(lambda checked=False,k=k:self.play(k));save.clicked.connect(lambda checked=False,k=k:self.save(k))
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(150);self.log.setMaximumHeight(125);layout.addWidget(self.log)
        self.updated.connect(self.on_update);self.completed.connect(self.on_done);self.play_timer=QTimer(self);self.play_timer.setInterval(50);self.play_timer.timeout.connect(self.play_tick);self.calibration=None;self.refresh()
        if realtime is not None:
            from fusionvrm.ui.calibration import Calibration
            self.calibration=Calibration(self,self.tabs,realtime);self.tabs.setCurrentIndex(1);self.finished.connect(lambda _:self.calibration.clear_pending_enrollment())
    def refresh(self):
        busy=self.worker is not None;playing=self.player is not None
        if self.calibration is not None:
            if not self.calibration.wizard_active and not self.calibration.worker:
                for i in range(1,self.tabs.count()):self.tabs.setTabEnabled(i,not busy and not playing)
        for x in (self.record,self.aec,self.vox,self.vad,*self.fields.values()):x.setEnabled(not busy and not playing)
        self.stop_button.setEnabled(busy);self.replay.setEnabled(not busy and not playing and bool(self.original));self.stop_play.setEnabled(playing)
        for k,p,s in self.actions:
            available=not busy and not playing and bool(self.result and self.result['audio'].get(k));p.setEnabled(available);s.setEnabled(available)
    def start(self,replay):
        if self.worker or self.player or (replay and not self.original):return
        cfg={**self.cfg,**{k:w.value() for k,w in self.fields.items()},'aec':self.aec.isChecked(),'voxlock':self.vox.isChecked(),'local_vad':self.vad.isChecked()}
        if replay and cfg['aec'] and not self.original['aec']:
            QMessageBox.information(self,'音声入力テスト','AEC3をONにした状態で録音してください．再テストでは記録済みAEC3音声を使用します．');return
        self.log.clear();self.status.setText('モデル初期化中…');self.result=None;self.wave.result=None;self.wave.update()
        self.worker=InputTest(self.mic,self.speaker,cfg,self.updated.emit,self.completed.emit,replay=self.original['audio'] if replay else None);self.refresh();self.worker.start()
    def stop(self):
        if self.worker:self.worker.stop();self.status.setText('停止処理中…');self.stop_button.setEnabled(False)
    def on_update(self,d):
        if not self.worker:return
        for k,w in self.meters.items():w.setValue(round(d['levels'][k]*100))
        prob=d['prob'];vad='OFF' if prob is None else f'{prob:.3f} / '+('発話中' if d['active'] else '無音')
        self.status.setText(f"音声 {d['seconds']:.1f}秒 / VAD {vad} / VoxLock入力キュー {d['queue']}件")
    def on_done(self,r):
        self.worker=None;self.result=r
        if not r['replay'] and not r['error'] and r['audio']['mic']:self.original=r
        self.wave.result=r;self.wave.update();m=r['metrics'];self.status.setText('エラー：'+r['error'] if r['error'] else '完了（音声はメモリ内のみ）')
        self.log.appendPlainText(f"FusionVRM本体CPU使用率（概算） {m['cpu_percent']:.1f}%")
        if 'vox_backend' in m:self.log.appendPlainText('VoxLock推論：'+m['vox_backend']+(f" / GPU PID {m['vox_gpu_pid']}" if m['vox_gpu_pid'] else ''))
        if 'vox_cpu_seconds' in m:self.log.appendPlainText(f"VoxLock IPCワーカーCPU使用率（概算・CUDA子プロセス除く） {100*m['vox_cpu_seconds']/max(.001,m['elapsed']):.1f}%")
        if 'vox_calls' in m:self.log.appendPlainText(f"VoxLock: {m['vox_calls']}回 / 平均 {m['vox_mean_ms']:.2f}ms / 最大 {m['vox_max_ms']:.2f}ms（40ms入力単位）")
        if 'vox_queue_ms' in m:self.log.appendPlainText(f"VoxLock: 最大待機 {m['vox_queue_ms']:.1f}ms / 最大処理往復（IPC含む） {m['vox_ipc_ms']:.1f}ms / 入力破棄 {m['vox_input_drop']:.2f}秒 / 出力破棄 {m['vox_output_drop']:.2f}秒")
        for a,b in r['ranges']:self.log.appendPlainText(f'VAD区間 {a/RATE:.3f}–{b/RATE:.3f}秒')
        for note in r['notes']:self.log.appendPlainText(note)
        self.refresh()
    def play(self,k):
        if self.worker or self.player:return
        try:
            self.player=AudioIO(speaker=self.speaker,capture=False,speaker_gain=self.cfg.get('speaker_gain',1.));self.player.write(self.result['audio'][k]);self.player.start();self.play_timer.start();self.refresh()
        except Exception as e:self.close_player();QMessageBox.warning(self,'試聴',str(e))
    def play_tick(self):
        try:
            self.player.check()
            if not self.player.state()[0]:self.close_player()
        except Exception as e:self.close_player();self.log.appendPlainText(str(e))
    def close_player(self):
        self.play_timer.stop()
        if self.player:self.player.close();self.player=None
        self.refresh()
    def save(self,k):
        path,_=QFileDialog.getSaveFileName(self,'WAV保存',k+'.wav','WAV (*.wav)')
        if path:
            try:save_wav(path,self.result['audio'][k])
            except Exception as e:QMessageBox.warning(self,'WAV保存',str(e))
    def reject(self):
        if self.calibration and (self.calibration.worker or self.calibration.wizard_active):self.calibration.cancel();return
        if self.worker:self.stop();return
        self.close_player();super().reject()
    def closeEvent(self,event):
        if self.calibration and (self.calibration.worker or self.calibration.wizard_active):self.calibration.cancel();event.ignore();return
        if self.worker:self.stop();event.ignore();return
        self.close_player();super().closeEvent(event)
