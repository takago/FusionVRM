"""Local motion preview panel; all renderer operations go through Controller."""
import json
import threading
import tempfile
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QComboBox,
    QListWidget,QListWidgetItem,QPushButton,QDoubleSpinBox,QCheckBox,QPlainTextEdit,QFormLayout,QInputDialog,QMessageBox)
from asset_manager import motion_files,motion_info,read_json,is_quiet_motion

class MotionTest(QDialog):
    generation_done=Signal(object, str)
    def __init__(self,ctl,parent=None):
        super().__init__(parent); self.ctl=ctl; self.setWindowTitle('モーションテスト'); self.resize(610,790)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True)
        self.catalog=[]; self.sequence=[]; self.seq_index=0; self.future=None; self.current=None; self.waiting=False
        layout=QVBoxLayout(self); self.setup_generation(layout); row=QHBoxLayout(); self.query=QLineEdit(); self.query.setPlaceholderText('名前・説明・タグを検索'); self.kind=QComboBox(); self.kind.addItem('すべて',''); refresh=QPushButton('更新'); row.addWidget(self.query,1);row.addWidget(self.kind);row.addWidget(refresh);layout.addLayout(row)
        self.items=QListWidget();layout.addWidget(self.items,1);self.details=QPlainTextEdit();self.details.setReadOnly(True);self.details.setMaximumHeight(125);layout.addWidget(self.details)
        row=QHBoxLayout();self.only_favorites=QCheckBox("お気に入りのみ");row.addWidget(self.only_favorites);self.quiet=QCheckBox("静かな動作のみ");row.addWidget(self.quiet);self.quiet.toggled.connect(self.filter);b=QPushButton("お気に入り切替");b.clicked.connect(self.toggle_favorite);row.addWidget(b);b=QPushButton("説明を編集");b.clicked.connect(self.edit_description);row.addWidget(b);layout.addLayout(row);self.only_favorites.toggled.connect(self.filter)
        form=QFormLayout();self.speed=QDoubleSpinBox();self.speed.setRange(.1,3);self.speed.setSingleStep(.1);self.speed.setValue(1);self.speed.setSuffix(' x');self.fade=QDoubleSpinBox();self.fade.setRange(0,5);self.fade.setSingleStep(.1);self.fade.setValue(.25);self.fade.setSuffix(' s');self.loop=QCheckBox('ループ再生');self.auto=QCheckBox('自動動作・まばたき');self.auto.setChecked(ctl.snapshot()['auto']);form.addRow('再生速度',self.speed);form.addRow('フェード',self.fade);form.addRow(self.loop,self.auto);layout.addLayout(form)
        row=QHBoxLayout();
        for label,fn in [('再生',self.play_selected),('停止',self.stop),('次へ',self.next_item),('一覧を連続再生',self.play_all)]:
            b=QPushButton(label);b.clicked.connect(fn);row.addWidget(b)
        layout.addLayout(row);row=QHBoxLayout();self.gesture=QComboBox();self.gesture.addItems(['nod','tilt','wave','bow','listen','explain']);b=QPushButton('仕草テスト');b.clicked.connect(self.test_gesture);row.addWidget(self.gesture);row.addWidget(b);self.expression=QComboBox();self.strength=QDoubleSpinBox();self.strength.setRange(0,1);self.strength.setSingleStep(.1);self.strength.setValue(.8);b=QPushButton('表情適用');b.clicked.connect(self.test_expression);row.addWidget(self.expression);row.addWidget(self.strength);row.addWidget(b);b=QPushButton("表情リセット");b.clicked.connect(self.reset_expression);row.addWidget(b);layout.addLayout(row)
        b=QPushButton('リップシンクテストを開く');b.clicked.connect(parent.open_lipsync_test);layout.addWidget(b)
        self.status=QLabel('');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.query.textChanged.connect(self.filter);self.kind.currentIndexChanged.connect(self.filter);refresh.clicked.connect(self.refresh);self.items.currentItemChanged.connect(self.show_details);self.items.itemDoubleClicked.connect(lambda _:self.play_selected());self.auto.toggled.connect(lambda v:self.ctl.submit('auto',value=v));self.speed.valueChanged.connect(lambda v:self.ctl.submit('speed',value=v));self.timer=QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.poll);self.refresh();self.timer.start()
    def setup_generation(self,layout):
        c=self.ctl.text_motion.settings(); row=QHBoxLayout(); self.mode=QComboBox();self.mode.addItem('既存モーション','library');self.mode.addItem('Text-To-VRMA生成','generate');self.mode.setCurrentIndex(self.mode.findData(c['mode']));row.addWidget(self.mode); b=QPushButton('生成API設定');b.clicked.connect(self.api_settings);row.addWidget(b);layout.addLayout(row)
        self.preview_dir=tempfile.TemporaryDirectory(prefix='vrm-body-preview-');self.last_result=None;self.preview_allowed=True
        self.prompt=QPlainTextEdit();self.prompt.setPlaceholderText('例：笑顔で右手を振って挨拶する');self.prompt.setMaximumHeight(75);layout.addWidget(self.prompt)
        row=QHBoxLayout();row.addWidget(QLabel('生成エンジン: '+c['engine']));self.duration=QDoubleSpinBox();self.duration.setRange(1,10);self.duration.setSingleStep(.5);self.duration.setValue(float(c.get('duration',3)));self.duration.setSuffix(' 秒');row.addWidget(self.duration);self.save_generated=QCheckBox('生成結果を保存');row.addWidget(self.save_generated);layout.addLayout(row)
        row=QHBoxLayout();self.generate_button=QPushButton('生成して再生');self.generate_button.clicked.connect(self.generate);row.addWidget(self.generate_button);self.replay_button=QPushButton('生成結果を再再生');self.replay_button.clicked.connect(self.replay);row.addWidget(self.replay_button);layout.addLayout(row)
        self.gen_status=QLabel('生成待ち');self.gen_status.setWordWrap(True);layout.addWidget(self.gen_status)
        self.gen_busy=False;self.mode.currentIndexChanged.connect(self.change_mode);self.generation_done.connect(self.generated);self.update_generation()
    def update_generation(self):
        enabled=self.mode.currentData()=='generate' and not self.gen_busy
        for widget in (self.prompt,self.generate_button,self.save_generated):widget.setEnabled(enabled)
        self.duration.setEnabled(enabled and self.ctl.text_motion.settings()['engine']=='ardy')
        self.replay_button.setEnabled(not self.gen_busy and self.last_result is not None)
        self.mode.setEnabled(not self.gen_busy)
    def change_mode(self,*_):
        try:self.ctl.text_motion.update(mode=self.mode.currentData())
        except Exception as e:
            QMessageBox.warning(self,'設定失敗',str(e));self.mode.blockSignals(True);self.mode.setCurrentIndex(self.mode.findData(self.ctl.text_motion.settings()['mode']));self.mode.blockSignals(False)
        self.update_generation()
    def api_settings(self):
        c=self.ctl.text_motion.settings()
        QMessageBox.information(self,'Text-To-VRMA API設定',
            'config.toml の [text_to_vrma] を編集し，再起動してください．\n\n'
            + 'URL: '+c['endpoint']+'\nEngine: '+c['engine']+'\nModel: '+(c['model'] or 'サーバ既定'))
    def generate(self):
        prompt=self.prompt.toPlainText().strip()
        if not prompt or self.gen_busy:return
        duration=self.duration.value() if self.ctl.text_motion.settings()['engine']=='ardy' else None
        save=self.save_generated.isChecked();directory=self.preview_dir.name
        self.gen_busy=True;self.preview_allowed=True;self.update_generation();self.gen_status.setText('生成中…')
        def work():
            try:self.generation_done.emit(self.ctl.text_motion.generate(prompt,duration,save=save,preview_dir=directory),'')
            except Exception as e:self.generation_done.emit(None,str(e))
        threading.Thread(target=work,daemon=True).start()
    @Slot(object,str)
    def generated(self,result,error):
        self.gen_busy=False
        if error:self.gen_status.setText('生成失敗: '+error);self.update_generation();return
        previous=self.last_result;self.last_result=result
        if previous and not previous['saved']:
            Path(previous['path']).unlink(missing_ok=True)
        if result['saved']:self.refresh()
        duration=result.get('duration');length=f'{duration:g} 秒（要求値）' if duration is not None else 'サーバ既定'
        self.gen_status.setText(f"生成時間: {result['elapsed']:.2f} 秒 / 動作時間: {length} / {'保存済み' if result['saved'] else '一時プレビュー'}\n表情: {', '.join(result['expressions']) or 'なし'}")
        self.update_generation()
        if self.isVisible() and self.preview_allowed:self.replay()
    def replay(self):
        if not self.last_result or self.gen_busy:return
        self.sequence=[];self.waiting=False
        p=Path(self.last_result['path']);self.current=self.last_result['name']
        if not p.is_file():self.status.setText('生成ファイルがありません');return
        self.future=self.ctl.submit('motion',url=p.as_uri(),name=self.current,loop=self.loop.isChecked(),fade=self.fade.value(),speed=self.speed.value())
        self.status.setText('生成モーションを読み込み中…')
    def refresh(self):
        self.catalog=[motion_info(n,p) for n,p in motion_files().items()];old=self.kind.currentData();self.kind.blockSignals(True);self.kind.clear();self.kind.addItem('すべて','');
        for k in sorted({str(x['kind']) for x in self.catalog if x.get('kind')}): self.kind.addItem(k,k)
        self.kind.setCurrentIndex(max(0,self.kind.findData(old)));self.kind.blockSignals(False);self.filter();self.update_expressions()
    def update_expressions(self):
        names=self.ctl.snapshot()['expressions'];old=self.expression.currentText()
        if names!=[self.expression.itemText(i) for i in range(self.expression.count())]:
            self.expression.clear();self.expression.addItems(names);self.expression.setCurrentIndex(max(0,self.expression.findText(old)))
    def filter(self,*_):
        words=self.query.text().casefold().split();kind=self.kind.currentData();self.items.clear()
        for m in self.catalog:
            if self.quiet.isChecked() and not is_quiet_motion(m):continue
            if self.only_favorites.isChecked() and not m.get("favorite"):continue
            if kind and str(m.get('kind'))!=kind:continue
            if not all(w in json.dumps(m,ensure_ascii=False).casefold() for w in words):continue
            item=QListWidgetItem(f"{'★ ' if m.get('favorite') else ''}{m['title']}  [{m.get('kind','—')}]\n{m['name']}");item.setData(Qt.ItemDataRole.UserRole,m);self.items.addItem(item)
        if self.items.count():self.items.setCurrentRow(0)
        else:self.details.clear()
        self.status.setText(f'{self.items.count()} / {len(self.catalog)} 件')
    def update_metadata(self,**changes):
        item=self.items.currentItem()
        if not item:return
        name=item.data(Qt.ItemDataRole.UserRole)["name"];p=motion_files().get(name)
        if not p:return
        target=p.with_suffix(".json");data=read_json(target);data.update(changes)
        try:
            tmp=target.with_suffix(".json.tmp");tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8");tmp.replace(target)
        except OSError as e:QMessageBox.warning(self,"保存失敗",str(e));return
        self.refresh()
        for i in range(self.items.count()):
            if self.items.item(i).data(Qt.ItemDataRole.UserRole)["name"]==name:self.items.setCurrentRow(i);break
    def toggle_favorite(self):
        item=self.items.currentItem()
        if item:self.update_metadata(favorite=not item.data(Qt.ItemDataRole.UserRole).get("favorite",False))
    def edit_description(self):
        item=self.items.currentItem()
        if not item:return
        value,ok=QInputDialog.getMultiLineText(self,"説明を編集","LLMに公開する説明",str(item.data(Qt.ItemDataRole.UserRole).get("description","")))
        if ok:self.update_metadata(description=value)
    def show_details(self,item,_previous=None):
        self.details.setPlainText(json.dumps(item.data(Qt.ItemDataRole.UserRole),ensure_ascii=False,indent=2) if item else '')
    def start(self,m,loop=False):
        self.preview_allowed=False
        p=motion_files().get(m['name']);self.current=m['name'];self.waiting=False
        if not p:self.status.setText('ファイルがありません');self.sequence=[];return
        self.future=self.ctl.submit('motion',url=p.as_uri(),name=self.current,loop=loop,fade=self.fade.value(),speed=self.speed.value());self.status.setText('読み込み中: '+self.current)
    def play_selected(self):
        self.sequence=[];item=self.items.currentItem()
        if item:self.start(item.data(Qt.ItemDataRole.UserRole),self.loop.isChecked())
    def stop(self):
        self.preview_allowed=False
        self.sequence=[];self.future=None;self.waiting=False;self.ctl.submit('stop',fade=self.fade.value());self.status.setText('停止')
    def next_item(self):
        if self.items.count():self.items.setCurrentRow((self.items.currentRow()+1)%self.items.count());self.play_selected()
    def play_all(self):
        self.sequence=[self.items.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.items.count())];self.seq_index=0
        if self.sequence:self.start(self.sequence[0])
    def poll(self):
        self.update_expressions()
        if self.future and self.future.done():
            result=self.future.result();self.future=None
            if not result.get('ok'):self.status.setText('再生失敗: '+str(result.get('error','中断')));self.sequence=[];self.waiting=False;return
            self.waiting=True;self.status.setText('再生中: '+self.current)
        if self.waiting and self.ctl.snapshot()['motion']!=self.current:
            self.waiting=False
            if self.ctl.snapshot()['motion'] is not None:self.sequence=[];self.status.setText('別の動作に切り替わりました');return
            if self.sequence:
                self.seq_index+=1
                if self.seq_index<len(self.sequence):self.start(self.sequence[self.seq_index]);return
            self.sequence=[];self.status.setText('再生終了')
    def test_gesture(self):
        self.stop();self.ctl.submit('gesture',name=self.gesture.currentText(),duration=1.5)
    def test_expression(self):
        if self.expression.currentText():self.ctl.submit('expression',name=self.expression.currentText(),value=self.strength.value())
    def reset_expression(self):
        self.ctl.submit("reset_expression");self.status.setText("手動表情をリセット（自動まばたき・口パクは継続）")
    def closeEvent(self,e):
        self.stop();super().closeEvent(e)
