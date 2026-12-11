"""Realtime chat using PortAudio streams."""
from fusionvrm.realtime import session_audio
import os
import time
import queue
import threading
from collections import deque
from fusionvrm.audio.chat_capture import ChatCapture
from fusionvrm.audio.voice_isolation import VoiceIsolation, SAMPLE, record_sample, save_sample
from PySide6.QtCore import QTimer, Signal, Qt
from fusionvrm.audio.realtime_audio import AudioIO, devices as audio_devices
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLineEdit,QCheckBox,QComboBox,QSpinBox,QDoubleSpinBox,QPushButton,QLabel,QHBoxLayout,QMessageBox)
from fusionvrm.realtime.realtime_client import DEFAULTS,Transport,endpoint,RecentIds
from fusionvrm.realtime.realtime_preferences import preferences
from fusionvrm.character.character_profiles import session_config, common_config
from fusionvrm.realtime.realtime_character import RealtimeCharacter
from fusionvrm.realtime.realtime_status import RealtimeStatus
from fusionvrm.realtime.preamble import PlaybackGate
from fusionvrm.realtime.conversation_log import ConversationLog
from fusionvrm.core.log_buffer import LogBuffer
from fusionvrm.audio.audio_device_diagnostics import AudioDeviceTest

class RealtimeDialog(QDialog):
    event_received=Signal(object,object)
    transport_finished=Signal(object,str)
    enrollment_finished=Signal(str)
    def __init__(self,window):
        super().__init__(window);self.window=window;self.ctl=window.ctl;self.setWindowTitle('リアルタイムチャット設定');self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True);self.resize(650,780)
        self.event_server=None;self.capture_worker=None;self.isolation=None;self.enrolling=False;self.transport=None;self.audio=None;self.ready=False;self.listening=False;self.response=None;self.blocked=RecentIds();self.last_diag=0;self.item=None;self.response_done=False;self.was_playing=False;self.owns_audio=False
        self.mic_muted=False;self.notice_history=deque(maxlen=100);self.notice_playback=False;self.notice_received_at=0.;self.notice_priority=''
        self.character=RealtimeCharacter(window)
        self.preamble=PlaybackGate()
        self.progress=RealtimeStatus(window.show_realtime_status)
        cfg=preferences(DEFAULTS,window.config.get('realtime',{}));layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form);self.fields={}
        for key,label in [('url','接続先URL'),('model','Realtimeモデル')]:
            w=QLineEdit(str(cfg[key]));self.fields[key]=w;form.addRow(label,w)
        self.key=QLineEdit(cfg['api_key'] or os.getenv('VRM_REALTIME_API_KEY',''));self.key.setEchoMode(QLineEdit.EchoMode.Password);form.addRow('APIキー',self.key)
        self.devices={}
        for key,label,capture in [('mic','マイク',True),('speaker','スピーカー',False)]:
            w=QComboBox();w.addItem('OSの既定デバイス',None)
            try:
                for name,index in audio_devices(capture):w.addItem(name,index)
            except Exception as e:w.addItem('デバイス列挙エラー: '+str(e),None)
            selected=cfg.get(key+'_device','');idx=w.findText(selected) if selected else 0
            if idx>0:w.setCurrentIndex(idx)
            self.devices[key]=w;form.addRow(label,w)
        self.test_button=QPushButton('音声デバイステスト'); self.test_button.clicked.connect(self.test_audio); form.addRow(self.test_button)
        for key,label,lo,hi in [('threshold','VAD閾値',.01,.99),('speech_start_ms','発話開始（ms）',32,1000),('prefix_padding_ms','発話前保持（ms）',0,1000),('silence_duration_ms','発話終了（ms）',100,3000)]:
            w=QDoubleSpinBox() if key=='threshold' else QSpinBox();w.setRange(lo,hi)
            if key=='threshold':w.setSingleStep(.05)
            w.setValue(cfg[key]);self.fields[key]=w;form.addRow(label,w)
        for key,label in [('function_calling','Function Calling（ローカルのボード・身体操作を許可）'),('interrupt','発話開始による割り込み'),('mute_playback','再生中はマイク送信を抑止（エコー対策）'),('aec','WebRTC AEC3（全二重対話）'),('aec_monitor','PC再生音もエコー除去する'),('voxlock','VoxLock（登録話者のみ抽出）')]:
            w=QCheckBox(label);w.setChecked(cfg[key]);self.fields[key]=w;layout.addWidget(w)
        device=QComboBox()
        for label,value in [('自動（CUDA優先）','auto'),('CPU（INT8）','cpu'),('CUDA（FP32）','cuda')]:device.addItem(label,value)
        device.setCurrentIndex(max(0,device.findData(cfg.get('voxlock_device','auto'))));self.fields['voxlock_device']=device;form.addRow('VoxLock推論デバイス',device)
        gpu_index=QSpinBox();gpu_index.setRange(0,63);gpu_index.setValue(int(cfg.get('voxlock_gpu_index',0)));self.fields['voxlock_gpu_index']=gpu_index;form.addRow('CUDAデバイス番号',gpu_index)
        self.fields['aec_monitor_source']=QLineEdit(str(cfg['aec_monitor_source']));form.addRow('AEC参照モニター（default / .monitor名）',self.fields['aec_monitor_source'])
        self.fields['aec_delay']=QSpinBox();self.fields['aec_delay'].setRange(-200,200);self.fields['aec_delay'].setValue(cfg['aec_delay']);form.addRow('AEC遅延補正（ms）',self.fields['aec_delay'])
        self.fields['aec'].toggled.connect(lambda enabled:self.fields['mute_playback'].setEnabled(not enabled))
        self.fields['mute_playback'].setEnabled(not cfg['aec'])
        def update_monitor(*args):
            enabled=self.fields['aec'].isChecked()
            self.fields['aec_monitor'].setEnabled(enabled)
            self.fields['aec_monitor_source'].setEnabled(enabled and self.fields['aec_monitor'].isChecked())
        self.fields['aec'].toggled.connect(update_monitor);self.fields['aec_monitor'].toggled.connect(update_monitor);update_monitor()
        layout.addWidget(QLabel('AEC3有効時はマイク抑止を行いません．無効時は従来の設定を使用します．'))
        enrollment_row=QHBoxLayout();layout.addLayout(enrollment_row)
        self.enrollment_status=QLabel('');enrollment_row.addWidget(self.enrollment_status)
        self.enroll_button=QPushButton('5秒録音・登録');enrollment_row.addWidget(self.enroll_button);self.enroll_button.clicked.connect(self.enroll_voice)
        self.delete_voice_button=QPushButton('登録削除');enrollment_row.addWidget(self.delete_voice_button);self.delete_voice_button.clicked.connect(self.delete_voice)
        self.enrollment_finished.connect(self.finish_enrollment);self.refresh_enrollment()
        row=QHBoxLayout();layout.addLayout(row);self.save_button=QPushButton('設定を保存');row.addWidget(self.save_button);self.save_button.clicked.connect(self.save_settings)
        self.status=QLabel('待機中');self.status.setWordWrap(True);layout.addWidget(self.status);self.log=ConversationLog();self.system_log=LogBuffer()
        self.auto_start=QCheckBox('起動時に前回のチャットモードを復元');self.auto_start.setChecked(bool(window.config.get('realtime_auto_start',False)));layout.addWidget(self.auto_start)
        self.event_received.connect(self.on_event);self.transport_finished.connect(self.on_finished)
        self.timer=QTimer(self);self.timer.setInterval(20);self.timer.timeout.connect(self.tick)
    def refresh_enrollment(self):
        self.enrollment_status.setText('登録済み' if SAMPLE.is_file() else '未登録')
    def enroll_voice(self):
        if self.transport or self.enrolling:return
        if QMessageBox.information(self,'音声登録','OKを押した後，静かな環境で5秒間話し続けてください．',QMessageBox.StandardButton.Ok|QMessageBox.StandardButton.Cancel)!=QMessageBox.StandardButton.Ok:return
        self.enrolling=True;self.set_fields_enabled(False);self.enrollment_status.setText('録音中…')
        mic=self.devices['mic'].currentData()
        def work():
            try:save_sample(record_sample(mic));msg=''
            except Exception as e:msg=str(e)
            self.enrollment_finished.emit(msg)
        threading.Thread(target=work,daemon=True,name='voice-enrollment').start()
    def finish_enrollment(self,msg):
        self.enrolling=False;self.set_fields_enabled(True);self.refresh_enrollment()
        if msg:self.report_error(msg)
    def delete_voice(self):
        if self.transport or self.enrolling:return
        if QMessageBox.question(self,'音声登録','登録音声を削除しますか？')==QMessageBox.StandardButton.Yes:
            try:SAMPLE.unlink(missing_ok=True);self.refresh_enrollment()
            except OSError as e:self.report_error(str(e))
    def test_audio(self):
        if self.transport:return
        mic=self.devices['mic'].currentData()
        speaker=self.devices['speaker'].currentData()
        AudioDeviceTest(self,mic,speaker).exec()
    def config(self):
        return session_config(self.window.config,{**{k:v for k,v in preferences(DEFAULTS,self.window.config.get('realtime',{})).items() if k.startswith('proactive')},**{k:(w.isChecked() if isinstance(w,QCheckBox) else w.text() if isinstance(w,QLineEdit) else w.currentData() if isinstance(w,QComboBox) else w.value()) for k,w in self.fields.items()},'api_key':self.key.text().strip(),**{k+'_device':w.currentText() if w.currentIndex()>0 else '' for k,w in self.devices.items()}})
    def save_settings(self):
        self.window.config['realtime']={**self.window.config.get('realtime',{}),**common_config(self.config())};self.window.config['realtime_auto_start']=self.auto_start.isChecked()
        if self.window.save_view():self.status.setText('設定を保存しました')
        else:self.status.setText('設定の保存に失敗しました')
    def start(self, *, reconnect=False, mic_muted=False):
        if self.transport or self.enrolling:return
        cfg=self.config();key=self.key.text().strip()
        try:
            if not key:raise ValueError('APIキーを入力してください')
            if not reconnect and endpoint(cfg['url'],cfg['model']).startswith('ws://') and QMessageBox.question(self,'暗号化なし','APIキーと音声を暗号化せず送信します．接続しますか？')!=QMessageBox.StandardButton.Yes:return
            mic=self.devices['mic'].currentData();speaker=self.devices['speaker'].currentData()
            tools = session_audio.make_local_tools(self.window, cfg)
            cfg['local_preamble_gate']=True
            cfg['client_audio_turns']=True
            cfg['media_notifications']=bool(self.window.media.cfg['enabled'] and self.window.media.cfg['notify'])
            transport=Transport(cfg,key,self.event_received.emit,self.transport_finished.emit,tools=tools)
            self.window.prepare_realtime()
            self.window.config['realtime']=common_config({k:v for k,v in cfg.items() if k not in ('media_notifications','client_audio_turns')});self.window.config['realtime_auto_start']=self.auto_start.isChecked()
            if not self.window.save_view():raise RuntimeError('設定の保存に失敗しました')
            self.cfg=cfg
            if self.window.lipsync_test:self.window.lipsync_test.stop()
            self.owns_audio=True;self.character.start();self.progress.clear()
            if cfg['voxlock']:
                if not SAMPLE.is_file():raise RuntimeError('VoxLockの登録音声がありません．先に録音してください．')
                self.isolation=VoiceIsolation(device=cfg.get('voxlock_device','auto'),gpu_index=cfg.get('voxlock_gpu_index',0))
                self.system_log.appendPlainText(f'VoxLock: ON ({self.isolation.backend} / PID {self.isolation.worker.pid})')
                if self.isolation.fallback:self.system_log.appendPlainText('VoxLock: '+self.isolation.fallback+' → CPU')
                if self.isolation.gpu_pid:self.system_log.appendPlainText(f'VoxLock CUDA PID: {self.isolation.gpu_pid}')
            self.audio=AudioIO(mic,speaker,aec=cfg['aec'],aec_delay=cfg['aec_delay'],aec_monitor=cfg['aec_monitor'],aec_monitor_source=cfg['aec_monitor_source'].strip() or 'default');self.audio.start()
            self.system_log.appendPlainText('AEC3: '+('ON' if cfg['aec'] else 'OFF'));self.system_log.appendPlainText(f'音声形式：マイク {self.audio.in_fmt} / スピーカー {self.audio.out_fmt}')
            self.transport=transport
            # Access only thread-safe audio state and plain snapshot, not Qt widgets.
            # Shared by text turns, notifications and isolated touch reactions.
            audio=self.audio
            transport.playback_state=lambda:(audio.state()[0],transport.ui_notice_ready)
            transport.ui_notice_ready=False
            if transport.notifications:
                from fusionvrm.proactive.events import EventServer
                try:
                    if cfg.get('proactive'):
                        self.event_server=EventServer(transport.notifications,cfg['proactive_port'],cfg['proactive_token'],host=cfg['proactive_host']);self.event_server.start()
                        self.system_log.appendPlainText(f"通知API: {cfg['proactive_host']}:{cfg['proactive_port']}")
                except (OSError,ValueError) as e:
                    self.system_log.appendPlainText('通知API開始失敗: '+type(e).__name__+'（会話は継続）')
            self.capture_worker=ChatCapture(self.audio,self.isolation,transport,not cfg['aec'] and cfg['mute_playback']);self.mic_muted=mic_muted;self.notice_playback=False;self.notice_received_at=0.;self.notice_priority='';
            if mic_muted:self.capture_worker.set_muted(True)
            self.capture_worker.start();self.ready=False;self.response=None;self.item=None;self.response_done=False;self.blocked.clear();self.deadline=time.monotonic()+15
            self.log.clear();self.listening=False;self.text_stream=None
            self.set_fields_enabled(False);self.status.setText('接続中');self.timer.start();transport.start();self.window.update_mode('chat')
        except Exception as e:
            self.stop();self.report_error(str(e))
    def clear_audio(self):
        self.was_playing=False;self.ctl.local_mouth(0)
        if self.audio:self.audio.clear()
    def interrupt_audio(self, t):
        self.preamble.clear()
        self.was_playing = False
        self.ctl.local_mouth(0)
        return session_audio.interrupt_audio(self.audio, t, self.response,
                                             self.system_log.appendPlainText)
    def clear_conversation(self):
        """End the old session before opening an independent conversation."""
        old = self.transport
        if old is None:
            self.log.clear()
            return True
        muted = self.mic_muted
        old.stop()
        self.clear_audio()
        joined = self.stop()
        self.log.clear()
        # WebSocket shutdown has a bounded close timeout. Never start a new
        # session while the old transport or native capture worker is active.
        if old.thread.is_alive():
            old.thread.join(timeout=2)
        if not joined or old.thread.is_alive():
            self.report_error('旧セッションの終了待ちです．再度チャットを開始してください．')
            return False
        self.start(reconnect=True, mic_muted=muted)
        return self.transport is not None

    def stop(self):
        self.preamble.clear()
        if self.event_server:self.event_server.close();self.event_server=None
        if self.transport:self.transport.stop();self.transport=None;self.progress.clear()
        self.timer.stop();self.ready=False;self.listening=False
        worker=self.capture_worker;self.capture_worker=None
        joined=worker is None or worker.close()
        if not joined:
            # Do not close native objects while the capture thread may be using them.
            audio,isolation=self.audio,self.isolation
            def release():
                worker.thread.join()
                if isolation:isolation.close()
                if audio:audio.close()
            threading.Thread(target=release,daemon=True,name='capture-cleanup').start()
            self.system_log.appendPlainText('音声処理終了待ち：バックグラウンドで解放します')
            self.audio=self.isolation=None
        if self.isolation:self.isolation.close();self.isolation=None
        if self.audio:
            try:self.audio.close()
            except Exception as e:self.system_log.appendPlainText("音声終了エラー: "+str(e))
            finally:self.audio=None
        self.was_playing=False
        if self.owns_audio:self.character.stop();self.owns_audio=False
        self.set_fields_enabled(True);self.status.setText('停止');self.window.realtime_stopped()
        return joined
    def set_fields_enabled(self,value):
        for w in [*self.fields.values(),*self.devices.values(),self.key,self.test_button,self.save_button,self.auto_start,self.enroll_button,self.delete_voice_button]:w.setEnabled(value)
        if value:
            enabled=self.fields['aec'].isChecked()
            self.fields['mute_playback'].setEnabled(not enabled)
            self.fields['aec_monitor'].setEnabled(enabled)
            self.fields['aec_monitor_source'].setEnabled(enabled and self.fields['aec_monitor'].isChecked())
    def closeEvent(self,e):e.ignore();self.hide()
    def report_error(self,msg):
        self.status.setText(msg);self.system_log.appendPlainText('エラー：'+msg);self.progress.set('error',new=True)
        if not self.isVisible() and not self.window.quitting:self.window.tray.showMessage('FusionVRM',msg)
    def on_finished(self,t,msg):
        if t is self.transport:
            msg=(self.capture_worker.error if self.capture_worker else None) or msg
            self.stop();self.report_error(msg)
    def record_notice(self,text):
        line=time.strftime('%H:%M:%S')+' '+text
        self.notice_history.append(line);self.system_log.appendPlainText(line)
    def toggle_mic(self):
        if not self.capture_worker or not self.ready:return
        self.mic_muted=not self.mic_muted
        try:self.capture_worker.set_muted(self.mic_muted)
        except queue.Full:self.stop();self.report_error('音声入力制御キュー満杯');return
        if self.mic_muted:
            self.listening=False
            if self.progress.phase in ('listen','recognize'):self.progress.clear()
        self.system_log.appendPlainText('音声入力: '+('無効' if self.mic_muted else '有効'))
    def cancel_response(self):
        if not self.transport:return
        if self.response_done and not self.transport.notice_active and self.progress.phase not in ('think','tool','board','board_read','motion','retry','answer','tool_failed') and self.audio and self.audio.state()[0]:
            self.notice_playback=False;self.interrupt_audio(self.transport);self.window.show_cancel_notice();return
        try:self.transport.cancel_response()
        except queue.Full:self.system_log.appendPlainText('中断要求を送信できませんでした．制御キュー満杯')
    def on_event(self,t,e):
        vision=getattr(self.window,'vision',None)
        if vision:vision.on_event(t,e)
        if t is not self.transport:return
        kind=e.get('type');rid=e.get('response_id')
        if self.mic_muted and kind in ('input_audio_buffer.speech_started','input_audio_buffer.speech_stopped','conversation.item.input_audio_transcription.completed','conversation.item.input_audio_transcription.failed'):return
        if kind in ('local.input_expired','local.transport_idle'):
            if kind=='local.input_expired' or self.progress.phase in ('listen','recognize','think','tool','board','board_read','motion','retry','answer','tool_failed') or self.listening:
                self.listening=False
                if kind=='local.transport_idle' or self.progress.phase in ('listen','recognize'):
                    self.progress.clear()
                    self.status.setText('会話中')
            return
        if kind in ('local.text_accepted','local.text_rejected'):
            accepted=kind=='local.text_accepted'
            if accepted:
                text=e['text'];self.character.user(text,source='Text',explicit_motion=not bool(t.tools));self.log.append_user(text)
                self.listening=False
                if not self.progress.response:self.progress.begin(True)
                self.status.setText('応答生成中')
            dialog=getattr(self.window,'text_input',None)
            if not accepted:self.system_log.appendPlainText('テキスト送信保留：'+str(e.get('reason','unknown')))
            if dialog:dialog.result(t,accepted,e.get('reason',''))
            return
        if kind=='local.proactive_received':
            event=e['event'];self.notice_received_at=time.monotonic();self.notice_priority=event.priority;self.record_notice(f'通知受信 [{event.priority}] {event.source}: {event.message}');return
        if kind=='local.proactive_status':
            self.record_notice(e.get('message',''))
            if e.get('stage')=='start':self.notice_playback=True;self.notice_priority=e.get('priority','normal')
            return
        if kind=='local.proactive_interrupt':
            self.notice_playback=False
            if rid:self.blocked.add(rid)
            if self.response:self.blocked.add(self.response)
            self.character.boundary();ok=self.interrupt_audio(t);self.progress.clear();self.response=None;self.response_done=True
            if not ok:return
            try:t.send({'type':'local.proactive_ack'})
            except queue.Full:self.system_log.appendPlainText('通知中断確認の送信失敗')
            return
        if kind=='local.response_cancelled':
            self.notice_playback=False
            if rid:self.blocked.add(rid)
            if self.response:self.blocked.add(self.response)
            self.character.boundary();self.interrupt_audio(t);self.progress.clear();self.listening=False;self.response=None;self.response_done=True;self.status.setText('応答の中断要求を処理しました');self.window.show_cancel_notice();return
        if not e.get('local_unrelated_delete') and rid not in self.blocked and not (kind in ('input_audio_buffer.speech_started','input_audio_buffer.speech_stopped') and not self.cfg['interrupt'] and self.progress.response):self.progress.event(e)
        if kind=='local.tool_retry':self.status.setText(f"やり直しています（{e.get('attempt',0)}/2）")
        elif kind=='local.tool_failed':self.preamble.clear();self.status.setText('ツール実行失敗')
        elif kind=='local.tool_recovered':self.status.setText('回答を準備中')
        elif kind=='session.updated':
            if not self.ready:
                self.ready=True
                if self.capture_worker:self.capture_worker.ready.set()
                self.status.setText('会話中')
        elif kind=='input_audio_buffer.speech_started':
            if self.cfg['interrupt']:self.notice_playback=False
            self.listening=True;self.status.setText('発話中')
            if self.cfg['interrupt']:
                if self.response:self.blocked.add(self.response)
                self.character.boundary()
                self.interrupt_audio(t)
        elif kind=='input_audio_buffer.speech_stopped':self.listening=False;self.status.setText('認識中')
        elif kind=='conversation.item.deleted' and not e.get('local_unrelated_delete'):self.status.setText('会話中')
        elif kind=='conversation.item.input_audio_transcription.completed':
            self.listening=False
            text=(e.get('transcript') or '').strip()
            if not text:
                self.listening=False
                if self.progress.phase in ('listen','recognize'):self.progress.clear()
                if not self.progress.response:self.status.setText('会話中')
                return
            self.character.user(text,interrupt=self.cfg['interrupt'],explicit_motion=not bool(t.tools))
            self.log.append_user(text);self.status.setText('応答生成中')
        elif kind=='response.created':
            if not e.get('local_touch'):self.character.boundary()
            else:
                emotion=e.get('local_touch_emotion','happy')
                if emotion in ('happy','surprised'):self.ctl.dispatch.emit(dict(op='emotion',name=emotion,value=.65,duration=1.2,fade_in=.2,fade_out=.5))
            self.response=e['response']['id'];self.text_stream=None;self.response_done=False;self.item=None;self.audio_index=0;self.status.setText('応答生成中')
        elif kind=='response.output_item.added' and rid==self.response and e.get('item',{}).get('type')=='message':
            self.item=e['item']['id']
        elif kind=='response.output_audio.delta' and rid==self.response and rid not in self.blocked:
            try:
                raw = session_audio.decode_audio(e)
                if rid==self.response and e.get('item_id') and e['item_id']!=self.item:
                    self.item=e['item_id']
                if rid==self.response:self.audio_index=e.get('content_index',0)
                session_audio.write_audio(self.audio, e, rid, raw)
            except Exception:self.system_log.appendPlainText('音声データエラー: 該当チャンクを破棄')
        elif kind in ('response.output_audio_transcript.delta','response.output_text.delta') and rid==self.response and rid not in self.blocked:
            if not getattr(self,'text_stream',None):self.text_stream=kind
            if self.text_stream!=kind:return
            if not e.get('local_touch'):
                self.character.delta(e.get('delta') or '')
                self.log.delta(rid,e.get('delta') or '')
        elif kind=='response.function_call_arguments.done':self.system_log.appendPlainText('ツール呼び出し：'+str(e.get('name','')))
        elif kind=='response.done':
            r=e['response']
            if r.get('status')=='failed':
                self.notice_playback=False
                self.system_log.appendPlainText('応答エラー：'+str(r.get('status_details') or r.get('error') or '詳細なし')[:2000])
            if r['id']==self.response and r['id'] not in self.blocked:
                session_audio.complete_response(self.audio, r)
                if not e.get('local_touch') and not self.notice_playback and r.get('status')=='completed':
                    self.log.record_usage(r.get('usage'))
                self.response_done=True
                if e.get('local_playback_gate'):self.preamble.arm(e['local_playback_gate'])
                if r.get('status') in ('cancelled','failed'):
                    if not e.get('local_touch'):self.character.boundary()
                    if self.cfg['interrupt']:self.interrupt_audio(t)
                elif r['id'] not in self.blocked and not e.get('local_touch'):self.character.flush()
                self.status.setText('応答エラー' if r.get('status')=='failed' else ('ツール実行中' if e.get('local_tools_pending') else '会話中'))
        elif kind in ('error','conversation.item.input_audio_transcription.failed'):
            if kind.endswith('.failed'):self.listening=False
            msg=e.get('error',{}).get('message',kind);self.system_log.appendPlainText('エラー：'+msg)
            self.system_log.appendPlainText('エラー詳細：'+str(e.get('error') or {})[:2000])
            if not self.ready:self.stop();self.report_error(msg)
            else:self.status.setText('エラー（接続維持）')
    def tick(self):
        try:
            if not self.ready and time.monotonic()>self.deadline:raise RuntimeError('接続タイムアウト')
            if self.capture_worker and self.capture_worker.error:raise RuntimeError(self.capture_worker.error)
            self.preamble.tick(self.audio)
            session_audio.drain_notes(self.audio, self.system_log.appendPlainText)
            if time.monotonic()-self.last_diag>=30:
                self.last_diag=time.monotonic();d=self.audio.diagnostics();q=self.transport.out.diagnostics()
                if self.audio.monitor:
                    hits=self.audio.reference_hits;miss=self.audio.reference_misses
                    if miss and hits+miss:self.system_log.appendPlainText(f'AEC3: PC参照一致 {hits}/{hits+miss} ({100*hits/(hits+miss):.1f}%)')
                if self.isolation:
                    v=self.isolation.diagnostics()
                    if v['input']>=4 or v['output']>=4 or v['max_ms']>=40 or v['input_drop_seconds'] or v['output_drop_seconds']:self.system_log.appendPlainText(f"VoxLock: 入力 {v['input']} / 出力 {v['output']} / 推論 平均 {v['mean_ms']:.1f}ms / 最大 {v['max_ms']:.1f}ms / 最大待機 {v['queue_ms']:.1f}ms / 最大処理往復（IPC含む） {v['ipc_ms']:.1f}ms / 入力破棄 {v['input_drop_seconds']:.2f}秒 / 出力破棄 {v['output_drop_seconds']:.2f}秒")
                message = session_audio.queue_log(d, q)
                if message:
                    self.system_log.appendPlainText(message)
            playing,level=self.audio.state()
            if self.notice_playback and not self.transport.notice_active and not playing:self.notice_playback=False
            self.transport.ui_notice_ready=self.ready and not self.listening and self.progress.phase not in ('listen','recognize')
            if playing:self.status.setText('AI発話中');self.progress.playing()
            elif self.was_playing:self.status.setText('会話中')
            self.character.mouth(level)
            self.was_playing=playing
        except Exception as e:self.stop();self.report_error(str(e))
