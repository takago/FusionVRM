"""Media settings and nonmodal task/asset list."""
import asyncio
import threading
import time
from pathlib import Path
from PySide6.QtCore import QTimer,QUrl,Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QCheckBox,QSpinBox,QPushButton,QLabel,QFileDialog,QMessageBox,QTableWidget,QTableWidgetItem,QTabWidget,QWidget,QAbstractItemView,QDialogButtonBox,QScrollArea,QComboBox,QPlainTextEdit,QInputDialog)
from fusionvrm.media.client import DEFAULTS, settings, validate, model_ids
from fusionvrm.media.guides import BUILTINS,KEYS,presets

class MediaSettings(QDialog):
    models_received=Signal(object,object)
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setWindowTitle('生成・非同期処理設定');self.resize(640,560)
        root=QVBoxLayout(self);scroll=QScrollArea(self);scroll.setWidgetResizable(True);body=QWidget();form=QFormLayout(body);scroll.setWidget(body);root.addWidget(scroll,1);self.fields={}
        stored=owner.config.get('media',{});raw={k:stored[k] if isinstance(stored,dict) and k in stored and type(stored[k]) is type(v) else v for k,v in DEFAULTS.items()}
        for k,label in [('enabled','画像・動画生成を有効にする'),('base_url','API Base URL（空欄ならLLM設定）'),('api_key','APIキー（同一URLなら空欄でLLM設定を継承）'),('image_model','画像生成モデル'),('edit_model','画像編集モデル（空欄なら画像生成モデル）'),('video_model','動画生成モデル'),('image_size','画像サイズ'),('video_size','動画サイズ（空欄ならAPI既定）'),('video_seconds','動画秒数（空欄ならAPI既定）'),('timeout','タスクタイムアウト（秒）'),('parallel','同時実行数'),('output_dir','保存フォルダ（空欄なら既定）'),('result_origins','結果URLの許可先を限定（任意・カンマ区切り）'),('gpu','GPUでWebM変換を試す'),('multiple_edits','複数画像編集（APIが image[] に対応する場合）'),('auto_show','完成したメディアをボードに表示'),('music_external_enabled','外部音楽生成・音源の取得とローカル再生（MCP等）'),('music_timeout','音楽生成・取得タイムアウト（秒）'),('music_auto_play','再生指定がない場合の自動再生')]:
            v=raw[k]
            if isinstance(v,bool):w=QCheckBox();w.setChecked(v)
            elif k in ('timeout','parallel','music_timeout'):
                w=QSpinBox();w.setRange(*( (10,7200) if k=='timeout' else (30,7200) if k=='music_timeout' else (1,4)));w.setValue(int(v))
            elif k in ('image_model','edit_model','video_model'):
                w=QComboBox();w.setEditable(True);w.setCurrentText(str(v))
            else:
                w=QLineEdit(str(v))
                if k=='api_key':w.setEchoMode(QLineEdit.EchoMode.Password)
                if k=='output_dir':w.setPlaceholderText(str(owner.media.output_dir()))
                if k=='result_origins':w.setPlaceholderText('空欄：HTTP(S)結果URLを許可（ローカル等は制限）')
            self.fields[k]=w
            form.addRow(label,w)
        self.external_servers=list(raw['external_mcp_servers'])
        mcp_manage=QPushButton('外部MCPサーバ管理…');mcp_manage.clicked.connect(self.manage_mcp);form.addRow(mcp_manage)
        self.custom_guides=dict(raw['prompt_presets']);self.guide_fields={}
        for key,label in zip(KEYS,('画像生成ガイド','画像編集ガイド','動画生成ガイド','初期画像付き動画ガイド')):
            combo=QComboBox();self.guide_fields[key]=combo;form.addRow(label,combo)
        self.refresh_guides({k:raw[k] for k in KEYS})
        manage=QPushButton('プロンプト生成ガイド管理…');manage.clicked.connect(self.manage_guides);form.addRow(manage)
        row=QHBoxLayout();root.addLayout(row);browse=QPushButton('保存フォルダを選択…');row.addWidget(browse);browse.clicked.connect(self.browse)
        self.fetch=QPushButton('モデル一覧取得');row.addWidget(self.fetch);self.fetch.clicked.connect(self.fetch_models);self.models_received.connect(self.on_models)
        self.fetch_status=QLabel(owner.media.cfg_error or '');self.fetch_status.setWordWrap(True);root.addWidget(self.fetch_status)
        note=QLabel('生成機能はRealtime ChatのFunction Callingを有効にすると利用できます．外部MCP設定は保存後，会話の区切りで自動反映します．音楽生成は外部MCPサーバ管理で設定できます．外部音源の取得先は結果URLの許可先で限定できます．外部音源にAPIキーは送信しません．歌声分離や歌唱モーションは行いません．参照画像はユーザの指示がある場合だけ送信します．関連会話の要点と生成プロンプトはローカルのタスク履歴に保存されます．');note.setWordWrap(True);root.addWidget(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);root.addWidget(buttons);buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject)
    def manage_mcp(self):
        dialog=ExternalMCPSettings(self,self.external_servers)
        if dialog.exec():self.external_servers=dialog.servers
    def refresh_guides(self,selected=None):
        selected=selected or {k:w.currentData() for k,w in self.guide_fields.items()}
        for k,w in self.guide_fields.items():
            w.clear();w.addItem('指定なし','')
            for name in presets({'prompt_presets':self.custom_guides}):w.addItem(name,name)
            w.setCurrentIndex(max(0,w.findData(selected.get(k,''))))
    def manage_guides(self):
        dialog=GuideManager(self,self.custom_guides)
        if dialog.exec():self.custom_guides=dialog.custom;self.refresh_guides()
    def browse(self):
        p=QFileDialog.getExistingDirectory(self,'生成物の保存先',str(self.owner.media.output_dir()))
        if p:self.fields['output_dir'].setText(p)
    def values(self):
        values={k:(w.isChecked() if isinstance(w,QCheckBox) else w.value() if isinstance(w,QSpinBox) else w.currentText().strip() if isinstance(w,QComboBox) else w.text().strip()) for k,w in self.fields.items()}
        return {**values,'external_mcp_servers':self.external_servers,'prompt_presets':dict(self.custom_guides),**{k:w.currentData() for k,w in self.guide_fields.items()}}
    def fetch_models(self):
        try:cfg=validate(settings(self.values(),self.owner.config.get('llm',self.owner.auto_cfg['llm'])))
        except Exception as e:self.fetch_status.setText(str(e));return
        self.fetch.setEnabled(False);self.fetch_status.setText('モデル一覧取得中…')
        def run():
            try:result=asyncio.run(model_ids(cfg));err=None
            except Exception as e:result=[];err=str(e) if type(e).__name__=='MediaError' else type(e).__name__
            try:self.models_received.emit(result,err)
            except RuntimeError:pass
        threading.Thread(target=run,daemon=True,name='media-models').start()
    def on_models(self,ids,error):
        self.fetch.setEnabled(True);self.fetch_status.setText('取得失敗: '+str(error) if error else f'{len(ids)}件（APIの公開モデル全体）')
        if error:return
        for key in ('image_model','edit_model','video_model'):
            w=self.fields[key];old=w.currentText();w.clear();w.addItems(['']+ids);w.setCurrentText(old)
    def save(self):
        raw=self.values()
        try:
            cfg=validate(settings(raw,self.owner.config.get('llm',self.owner.auto_cfg['llm'])))
            if self.owner.media.temp_error and (cfg['enabled'] or cfg['music_external_enabled']):raise RuntimeError(self.owner.media.temp_error)
            self.owner.media.prepare_output(cfg)
            old=self.owner.config.get('media');self.owner.config['media']=raw
            if not self.owner.save_view():
                if old is None:self.owner.config.pop('media',None)
                else:self.owner.config['media']=old
                raise RuntimeError('設定の保存に失敗しました')
            self.owner.media.configure(raw,self.owner.config.get('llm',self.owner.auto_cfg['llm']));self.accept()
        except Exception as e:QMessageBox.warning(self,'設定エラー',str(e))

