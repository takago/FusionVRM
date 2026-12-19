"""Local motion preview panel; all renderer operations go through Controller."""
from fusionvrm.core.paths import temporary_motion_dir, RESOURCES
import threading
from fusionvrm.motion.sequence_planner import plan_sequence
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,
    QPushButton,QDoubleSpinBox,QCheckBox,QPlainTextEdit,QFormLayout,QFileDialog,QMessageBox,QWidget,QRadioButton,QButtonGroup)

from fusionvrm.motion.stream import MotionStream

class MotionTest(QDialog):
    generation_done=Signal(object, str)
    plan_ready=Signal(object)
    description_ready=Signal(str)

    def __init__(self,ctl,parent=None):
        super().__init__(parent); self.ctl=ctl; self.setWindowTitle('モーションテスト'); self.resize(610,570)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True)
        self.future=None; self.current=None; self.waiting=False; self.repeat_token=None
        layout=QVBoxLayout(self); self.setup_generation(layout)
        form=QFormLayout();self.speed=QDoubleSpinBox();self.speed.setRange(.1,3);self.speed.setSingleStep(.1);self.speed.setValue(1);self.speed.setSuffix(' x');self.loop=QCheckBox('同じVRMAをループ再生');self.auto=QCheckBox('自動動作・まばたき');self.auto.setChecked(ctl.snapshot()['auto']);form.addRow('再生速度',self.speed);form.addRow(self.loop,self.auto);layout.addLayout(form)
        row=QHBoxLayout();
        for label,fn in [('VRMAファイル再生',self.play_file)]:
            b=QPushButton(label);b.clicked.connect(fn);row.addWidget(b)
        layout.addLayout(row)
        row=QHBoxLayout();row.addWidget(QLabel('起き上がり試験'))
        for case,label in [('A','A: 仰向け・目標なし'),('B','B: 仰向け・立位'),('C','C: うつ伏せ・立位')]:
            b=QPushButton(label);b.clicked.connect(lambda checked=False,k=case:self.play_getup_fixture(k));row.addWidget(b)
        layout.addLayout(row);row=QHBoxLayout();self.expression=QComboBox();self.strength=QDoubleSpinBox();self.strength.setRange(0,1);self.strength.setSingleStep(.1);self.strength.setValue(.8);b=QPushButton('表情適用');b.clicked.connect(self.test_expression);row.addWidget(self.expression);row.addWidget(self.strength);row.addWidget(b);b=QPushButton("表情リセット");b.clicked.connect(self.reset_expression);row.addWidget(b);layout.addLayout(row)
        self.status=QLabel('');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.auto.toggled.connect(lambda v:self.ctl.submit('auto',value=v));self.speed.valueChanged.connect(lambda v:self.ctl.submit('speed',value=v));self.timer=QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.poll);self.refresh();self.update_generation()
    def setup_generation(self,layout):
        c=self.ctl.text_motion.settings()
        layout.addWidget(QLabel('VRM-Motion-API'))
        self.preview_dir=temporary_motion_dir(prefix='vrm-body-preview-');self.last_result=None;self.preview_allowed=True
        self.mode_group=QButtonGroup(self); self.modes={}
        for i,(mode,label) in enumerate((('single','単発生成 — 1つの動作'),('sequence','シーケンス生成 — 複数の動作を1本にまとめる（ARDY）'),('repeat','継続生成 — 新しい動作を繰り返し生成（ARDY）'))):
            button=QRadioButton(label);self.mode_group.addButton(button,i);self.modes[mode]=button;layout.addWidget(button)
        self.modes['single'].setChecked(True)
        self.prompt=QPlainTextEdit();self.prompt.setMaximumHeight(85);layout.addWidget(self.prompt)
        self.duration_row=QWidget();row=QHBoxLayout(self.duration_row);row.setContentsMargins(0,0,0,0)
        self.duration=QDoubleSpinBox();self.duration.setRange(1,10);self.duration.setSingleStep(.5);self.duration.setValue(float(c.get('duration',3)));self.duration.setSuffix(' 秒');self.duration_label=QLabel('モーションの長さ');row.addWidget(self.duration_label);row.addWidget(self.duration);row.addStretch();layout.addWidget(self.duration_row)
        self.chunk_row=QWidget();row=QHBoxLayout(self.chunk_row);row.setContentsMargins(0,0,0,0)
        self.chunk_duration=QDoubleSpinBox();self.chunk_duration.setRange(1,10);self.chunk_duration.setDecimals(3);self.chunk_duration.setSingleStep(.5);self.chunk_duration.setValue(float(self.ctl.continuous_motion.cfg.get('continuous_chunk_duration',8)));self.chunk_duration.setSuffix(' 秒');self.chunk_duration.setToolTip('一度に生成するモーションの長さの目安です．このテストだけに適用します．');row.addWidget(QLabel('1回あたりの生成区間'));row.addWidget(self.chunk_duration);row.addStretch();layout.addWidget(self.chunk_row)
        self.repeat_row=QWidget();row=QHBoxLayout(self.repeat_row);row.setContentsMargins(0,0,0,0)
        self.repeat_duration=QDoubleSpinBox();self.repeat_duration.setRange(0,3600);self.repeat_duration.setDecimals(0);self.repeat_duration.setValue(30);self.repeat_duration.setSpecialValueText('停止まで');self.repeat_duration.setSuffix(' 秒');row.addWidget(QLabel('合計再生時間'));row.addWidget(self.repeat_duration);row.addStretch();layout.addWidget(self.repeat_row)
        self.mode_help=QLabel();self.mode_help.setWordWrap(True);layout.addWidget(self.mode_help)
        row=QHBoxLayout();self.generate_button=QPushButton('生成して再生');self.generate_button.clicked.connect(self.generate);row.addWidget(self.generate_button,1);self.stop_button=QPushButton('停止');self.stop_button.clicked.connect(self.stop);row.addWidget(self.stop_button);layout.addLayout(row)
        row=QHBoxLayout();self.replay_button=QPushButton('前回のVRMAを再生');self.replay_button.clicked.connect(self.replay);row.addWidget(self.replay_button);self.save_button=QPushButton('前回のVRMAを保存…');self.save_button.clicked.connect(self.save_result);row.addWidget(self.save_button);layout.addLayout(row)
        self.describe_button = QPushButton('前回のVRMAを解析（M2T）')
        self.describe_button.clicked.connect(self.describe_previous)
        layout.addWidget(self.describe_button)
        self.caption = QPlainTextEdit()
        self.caption.setReadOnly(True)
        self.caption.setMaximumHeight(80)
        self.caption.hide()
        layout.addWidget(self.caption)
        self.describing = False
        self.description_ready.connect(self.show_description)
        self.gen_status=QLabel('生成待ち');self.gen_status.setWordWrap(True);layout.addWidget(self.gen_status)
        self.plan_label=QLabel('');self.plan_label.setTextFormat(Qt.TextFormat.PlainText);self.plan_label.setWordWrap(True);layout.addWidget(self.plan_label)
        self.gen_busy=False;self.plan_ready.connect(self.show_plan);self.generation_done.connect(self.generated)
        self.mode_group.idToggled.connect(lambda _id,checked:self.update_generation() if checked else None)
        self.update_generation()
    def describe_previous(self):
        if not self.last_result or self.describing or self.gen_busy:
            return
        path = self.last_result['path']
        self.describing = True
        self.update_generation()
        self.caption.setPlainText('解析中…')
        self.caption.show()
        def work():
            try:
                text = self.ctl.text_motion.describe(path)
            except Exception as exc:
                text = '解析失敗: ' + str(exc)
            self.description_ready.emit(text)
        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def show_description(self, text):
        self.describing = False
        self.caption.setPlainText(text)
        self.update_generation()

    def generation_mode(self):
        return next((mode for mode,button in self.modes.items() if button.isChecked()),'single')
    def update_generation(self):
        enabled=not self.gen_busy and not self.repeat_token and not self.describing
        repeat_available=self.ctl.continuous_motion.enabled()
        mode=self.generation_mode()
        for key,button in self.modes.items():button.setEnabled(enabled and (key!='repeat' or repeat_available))
        self.describe_button.setVisible(mode != 'repeat')
        self.describe_button.setEnabled(enabled and self.last_result is not None)
        self.caption.setVisible(mode != 'repeat' and bool(self.caption.toPlainText()))
        self.prompt.setEnabled(enabled)
        self.generate_button.setEnabled(enabled and (mode!='repeat' or repeat_available))
        self.duration_row.setVisible(mode!='repeat');self.duration.setEnabled(enabled)
        self.chunk_row.setVisible(mode=='repeat');self.chunk_duration.setEnabled(enabled)
        self.repeat_row.setVisible(mode=='repeat');self.repeat_duration.setEnabled(enabled)
        self.duration_label.setText('各動作の既定の長さ' if mode=='sequence' else 'モーションの長さ')
        self.prompt.setPlaceholderText({'single':'例：笑顔で右手を振って挨拶する','sequence':'例：3秒歩いて，右手を2秒振り，最後にお辞儀する','repeat':'例：楽しそうにダンスする'}[mode])
        self.mode_help.setText({'single':'1回の生成で1つのVRMAを作ります．長さはモーションの再生時間の要求値です．','sequence':'動作指示を区間に分け，1本のVRMAを作ります．時間指定がない各動作には上の長さを使います．','repeat':'再生中に次のVRMAを生成します．区間時間はこのテスト専用です．合計再生時間は要求値の合計で，0秒は停止まで継続します．生成待ち時間は含みません．'}[mode])
        self.replay_button.setVisible(mode!='repeat');self.save_button.setVisible(mode!='repeat')
        self.replay_button.setEnabled(enabled and self.last_result is not None)
        self.save_button.setEnabled(enabled and self.last_result is not None)
        if hasattr(self,'loop'):
            self.loop.setVisible(mode!='repeat');self.loop.setEnabled(enabled and mode!='repeat');self.loop.setToolTip('生成完了後に同じVRMAを繰り返し再生します．ストリーミング再生は使用しません．')
            self.speed.setEnabled(mode!='repeat')
    def start_repeat(self):
        prompt=self.prompt.toPlainText().strip()
        if not prompt or self.gen_busy:return
        try:
            self.repeat_token=self.ctl.continuous_motion.start(prompt,self.repeat_duration.value() or None,chunk_duration=self.chunk_duration.value())
            self.future=None;self.waiting=False;self.plan_label.clear();self.gen_status.setText('継続生成を開始しました．停止ボタンで終了できます．');self.update_generation()
        except ValueError as exc:self.gen_status.setText(str(exc))
    def generate(self):
        prompt=self.prompt.toPlainText().strip()
        if not prompt or self.gen_busy:return
        if self.generation_mode()=='repeat':self.start_repeat();return
        self.ctl.continuous_motion.cancel(stop=True);self.repeat_token=None
        duration=self.duration.value()
        sequence=self.generation_mode()=='sequence'
        cfg=dict(getattr(getattr(self.ctl,'autonomous',None),'cfg',{}).get('llm',{}))
        save=False;directory=self.preview_dir.name;loop_requested=self.loop.isChecked()
        self.ctl.text_motion.begin_priority()
        self.gen_busy=True;self.preview_allowed=True;self.update_generation();self.plan_label.clear();self.gen_status.setText('動作を解析中…' if sequence else '生成中…')
        def work():
            try:
                options={}
                if sequence:
                    segments=plan_sequence(prompt,cfg,duration or 3)
                    self.plan_ready.emit(segments)
                    options={'segments':segments,'continuous':True}
                if self.ctl.text_motion.settings().get('stream') and not loop_requested:
                    def check():
                        if not self.preview_allowed:raise RuntimeError('Preview stopped')
                    options['playback']=MotionStream(self.ctl.submit,check,motion_prompt=prompt)
                self.generation_done.emit(self.ctl.text_motion.generate(prompt,None if sequence else duration,save=save,preview_dir=directory,**options),'')
            except Exception as e:self.generation_done.emit(None,str(e))
        threading.Thread(target=work,daemon=True).start()
    @Slot(object)
    def show_plan(self,segments):
        self.plan_label.setText('解析結果: '+' → '.join(f"{s['text']} ({s['duration']:g} 秒)" for s in segments))
        self.gen_status.setText('シーケンス生成中…')
    @Slot(object,str)
    def generated(self,result,error):
        self.gen_busy=False
        if error:self.ctl.text_motion.end_priority();self.gen_status.setText('生成失敗: '+error);self.update_generation();return
        self.caption.clear()
        previous=self.last_result;self.last_result=result
        if previous and not previous['saved']:
            Path(previous['path']).unlink(missing_ok=True)
        if result['saved']:self.refresh()
        duration=result.get('duration');length=f'{duration:g} 秒（要求値）' if duration is not None else 'サーバ既定'
        self.gen_status.setText(f"生成処理時間: {result['elapsed']:.2f} 秒 / モーションの長さ: {length} / {'保存済み' if result['saved'] else '一時プレビュー'}\n表情: {', '.join(result['expressions']) or 'なし'}")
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
        self.future=self.ctl.submit('motion',motion_prompt=self.last_result.get('prompt'),url=p.as_uri(),name=self.current,loop=self.loop.isChecked() and self.generation_mode()!='repeat',fade=.25,speed=self.speed.value())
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
    def update_expressions(self, state=None):
        if state is None:state=self.ctl.snapshot()
        names=state['expressions'];old=self.expression.currentText()
        if names!=[self.expression.itemText(i) for i in range(self.expression.count())]:
            self.expression.clear();self.expression.addItems(names);self.expression.setCurrentIndex(max(0,self.expression.findText(old)))
    def play_getup_fixture(self,case):
        if case not in ('A','B','C'):return
        self.start({'name':'getup-test/'+case,'path':RESOURCES/'getup_tests'/(case+'.vrma')},False)
    def play_file(self):
        name,_=QFileDialog.getOpenFileName(self,'VRMAファイルを選択','','VRMA (*.vrma)')
        if name:self.start({'name':Path(name).name,'path':name},self.loop.isChecked() and self.generation_mode()!='repeat')
    def start(self,m,loop=False):
        self.preview_allowed=False
        p=Path(m['path']).resolve();self.current=m['name'];self.waiting=False
        if not p.is_file():self.status.setText('ファイルがありません');return
        self.future=self.ctl.submit('motion',url=p.as_uri(),name=self.current,loop=loop,fade=.25,speed=self.speed.value());self.status.setText('読み込み中: '+self.current)
    def stop(self):
        self.preview_allowed=False;self.repeat_token=None
        self.future=None;self.waiting=False;self.ctl.submit('stop',fade=.25);self.status.setText('停止');self.update_generation()
    def poll(self):
        if self.repeat_token and not self.ctl.continuous_motion.valid(self.repeat_token):
            self.repeat_token=None;self.gen_status.setText('継続生成が終了しました．詳細はモーションログを参照してください．');self.update_generation()
        if self.future and self.future.done():
            result=self.future.result();self.future=None
            if not result.get('ok'):
                self.update_expressions();self.status.setText('再生失敗: '+str(result.get('error','中断')));self.waiting=False;return
            self.waiting=True;self.status.setText('再生中: '+self.current)
        # Read after observing Future completion, not before its state update.
        state=self.ctl.snapshot();self.update_expressions(state)
        if self.waiting and state['motion']!=self.current:
            self.waiting=False
            if state['motion'] is not None:self.status.setText('別の動作に切り替わりました');return
            self.status.setText('再生終了')
    def test_expression(self):
        if self.expression.currentText():self.ctl.submit('expression',name=self.expression.currentText(),value=self.strength.value())
    def reset_expression(self):
        self.ctl.submit("reset_expression");self.status.setText("手動表情をリセット（自動まばたき・口パクは継続）")
    def showEvent(self,e):
        super().showEvent(e);self.poll();self.timer.start()
    def hideEvent(self,e):
        self.timer.stop();super().hideEvent(e)
    def closeEvent(self,e):
        self.stop();super().closeEvent(e)
