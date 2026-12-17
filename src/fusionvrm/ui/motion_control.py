"""Floating Studio controls; closing the window never stops a running job."""
import json
import shutil
import threading
import time
from pathlib import Path
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QTabWidget,
    QWidget, QLabel, QPlainTextEdit, QComboBox, QPushButton, QDoubleSpinBox,
    QSpinBox, QLineEdit, QFileDialog, QMessageBox, QCheckBox)
from fusionvrm.core.paths import CONFIG_DIR, temporary_motion_dir
from fusionvrm.core.config_store import write_config
from fusionvrm.motion.srt_sender import SRTSender, RESOLUTIONS, srt_url
from fusionvrm.motion.direct_control import (DirectAPI, Cancelled, read_audio,
    camera_frames, video_frames, capture)
from fusionvrm.motion.stream import MotionStream
from fusionvrm.motion.text_motion import validate_vrma


class MotionControl(QDialog):
    progress = Signal(object, str)
    completed = Signal(object, object, str)
    produced = Signal(object, object)

    def __init__(self, owner):
        super().__init__(owner, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.owner=owner;self.ctl=owner.ctl;self.job=None;self.last=None
        self.temp=temporary_motion_dir(prefix='fusionvrm-studio-')
        self.setWindowTitle('Motion Control — ユーザ制御');self.resize(520,510)
        layout=QVBoxLayout(self);layout.setSpacing(10)
        title=QLabel('入力方式を選んでキャラクターを動かします．');title.setWordWrap(True);layout.addWidget(title)
        self.tabs=QTabWidget();layout.addWidget(self.tabs)
        self.text_page=QWidget();v=QVBoxLayout(self.text_page)
        self.prompt=QPlainTextEdit();self.prompt.setPlaceholderText('例：右手を振ってから，ゆっくりお辞儀する');self.prompt.setMaximumHeight(100);v.addWidget(self.prompt)
        row=QHBoxLayout();row.addWidget(QLabel('動作時間'));self.duration=QDoubleSpinBox();self.duration.setRange(1,10);self.duration.setSingleStep(.5);self.duration.setSuffix(' 秒');self.duration.setValue(self.ctl.text_motion.settings()['duration']);row.addWidget(self.duration);row.addStretch();v.addLayout(row)
        self.text_start=QPushButton('生成して再生');self.text_start.clicked.connect(self.start_text);v.addWidget(self.text_start);v.addStretch();self.tabs.addTab(self.text_page,'テキスト')
        self.voice_page=QWidget();v=QVBoxLayout(self.voice_page)
        hint=QLabel('音声制御を開始すると，発話の終了を自動検出してモーションを生成します．発話待機中に動作を指示してください．');hint.setWordWrap(True);v.addWidget(hint)
        row=QHBoxLayout();row.addWidget(QLabel('マイク'));self.mic=QLabel();self.mic.setTextFormat(Qt.TextFormat.PlainText);self.mic.setWordWrap(True);row.addWidget(self.mic,1);v.addLayout(row)
        self.audio_hint=QLabel('AI音声対話のマイク・VAD・AEC3・VoxLock設定を共用します．変更はAgent制御のリアルタイムチャット設定から行えます．');self.audio_hint.setWordWrap(True);v.addWidget(self.audio_hint)
        self.record=QPushButton('音声制御開始');self.record.clicked.connect(self.start_mic);v.addWidget(self.record)
        self.voice_file=QPushButton('音声ファイルから生成…');self.voice_file.clicked.connect(self.start_audio_file);v.addWidget(self.voice_file);v.addStretch();self.tabs.addTab(self.voice_page,'音声')
        self.video_page=QWidget();v=QVBoxLayout(self.video_page)
        hint=QLabel('映像の姿勢をキャラクターに反映します．停止後に録画VRMAを保存できます（最大5分）．');hint.setWordWrap(True);v.addWidget(hint)
        row=QHBoxLayout();row.addWidget(QLabel('カメラ'));self.camera=QComboBox();row.addWidget(self.camera,1);self.camera_configure=QPushButton('設定…');self.camera_configure.clicked.connect(self.configure_camera);row.addWidget(self.camera_configure);v.addLayout(row)
        self.video_settings_path=CONFIG_DIR/'studio-video.json'
        try:
            self.video_config=json.loads(self.video_settings_path.read_text(encoding='utf-8'))
            if not isinstance(self.video_config,dict):self.video_config={}
        except (OSError,ValueError):self.video_config={}
        form=QFormLayout();v.addLayout(form)
        self.transport=QComboBox();self.transport.addItem('WebSocket（JPEG）','ws');self.transport.addItem('SRT（直接送信）','srt');form.addRow('伝送方式',self.transport)
        self.fps=QSpinBox();self.fps.setRange(5,30);form.addRow('送信FPS',self.fps)
        self.interpolate=QCheckBox('有効（SLERP・自動）');self.interpolate.setChecked(self.video_config.get('interpolate',True) is not False);self.interpolate.setToolTip('受信間隔に応じて30〜150 msの補間を行います．次回のキャプチャから適用されます．');form.addRow('姿勢補間',self.interpolate)
        self.root_motion=QCheckBox('有効（水平方向の移動）');self.root_motion.setChecked(self.video_config.get('root_motion',False) is True);self.root_motion.setToolTip('固定カメラに対する人物の移動をキャラクターの空間位置に反映します．次回のキャプチャから適用されます．');form.addRow('空間移動',self.root_motion)
        self.root_scale=QDoubleSpinBox();self.root_scale.setRange(.1,3.);self.root_scale.setSingleStep(.1);self.root_scale.setDecimals(1);self.root_scale.setSuffix(' 倍')
        try:self.root_scale.setValue(float(self.video_config.get('root_scale',1.)))
        except (TypeError,ValueError):self.root_scale.setValue(1.)
        self.root_scale.setEnabled(self.root_motion.isChecked());self.root_scale.setToolTip('ライブ表示の水平移動だけに適用します．録画VRMAはEngineの元の移動量を使用します．');form.addRow('移動倍率',self.root_scale)
        self.srt_fields=QWidget();srt_form=QFormLayout(self.srt_fields);srt_form.setContentsMargins(0,0,0,0)
        self.srt_target=QLineEdit();self.srt_target.setPlaceholderText('srt://サーバのIP:9001');self.srt_target.setText(str(self.video_config.get('srt_url','')));srt_form.addRow('SRT送信先',self.srt_target)
        self.srt_source=QLineEdit(str(self.video_config.get('srt_source','camera')));srt_form.addRow('受信ソース名',self.srt_source)
        self.srt_encoder=QComboBox();self.srt_encoder.addItem('Auto（NVENC優先）','auto');self.srt_encoder.addItem('H.264 NVENC','nvenc');self.srt_encoder.addItem('H.264 CPU（libx264）','cpu');self.srt_encoder.setCurrentIndex(max(0,self.srt_encoder.findData(self.video_config.get('encoder','auto'))));srt_form.addRow('エンコーダ',self.srt_encoder)
        self.srt_resolution=QComboBox()
        for w,h in RESOLUTIONS:self.srt_resolution.addItem(f'{w} × {h}',f'{w}x{h}')
        self.srt_resolution.setCurrentIndex(max(0,self.srt_resolution.findData(self.video_config.get('resolution','1280x720'))));srt_form.addRow('映像解像度',self.srt_resolution)
        self.srt_latency=QSpinBox();self.srt_latency.setRange(20,2000);self.srt_latency.setSuffix(' ms');self.srt_latency.setValue(self.video_int('latency',120,20,2000));srt_form.addRow('SRT latency',self.srt_latency)
        v.addWidget(self.srt_fields)
        self.transport_hint=QLabel();self.transport_hint.setWordWrap(True);v.addWidget(self.transport_hint)
        self._video_mode=None
        self.transport.setCurrentIndex(max(0,self.transport.findData(self.video_config.get('transport','ws'))));self.transport_changed()
        self.transport.currentIndexChanged.connect(self.transport_changed)
        self.fps.valueChanged.connect(self.save_video_settings);self.interpolate.toggled.connect(self.save_video_settings)
        self.root_motion.toggled.connect(self.root_scale.setEnabled);self.root_motion.toggled.connect(self.save_video_settings);self.root_scale.valueChanged.connect(self.save_video_settings)
        self.srt_target.editingFinished.connect(self.save_video_settings);self.srt_source.editingFinished.connect(self.save_video_settings)
        self.srt_encoder.currentIndexChanged.connect(self.save_video_settings);self.srt_resolution.currentIndexChanged.connect(self.save_video_settings);self.srt_latency.valueChanged.connect(self.save_video_settings)
        row=QHBoxLayout();self.video_start=QPushButton('カメラ開始');self.video_start.clicked.connect(self.start_camera);row.addWidget(self.video_start);self.video_file=QPushButton('動画ファイル…');self.video_file.clicked.connect(self.start_video_file);row.addWidget(self.video_file);v.addLayout(row)
        self.refresh_devices=QPushButton('入力機器を更新');self.refresh_devices.clicked.connect(self.devices);v.addWidget(self.refresh_devices);v.addStretch();self.tabs.addTab(self.video_page,'ビデオ')
        self.status=QLabel('待機中');self.status.setTextFormat(Qt.TextFormat.PlainText);self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();self.stop_button=QPushButton('停止');self.stop_button.clicked.connect(self.stop);row.addWidget(self.stop_button);self.replay=QPushButton('前回を再生');self.replay.clicked.connect(self.play_previous);row.addWidget(self.replay);self.save=QPushButton('VRMAを保存…');self.save.clicked.connect(self.save_previous);row.addWidget(self.save);layout.addLayout(row)
        for button in self.findChildren(QPushButton):button.setAutoDefault(False);button.setDefault(False)
        self.progress.connect(self.on_progress);self.completed.connect(self.on_completed);self.produced.connect(self.on_produced)
        self.camera.currentIndexChanged.connect(lambda *_:self.sync())
        self.devices();self.sync()

    def video_int(self,key,default,lo,hi):
        try:return max(lo,min(hi,int(self.video_config.get(key,default))))
        except (ValueError,TypeError):return default

    def transport_changed(self,*_):
        if self._video_mode:self.video_config[self._video_mode+'_fps']=self.fps.value()
        mode=self.transport.currentData();self._video_mode=mode
        self.fps.blockSignals(True)
        self.fps.setValue(self.video_int(mode+'_fps',30 if mode=='srt' else 10,5,30))
        self.fps.blockSignals(False)
        self.srt_fields.setVisible(mode=='srt')
        self.transport_hint.setText('映像はSRTで直接送信し，姿勢・録画は従来のAPIから取得します．' if mode=='srt' else 'JPEG画像を既存のAPI接続先へ送信します．')
        if hasattr(self,'status'):self.save_video_settings()

    def save_video_settings(self,*_):
        mode=self.transport.currentData()
        self.video_config.update(transport=mode,interpolate=self.interpolate.isChecked(),root_motion=self.root_motion.isChecked(),root_scale=self.root_scale.value(),srt_url=self.srt_target.text().strip(),
            srt_source=self.srt_source.text().strip(),encoder=self.srt_encoder.currentData(),
            resolution=self.srt_resolution.currentData(),latency=self.srt_latency.value())
        self.video_config[mode+'_fps']=self.fps.value()
        try:write_config(self.video_settings_path,self.video_config)
        except OSError:
            if hasattr(self,'status'):self.status.setText('映像設定を保存できませんでした．')

    def video_args(self):
        self.save_video_settings()
        mode=self.transport.currentData();args={'fps':self.fps.value(),'transport':mode,'interpolate':self.interpolate.isChecked(),'root_motion':self.root_motion.isChecked(),'root_scale':self.root_scale.value()}
        if mode=='srt':
            url=self.srt_target.text().strip();latency=self.srt_latency.value()
            srt_url(url,latency)
            source=self.srt_source.text().strip()
            if not source or source=='browser-camera':raise ValueError('SRT受信ソース名を指定してください．（初期値 camera）')
            args.update(srt_url=url,latency=latency,source=source,encoder=self.srt_encoder.currentData(),
                resolution=tuple(map(int,self.srt_resolution.currentData().split('x'))))
        return args

    def devices(self):
        self.refresh_voice_settings()
        old=self.camera.currentData();self.camera.clear()
        try:
            from fusionvrm.vision.camera_controller import camera_devices
            for key,label in camera_devices():self.camera.addItem(label,key)
        except Exception:pass
        if not self.camera.count():self.camera.addItem('カメラなし',None)
        self.camera.setCurrentIndex(max(0,self.camera.findData(old)));self.sync()

    def configure_camera(self):
        if self.job is not None:return
        device=self.camera.currentData()
        if device:self.owner.configure_camera_device(device)

    def refresh_voice_settings(self):
        d=self.owner.realtime_instance();cfg=d.config()
        self.mic.setText(d.devices['mic'].currentText())
        self.audio_hint.setText('AI音声対話の設定を共用：AEC3 '+('ON' if cfg['aec'] else 'OFF')+
                                ' / VoxLock '+('ON' if cfg['voxlock'] else 'OFF')+
                                '．変更はAgent制御のリアルタイムチャット設定から．')

    def showEvent(self,event):
        super().showEvent(event);self.refresh_voice_settings()

    def sync(self):
        busy=self.job is not None
        for w in (self.prompt,self.duration,self.text_start,self.record,self.voice_file,
                  self.camera,self.camera_configure,self.fps,self.video_file,self.refresh_devices,self.transport,self.interpolate,self.root_motion,self.srt_fields):w.setEnabled(not busy)
        self.root_scale.setEnabled(not busy and self.root_motion.isChecked())
        self.video_start.setEnabled(not busy and bool(self.camera.currentData()))
        self.camera_configure.setEnabled(not busy and bool(self.camera.currentData()))
        self.stop_button.setEnabled(busy or bool(self.ctl.snapshot().get('motion')) or self.last is not None)
        self.replay.setEnabled(not busy and self.last is not None);self.save.setEnabled(not busy and self.last is not None)
        self.owner.refresh_studio_controls()

    def begin(self, kind, **args):
        if self.job is not None or not self.owner.studio_user:return
        token=self.ctl.new_direct_token();job={'token':token,'kind':kind,'finish':threading.Event(),'phase':'開始中'}
        self.job=job;self.status.setText('開始中…');self.sync()
        settings=self.ctl.text_motion.settings();key=self.ctl.text_motion.api_key
        def check():
            if not self.ctl.direct_valid(job['token']):raise Cancelled('停止しました．')
        def notify(text):self.progress.emit(job,text)
        def send(op,**data):
            check();f=self.ctl.submit(op,direct_motion_token=token,**data)
            result=f.result(timeout=15);check()
            if not result.get('ok'):raise RuntimeError(result.get('error','再生に失敗しました．'))
        def generate(prompt,duration):
            check();notify('モーション生成中…')
            # Allow an already-issued agent HTTP request to retire, without queuing unbounded work.
            deadline=time.monotonic()+min(float(settings['timeout']),60)
            while self.ctl.text_motion.busy.locked():
                check()
                if time.monotonic()>deadline:raise TimeoutError('前のモーション生成の終了待ちがタイムアウトしました．')
                time.sleep(.1)
            check();opts={}
            if settings.get('stream'):
                opts['playback']=MotionStream(self.ctl.submit,check,direct_motion_token=token,motion_prompt=prompt)
            result=self.ctl.text_motion.generate(prompt,duration,override=settings,api_key=key,save=False,preview_dir=self.temp.name,**opts)
            check()
            if not result.get('streamed'):
                send('motion',motion_prompt=prompt,url=Path(result['path']).as_uri(),name=result['name'],loop=False,fade=.25,speed=1.)
            return result
        def work():
            result=None;error='';self.ctl.text_motion.begin_priority()
            try:
                api=DirectAPI(settings,key);check()
                if kind=='text':result=generate(args['prompt'],args['duration'])
                elif kind in ('mic','audio'):
                    def from_voice(data,name):
                        check();notify('音声認識・動作指示の解析中…');plan=api.voice_plan(data,name);check()
                        if not plan.get('is_motion'):return None
                        notify('認識：'+str(plan.get('transcript',''))[:400])
                        return generate(plan['prompt'],float(plan['duration']))
                    if kind=='mic':
                        from fusionvrm.audio.audio_monitor import Silero, MODEL
                        if not MODEL.is_file():raise RuntimeError('Silero VADモデルがありません．make または音声連動設定から取得してください．')
                        if not api.json('/voice/status').get('configured'):
                            raise ValueError('Motion EngineのVoiceバックエンドが無効です．')
                        from fusionvrm.audio.direct_voice import DirectVoiceInput
                        voice=DirectVoiceInput(args['mic'],args['speaker'],args['audio_cfg'],Silero(),job['finish'])
                        job['voice']=voice
                        with voice:
                            while True:
                                check();data=voice.listen(check,notify)
                                item=from_voice(data,'voice.wav');check()
                                if item:self.produced.emit(job,item)
                                # The shared capture pump is muted during inference.
                    else:
                        result=from_voice(read_audio(args['path']),Path(args['path']).name)
                        if not result:raise ValueError('動作指示を認識できませんでした．')
                else:
                    fps=args['fps'];sender=None;source='browser-camera';frames=None
                    if args.get('transport')=='srt':
                        notify('SRTエンコーダの確認中…')
                        inputs={'frames_factory':lambda stop_check:camera_frames(args['device'],stop_check)} if kind=='camera' else {'path':args['path']}
                        sender=SRTSender(url=args['srt_url'],latency_ms=args['latency'],encoder=args['encoder'],
                            resolution=args['resolution'],fps=fps,**inputs)
                        sender.prepare();check();source=args['source']
                        notify('SRT接続中…（'+('NVENC' if sender.encoder=='nvenc' else 'CPU H.264')+'）')
                    else:
                        frames=camera_frames(args['device'],check) if kind=='camera' else video_frames(args['path'],fps,check)
                        notify('映像キャプチャ接続中…')
                    def pose(s):
                        if not job['finish'].is_set():
                            try:send('capture_pose',rotations=s['rotations'],root=s.get('root'),
                                interpolate=args.get('interpolate',True),root_motion=args.get('root_motion',False),root_scale=args.get('root_scale',1.),frame=s.get('frames'),person_switches=s.get('person_switches'))
                            except RuntimeError:
                                if not job['finish'].is_set():raise
                    if job['finish'].is_set():raise Cancelled('停止しました．')
                    data=capture(api,source,fps,frames,job['finish'],check,pose,notify,sender=sender,root_motion=args.get('root_motion',False),pose_fields=lambda:self.ctl.pose_conditioning.fields(settings,key,enabled=settings.get('pose_conditioning',True)));check()
                    if data:
                        validate_vrma(data);path=Path(self.temp.name)/f'capture-{token}.vrma';path.write_bytes(data)
                        result={'path':str(path),'name':path.stem,'prompt':'ビデオキャプチャ'}
                check()
            except Cancelled:error='停止しました．'
            except Exception as exc:error=str(exc)[:500]
            finally:
                self.ctl.text_motion.end_priority();self.completed.emit(job,result,error)
        threading.Thread(target=work,daemon=True,name='studio-direct-motion').start()

    def start_text(self):
        prompt=self.prompt.toPlainText().strip()
        if prompt:self.begin('text',prompt=prompt,duration=self.duration.value())
        else:self.status.setText('動作の指示を入力してください．')
    def start_mic(self):
        d=self.owner.realtime_instance();self.refresh_voice_settings()
        self.begin('mic',mic=d.devices['mic'].currentData(),speaker=d.devices['speaker'].currentData(),audio_cfg=d.config())
    def start_audio_file(self):
        path,_=QFileDialog.getOpenFileName(self,'音声ファイル','','音声 (*.wav *.mp3 *.flac *.ogg *.m4a *.webm *.opus *.mp4 *.mpeg *.mpga)')
        if path:self.begin('audio',path=path)
    def start_camera(self):
        device=self.camera.currentData()
        if device:
            try:self.begin('camera',device=device,**self.video_args())
            except ValueError as exc:self.status.setText(str(exc))
    def start_video_file(self):
        path,_=QFileDialog.getOpenFileName(self,'動画ファイル','','動画 (*.mp4 *.mkv *.mov *.avi *.webm *.m4v)')
        if path:
            try:self.begin('video',path=path,**self.video_args())
            except ValueError as exc:self.status.setText(str(exc))

    @Slot(object,str)
    def on_progress(self,job,text):
        if job is not self.job or not self.ctl.direct_valid(job['token']):return
        job['phase']=text
        self.status.setText(text);self.sync()
    @Slot(object,object)
    def on_produced(self,job,result):
        if job is not self.job or not self.ctl.direct_valid(job['token']):
            Path(result['path']).unlink(missing_ok=True);return
        self.remember_result(result);self.sync()

    def remember_result(self,result):
        old=self.last;self.last=result
        if old and old['path']!=result['path']:Path(old['path']).unlink(missing_ok=True)

    @Slot(object,object,str)
    def on_completed(self,job,result,error):
        if job is not self.job:return
        valid=self.ctl.direct_valid(job['token']);self.job=None
        if valid and result:
            self.remember_result(result)
        if valid:
            self.status.setText(('処理失敗：'+error) if error else ('完了 — VRMA保存可能' if result else '映像処理終了（録画なし）'))
            if error and not self.isVisible():self.ctl.dispatch.emit(dict(op='show_message',text='モーション操作に失敗しました．操作ウィンドウを確認してください．',duration=4.,style='normal'))
        else:self.status.setText('停止しました．')
        self.sync()

    def stop(self, *, leave=False, stop_body=True):
        # Video Stop finalizes the recording; leaving User mode cancels all late results.
        if self.job and self.job['kind'] in ('camera','video') and not leave:
            self.job['finish'].set();self.job['token']=self.ctl.new_direct_token();self.status.setText('録画の終了処理中…')
        else:
            self.ctl.invalidate_direct_token()
            if self.job:
                self.job['finish'].set()
                if self.job.get('voice'):self.job['voice'].request_stop()
            if self.job:self.job['phase']='停止処理中…'
            self.status.setText('停止しました．')
        if stop_body:self.ctl.submit('stop',fade=.25)
        self.sync()
    def play_previous(self):
        if self.job or not self.last or not self.owner.studio_user:return
        token=self.ctl.new_direct_token();p=Path(self.last['path'])
        self.ctl.submit('motion',direct_motion_token=token,motion_prompt=self.last.get('prompt'),url=p.as_uri(),name=self.last['name'],loop=False,fade=.25,speed=1.)
    def save_previous(self):
        if not self.last:return
        path,_=QFileDialog.getSaveFileName(self,'VRMAを保存','motion.vrma','VRMA (*.vrma)')
        if path:
            try:
                target=Path(path)
                if target.suffix.lower()!='.vrma':
                    target=target.with_suffix('.vrma')
                    if target.exists() and QMessageBox.question(self,'上書き確認',str(target)+' を上書きしますか？')!=QMessageBox.StandardButton.Yes:return
                shutil.copyfile(self.last['path'],target);self.status.setText('保存しました：'+target.name)
            except OSError as exc:self.status.setText(str(exc))
    def closeEvent(self,event):event.ignore();self.hide()
    def reject(self):self.hide()