class ExternalMCPSettings(QDialog):
    test_received=Signal(object,object,object)
    """Explicit server opt-in; keys are never shown in the server list."""
    def __init__(self,parent,servers):
        super().__init__(parent);self.setWindowTitle('外部MCPサーバ管理');self.resize(650,400)
        self.servers=[dict(s) for s in servers];root=QVBoxLayout(self)
        self.test_received.connect(self.on_test)
        note=QLabel('FusionVRMから直接接続します．音楽非同期プロファイルでは，生成・状態・結果・中止を自動管理します．Gateway側の同じツールは無効にしてください．');note.setWordWrap(True);root.addWidget(note)
        self.table=QTableWidget(0,3);self.table.setHorizontalHeaderLabels(['ID','URL','用途']);self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);root.addWidget(self.table)
        row=QHBoxLayout();root.addLayout(row)
        for label,slot in [('追加…',lambda:self.edit(-1)),('編集…',lambda:self.edit(self.table.currentRow())),('削除',self.remove),('接続テスト',self.test_selected)]:
            b=QPushButton(label);b.clicked.connect(slot);row.addWidget(b)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);root.addWidget(buttons);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);self.refresh()
    def test_selected(self):
        i=self.table.currentRow()
        if i>=0:self.start_test(self.servers[i],self)
        else:QMessageBox.information(self,"接続テスト","サーバを選択してください．")
    def start_test(self,server,target):
        from fusionvrm.mcp.external import test_connection
        target.setEnabled(False)
        def run():
            try:result=asyncio.run(test_connection(server));error=None
            except Exception as e:result=None;error=type(e).__name__
            try:self.test_received.emit(target,result,error)
            except RuntimeError:pass
        threading.Thread(target=run,daemon=True,name="mcp-test").start()
    def on_test(self,target,result,error):
        try:target.setEnabled(True)
        except RuntimeError:return
        if error:QMessageBox.warning(target,"MCP接続テスト","接続失敗："+error+"．URL・認証・サーバログを確認してください．");return
        names,missing=result
        msg=f"接続成功：{len(names)}ツール\n"+", ".join(names)
        if missing:QMessageBox.warning(target,"MCP接続テスト",msg+"\n不足する設定済みツール："+", ".join(missing))
        else:QMessageBox.information(target,"MCP接続テスト",msg)
    def refresh(self):
        self.table.setRowCount(len(self.servers))
        for i,s in enumerate(self.servers):
            for j,t in enumerate((s['id'],s['url'],('音楽非同期' if s.get('music') else '汎用') if s.get('enabled',True) else '無効')):self.table.setItem(i,j,QTableWidgetItem(t))
        self.table.resizeColumnsToContents()
    def remove(self):
        i=self.table.currentRow()
        if i>=0:self.servers.pop(i);self.refresh()
    def edit(self,i):
        from fusionvrm.mcp.external import MUSIC_DEFAULTS,server_settings
        old=self.servers[i] if i>=0 else {}
        d=QDialog(self);d.setWindowTitle('MCPサーバ設定');form=QFormLayout(d);fields={}
        for k,label,value in [('id','ID',''),('url','MCP URL',''),('api_key','Bearer APIキー',''),('tools','追加で許可するツール（カンマ区切り）','')]:
            v=old.get(k,value);w=QLineEdit(','.join(v) if isinstance(v,list) else v);fields[k]=w;form.addRow(label,w)
            if k=='api_key':w.setEchoMode(QLineEdit.EchoMode.Password)
        enabled=QCheckBox();enabled.setChecked(old.get('enabled',True));form.addRow('有効',enabled)
        music=QCheckBox();music.setChecked(old.get('music',True));form.addRow('音楽非同期プロファイル',music)
        mapped={}
        for k,name in MUSIC_DEFAULTS.items():
            w=QLineEdit(old.get('music_tools',{}).get(k,name));mapped[k]=w;form.addRow('音楽ツール：'+k,w)
        note=QLabel('音楽プロファイルは標準Tasksではなく，job_id/status/audio_url を返す従来の非同期ツール契約です．汎用ツールは明示的に許可した名前のみLLMに公開します．');note.setWordWrap(True);form.addRow(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);form.addRow(buttons);buttons.rejected.connect(d.reject)
        def draft():
            raw={k:w.text().strip() for k,w in fields.items()};raw.update(enabled=enabled.isChecked(),music=music.isChecked(),tools=[n.strip() for n in raw['tools'].split(',') if n.strip()],music_tools={k:w.text().strip() for k,w in mapped.items()})
            candidate=list(self.servers)
            if i<0:candidate.append(raw)
            else:candidate[i]=raw
            return server_settings(candidate)
        def save():
            try:self.servers=draft()
            except Exception as e:QMessageBox.warning(d,'設定エラー',str(e));return
            d.accept()
        def test():
            try:server=draft()[i if i>=0 else -1]
            except Exception as e:QMessageBox.warning(d,'設定エラー',str(e));return
            self.start_test(server,d)
        test_button=QPushButton('接続テスト');form.addRow(test_button);test_button.clicked.connect(test)
        buttons.accepted.connect(save)
        if d.exec():self.refresh()

