"""Settings editors. Backend changes take effect on restart."""
from copy import deepcopy
import json
import threading
import time
from urllib.request import Request
from PySide6.QtCore import Signal, QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QHBoxLayout,QLineEdit,
    QCheckBox,QComboBox,QSpinBox,QDoubleSpinBox,QPushButton,QLabel,QMessageBox,
    QDialogButtonBox,QApplication,QScrollArea,QWidget)
from fusionvrm.core.config_store import DEFAULTS, validate_config, check_url, write_config, CONFIG
from fusionvrm.network.backend_http import read_backend
from fusionvrm.motion.motion_api import MOTION_API_URL

class BackendSettings(QDialog):
    models_ready=Signal(object,str)
    def __init__(self,owner,kind):
        super().__init__(owner);self.owner=owner;self.kind=kind;self.fields={}
        self.setWindowTitle('LLM・STT設定' if kind=='llm' else 'VRM-Motion-API設定');self.resize(620,620)
        layout=QVBoxLayout(self);scroll=QScrollArea();scroll.setWidgetResizable(True);layout.addWidget(scroll);panel=QWidget();scroll.setWidget(panel);form=QFormLayout(panel)
        self.sections=('llm','stt','autonomous','expression','mcp','websocket','debug') if kind=='llm' else ('motion_api',)
        labels={'llm':'LLM','stt':'STT','autonomous':'AIモーション','expression':'表情','mcp':'ローカルMCP','websocket':'WebSocket','debug':'診断ログ','motion_api':'VRM-Motion-API'}
        names={'server_steps':'生成ステップ数はサーバー標準値を使用','pose_stream':'骨格姿勢を常時送信','pose_recognition':'連続動作認識（推論負荷あり）','pose_fps':'姿勢送信 FPS','continuous_chunk_duration':'継続生成の既定区間（秒）','steps':'ARDY 拡散ステップ数','stream':'ARDY ストリーミング再生','low_latency':'ARDY 先読みを減らす','enabled':'有効','api_key':'APIキー','base_url':'API Base URL','url':'API URL','model':'モデル','timeout':'タイムアウト（秒）','temperature':'Temperature','reasoning_effort':'Reasoning effort','language':'言語','duration':'モーションの既定の長さ（秒）','motion_enabled':'自律モーション生成','emotion_enabled':'自律表情','host':'待ち受け（localhostのみ）','port':'ポート','pose_conditioning':'現在の姿勢から生成（ARDY）','idle_return':'自然な立ち姿への自動復帰（ARDY）','idle_return_delay':'自動復帰の待機時間（秒）'}
        for section in self.sections:
            form.addRow(QLabel('<b>'+labels[section]+'</b>'))
            values={**DEFAULTS[section],**owner.config.get(section,{})}
            for key,default in DEFAULTS[section].items():
                if key in ('motion_cache','disposable') or key.startswith('idle_return') or key.startswith('behavior_'):continue
                value=values[key]
                if isinstance(default,bool):w=QCheckBox();w.setChecked(bool(value))
                elif key=='model' and section in ('llm','stt'):w=QComboBox();w.setEditable(True);w.setCurrentText(str(value))
                elif key in ('reasoning_effort','motion_frequency'):
                    options={'reasoning_effort':['none','low','medium','high','auto'],'motion_frequency':['low','normal','high']}[key];w=QComboBox();w.addItems(options);w.setCurrentText(str(value))
                elif isinstance(default,int):w=QSpinBox();w.setRange(5,60) if key=="pose_fps" else w.setRange(1,10 if key=="steps" else 65535);w.setValue(int(value))
                elif isinstance(default,float):w=QDoubleSpinBox();w.setDecimals(3);w.setRange(1,300) if key=='idle_return_delay' else w.setRange(1,10) if key=='continuous_chunk_duration' else w.setRange(0,1800);w.setValue(float(value))
                else:
                    w=QLineEdit(str(value))
                    if key=='api_key':w.setEchoMode(QLineEdit.EchoMode.Password)
                    if key=='host':w.setReadOnly(True)
                self.fields[section,key]=w;form.addRow(names.get(key,key),w)
            if section in ('llm','stt'):
                b=QPushButton('モデル一覧取得・接続確認');b.clicked.connect(lambda _,s=section:self.fetch_models(s));form.addRow(b)
        if kind=='motion':
            hint = QLabel()
            hint.setWordWrap(True)
            form.addRow(hint)
            url = self.fields['motion_api', 'url']
            url.setPlaceholderText(MOTION_API_URL)
            def refresh_mode():
                stream = self.value('motion_api','stream')
                pose = self.value('motion_api','pose_conditioning')
                hint.setVisible(stream)
                hint.setText('現在姿勢を引き継いで逐次再生します．自動復帰には通常生成を使用します．'
                             if pose else '逐次再生が有効です．現在姿勢の指定と自動復帰は無効です．独立生成では通常再生します．')
            for key in ('stream','pose_conditioning'):
                self.fields['motion_api',key].toggled.connect(refresh_mode)
            refresh_mode()
            server_steps=self.fields['motion_api','server_steps'];steps=self.fields['motion_api','steps']
            server_steps.toggled.connect(lambda value:steps.setEnabled(not value));steps.setEnabled(not server_steps.isChecked())
            def open_admin():
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                from fusionvrm.motion.motion_api import generation_url
                try:base=generation_url(url.text()).removesuffix('/v1/motions/generations')
                except ValueError as exc:QMessageBox.warning(self,'URLエラー',str(exc));return
                QDesktopServices.openUrl(QUrl(base+'/ui/settings.html'))
            admin_button=QPushButton('Motion Engine 統合設定を開く');admin_button.clicked.connect(open_admin);form.addRow(admin_button)
            admin_hint=QLabel('Gateway経由の場合は，Motion Engineの直接URLから統合設定を開いてください．');admin_hint.setWordWrap(True);form.addRow(admin_hint)
            motion_help = QLabel('自動復帰は「設定」→「自律モーション設定…」で調整できます．')
            motion_help.setWordWrap(True)
            form.addRow(motion_help)
            server_link = QLabel('<a href="https://github.com/takago/VRM-Motion-API">VRM-Motion-API（生成・認識）</a>　生成URLの末尾は /v1/motions/generations')
            server_link.setOpenExternalLinks(True)
            form.addRow(server_link)
            form.addRow(QLabel('接続・生成の確認は保存と再起動後に「テスト」→「モーションテスト…」から行います．'))
        self.status=QLabel('保存後，FusionVRMを再起動してください．');self.status.setWordWrap(True);layout.addWidget(self.status)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons);buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject);self.models_ready.connect(self.show_models)
    def value(self,s,k):
        w=self.fields[s,k]
        if isinstance(w,QCheckBox):return w.isChecked()
        if isinstance(w,QComboBox):return w.currentText()
        if isinstance(w,QLineEdit):return w.text().strip()
        return w.value()
    def fetch_models(self,section):
        url=self.value(section,'base_url');key=self.value(section,'api_key');self.status.setText('モデル一覧取得中…')
        def work():
            try:
                check_url(url);headers={'Accept':'application/json'}
                if key:headers['Authorization']='Bearer '+key
                data=read_backend(Request(url.rstrip('/')+'/models',headers=headers),timeout=10,limit=2*1024*1024,label='Models')
                models=[x['id'] for x in json.loads(data)['data'] if isinstance(x.get('id'),str)]
                self.models_ready.emit((section,models),'')
            except Exception as e:self.models_ready.emit(None,type(e).__name__+': モデル一覧取得失敗')
        threading.Thread(target=work,daemon=True).start()
    def show_models(self,result,error):
        if error:self.status.setText(error);return
        section,models=result;w=self.fields[section,'model'];old=w.currentText();w.clear();w.addItems(models);w.setCurrentText(old or (models[0] if models else ''));self.status.setText(f'{len(models)} モデル取得')
    def save(self):
        data=deepcopy(self.owner.config)
        for section,key in self.fields:data.setdefault(section,{})[key]=self.value(section,key)
        try:validate_config(data);write_config(CONFIG,data)
        except (ValueError,TypeError,OSError) as e:QMessageBox.warning(self,'設定エラー',str(e));return
        self.owner.config.update({k:data[k] for k in self.sections});self.accept();QMessageBox.information(self.owner,'設定保存','再起動後に反映されます．')

