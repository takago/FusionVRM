"""Independent Realtime test session; never opens a microphone."""
import base64
import time
from PySide6.QtCore import Signal, QTimer
from PySide6.QtWidgets import QWidget,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QPlainTextEdit,QLineEdit,QCheckBox,QMessageBox
from realtime_client import Transport, endpoint, text_turn
from realtime_audio import AudioIO
from realtime_character import RealtimeCharacter

class BoardChat(QWidget):
    received=Signal(object,object)
    finished=Signal(object,str)
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.transport=None;self.audio=None;self.ready=False;self.busy=False;self.deadline=0
        self.character=RealtimeCharacter(owner);self.response=None
        layout=QVBoxLayout(self);row=QHBoxLayout();layout.addLayout(row)
        self.connect_button=QPushButton('接続');row.addWidget(self.connect_button);self.connect_button.clicked.connect(self.toggle)
        self.status=QLabel('未接続');row.addWidget(self.status,1)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(500);layout.addWidget(self.log)
        self.voice=QCheckBox('回答を音声でも再生する');layout.addWidget(self.voice)
        row=QHBoxLayout();layout.addLayout(row);self.input=QLineEdit();self.input.setPlaceholderText('Realtime Chatへの指示');row.addWidget(self.input,1)
        self.send_button=QPushButton('送信');row.addWidget(self.send_button);self.send_button.clicked.connect(self.send);self.input.returnPressed.connect(self.send)
        row=QHBoxLayout();layout.addLayout(row)
        reset=QPushButton('会話をリセット');row.addWidget(reset);reset.clicked.connect(self.reset_session)
        clear=QPushButton('ログをクリア');row.addWidget(clear);clear.clicked.connect(self.log.clear)
        self.received.connect(self.on_realtime_event);self.finished.connect(self.on_finished)
        self.timer=QTimer(self);self.timer.setInterval(20);self.timer.timeout.connect(self.tick);self.refresh()
    def refresh(self):
        self.connect_button.setText('切断' if self.transport else '接続');self.send_button.setEnabled(self.ready and not self.busy and not (self.audio and self.audio.state()[0]));self.voice.setEnabled(not self.busy)
    def toggle(self):
        if getattr(self.owner,'character_switching',False):return
        if self.transport:self.disconnect();return
        d=self.owner.realtime_instance();cfg=d.config();cfg['text_test']=True
        try:
            if not cfg['api_key']:raise ValueError('リアルタイムチャット設定でAPIキーを入力してください')
            if endpoint(cfg['url'],cfg['model']).startswith('ws://') and QMessageBox.question(self,'暗号化なし','APIキーとテキストを暗号化せず送信します．接続しますか？')!=QMessageBox.StandardButton.Yes:return
            transport=Transport(cfg,cfg['api_key'],self.received.emit,self.finished.emit)
            self.owner.set_mode('idle');self.character.start();self.response=None
            self.transport=transport;self.deadline=time.monotonic()+15;self.status.setText('接続中');self.log.clear();self.transport.start();self.timer.start();self.refresh()
        except Exception as e:self.disconnect(str(e))
    def reset_session(self):
        if self.transport:
            self.disconnect();self.toggle()
        else:self.log.clear()
    def disconnect(self,message='未接続'):
        t=self.transport;self.transport=None
        if t:t.stop()
        self.timer.stop();self.ready=False;self.busy=False;self.response=None
        if self.audio:
            try:self.audio.close()
            except Exception as e:self.log.appendPlainText(str(e))
            finally:self.audio=None
        self.character.stop();self.status.setText(message);self.refresh()
    def send(self):
        text=self.input.text().strip()
        if not self.ready or self.busy or not text or (self.audio and self.audio.state()[0]):return
        try:
            if self.audio:self.audio.close();self.audio=None
            if self.voice.isChecked():
                d=self.owner.realtime_instance()
                if d.transport:raise ValueError('音声会話を停止してから音声応答を有効にしてください')
                self.audio=AudioIO(speaker=d.devices['speaker'].currentData(),capture=False);self.audio.start()
            for e in text_turn(text,self.voice.isChecked()):self.transport.send(e)
            self.character.user(text,source='Text test');self.log.appendPlainText('User：'+text);self.input.clear();self.busy=True;self.deadline=time.monotonic()+120;self.status.setText('応答待ち');self.refresh()
        except Exception as e:self.disconnect(str(e))
    def on_realtime_event(self,t,e):
        if t is not self.transport:return
        kind=e.get('type')
        if kind=='session.updated':self.ready=True;self.status.setText('接続中')
        elif kind=='response.created':
            self.character.boundary();self.response=e.get('response',{}).get('id');self.log.appendPlainText('AI：')
        elif kind in ('response.output_text.delta','response.output_audio_transcript.delta'):
            if e.get('response_id')!=self.response:return
            self.character.delta(e.get('delta') or '')
            c=self.log.textCursor();c.movePosition(c.MoveOperation.End);c.insertText(e.get('delta',''));self.log.setTextCursor(c)
        elif kind=='response.output_audio.delta' and self.audio:
            if e.get('response_id')!=self.response:return
            try:
                raw=base64.b64decode(e['delta'],validate=True)
                if len(raw)%2 or len(raw)>48000*120:raise ValueError('音声データエラー')
                self.audio.write(raw)
            except Exception as ex:self.disconnect(str(ex));return
        elif kind=='response.done':
            r=e.get('response',{})
            if r.get('id')!=self.response:return
            if r.get('status') in ('cancelled','failed'):
                self.character.boundary()
                if self.audio:self.audio.clear()
            else:self.character.flush()
            self.busy=False;self.status.setText('応答終了：'+r.get('status',''))
        elif kind=='response.function_call_arguments.done':self.log.appendPlainText('ツール呼び出し：'+str(e.get('name','')))
        elif kind=='error':
            self.log.appendPlainText('エラー：'+str(e.get('error',{}).get('message','')));self.disconnect('エラー');return
        self.refresh()
    def on_finished(self,t,msg):
        if t is self.transport:self.disconnect(msg)
    def tick(self):
        if (not self.ready or self.busy) and time.monotonic()>self.deadline:self.disconnect('タイムアウト')
        elif self.audio:
            try:
                self.audio.check()
                playing,level=self.audio.state();self.character.mouth(level if playing else 0)
                if not self.busy and not playing:self.audio.close();self.audio=None;self.character.mouth(0)
                self.refresh()
            except Exception as e:self.disconnect(str(e))


class RealtimeChatTest(QDialog):
    """Standalone test window; closing it ends only its own session."""
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle('Realtime Chatテスト')
        self.resize(620, 460)
        layout = QVBoxLayout(self)
        self.chat = BoardChat(owner)
        layout.addWidget(self.chat)

    def done(self, result):
        self.chat.disconnect()
        super().done(result)

    def closeEvent(self, event):
        self.chat.disconnect()
        super().closeEvent(event)