class GuideManager(QDialog):
    def __init__(self,parent,custom):
        super().__init__(parent);self.setWindowTitle('プロンプト生成ガイド管理');self.resize(620,430);self.custom=dict(custom)
        root=QVBoxLayout(self);self.names=QComboBox();root.addWidget(self.names);self.body=QPlainTextEdit();root.addWidget(self.body,1)
        self.names.currentTextChanged.connect(self.load)
        row=QHBoxLayout();root.addLayout(row)
        for title,fn in [('新規',self.new),('複製',self.duplicate),('削除／標準に戻す',self.remove),('本文を保存',self.save_body)]:
            b=QPushButton(title);b.clicked.connect(fn);row.addWidget(b)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);root.addWidget(buttons);buttons.accepted.connect(self.finish);buttons.rejected.connect(self.reject)
        self.refresh()
    def refresh(self,name=''):
        self.names.clear();self.names.addItems(list(presets({'prompt_presets':self.custom})));self.names.setCurrentIndex(max(0,self.names.findText(name)));self.load(self.names.currentText())
    def load(self,name):self.body.setPlainText(presets({'prompt_presets':self.custom}).get(name,''))
    def add(self,body):
        name,ok=QInputDialog.getText(self,'ガイド','プリセット名')
        name=name.strip()
        if not ok:return
        if not name or len(name)>80 or name in presets({'prompt_presets':self.custom}) or len(self.custom)>=64:
            QMessageBox.warning(self,'ガイド','名前が不正，重複，または登録上限です．');return
        self.custom[name]=body or 'ユーザの意図に沿って生成プロンプトを記述する．';self.refresh(name)
    def new(self):self.add('')
    def duplicate(self):self.add(self.body.toPlainText())
    def remove(self):
        name=self.names.currentText()
        if name not in self.custom:return
        self.custom.pop(name);self.refresh(name)
    def save_body(self):
        name=self.names.currentText();body=self.body.toPlainText().strip()
        if not name or not body or len(body)>8000 or (name not in self.custom and len(self.custom)>=64):
            QMessageBox.warning(self,'ガイド','本文は1〜8000文字，登録上限64件です．');return False
        if body!=BUILTINS.get(name) or name in self.custom:self.custom[name]=body
        return True
    def finish(self):
        if self.save_body():self.accept()