class PoseRecoverySettings(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setModal(False);self.setWindowTitle('Engine 自律モーション');self.resize(620,220)
        layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form)
        self.mode=QComboBox();self.mode.addItem('OFF','off');self.mode.addItem('自動立位復帰','recovery');self.mode.addItem('自律モーション','autonomous');form.addRow('モード',self.mode)
        self.policy=QLineEdit();self.policy.setMaxLength(2000);form.addRow('行動指針',self.policy)
        self.status=QLabel('連続動作認識と姿勢送信を有効にしてください．Motion LLMはEngine管理画面で設定します．');self.status.setWordWrap(True);layout.addWidget(self.status)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons);buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject);self.refresh()
    def refresh(self):
        values={**DEFAULTS['motion_api'],**self.owner.config.get('motion_api',{})};self.mode.setCurrentIndex(self.mode.findData(values['behavior_mode']));self.policy.setText(values['behavior_policy'])
    def save(self):
        values={'behavior_mode':self.mode.currentData(),'behavior_policy':self.policy.text().strip()};data=deepcopy(self.owner.config);data['motion_api'].update(values)
        try:validate_config(data);write_config(CONFIG,data)
        except (ValueError,TypeError,OSError) as e:QMessageBox.warning(self,'設定エラー',str(e));return
        self.owner.ctl.idle_return.update_settings(values);self.owner.config['motion_api'].update(values);self.accept()
