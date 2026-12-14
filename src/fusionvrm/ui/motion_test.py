"""Local motion preview panel; all renderer operations go through Controller."""
from fusionvrm.core.paths import temporary_motion_dir, RESOURCES
import threading
from fusionvrm.motion.sequence_planner import plan_sequence
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QComboBox,
    QPushButton,QDoubleSpinBox,QCheckBox,QPlainTextEdit,QFormLayout,QFileDialog,QMessageBox)

from fusionvrm.motion.stream import MotionStream

class MotionTest(QDialog):
    generation_done=Signal(object, str)
    plan_ready=Signal(object)

    def __init__(self,ctl,parent=None):
        super().__init__(parent); self.ctl=ctl; self.setWindowTitle('モーションテスト'); self.resize(610,570)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True)
        self.future=None; self.current=None; self.waiting=False
        layout=QVBoxLayout(self); self.setup_generation(layout)
        form=QFormLayout();self.speed=QDoubleSpinBox();self.speed.setRange(.1,3);self.speed.setSingleStep(.1);self.speed.setValue(1);self.speed.setSuffix(' x');self.loop=QCheckBox('ループ再生');self.auto=QCheckBox('自動動作・まばたき');self.auto.setChecked(ctl.snapshot()['auto']);form.addRow('再生速度',self.speed);form.addRow(self.loop,self.auto);layout.addLayout(form)
        row=QHBoxLayout();
        for label,fn in [('停止',self.stop),('VRMAファイル再生',self.play_file)]:
            b=QPushButton(label);b.clicked.connect(fn);row.addWidget(b)
        layout.addLayout(row)
        row=QHBoxLayout();row.addWidget(QLabel('起き上がり試験'))
        for case,label in [('A','A: 仰向け・目標なし'),('B','B: 仰向け・立位'),('C','C: うつ伏せ・立位')]:
            b=QPushButton(label);b.clicked.connect(lambda checked=False,k=case:self.play_getup_fixture(k));row.addWidget(b)
        layout.addLayout(row);row=QHBoxLayout();self.expression=QComboBox();self.strength=QDoubleSpinBox();self.strength.setRange(0,1);self.strength.setSingleStep(.1);self.strength.setValue(.8);b=QPushButton('表情適用');b.clicked.connect(self.test_expression);row.addWidget(self.expression);row.addWidget(self.strength);row.addWidget(b);b=QPushButton("表情リセット");b.clicked.connect(self.reset_expression);row.addWidget(b);layout.addLayout(row)
        self.status=QLabel('');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.auto.toggled.connect(lambda v:self.ctl.submit('auto',value=v));self.speed.valueChanged.connect(lambda v:self.ctl.submit('speed',value=v));self.timer=QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.poll);self.refresh();self.timer.start()
    def setup_generation(self,layout):
        c=self.ctl.text_motion.settings(); row=QHBoxLayout(); row.addWidget(QLabel('Text-to-VRMA'));layout.addLayout(row)
        self.preview_dir=temporary_motion_dir(prefix='vrm-body-preview-');self.last_result=None;self.preview_allowed=True
        self.prompt=QPlainTextEdit();self.prompt.setPlaceholderText('例：笑顔で右手を振って挨拶する');self.prompt.setMaximumHeight(75);layout.addWidget(self.prompt)
        row=QHBoxLayout();row.addWidget(QLabel('生成エンジン: '+c['engine']));self.duration=QDoubleSpinBox();self.duration.setRange(1,10);self.duration.setSingleStep(.5);self.duration.setValue(float(c.get('duration',3)));self.duration.setSuffix(' 秒');self.duration_label=QLabel('動作時間');row.addWidget(self.duration_label);row.addWidget(self.duration);layout.addLayout(row)
        row=QHBoxLayout();self.generate_button=QPushButton('生成して再生');self.generate_button.clicked.connect(self.generate);row.addWidget(self.generate_button);self.replay_button=QPushButton('生成結果を再再生');self.replay_button.clicked.connect(self.replay);row.addWidget(self.replay_button);self.save_button=QPushButton('保存…');self.save_button.clicked.connect(self.save_result);row.addWidget(self.save_button);layout.addLayout(row)
        self.sequence=QCheckBox('連続モーション（自然言語／ARDY）');self.sequence.setEnabled(c['engine']=='ardy');self.sequence.toggled.connect(self.sequence_toggled);layout.addWidget(self.sequence)
        self.gen_status=QLabel('生成待ち');self.gen_status.setWordWrap(True);layout.addWidget(self.gen_status)
        self.plan_label=QLabel('');self.plan_label.setTextFormat(Qt.TextFormat.PlainText);self.plan_label.setWordWrap(True);layout.addWidget(self.plan_label)
        self.gen_busy=False;self.plan_ready.connect(self.show_plan);self.generation_done.connect(self.generated);self.update_generation()
    def sequence_toggled(self,on):
        self.duration_label.setText('未指定時の秒数の目安' if on else '動作時間')
        self.prompt.setPlaceholderText('例：3秒歩いて，右手を2秒振り，最後にお辞儀する' if on else '例：笑顔で右手を振って挨拶する')
        self.update_generation()
    def update_generation(self):
        enabled=not self.gen_busy
        for widget in (self.prompt,self.generate_button):widget.setEnabled(enabled)
        self.sequence.setEnabled(enabled and self.ctl.text_motion.settings()['engine']=='ardy')
        self.duration.setEnabled(enabled and self.ctl.text_motion.settings()['engine']=='ardy')
        self.replay_button.setEnabled(not self.gen_busy and self.last_result is not None)
        self.save_button.setEnabled(not self.gen_busy and self.last_result is not None)
    def generate(self):
        prompt=self.prompt.toPlainText().strip()
        if not prompt or self.gen_busy:return
        duration=self.duration.value() if self.ctl.text_motion.settings()['engine']=='ardy' else None
        sequence=self.sequence.isChecked()
        cfg=dict(getattr(getattr(self.ctl,'autonomous',None),'cfg',{}).get('llm',{}))
        save=False;directory=self.preview_dir.name
        self.ctl.text_motion.begin_priority()
        self.gen_busy=True;self.preview_allowed=True;self.update_generation();self.plan_label.clear();self.gen_status.setText('動作を解析中…' if sequence else '生成中…')
        def work():
            try:
                options={}
                if sequence:
                    segments=plan_sequence(prompt,cfg,duration or 3)
                    self.plan_ready.emit(segments)
                    options={'segments':segments,'continuous':True}
                if self.ctl.text_motion.settings().get('stream'):
                    def check():
                        if not self.preview_allowed:raise RuntimeError('Preview stopped')
                    options['playback']=MotionStream(self.ctl.submit,check)
                self.generation_done.emit(self.ctl.text_motion.generate(prompt,None if sequence else duration,save=save,preview_dir=directory,**options),'')
            except Exception as e:self.generation_done.emit(None,str(e))
        threading.Thread(target=work,daemon=True).start()
    @Slot(object)
    def show_plan(self,segments):
        self.plan_label.setText('解析結果: '+' → '.join(f"{s['text']} ({s['duration']:g} 秒)" for s in segments))
        self.gen_status.setText('連続モーション生成中…')
    @Slot(object,str)
    def generated(self,result,error):
        self.gen_busy=False
        if error:self.ctl.text_motion.end_priority();self.gen_status.setText('生成失敗: '+error);self.update_generation();return
        previous=self.last_result;self.last_result=result
        if previous and not previous['saved']:
            Path(previous['path']).unlink(missing_ok=True)
        if result['saved']:self.refresh()
        duration=result.get('duration');length=f'{duration:g} 秒（要求値）' if duration is not None else 'サーバ既定'
        self.gen_status.setText(f"生成時間: {result['elapsed']:.2f} 秒 / 動作時間: {length} / {'保存済み' if result['saved'] else '一時プレビュー'}\n表情: {', '.join(result['expressions']) or 'なし'}")
        if result.get('pose_conditioned'):self.gen_status.setText(self.gen_status.text()+'\n開始姿勢: 現在のボーン姿勢をAPIに送信')
        self.update_generation()
        try:
            if result.get('streamed'):
                self.gen_status.setText(self.gen_status.text()+f"\nストリーム再生開始まで {result['first_chunk_ms']} ms")
            elif self.isVisible() and self.preview_allowed:self.replay()
        finally:self.ctl.text_motion.end_priority()
    def replay(self):
        if not self.last_result or self.gen_busy:return
        self.waiting=False
        p=Path(self.last_result['path']);self.current=self.last_result['name']
        if not p.is_file():self.status.setText('生成ファイルがありません');return
        self.future=self.ctl.submit('motion',url=p.as_uri(),name=self.current,loop=self.loop.isChecked(),fade=.25,speed=self.speed.value())
        self.status.setText('生成モーションを読み込み中…')
    def save_result(self):
        if not self.last_result:return
        import shutil
        name,_=QFileDialog.getSaveFileName(self,'VRMAを保存','motion.vrma','VRMA (*.vrma)')
        if not name:return
        try:
            target=Path(name)
            if target.suffix.lower()!='.vrma':
                target=target.with_suffix('.vrma')
                if target.exists() and QMessageBox.question(self,'上書き確認',str(target)+' を上書きしますか？')!=QMessageBox.StandardButton.Yes:return
            shutil.copyfile(self.last_result['path'],target)
            self.gen_status.setText('保存完了: '+target.name)
        except OSError as e:QMessageBox.warning(self,'保存失敗',str(e))
    def refresh(self):
        self.update_expressions()
    def update_expressions(self):
        names=self.ctl.snapshot()['expressions'];old=self.expression.currentText()
        if names!=[self.expression.itemText(i) for i in range(self.expression.count())]:
            self.expression.clear();self.expression.addItems(names);self.expression.setCurrentIndex(max(0,self.expression.findText(old)))
    def play_getup_fixture(self,case):
        if case not in ('A','B','C'):return
        self.start({'name':'getup-test/'+case,'path':RESOURCES/'getup_tests'/(case+'.vrma')},False)
    def play_file(self):
        name,_=QFileDialog.getOpenFileName(self,'VRMAファイルを選択','','VRMA (*.vrma)')
        if name:self.start({'name':Path(name).name,'path':name},self.loop.isChecked())
    def start(self,m,loop=False):
        self.preview_allowed=False
        p=Path(m['path']).resolve();self.current=m['name'];self.waiting=False
        if not p.is_file():self.status.setText('ファイルがありません');return
        self.future=self.ctl.submit('motion',url=p.as_uri(),name=self.current,loop=loop,fade=.25,speed=self.speed.value());self.status.setText('読み込み中: '+self.current)
    def stop(self):
        self.preview_allowed=False
        self.future=None;self.waiting=False;self.ctl.submit('stop',fade=.25);self.status.setText('停止')
    def poll(self):
        self.update_expressions()
        if self.future and self.future.done():
            result=self.future.result();self.future=None
            if not result.get('ok'):self.status.setText('再生失敗: '+str(result.get('error','中断')));self.waiting=False;return
            self.waiting=True;self.status.setText('再生中: '+self.current)
        if self.waiting and self.ctl.snapshot()['motion']!=self.current:
            self.waiting=False
            if self.ctl.snapshot()['motion'] is not None:self.status.setText('別の動作に切り替わりました');return
            self.status.setText('再生終了')
    def test_expression(self):
        if self.expression.currentText():self.ctl.submit('expression',name=self.expression.currentText(),value=self.strength.value())
    def reset_expression(self):
        self.ctl.submit("reset_expression");self.status.setText("手動表情をリセット（自動まばたき・口パクは継続）")
    def closeEvent(self,e):
        self.stop();super().closeEvent(e)
