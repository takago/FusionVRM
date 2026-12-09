"""Edit a private copy of the profile list; apply only after validation."""
from copy import deepcopy
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QListWidget,QLineEdit,QPlainTextEdit,QPushButton,QFileDialog,QMessageBox,QDialogButtonBox)
from fusionvrm.character.character_profiles import new_profile,duplicate,model_path
from fusionvrm.core.asset_manager import valid_model, import_model

class CharacterManager(QDialog):
    def __init__(self, owner):
        super().__init__(owner);self.setWindowTitle('キャラクター管理');self.resize(650,500)
        self.profiles=deepcopy(owner.config['characters']);self.current=-1
        layout=QVBoxLayout(self);self.list=QListWidget();layout.addWidget(self.list)
        row=QHBoxLayout();layout.addLayout(row)
        for label,fn in [('新規登録',self.add),('複製',self.copy),('削除',self.remove)]:
            b=QPushButton(label);row.addWidget(b);b.clicked.connect(fn)
        form=QFormLayout();layout.addLayout(form);self.name=QLineEdit();form.addRow('キャラクター名',self.name)
        row=QHBoxLayout();self.model=QLineEdit();row.addWidget(self.model);b=QPushButton('参照…');row.addWidget(b);b.clicked.connect(self.browse);form.addRow('VRMモデル',row)
        self.voice=QLineEdit();self.voice.setPlaceholderText('空欄はサーバの既定音声');form.addRow('Voice ID',self.voice)
        self.prompt=QPlainTextEdit();form.addRow('システムプロンプト',self.prompt)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)
        self.list.currentRowChanged.connect(self.select)
        self.refresh(next(i for i,p in enumerate(self.profiles) if p['id']==owner.config['active_character']))
    def stash(self):
        if 0<=self.current<len(self.profiles):
            self.profiles[self.current].update(name=self.name.text().strip(),vrm=self.model.text().strip(),voice=self.voice.text().strip(),system_prompt=self.prompt.toPlainText())
            item=self.list.item(self.current)
            if item:item.setText(self.profiles[self.current]['name'])
    def select(self,index):
        self.stash();self.current=index
        if index<0:return
        p=self.profiles[index];self.name.setText(p['name']);self.model.setText(p['vrm']);self.voice.setText(p['voice']);self.prompt.setPlainText(p['system_prompt'])
    def refresh(self,index):
        self.current=-1;self.list.blockSignals(True);self.list.clear();self.list.addItems([p['name'] for p in self.profiles]);self.list.blockSignals(False);self.list.setCurrentRow(index)
    def add(self):
        self.stash();self.profiles.append(new_profile());self.refresh(len(self.profiles)-1)
    def copy(self):
        self.stash();self.profiles.append(duplicate(self.profiles[self.current]));self.refresh(len(self.profiles)-1)
    def remove(self):
        if len(self.profiles)<=1:return
        if QMessageBox.question(self,'キャラクター管理','選択した登録を削除しますか？ VRMファイルは削除しません．')!=QMessageBox.StandardButton.Yes:return
        self.stash();i=self.current;del self.profiles[i];self.refresh(min(i,len(self.profiles)-1))
    def browse(self):
        path,_=QFileDialog.getOpenFileName(self,'VRMを選択',self.model.text(),'VRM (*.vrm)')
        if path:self.model.setText(path)
    def accept(self):
        self.stash()
        for p in self.profiles:
            if not p['name'] or not p['vrm'] or not valid_model(model_path(p['vrm'])):
                QMessageBox.warning(self,'キャラクター管理',p['name']+'：名前と有効なVRMファイルを指定してください．');return
        try:
            for p in self.profiles: p['vrm']=str(import_model(model_path(p['vrm'])))
        except (OSError,ValueError) as e:
            QMessageBox.warning(self,'VRMコピー失敗',str(e));return
        self.selected=self.profiles[self.current]['id'];super().accept()
