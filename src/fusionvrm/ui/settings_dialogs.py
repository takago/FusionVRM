"""Settings editors. Backend changes take effect on restart; notifications on reconnect."""
from copy import deepcopy
import json
import secrets
import threading
import time
from urllib.request import Request
from PySide6.QtCore import Signal, QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QHBoxLayout,QLineEdit,
    QCheckBox,QComboBox,QSpinBox,QDoubleSpinBox,QPushButton,QLabel,QMessageBox,
    QDialogButtonBox,QApplication,QScrollArea,QWidget)
from fusionvrm.core.config_store import DEFAULTS, validate_config, check_url, write_config, CONFIG
from fusionvrm.realtime.realtime_client import DEFAULTS as RT_DEFAULTS
from fusionvrm.realtime.realtime_preferences import preferences
from fusionvrm.network.backend_http import read_backend

class BackendSettings(QDialog):
    models_ready=Signal(object,str)
    def __init__(self,owner,kind):
        super().__init__(owner);self.owner=owner;self.kind=kind;self.fields={}
        self.setWindowTitle('LLM・STT設定' if kind=='llm' else 'Text-to-VRMA設定');self.resize(620,620)
        layout=QVBoxLayout(self);scroll=QScrollArea();scroll.setWidgetResizable(True);layout.addWidget(scroll);panel=QWidget();scroll.setWidget(panel);form=QFormLayout(panel)
        self.sections=('llm','stt','autonomous','expression','mcp','websocket','debug') if kind=='llm' else ('text_to_vrma',)
        labels={'llm':'LLM','stt':'STT','autonomous':'AIモーション','expression':'表情','mcp':'ローカルMCP','websocket':'WebSocket','debug':'診断ログ','text_to_vrma':'Text-to-VRMA'}
        names={'enabled':'有効','api_key':'APIキー','base_url':'API Base URL','url':'API URL','model':'モデル','timeout':'タイムアウト（秒）','temperature':'Temperature','reasoning_effort':'Reasoning effort','language':'言語','engine':'エンジン','duration':'生成時間（秒）','motion_enabled':'自律モーション生成','emotion_enabled':'自律表情','host':'待ち受け（localhostのみ）','port':'ポート','pose_conditioning':'現在の姿勢から生成（ARDY）','idle_return':'自然な立ち姿への自動復帰（ARDY）','idle_return_delay':'自動復帰の待機時間（秒）'}
        for section in self.sections:
            form.addRow(QLabel('<b>'+labels[section]+'</b>'))
            values={**DEFAULTS[section],**owner.config.get(section,{})}
            for key,default in DEFAULTS[section].items():
                if key in ('motion_cache','disposable') or key.startswith('idle_return'):continue
                value=values[key]
                if isinstance(default,bool):w=QCheckBox();w.setChecked(bool(value))
                elif key=='model' and section in ('llm','stt'):w=QComboBox();w.setEditable(True);w.setCurrentText(str(value))
                elif key in ('engine','reasoning_effort','motion_frequency'):
                    options={'engine':['openai','claude','codex','ardy'],'reasoning_effort':['none','low','medium','high','auto'],'motion_frequency':['low','normal','high']}[key];w=QComboBox();w.addItems(options);w.setCurrentText(str(value))
                elif isinstance(default,int):w=QSpinBox();w.setRange(1,65535);w.setValue(int(value))
                elif isinstance(default,float):w=QDoubleSpinBox();w.setDecimals(3);w.setRange(1,300) if key=='idle_return_delay' else w.setRange(0,1800);w.setValue(float(value))
                else:
                    w=QLineEdit(str(value))
                    if key=='api_key':w.setEchoMode(QLineEdit.EchoMode.Password)
                    if key=='host':w.setReadOnly(True)
                self.fields[section,key]=w;form.addRow(names.get(key,key),w)
            if section in ('llm','stt'):
                b=QPushButton('モデル一覧取得・接続確認');b.clicked.connect(lambda _,s=section:self.fetch_models(s));form.addRow(b)
        if kind=='motion':
            motion_help = QLabel('姿勢指定・自動復帰には対応版が必要です．'
                '旧版では姿勢指定と自動復帰をOFFにしてください．自動復帰は「設定」→「姿勢復元設定…」で調整できます．')
            motion_help.setWordWrap(True)
            form.addRow(motion_help)
            server_link = QLabel('<a href="https://github.com/takago/text-to-vrma">推奨モーション生成サーバ（Docker Compose対応）</a>')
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
        super().__init__(owner);self.owner=owner;self.setModal(False);self.setWindowTitle('姿勢復元設定');self.resize(650,420)
        self.pose_future=None;self.pose_deadline=0.
        self.pose_timer=QTimer(self);self.pose_timer.setInterval(50);self.pose_timer.timeout.connect(self.poll_pose)
        self.finished.connect(self.cancel_pose)
        self.fields={};self.defaults=DEFAULTS['text_to_vrma'];values={**self.defaults,**owner.config.get('text_to_vrma',{})}
        layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form)
        self.fields['idle_return']=QCheckBox('自動姿勢復元を有効にする');form.addRow(self.fields['idle_return'])
        def number(key,label,lo,hi):
            w=QDoubleSpinBox();w.setDecimals(2);w.setRange(lo,hi);w.setSingleStep(.5);w.setSuffix(' 秒');self.fields[key]=w;form.addRow(label,w)
        number('idle_return_delay','モーション終了後の待機時間',1,300)
        for kind,label in (('standing','立位からの復元'),('other','非立位からの復元')):
            form.addRow(QLabel('<b>'+label+'</b>'))
            key='idle_return_'+kind+'_prompt';w=QLineEdit();w.setMaxLength(4000);self.fields[key]=w;form.addRow('プロンプト',w)
            number('idle_return_'+kind+'_duration','モーションの長さ',1,10)
        self.load_values(values)
        help_text=QLabel('ARDYと現在姿勢からの生成が有効な場合に動作します．終点姿勢は指定しません．保存すると即時反映します．')
        help_text.setWordWrap(True);layout.addWidget(help_text)
        self.status=QLabel('姿勢判定テストで現在の骨格を確認できます．');self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();layout.addLayout(row)
        self.test=QPushButton('姿勢判定テスト');self.test.clicked.connect(self.test_pose);row.addWidget(self.test)
        now=QPushButton('今すぐ復元（保存済み設定）');now.clicked.connect(self.restore_now);row.addWidget(now)
        reset=QPushButton('初期値に戻す');reset.clicked.connect(lambda:self.load_values(self.defaults));row.addWidget(reset)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Apply|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons)
        buttons.accepted.connect(lambda:self.save(True));buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(lambda:self.save(False));buttons.rejected.connect(self.reject)
    def load_values(self,values):
        for key,w in self.fields.items():
            value=values[key]
            if isinstance(w,QCheckBox):w.setChecked(value)
            elif isinstance(w,QLineEdit):w.setText(value)
            else:w.setValue(float(value))
    def values(self):
        return {key:w.isChecked() if isinstance(w,QCheckBox) else w.text().strip() if isinstance(w,QLineEdit) else w.value() for key,w in self.fields.items()}
    def save(self,close):
        values=self.values();data=deepcopy(self.owner.config);data.setdefault('text_to_vrma',{}).update(values)
        try:validate_config(data);write_config(CONFIG,data)
        except (ValueError,TypeError,OSError) as e:QMessageBox.warning(self,'設定エラー',str(e));return
        self.owner.config.setdefault('text_to_vrma',{}).update(values)
        self.owner.ctl.idle_return.update_settings(values)
        self.status.setText('保存しました．')
        if close:self.accept()
    def refresh(self):
        self.cancel_pose()
        self.load_values({**self.defaults,**self.owner.config.get('text_to_vrma',{})})
        self.status.setText('姿勢判定テストで現在の骨格を確認できます．')
    def cancel_pose(self, *_):
        self.pose_timer.stop()
        if self.pose_future is not None:self.pose_future.cancel()
        self.pose_future=None
        self.test.setEnabled(True)
    def test_pose(self):
        if self.pose_future is not None:return
        self.test.setEnabled(False);self.status.setText('姿勢取得中…')
        try:
            # Same renderer command as automatic recovery, without a blocking wait
            # or a worker thread. The Qt event loop must service WebChannel replies.
            self.pose_future=self.owner.ctl.submit('get_body_pose')
            self.pose_deadline=time.monotonic()+8
            self.pose_timer.start()
        except Exception as exc:
            self.cancel_pose();self.show_pose(None,str(exc))
    def poll_pose(self):
        f=self.pose_future
        if f is None:return
        if not f.done():
            if time.monotonic()>=self.pose_deadline:
                self.cancel_pose();self.show_pose(None,'姿勢取得タイムアウト（VRMの表示・接続状態を確認してください）')
            return
        self.pose_timer.stop();self.pose_future=None
        try:
            state=f.result()  # Already completed; never block the GUI thread.
            if not state.get('ok') or not isinstance(state.get('pose'),dict):
                raise RuntimeError(state.get('error','現在の姿勢を取得できません'))
        except Exception as exc:self.show_pose(None,str(exc))
        else:self.show_pose(state,'')
    def show_pose(self,state,error):
        self.test.setEnabled(True)
        p=state.get('posture') if state else None
        if error or not isinstance(p,dict) or not isinstance(p.get('standing'),bool):self.status.setText('姿勢判定不可: '+(error or '骨格情報が不足しています'));return
        label='立位' if p['standing'] else '非立位';kind='standing' if p['standing'] else 'other'
        prompt=self.values()['idle_return_'+kind+'_prompt']
        self.status.setText(f"{label} / 腰の高さ {p['hipHeightRatio']*100:.1f}% / 胴体の傾斜 {p['torsoTiltDeg']:.1f}°\n選択プロンプト（編集中）: {prompt}")
    def restore_now(self):
        if self.owner.ctl.idle_return.request_now():self.status.setText('復元を受け付けました．操作中は延期または見送りになります．診断ログで確認できます．')
        else:self.status.setText('復元できません．ARDY・姿勢指定・自動復元の有効化と，動作や生成が終了していることを確認してください．')

