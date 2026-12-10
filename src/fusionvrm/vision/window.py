"""Independent Vision window. Camera and attachments are explicitly enabled."""
import time
from PySide6.QtCore import Qt,QTimer,QSettings,QBuffer,QIODevice,QPoint,QRectF,QUrl
from PySide6.QtGui import QImage,QPainter,QColor,QFont,QKeySequence,QShortcut
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QVBoxLayout,QHBoxLayout,QPushButton,QComboBox,QCheckBox,QSlider,QFileDialog,QSizeGrip,QPlainTextEdit,QDialog,QFormLayout,QDialogButtonBox)
from fusionvrm.core.paths import CONFIG_DIR,RESOURCES
from fusionvrm.vision.capture_sound import capture_pcm
from fusionvrm.vision.protocol import attachment_event,attachment_status,MAX_IMAGE_BYTES
from fusionvrm.realtime.receive_progress import BUSY_PHASES

from fusionvrm.vision.timestamp import draw_timestamp
from fusionvrm.vision.camera_ipc import CameraProcess
from fusionvrm.vision.camera_health import CameraHealth

def decode_preview(header,data):
    # QImage is reentrant; decode outside the GUI thread. Never use QPixmap here.
    return header,QImage.fromData(data)

def decode_capture(header,data):
    return header,data,QImage.fromData(data),attachment_event(data,'image/jpeg')

class Preview(QLabel):
    def __init__(self):
        super().__init__('画像なし');self.setAlignment(Qt.AlignmentFlag.AlignCenter);self.setMinimumSize(160,100);self.image=QImage();self.stamp=''
    def paintEvent(self,e):
        super().paintEvent(e)
        if self.image.isNull():return
        painter=QPainter(self);size=self.image.size();size.scale(self.size(),Qt.AspectRatioMode.KeepAspectRatio)
        area=QRectF((self.width()-size.width())/2,(self.height()-size.height())/2,size.width(),size.height());painter.drawImage(area,self.image);draw_timestamp(painter,area,self.stamp)
        painter.end()