class MediaTasks(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setModal(False);self.setWindowTitle('作業・生成物');self.resize(850,470);root=QVBoxLayout(self);tabs=QTabWidget();root.addWidget(tabs);self.tabs=tabs
        self.jobs=QTableWidget(0,5);self.assets=QTableWidget(0,4)
        for table,labels in [(self.jobs,['作業','状態','経過','指示','ID']),(self.assets,['番号','種類','名前','ID'])]:
            table.setHorizontalHeaderLabels(labels);table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection);table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);table.horizontalHeader().setStretchLastSection(True);table.setColumnHidden(len(labels)-1,True)
        for table,title,actions in [(self.jobs,'タスク履歴',[('中止',self.cancel),('結果を表示・再生',self.show_job),('保存先を開く',self.open_job),('詳細・プロンプト',self.details)]),(self.assets,'参照素材・生成物',[('ボードに表示',self.show_asset)])]:
            widget=QWidget();layout=QVBoxLayout(widget);layout.addWidget(table);row=QHBoxLayout();layout.addLayout(row)
            for label,fn in actions:
                b=QPushButton(label);b.clicked.connect(fn);row.addWidget(b)
            tabs.addTab(widget,title)
        label=QLabel('中止はローカル処理を停止します．生成サーバ側では継続する場合があります．');label.setWordWrap(True);root.addWidget(label)
        b=QPushButton('生成物フォルダを開く');b.clicked.connect(owner.open_generated_folder);root.addWidget(b)
        self.timer=QTimer(self);self.timer.setInterval(700);self.timer.timeout.connect(self.refresh);self.rows={};tabs.currentChanged.connect(self.refresh)
    def selected(self,t):
        r=t.currentRow();i=t.item(r,t.columnCount()-1) if r>=0 else None;return i.text() if i else None
    def fill(self,t,rows):
        sel=self.selected(t);t.setRowCount(len(rows));selected=-1
        for r,values in enumerate(rows):
            for c,v in enumerate(values):
                item=t.item(r,c)
                if item is None:item=QTableWidgetItem();t.setItem(r,c,item)
                value=str(v)
                if item.text()!=value:item.setText(value)
            if values[-1]==sel:selected=r
        if selected>=0:
            if t.currentRow()!=selected or not t.item(selected,0).isSelected():t.selectRow(selected)
        else:t.clearSelection()
    def refresh(self):
        if self.tabs.currentIndex()==0:
            rows=self.owner.media.history_rows();self.rows={r['id']:r for r in rows}
            now=time.time()
            self.fill(self.jobs,[(r.get('song_title') or r['title'],r['stage']+(f" {r['progress']}%" if r.get('progress') is not None and r['state']=='running' else ''),f"{max(0,int((r.get('ended') or now)-(r.get('started') or r['created'])))} 秒",r.get('prompt','')[:160],r['id']) for r in rows])
        else:
            self.fill(self.assets,[(r['number'],('参照' if r['source']=='reference' else '生成')+' / '+r['kind'],r['name']+('（ボード）' if r['current_board'] else ''),r['id']) for r in self.owner.media.list_media()])
    def showEvent(self,e):
        super().showEvent(e);self.refresh();self.timer.start()
    def hideEvent(self,e):
        self.timer.stop();super().hideEvent(e)
    def cancel(self):
        i=self.selected(self.jobs)
        if i and not self.owner.media.cancel(i):QMessageBox.information(self,'作業','実行中のタスクではありません．')
        self.refresh()
    def details(self):
        i=self.selected(self.jobs)
        if not i:return
        r=self.rows[i];d=QDialog(self);d.setWindowTitle('タスク詳細');d.resize(700,510);layout=QVBoxLayout(d)
        for label,key in [('モデル','model'),('ガイド','guide'),('参照ID','reference_ids'),('状態','stage')]:
            w=QLabel(label+'：'+str(r.get(key,'')));w.setWordWrap(True);layout.addWidget(w)
        for label,key in [('会話の関連文脈','context'),('API送信プロンプト','prompt')]:
            layout.addWidget(QLabel(label));w=QPlainTextEdit(str(r.get(key,'')));w.setReadOnly(True);layout.addWidget(w,1)
        b=QPushButton('プロンプトをコピー');b.clicked.connect(lambda:__import__('PySide6.QtWidgets',fromlist=['QApplication']).QApplication.clipboard().setText(str(r.get('prompt',''))));layout.addWidget(b);d.exec()
    def show_job(self):
        i=self.selected(self.jobs)
        if i:
            r=self.rows[i];self.owner.show_job_result(r)
    def open_job(self):
        i=self.selected(self.jobs)
        if i:
            path=self.rows[i].get('result') or self.rows[i].get('recovery')
            if path and Path(path).is_file():QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
    def show_asset(self):
        i=self.selected(self.assets)
        if i:self.owner.show_media(i)