class ProactiveSettings(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setWindowTitle('能動通知設定');self.resize(520,280)
        cfg=preferences(RT_DEFAULTS,owner.config.get('realtime',{}));layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form)
        self.enabled=QCheckBox('能動通知を有効にする');self.enabled.setChecked(cfg['proactive']);layout.addWidget(self.enabled)
        self.interrupt=QCheckBox('Critical通知によるAI応答の中断を許可');self.interrupt.setChecked(cfg['proactive_interrupt']);layout.addWidget(self.interrupt)
        self.host=QComboBox();self.host.addItems(['127.0.0.1','0.0.0.0']);self.host.setCurrentText(cfg['proactive_host']);form.addRow('待ち受けアドレス',self.host)
        self.port=QSpinBox();self.port.setRange(1024,65535);self.port.setValue(cfg['proactive_port']);form.addRow('ポート',self.port)
        self.token=QLineEdit(cfg['proactive_token'] or secrets.token_urlsafe(24));self.token.setEchoMode(QLineEdit.EchoMode.Password);form.addRow('APIキー',self.token)
        row=QHBoxLayout();layout.addLayout(row);show=QCheckBox('表示');show.toggled.connect(lambda v:self.token.setEchoMode(QLineEdit.EchoMode.Normal if v else QLineEdit.EchoMode.Password));row.addWidget(show)
        for title,fn in [('コピー',lambda:QApplication.clipboard().setText(self.token.text())),('再生成',lambda:self.token.setText(secrets.token_urlsafe(24)))]:
            b=QPushButton(title);b.clicked.connect(fn);row.addWidget(b)
        warning=QLabel('HTTPは暗号化されません．外部受信は信頼できるLAN・VPN内に限定してください．保存後，再接続すると反映されます．');warning.setWordWrap(True);layout.addWidget(warning)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons);buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject)
    def save(self):
        token=self.token.text().strip()
        if len(token)<16 or any(ord(c)<33 or ord(c)>126 for c in token):QMessageBox.warning(self,'設定エラー','16文字以上の有効なAPIキーを入力してください．');return
        data=deepcopy(self.owner.config);data.setdefault('realtime',{}).update(proactive=self.enabled.isChecked(),proactive_interrupt=self.interrupt.isChecked(),proactive_host=self.host.currentText(),proactive_port=self.port.value(),proactive_token=token)
        try:write_config(CONFIG,data)
        except OSError as e:QMessageBox.warning(self,'保存失敗',str(e));return
        self.owner.config['realtime']=data['realtime'];self.accept()

class NoticeTest(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setWindowTitle('能動通知テスト');layout=QVBoxLayout(self);self.priority=QComboBox();self.priority.addItems(['low','normal','high','critical']);self.priority.setCurrentText('normal');layout.addWidget(self.priority);self.message=QLineEdit('通知テストです．');layout.addWidget(self.message);b=QPushButton('通知送信');b.clicked.connect(self.send);layout.addWidget(b);self.status=QLabel();layout.addWidget(self.status)
    def send(self):
        d=self.owner.active_realtime()
        if not d or not d.transport or not d.transport.notifications or not d.ready:self.status.setText('能動通知を有効にしてチャットを開始してください．');return
        try:d.transport.notifications.submit({'source':'local-test','priority':self.priority.currentText(),'message':self.message.text(),'expires_in':120})
        except (ValueError,OverflowError) as e:self.status.setText(str(e))
        else:self.status.setText('テスト通知を受け付けました．')