class VisionWindow(QWidget):
    def __init__(self,owner):
        super().__init__(None,Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint)
        self.owner=owner;self.setWindowTitle('FusionVRM カメラ・画像入力');self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground);self.setAcceptDrops(True)
        CONFIG_DIR.mkdir(parents=True,exist_ok=True);self.settings=QSettings(str(CONFIG_DIR/'vision.ini'),QSettings.Format.IniFormat)
        self.resize(520,440);geometry=self.settings.value('geometry')
        if geometry:self.restoreGeometry(geometry)
        if not any(s.availableGeometry().intersects(self.geometry()) for s in QApplication.screens()):self.move(QApplication.primaryScreen().availableGeometry().topLeft()+QPoint(40,40))
        self.camera=None;self.camera_health=None;self.next_probe=0.;self.preview_future=None;self.capture_future=None;self.sequence=0;self.input_encoded=None;self.live=QImage();self.input_image=QImage();self.input_text='';self.input_camera=False;self.input_stamp='';self.live_stamp='';self.sent_image=QImage();self.sent_text='';self.sent_stamp='';self.pending=None;self.last_frame=0.;self.capture_request=None;self.manual_pending=False;self.drag=None
        layout=QVBoxLayout(self);head=QHBoxLayout();layout.addLayout(head);title=QLabel('カメラ・画像入力');head.addWidget(title);head.addStretch();self.close_btn=QPushButton('×');head.addWidget(self.close_btn);self.close_btn.clicked.connect(self.hide)
        self.camera_settings=QDialog(owner);self.camera_settings.setWindowTitle('カメラ設定');self.camera_settings.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True);settings_layout=QVBoxLayout(self.camera_settings);row=QHBoxLayout();settings_layout.addLayout(row);self.devices=QComboBox();row.addWidget(self.devices,1);self.button(row,'更新',self.enumerate_cameras);self.camera_btn=self.button(row,'カメラ開始',self.toggle_camera)
        row=QHBoxLayout();layout.addLayout(row);self.button(row,'カメラ設定…',self.show_camera_settings)
        row=QHBoxLayout();layout.addLayout(row);self.view=QComboBox();self.view.addItems(['ライブ映像','入力内容','AIに送信した内容']);row.addWidget(self.view,1);self.view.currentIndexChanged.connect(self.refresh)
        self.preview=Preview();layout.addWidget(self.preview,1);self.text=QPlainTextEdit();self.text.setReadOnly(True);self.text.hide();layout.addWidget(self.text,1)
        row=QHBoxLayout();layout.addLayout(row);self.button(row,'撮影',self.capture);self.button(row,'画像ファイル',self.open_image);self.button(row,'貼り付け',self.paste);self.screens=QComboBox();row.addWidget(self.screens);self.button(row,'画面取得',self.screen_capture)
        row=QHBoxLayout();layout.addLayout(row);self.button(row,'AIに送信',self.send);self.button(row,'消去',self.clear)
        self.sound_enabled=QCheckBox('撮影音');self.sound_enabled.setChecked(self.settings.value('capture_sound',True,type=bool));settings_layout.addWidget(self.sound_enabled);self.sound_enabled.toggled.connect(lambda _:self.save())
        self.capture_sound=None
        self.capture_pcm=capture_pcm()
        try:
            from PySide6.QtMultimedia import QSoundEffect
            self.capture_sound=QSoundEffect(self)
            self.capture_sound.setSource(QUrl.fromLocalFile(str(RESOURCES/'assets'/'vision_pipo.wav')))
            self.capture_sound.setVolume(.7)
        except Exception:pass
        self.auto_camera=QCheckBox('AIによるカメラ撮影を許可');settings_layout.addWidget(self.auto_camera);self.auto_camera.setEnabled(False);self.auto_camera.toggled.connect(self.permission_changed)
        self.camera_status=QLabel('カメラ停止中');settings_layout.addWidget(self.camera_status);self.camera_status.setWordWrap(True)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);settings_layout.addWidget(buttons);buttons.rejected.connect(self.camera_settings.hide)
        self.status=QLabel('カメラ停止中');self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();layout.addLayout(row);row.addWidget(QLabel('背景'));self.opacity=QSlider(Qt.Orientation.Horizontal);self.opacity.setRange(0,100);self.opacity.setValue(int(self.settings.value('opacity',25)));self.opacity.valueChanged.connect(self.update);row.addWidget(self.opacity);row.addWidget(QSizeGrip(self))
        self.shortcut=QShortcut(QKeySequence.StandardKey.Paste,self);self.shortcut.activated.connect(self.paste)
        self.setStyleSheet('QLabel,QCheckBox {color:white;} QPushButton,QComboBox,QPlainTextEdit {color:#eee;background:#30353b;}')
        self.enumerate_cameras();self.refresh_screens();self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(67)
    def show_camera_settings(self):
        self.camera_settings.show();self.camera_settings.raise_();self.camera_settings.activateWindow()
    def permission_changed(self,allowed):
        if not allowed and self.capture_request and self.capture_request[0] is not None:self.fail_capture('Camera permission revoked')
        self.owner.camera_permission_changed()
    def button(self,row,text,fn):
        b=QPushButton(text);row.addWidget(b);b.clicked.connect(fn);return b
    def paintEvent(self,e):
        p=QPainter(self);p.fillRect(self.rect(),QColor(20,24,30,round(255*self.opacity.value()/100)));p.end()
    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton:self.drag=e.globalPosition().toPoint()-self.pos()
    def mouseMoveEvent(self,e):
        if self.drag is not None:self.move(e.globalPosition().toPoint()-self.drag)
    def mouseReleaseEvent(self,e):self.drag=None
    def save(self):
        self.settings.setValue('geometry',self.saveGeometry());self.settings.setValue('opacity',self.opacity.value());self.settings.setValue('capture_sound',self.sound_enabled.isChecked());self.settings.remove('model');self.settings.sync()
    def hideEvent(self,e):
        self.save();self.live=QImage();self.live_stamp='';self.last_frame=0.;self.refresh();super().hideEvent(e)
    def closeEvent(self,e):e.ignore();self.hide()
    def shutdown(self):self.camera_settings.hide();self.save();self.stop_camera();self.timer.stop()
    def enumerate_cameras(self):
        self.devices.clear()
        try:
            from PySide6.QtMultimedia import QMediaDevices
            for device in QMediaDevices.videoInputs():self.devices.addItem(device.description(),device)
            selected=self.settings.value('camera_id','')
            if not selected:
                default=QMediaDevices.defaultVideoInput()
                if not default.isNull():selected=bytes(default.id()).hex()
            for i in range(self.devices.count()):
                if bytes(self.devices.itemData(i).id()).hex()==selected:self.devices.setCurrentIndex(i);break
        except Exception as e:self.status.setText('カメラ列挙失敗: '+type(e).__name__)
    def refresh_screens(self):
        self.screens.clear()
        for s in QApplication.screens():self.screens.addItem(s.name(),s.name())
    def toggle_camera(self):
        if self.camera:self.stop_camera();return
        try:
            device=self.devices.currentData()
            if device is None:raise ValueError('カメラがありません')
            self.camera=CameraProcess(bytes(device.id()).hex());self.camera_health=CameraHealth(time.monotonic());self.next_probe=0.;self.settings.setValue('camera_id',bytes(device.id()).hex());self.settings.sync();self.auto_camera.setEnabled(False);self.sequence=0;self.camera_btn.setText('起動を中止');self.view.setCurrentIndex(0);self.status.setText('カメラ起動中');self.owner.camera_permission_changed()
        except Exception as e:self.camera_failed('カメラを利用できません（'+type(e).__name__+'）')
    def camera_ready(self):
        return bool(self.camera and self.camera_health and self.camera.process.poll() is None and self.camera_health.ready(time.monotonic()))
    def camera_failed(self,message):
        self.stop_camera();self.status.setText(message);self.camera_status.setText(message)
        self.owner.ctl.dispatch.emit(dict(op='show_message',text=message,duration=4.,style='normal'))
    def stop_camera(self):
        camera,self.camera=self.camera,None
        self.camera_health=None;self.next_probe=0.
        if camera:camera.close()
        self.fail_capture('Camera stopped');self.preview_future=None;self.live=QImage();self.last_frame=0.;self.live_stamp='';self.camera_btn.setText('カメラ開始');self.auto_camera.setChecked(False);self.auto_camera.setEnabled(False);self.refresh();self.status.setText('カメラ停止中');self.owner.camera_permission_changed()
    def fail_capture(self,message):
        request,self.capture_request=self.capture_request,None
        f,self.capture_future=self.capture_future,None
        if f:f.cancel()
        if request:
            future,_,_,_=request
            if future is not None and not future.done() and future.set_running_or_notify_cancel():future.set_exception(ValueError(message))
            self.status.setText('新しいカメラ画像を取得できませんでした')
    def begin_capture(self,future=None,send_now=False):
        if not self.camera_ready() or self.pending or self.capture_request:raise ValueError('Camera unavailable or busy')
        session=self.owner.active_realtime() if future is not None or send_now else None
        if (future is not None or send_now) and (not session or not session.ready):raise ValueError('Realtime not connected')
        if self.preview_future:self.preview_future.cancel();self.preview_future=None
        self.capture_future=self.camera.request('CAPTURE',transform=decode_capture)
        self.capture_request=(future,time.monotonic(),send_now,session.transport if session else None)
        self.status.setText('新しいカメラフレームを待っています')
    def finish_capture(self):
        future,_,send_now,transport=self.capture_request
        self.capture_request=None
        f,self.capture_future=self.capture_future,None
        if future is not None and (future.done() or not future.set_running_or_notify_cancel()):return
        try:
            header,data,image,event=f.result()
            if image.isNull() or not self.camera_health or not self.camera_health.accept(header,True,time.monotonic()):raise ValueError('Invalid or stale camera frame')
            self.sequence=self.camera_health.sequence
            self.play_capture_sound()
            if future is not None or send_now:
                session=self.owner.active_realtime()
                if not session or not session.ready or session.transport is not transport:raise ValueError('Realtime session changed')
                if send_now and (getattr(session,'busy',False) or getattr(session,'listening',False) or getattr(getattr(session,'progress',None),'phase','') in BUSY_PHASES|{'listen','recognize'} or (getattr(session,'audio',None) and session.audio.state()[0])):
                    self.set_image(image,True,'');self.input_encoded=data
                    self.status.setText('応答・認識中のため送信を保留しました．終了後にAIに送信してください');return
                event['local_camera']=True
                self.manual_pending=future is None;self.pending=(session.transport,event,image,'',time.monotonic());self.status.setText('サーバ受付待ち')
                if future is not None:future.set_result(event)
                else:session.transport.send(event)
            else:
                # Worker already stamped the transmitted JPEG; no second overlay.
                self.set_image(image,True,'');self.input_encoded=data
        except Exception as e:
            self.pending=None;self.status.setText(str(e))
            if future is not None:future.set_exception(e)
    def play_capture_sound(self):
        if not self.sound_enabled.isChecked():return
        try:
            session=self.owner.active_realtime()
            audio=getattr(session,'audio',None)
            if audio is not None:
                audio.write(self.capture_pcm)
            else:
                from PySide6.QtMultimedia import QSoundEffect
                if self.capture_sound is None:
                    self.capture_sound=QSoundEffect(self)
                    self.capture_sound.setSource(QUrl.fromLocalFile(str(RESOURCES/'assets'/'vision_pipo.wav')))
                    self.capture_sound.setVolume(.7)
                self.capture_sound.play()
        except Exception as exc:
            print('Vision capture sound: '+type(exc).__name__,flush=True)
    def stamped(self,image,stamp):
        image=image.copy();p=QPainter(image);draw_timestamp(p,QRectF(image.rect()),stamp);p.end();return image
    def request_capture(self,future):
        if not self.camera_ready() or not self.auto_camera.isChecked():raise ValueError('Camera access disabled')
        self.begin_capture(future)
    def set_image(self,image,camera=False,stamp=''):
        if image.isNull():self.status.setText('画像を読み込めません');return
        self.input_encoded=None;self.input_image=image.copy();self.input_text='';self.input_camera=camera;self.input_stamp=stamp;self.view.setCurrentIndex(1);self.refresh()
    def capture(self):
        try:self.begin_capture()
        except Exception as e:self.status.setText(str(e))
    def open_image(self):
        path,_=QFileDialog.getOpenFileName(self,'画像を開く','','Images (*.png *.jpg *.jpeg *.webp *.bmp)')
        if path:self.set_image(QImage(path))
    def paste(self):
        cb=QApplication.clipboard();image=cb.image()
        if not image.isNull():self.set_image(image)
        elif cb.text():self.input_encoded=None;self.input_text=cb.text();self.input_image=QImage();self.input_camera=False;self.input_stamp='';self.view.setCurrentIndex(1);self.refresh()
        else:self.status.setText('クリップボードに画像・テキストがありません')
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():e.acceptProposedAction()
    def dropEvent(self,e):
        if e.mimeData().hasImage():self.set_image(QImage(e.mimeData().imageData()))
        elif e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():self.set_image(QImage(e.mimeData().urls()[0].toLocalFile()))
        e.acceptProposedAction()
    def screen_capture(self):
        name=self.screens.currentData();screen=next((s for s in QApplication.screens() if s.name()==name),None)
        if screen is None:self.refresh_screens();return
        self.hide()
        def capture():
            try:
                current=next((s for s in QApplication.screens() if s.name()==name),None)
                if current is None:raise ValueError('モニターが取り外されました')
                self.set_image(current.grabWindow(0).toImage())
            except Exception as e:self.status.setText(str(e))
            finally:self.show()
        QTimer.singleShot(250,capture)
    def encode(self,image,photo=False,stamp=''):
        image=image.scaled(1280,1280,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation) if max(image.width(),image.height())>1280 else image
        for size in (1280,960,640):
            if max(image.width(),image.height())>size:image=image.scaled(size,size,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
            rendered=self.stamped(image,stamp) if stamp else image
            for fmt in (('JPEG',) if photo else ('PNG','JPEG')):
                buf=QBuffer();buf.open(QIODevice.OpenModeFlag.WriteOnly);ok=rendered.save(buf,fmt,90);data=bytes(buf.data())
                if ok and len(data)<=MAX_IMAGE_BYTES:return data,'image/jpeg' if fmt=='JPEG' else 'image/png',QImage.fromData(data)
        raise ValueError('画像を圧縮できません')
    def send(self):
        if self.pending or self.capture_request:self.status.setText('前の送信の確認待ちです');return
        session=self.owner.active_realtime()
        if not session or not session.ready:self.status.setText('Realtime Chatに接続してください');return
        if getattr(session,'busy',False) or getattr(session,'listening',False) or getattr(getattr(session,'progress',None),'phase','') in BUSY_PHASES|{'listen','recognize'} or (getattr(session,'audio',None) and session.audio.state()[0]):self.status.setText('応答・認識中は送信できません');return
        try:
            if self.view.currentIndex()==0:
                self.begin_capture(send_now=True);return
            image=self.input_image if self.view.currentIndex()==1 else QImage()
            text=self.input_text if self.view.currentIndex()==1 else ''
            if image.isNull():event=attachment_event(text);sent=QImage()
            else:
                camera=self.view.currentIndex()==0 or self.input_camera
                stamp=self.live_stamp if self.view.currentIndex()==0 else self.input_stamp
                if camera and self.input_encoded is not None:data,mime,sent=self.input_encoded,'image/jpeg',image
                else:data,mime,sent=self.encode(image,camera,stamp if camera else '')
                event=attachment_event(data,mime)
                if camera:event['local_camera']=True
            session.transport.send(event);self.manual_pending=True;self.pending=(session.transport,event,sent,text,time.monotonic());self.status.setText('送信確認待ち（次の発話と組み合わせます）')
        except Exception as e:self.status.setText(str(e))
    def on_event(self,transport,event):
        if not self.pending or self.pending[0] is not transport:return
        _,request,image,text,_=self.pending
        if request.get('local_camera'):
            if event.get('type')!='local.camera_attachment' or event.get('event_id')!=request['event_id']:return
            status='accepted' if event.get('accepted') else 'rejected'
        else:status=attachment_status(event,request)
        if status=='accepted':
            self.sent_image=image;self.sent_text=text;self.sent_stamp=time.strftime('%H:%M:%S');self.pending=None;self.status.setText('サーバ受付済み：'+self.sent_stamp+'（画像認識能力はモデルに依存）');self.view.setCurrentIndex(2) if self.manual_pending else None;self.refresh()
            if self.manual_pending:self.attachment_notice('画像を受け取りました' if not image.isNull() else 'テキストを受け取りました',True)
        elif status=='rejected':
            self.pending=None;self.status.setText({'delete_failed':'旧カメラ画像の削除を確認できませんでした','create_rejected':'サーバが新しい画像を拒否しました','timeout':'画像更新の受付がタイムアウトしました'}.get(event.get('reason'),'画像更新または受付に失敗しました') if request.get('local_camera') else 'サーバが入力を拒否しました')
            if self.manual_pending:self.attachment_notice('入力を受け取れませんでした',False)
    def attachment_notice(self,text,success):
        self.owner.ctl.dispatch.emit(dict(op='show_message',text=text,duration=2.5,style='normal'))
        self.owner.ctl.dispatch.emit(dict(op='emotion',name='happy' if success else 'sad',value=.65,duration=1.5,fade_in=.2,fade_out=.4))
    def clear(self):
        if self.pending or self.capture_request:self.status.setText('送信処理中です');return
        self.input_encoded=None;self.input_image=QImage();self.input_text='';self.input_camera=False;self.input_stamp='';self.sent_image=QImage();self.sent_text='';self.sent_stamp='';self.pending=None;self.refresh();self.status.setText('ローカル表示を消去しました（会話履歴は保持）')
    def tick(self):
        self.camera_status.setText(self.status.text())
        now=time.monotonic()
        if self.camera and self.camera.process.poll() is not None:
            self.camera_failed('カメラを利用できません（デバイス停止）')
        if self.capture_request:
            future,requested,_,_=self.capture_request
            if future is not None and future.cancelled():self.fail_capture('Capture cancelled')
            elif self.capture_future and self.capture_future.done():self.finish_capture()
            elif now-requested>2.8:self.fail_capture('No fresh camera frame')
        if self.preview_future and self.preview_future.done():
            f,self.preview_future=self.preview_future,None
            try:
                header,image=f.result()
                health=self.camera_health
                first=health is not None and health.last_frame is None
                if health and not health.expired(time.monotonic()) and health.accept(header,not image.isNull(),time.monotonic()):
                    self.sequence=health.sequence
                    if self.isVisible() and self.view.currentIndex()==0:
                        self.live=image;self.last_frame=header['acquired_ns']/1e9;self.live_stamp=header['stamp'];self.refresh()
                    if first:
                        self.camera_btn.setText('カメラ停止');self.auto_camera.setEnabled(True)
                        self.status.setText('カメラ動作中（'+header.get('backend','')+'）')
                        self.auto_camera.setChecked(True)
            except Exception:pass
        if self.camera and self.camera_health.expired(time.monotonic()):
            self.camera_failed('カメラを利用できません（映像取得タイムアウト）')
        if self.camera and not self.preview_future and not self.capture_request and now>=self.next_probe:
            # Keep monitoring even when the preview window is hidden or on another tab.
            self.next_probe=now+(.067 if self.isVisible() and self.view.currentIndex()==0 else .5)
            try:self.preview_future=self.camera.request('FRAME',after_seq=self.sequence,transform=decode_preview)
            except Exception:self.camera_failed('カメラを利用できません（取得失敗）')

        if self.pending and (now-self.pending[4]>30 or self.owner.active_realtime() is None or self.owner.active_realtime().transport is not self.pending[0]):self.pending=None;self.status.setText('サーバ受付を確認できませんでした')
    def refresh(self,*args):
        mode=self.view.currentIndex();image=self.live if mode==0 else self.input_image if mode==1 else self.sent_image;text='' if mode==0 else self.input_text if mode==1 else self.sent_text
        stamp=self.live_stamp if mode==0 else self.input_stamp if mode==1 and self.input_camera else '';self.preview.image=image;self.preview.stamp=stamp;self.preview.setVisible(not bool(text));self.text.setVisible(bool(text));self.text.setPlainText(text) if text and self.text.toPlainText()!=text else None;self.preview.update()
