"""Local motion preview panel; all renderer operations go through Controller."""
from fusionvrm.core.paths import temporary_motion_dir
import threading
import tempfile
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QComboBox,
    QListWidget,QListWidgetItem,QPushButton,QDoubleSpinBox,QCheckBox,QPlainTextEdit,QFormLayout,QFileDialog,QMessageBox,QInputDialog)
from fusionvrm.core.asset_manager import motion_files, motion_info, read_json
import json
from fusionvrm.motion.autonomous import request_json
from fusionvrm.motion.motion_policy import describe_motion

class MotionTest(QDialog):
    generation_done=Signal(object, str)
    description_done=Signal(object,str,str)
    def __init__(self,ctl,parent=None):
        super().__init__(parent); self.ctl=ctl; self.setWindowTitle('モーションテスト'); self.resize(610,570)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True)
        self.catalog=[]; self.future=None; self.current=None; self.waiting=False
        layout=QVBoxLayout(self); self.setup_generation(layout); row=QHBoxLayout(); self.query=QLineEdit(); self.query.setPlaceholderText('ファイル名で検索'); refresh=QPushButton('更新'); row.addWidget(self.query,1);row.addWidget(refresh);layout.addLayout(row)
        layout.addWidget(QLabel('保存済みモーション'));self.items=QListWidget();layout.addWidget(self.items,1)
        form=QFormLayout();self.speed=QDoubleSpinBox();self.speed.setRange(.1,3);self.speed.setSingleStep(.1);self.speed.setValue(1);self.speed.setSuffix(' x');self.loop=QCheckBox('ループ再生');self.auto=QCheckBox('自動動作・まばたき');self.auto.setChecked(ctl.snapshot()['auto']);form.addRow('再生速度',self.speed);form.addRow(self.loop,self.auto);layout.addLayout(form)
        row=QHBoxLayout();
        for label,fn in [('再生',self.play_selected),('停止',self.stop),('ファイル選択',self.play_file),('説明編集',self.edit_description),('フォルダを開く',self.open_folder)]:
            b=QPushButton(label);b.clicked.connect(fn);row.addWidget(b)
        layout.addLayout(row);row=QHBoxLayout();self.expression=QComboBox();self.strength=QDoubleSpinBox();self.strength.setRange(0,1);self.strength.setSingleStep(.1);self.strength.setValue(.8);b=QPushButton('表情適用');b.clicked.connect(self.test_expression);row.addWidget(self.expression);row.addWidget(self.strength);row.addWidget(b);b=QPushButton("表情リセット");b.clicked.connect(self.reset_expression);row.addWidget(b);layout.addLayout(row)
        self.status=QLabel('');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.query.textChanged.connect(self.filter);refresh.clicked.connect(self.refresh);self.items.itemDoubleClicked.connect(lambda _:self.play_selected());self.auto.toggled.connect(lambda v:self.ctl.submit('auto',value=v));self.speed.valueChanged.connect(lambda v:self.ctl.submit('speed',value=v));self.timer=QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.poll);self.refresh();self.timer.start()
    def setup_generation(self,layout):
        c=self.ctl.text_motion.settings(); row=QHBoxLayout(); row.addWidget(QLabel('Text-to-VRMA')); b=QPushButton('生成API設定');b.clicked.connect(self.api_settings);row.addWidget(b);layout.addLayout(row)
        self.preview_dir=temporary_motion_dir(prefix='vrm-body-preview-');self.last_result=None;self.preview_allowed=True
        self.prompt=QPlainTextEdit();self.prompt.setPlaceholderText('例：笑顔で右手を振って挨拶する');self.prompt.setMaximumHeight(75);layout.addWidget(self.prompt)
        row=QHBoxLayout();row.addWidget(QLabel('生成エンジン: '+c['engine']));self.duration=QDoubleSpinBox();self.duration.setRange(1,10);self.duration.setSingleStep(.5);self.duration.setValue(float(c.get('duration',3)));self.duration.setSuffix(' 秒');row.addWidget(self.duration);layout.addLayout(row)
        row=QHBoxLayout();self.generate_button=QPushButton('生成して再生');self.generate_button.clicked.connect(self.generate);row.addWidget(self.generate_button);self.replay_button=QPushButton('生成結果を再再生');self.replay_button.clicked.connect(self.replay);row.addWidget(self.replay_button);self.save_button=QPushButton('保存…');self.save_button.clicked.connect(self.save_result);row.addWidget(self.save_button);layout.addLayout(row)
        self.gen_status=QLabel('生成待ち');self.gen_status.setWordWrap(True);layout.addWidget(self.gen_status)
        self.gen_busy=False;self.generation_done.connect(self.generated);self.description_done.connect(self.finish_save);self.update_generation()
    def update_generation(self):
        enabled=not self.gen_busy
        for widget in (self.prompt,self.generate_button):widget.setEnabled(enabled)
        self.duration.setEnabled(enabled and self.ctl.text_motion.settings()['engine']=='ardy')
        self.replay_button.setEnabled(not self.gen_busy and self.last_result is not None)
        self.save_button.setEnabled(not self.gen_busy and self.last_result is not None)
    def api_settings(self):
        c=self.ctl.text_motion.settings()
        QMessageBox.information(self,'Text-To-VRMA API設定',
            'config.toml の [text_to_vrma] を編集し，再起動してください．\n\n'
            + 'URL: '+c['endpoint']+'\nEngine: '+c['engine']+'\nModel: '+(c['model'] or 'サーバ既定'))
    def generate(self):
        prompt=self.prompt.toPlainText().strip()
        if not prompt or self.gen_busy:return
        duration=self.duration.value() if self.ctl.text_motion.settings()['engine']=='ardy' else None
        save=False;directory=self.preview_dir.name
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
        self.waiting=False
        p=Path(self.last_result['path']);self.current=self.last_result['name']
        if not p.is_file():self.status.setText('生成ファイルがありません');return
        self.future=self.ctl.submit('motion',url=p.as_uri(),name=self.current,loop=self.loop.isChecked(),fade=.25,speed=self.speed.value())
        self.status.setText('生成モーションを読み込み中…')
    def open_folder(self):
        root=self.ctl.text_motion.root;root.mkdir(parents=True,exist_ok=True);QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)))
    def save_result(self):
        if not self.last_result:return
        result=self.last_result
        name,ok=QInputDialog.getText(self,'モーションの保存','ファイル名',text='motion_'+Path(result['path']).stem[:8]+'.vrma')
        if not ok:return
        prompt=result.get('prompt',result.get('description',''))
        self.gen_busy=True;self.update_generation();self.gen_status.setText('Descriptionを生成中…')
        def work():
            try:description=describe_motion(prompt,self.ctl.autonomous.cfg,request_json)
            except Exception:description=prompt
            self.description_done.emit(result,name,description)
        threading.Thread(target=work,daemon=True).start()
    @Slot(object,str,str)
    def finish_save(self,result,name,description):
        self.gen_busy=False;self.update_generation()
        if not self.isVisible():return
        description,ok=QInputDialog.getMultiLineText(self,'モーションの保存','Description（動作と適した場面）',description)
        if not ok:self.gen_status.setText('保存をキャンセルしました');return
        try:
            p=self.ctl.text_motion.save_preview(result,name,description);self.refresh();self.gen_status.setText('保存完了: '+p.name)
        except Exception as e:QMessageBox.warning(self,'保存失敗',str(e))
    def edit_description(self):
        item=self.items.currentItem()
        if not item:return
        m=item.data(Qt.ItemDataRole.UserRole);p=Path(m['path']).with_suffix('.json')
        description,ok=QInputDialog.getMultiLineText(self,'説明編集','Description（LLMによる選択用）',str(m['description']))
        if ok:
            try:
                meta=read_json(p);meta['description']=description.strip() or Path(m['path']).stem
                tmp=p.with_suffix('.json.tmp');tmp.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(p);self.refresh()
            except OSError as e:QMessageBox.warning(self,'保存失敗',str(e))
    def refresh(self):
        self.catalog=[{'name':n,'path':str(p),'title':motion_info(n,p)['title'],'description':motion_info(n,p)['description']} for n,p in motion_files().items()];self.filter();self.update_expressions()
    def update_expressions(self):
        names=self.ctl.snapshot()['expressions'];old=self.expression.currentText()
        if names!=[self.expression.itemText(i) for i in range(self.expression.count())]:
            self.expression.clear();self.expression.addItems(names);self.expression.setCurrentIndex(max(0,self.expression.findText(old)))
    def filter(self,*_):
        words=self.query.text().casefold().split();self.items.clear()
        for m in self.catalog:
            if not all(w in m['name'].casefold() for w in words):continue
            item=QListWidgetItem((str(m['title'])+' — ' if m['title']!=Path(m['name']).name else '')+m['name']+'.vrma');item.setToolTip(str(m['description']));item.setData(Qt.ItemDataRole.UserRole,m);self.items.addItem(item)
        if self.items.count():self.items.setCurrentRow(0)
        self.status.setText(f'{self.items.count()} / {len(self.catalog)} 件')
    def play_file(self):
        name,_=QFileDialog.getOpenFileName(self,'VRMAファイルを選択','','VRMA (*.vrma)')
        if name:self.start({'name':Path(name).name,'path':name},self.loop.isChecked())
    def start(self,m,loop=False):
        self.preview_allowed=False
        p=Path(m['path']).resolve();self.current=m['name'];self.waiting=False
        if not p.is_file():self.status.setText('ファイルがありません');return
        self.future=self.ctl.submit('motion',url=p.as_uri(),name=self.current,loop=loop,fade=.25,speed=self.speed.value());self.status.setText('読み込み中: '+self.current)
    def play_selected(self):
        item=self.items.currentItem()
        if item:self.start(item.data(Qt.ItemDataRole.UserRole),self.loop.isChecked())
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
