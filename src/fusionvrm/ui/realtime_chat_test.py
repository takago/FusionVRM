"""Independent Realtime test session; never opens a microphone."""
import base64
import time
import queue
from PySide6.QtCore import Signal, QTimer, Qt
from PySide6.QtWidgets import QWidget,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,QCheckBox,QMessageBox
from fusionvrm.realtime.realtime_client import Transport, endpoint, text_turn, RecentIds
from fusionvrm.audio.realtime_audio import AudioIO
from fusionvrm.realtime.realtime_character import RealtimeCharacter
from fusionvrm.realtime.realtime_status import RealtimeStatus
from fusionvrm.realtime.preamble import PlaybackGate
from fusionvrm.realtime.conversation_log import ConversationLog
from fusionvrm.ui.log_tabs import LogTabs
from fusionvrm.core.log_buffer import LogBuffer

class BoardChat(QWidget):
    received=Signal(object,object)
    finished=Signal(object,str)
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.transport=None;self.audio=None;self.ready=False;self.busy=False;self.deadline=0
        self.character=RealtimeCharacter(owner);self.response=None;self.last_diag=0;self.blocked=RecentIds()
        self.preamble=PlaybackGate()
        self.progress=RealtimeStatus(owner.show_realtime_status)
        layout=QVBoxLayout(self);row=QHBoxLayout();layout.addLayout(row)
        self.connect_button=QPushButton('接続');row.addWidget(self.connect_button);self.connect_button.clicked.connect(self.toggle)
        self.status=QLabel('未接続');row.addWidget(self.status,1)
        self.log=ConversationLog();self.system_log=LogBuffer();self.log_tabs=LogTabs(self.log,self.system_log,self);layout.addWidget(self.log_tabs)
        self.voice=QCheckBox('回答を音声でも再生する');layout.addWidget(self.voice)
        row=QHBoxLayout();layout.addLayout(row);self.input=QLineEdit();self.input.setPlaceholderText('Realtime Chatへの指示');row.addWidget(self.input,1)
        self.send_button=QPushButton('送信');row.addWidget(self.send_button);self.send_button.clicked.connect(self.send);self.input.returnPressed.connect(self.send)
        row=QHBoxLayout();layout.addLayout(row)
        self.cancel_button=QPushButton('応答を中断');row.addWidget(self.cancel_button);self.cancel_button.clicked.connect(self.cancel_response)
        reset=QPushButton('会話をリセット');row.addWidget(reset);reset.clicked.connect(self.reset_session)
        
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False);button.setDefault(False)
        self.received.connect(self.on_realtime_event);self.finished.connect(self.on_finished)
        self.timer=QTimer(self);self.timer.setInterval(20);self.timer.timeout.connect(self.tick);self.refresh()
    def refresh(self):
        self.connect_button.setText('切断' if self.transport else '接続');self.send_button.setEnabled(self.ready and not self.busy and not (self.audio and self.audio.state()[0]));self.voice.setEnabled(not self.busy);self.cancel_button.setEnabled(bool(self.transport and (self.busy or (self.audio and self.audio.state()[0]))))
    def toggle(self):
        if getattr(self.owner,'character_switching',False):return
        if self.transport:self.disconnect();return
        d=self.owner.realtime_instance();cfg=d.config();cfg['text_test']=True
        try:
            if not cfg['api_key']:raise ValueError('リアルタイムチャット設定でAPIキーを入力してください')
            if endpoint(cfg['url'],cfg['model']).startswith('ws://') and QMessageBox.question(self,'暗号化なし','APIキーとテキストを暗号化せず送信します．接続しますか？')!=QMessageBox.StandardButton.Yes:return
            tools=None
            if cfg.get('function_calling'):
                from fusionvrm.mcp.control_server import create_mcp
                from fusionvrm.mcp.realtime_tools import LocalTools
                tools=LocalTools(create_mcp(self.owner.ctl,realtime=True),camera_request=self.owner.request_vision_capture,media_tools=self.owner.media_tools,camera_enabled=self.owner.camera_tool_enabled())
            cfg['local_preamble_gate']=True
            transport=Transport(cfg,cfg['api_key'],self.received.emit,self.finished.emit,tools=tools)
            self.owner.set_mode('idle');self.character.start();self.response=None;self.blocked.clear();self.progress.clear()
            self.transport=transport;self.deadline=time.monotonic()+15;self.status.setText('接続中');self.log.clear();self.transport.start();self.timer.start();self.refresh()
        except Exception as e:self.disconnect(str(e))
    def reset_session(self):
        if self.transport:
            self.disconnect();self.toggle()
        else:self.log.clear()
    def disconnect(self,message='未接続'):
        self.preamble.clear()
        t=self.transport;self.transport=None
        if t:t.stop();self.progress.clear()
        self.timer.stop();self.ready=False;self.busy=False;self.response=None
        if self.audio:
            try:self.audio.close()
            except Exception as e:self.system_log.appendPlainText(str(e))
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
            self.progress.begin(self.voice.isChecked())
            for e in text_turn(text,self.voice.isChecked()):self.transport.send(e)
            self.character.user(text,source='Text test',explicit_motion=not bool(self.transport.tools));self.log.append_user(text);self.input.clear();self.busy=True;self.deadline=time.monotonic()+120;self.status.setText('応答待ち');self.refresh()
        except Exception as e:self.disconnect(str(e))
    def cancel_response(self):
        if not self.transport:return
        if not self.busy and self.audio and self.audio.state()[0]:
            if self.response:self.blocked.add(self.response)
            self.character.boundary();self.interrupt_audio(self.transport);self.progress.clear()
            self.status.setText('音声再生を中断しました');self.owner.show_cancel_notice();self.refresh();return
        try:self.transport.cancel_response();self.status.setText('中断要求を送信中')
        except queue.Full:self.system_log.appendPlainText('中断要求を送信できませんでした．制御キュー満杯')
    def interrupt_audio(self,t):
        self.preamble.clear()
        if self.audio:
            for event in self.audio.interrupt(self.response):
                try:t.send(event)
                except queue.Full:self.system_log.appendPlainText('制御送信キュー満杯')
    def on_realtime_event(self,t,e):
        vision=getattr(self.owner,'vision',None)
        if vision:vision.on_event(t,e)
        if t is not self.transport:return
        kind=e.get('type')
        if kind=='local.response_cancelled':
            if e.get('response_id'):self.blocked.add(e['response_id'])
            if self.response:self.blocked.add(self.response)
            self.busy=False;self.progress.clear();self.character.boundary()
            self.interrupt_audio(t);self.response=None
            self.status.setText('応答の中断要求を処理しました');self.owner.show_cancel_notice();self.refresh();return
        rid=e.get('response_id') or (e.get('response') or {}).get('id')
        if rid in self.blocked:return
        if self.busy and kind.startswith('response.') and (rid is None or rid==self.response or kind=='response.created'):
            self.deadline=time.monotonic()+180
        self.progress.event(e)
        if kind=='local.tool_retry':self.status.setText(f"やり直しています（{e.get('attempt',0)}/2）")
        elif kind=='local.tool_failed':self.preamble.clear();self.status.setText('ツール実行失敗')
        elif kind=='local.tool_recovered':self.status.setText('回答を準備中')
        elif kind=='session.updated':
            if not self.ready:self.ready=True;self.status.setText('接続中')
        elif kind=='response.created':
            self.character.boundary();self.response=e.get('response',{}).get('id');self.text_stream=None
        elif kind in ('response.output_text.delta','response.output_audio_transcript.delta'):
            if e.get('response_id')!=self.response:return
            if not getattr(self,'text_stream',None):self.text_stream=kind
            if self.text_stream!=kind:return
            self.character.delta(e.get('delta') or '')
            self.log.delta(rid,e.get('delta') or '')
        elif kind=='response.output_audio.delta' and self.audio:
            if e.get('response_id')!=self.response:return
            try:
                raw=base64.b64decode(e['delta'],validate=True)
                if len(raw)%2 or len(raw)>48000*120:raise ValueError('音声データエラー')
                self.audio.write(raw,response_id=rid,item_id=e.get('item_id'),content_index=e.get('content_index',0))
            except Exception as ex:self.system_log.appendPlainText("音声チャンク破棄: "+type(ex).__name__);return
        elif kind=='response.done':
            r=e.get('response',{})
            if r.get('id')!=self.response:return
            if e.get('local_playback_gate'):self.preamble.arm(e['local_playback_gate'])
            if r.get('status') in ('cancelled','failed'):
                self.character.boundary()
                self.interrupt_audio(t)
            else:self.character.flush()
            self.busy=bool(e.get('local_tools_pending'));self.deadline=time.monotonic()+180;self.status.setText('ツール実行中' if self.busy else '応答終了：'+r.get('status',''))
        elif kind=='response.function_call_arguments.done':self.system_log.appendPlainText('ツール呼び出し：'+str(e.get('name','')))
        elif kind=='error':
            self.system_log.appendPlainText('エラー：'+str(e.get('error',{}).get('message','')))
            if not self.ready:self.disconnect('エラー')
            else:
                self.busy=False;self.response=None;self.character.boundary()
                self.interrupt_audio(t)
                self.status.setText('エラー（接続維持）');self.refresh()
            self.progress.set('error',new=True);return
        self.refresh()
    def on_finished(self,t,msg):
        if t is self.transport:self.disconnect(msg);self.progress.set('error',new=True)
    def tick(self):
        self.preamble.tick(self.audio)
        if (not self.ready or self.busy) and time.monotonic()>self.deadline:self.disconnect('タイムアウト');self.progress.set('error',new=True)
        elif self.audio:
            try:
                self.audio.check()
                while True:
                    try:self.system_log.appendPlainText(self.audio.notes.get_nowait())
                    except queue.Empty:break
                if time.monotonic()-self.last_diag>=30:
                    self.last_diag=time.monotonic();d=self.audio.diagnostics()
                    if d['queued_seconds']>=1 or d['dropped_seconds']:self.system_log.appendPlainText(f"音声キュー: 未再生 {d['queued_seconds']:.1f}秒 / 最大蓄積 {d['peak_seconds']:.1f}秒 / 自動破棄 {d['dropped_seconds']:.1f}秒")
                playing,level=self.audio.state();self.character.mouth(level if playing else 0)
                if playing:self.progress.playing()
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

    def keyPressEvent(self, event):
        # QLineEdit handles committed Enter itself; unhandled Enter must never
        # activate a dialog button (including during IME conversion).
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept();return
        super().keyPressEvent(event)

    def done(self, result):
        self.chat.disconnect()
        super().done(result)

    def closeEvent(self, event):
        self.chat.disconnect()
        super().closeEvent(event)
