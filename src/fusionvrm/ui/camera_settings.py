"""Per-device camera settings and explicit preview using the shared worker."""
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QComboBox,
    QSpinBox,QCheckBox,QPushButton,QScrollArea,QWidget,QDialogButtonBox,QMessageBox)
from fusionvrm.vision.camera_settings import discover,load_profile,save_profile,device_path
from fusionvrm.vision.camera_ipc import CameraProcess


class CameraSettings(QDialog):
    def __init__(self,parent,device_id):
        super().__init__(parent)
        self.device_id=device_id;self.profile=load_profile(device_id);self.modes=[];self.controls=[];self.widgets={}
        self.worker=None;self.pending=None;self.seq=0
        self.setWindowTitle('カメラ設定');self.resize(560,660)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel(device_path(device_id) or 'Qt Multimedia camera'))
        form=QFormLayout();layout.addLayout(form)
        self.backend=QComboBox()
        for label,value in [('Auto（自動選択）','auto'),('V4L2','v4l2'),('FFmpeg','ffmpeg'),('Qt Multimedia','qt')]:self.backend.addItem(label,value)
        self.backend.setCurrentIndex(max(0,self.backend.findData(self.profile['backend'])))
        form.addRow('取得方式',self.backend)
        self.format=QComboBox();self.resolution=QComboBox();self.fps=QComboBox()
        form.addRow('映像形式',self.format);form.addRow('解像度',self.resolution);form.addRow('取得FPS',self.fps)
        self.format.currentIndexChanged.connect(self.update_resolutions);self.resolution.currentIndexChanged.connect(self.update_rates)
        self.discovery=QLabel('対応パラメータを取得中…');self.discovery.setWordWrap(True);layout.addWidget(self.discovery)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);body=QWidget();self.control_form=QFormLayout(body);self.scroll.setWidget(body);layout.addWidget(self.scroll,1)
        row=QHBoxLayout();self.reset=QPushButton('調整項目を初期値に');self.reset.clicked.connect(self.reset_controls);row.addWidget(self.reset)
        self.preview_button=QPushButton('プレビュー開始');self.preview_button.clicked.connect(self.toggle_preview);row.addWidget(self.preview_button);layout.addLayout(row)
        self.preview=QLabel('プレビュー停止中');self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter);self.preview.setMinimumHeight(160);layout.addWidget(self.preview)
        self.status=QLabel('設定の変更は次の取得開始時に適用します．');self.status.setWordWrap(True);layout.addWidget(self.status)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.save_button=buttons.button(QDialogButtonBox.StandardButton.Save);self.save_button.setEnabled(False);self.preview_button.setEnabled(False)
        self.executor=ThreadPoolExecutor(max_workers=1);self.discovery_future=self.executor.submit(discover,device_id)
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(100)
        self.format.addItem('Auto（自動選択）',None)

    def set_modes(self):
        saved=self.profile['mode']
        self.format.blockSignals(True);self.format.clear();self.format.addItem('Auto（自動選択）',None)
        for fmt in dict.fromkeys(m['format'] for m in self.modes):self.format.addItem(fmt,fmt)
        # Preserve a saved explicit mode if probing is unavailable, not silently reset it.
        if saved and self.format.findData(saved['format'])<0 and not self.modes:
            self.modes=[saved];self.format.addItem(saved['format']+'（保存済み・未確認）',saved['format'])
        if saved and saved not in self.modes:
            self.discovery.setText(self.discovery.text()+' 保存済みモードが見つからないためAutoを選択します．');saved=None
        self.format.setCurrentIndex(max(0,self.format.findData(saved['format'] if saved else None)));self.format.blockSignals(False)
        self.update_resolutions()
        if saved:
            self.resolution.setCurrentIndex(max(0,self.resolution.findData(f"{saved['width']}x{saved['height']}")))
            self.fps.setCurrentIndex(max(0,self.fps.findData(saved['fps'])))

    def update_resolutions(self,*_):
        fmt=self.format.currentData();old=self.resolution.currentData()
        self.resolution.blockSignals(True);self.resolution.clear()
        for m in self.modes:
            if m['format']!=fmt:continue
            key=f"{m['width']}x{m['height']}"
            if self.resolution.findData(key)<0:self.resolution.addItem(key.replace('x',' × '),key)
        self.resolution.setCurrentIndex(max(0,self.resolution.findData(old)));self.resolution.blockSignals(False)
        self.resolution.setEnabled(bool(fmt));self.update_rates()

    def update_rates(self,*_):
        fmt=self.format.currentData();res=self.resolution.currentData();old=self.fps.currentData();self.fps.clear()
        for m in self.modes:
            if m['format']==fmt and f"{m['width']}x{m['height']}"==res:self.fps.addItem(f"{m['fps']:g} fps",m['fps'])
        self.fps.setCurrentIndex(max(0,self.fps.findData(old)));self.fps.setEnabled(bool(res))

    def build_controls(self):
        for c in self.controls:
            name=c['name'];value=self.profile['controls'].get(name,c['value'])
            if c['kind']=='bool':
                w=QCheckBox();w.setChecked(bool(value));getter=lambda w=w:int(w.isChecked());setter=lambda v,w=w:w.setChecked(bool(v))
            elif c['kind'] in ('menu','intmenu'):
                w=QComboBox()
                for n,label in c['items'].items():w.addItem(label,n)
                w.setCurrentIndex(max(0,w.findData(value)));getter=w.currentData;setter=lambda v,w=w:w.setCurrentIndex(max(0,w.findData(v)))
            else:
                w=QSpinBox();w.setRange(max(-2147483648,c['minimum']),min(2147483647,c['maximum']));w.setSingleStep(c['step']);w.setValue(value);getter=w.value;setter=w.setValue
            self.widgets[name]=(c,w,getter,setter)
            # Explicit opt-in prevents unrelated controls from being written.
            enabled=QCheckBox(name);enabled.setChecked(name in self.profile['controls']);w.setEnabled(enabled.isChecked());enabled.toggled.connect(w.setEnabled)
            if c['inactive']:enabled.setToolTip('現在は自動設定等によって無効です．手動設定に切り替えた場合のみ適用可能です．')
            self.widgets[name]=(c,w,getter,setter,enabled);self.control_form.addRow(enabled,w)

    def reset_controls(self):
        for c,w,getter,setter,enabled in self.widgets.values():setter(c['default']);enabled.setChecked(True)
        self.status.setText('初期値を選択しました．保存またはプレビューで適用します．')

    def current_profile(self):
        mode=None
        if self.format.currentData() and self.resolution.currentData() and self.fps.currentData():
            width,height=map(int,self.resolution.currentData().split('x'));mode=dict(format=self.format.currentData(),width=width,height=height,fps=self.fps.currentData())
        # Preserve saved controls if enumeration failed.
        controls={name:getter() for name,(c,w,getter,setter,enabled) in self.widgets.items() if enabled.isChecked()}
        if not self.widgets:controls=self.profile['controls']
        return dict(backend=self.backend.currentData(),mode=mode,controls=controls)

    def toggle_preview(self):
        if self.worker:self.stop_preview();return
        try:
            self.worker=CameraProcess(self.device_id,self.current_profile());self.seq=0;self.pending=None
            self.preview_button.setText('プレビュー停止');self.status.setText('映像取得中…');self.preview.setText('初期化中…')
        except Exception as exc:self.status.setText(str(exc))

    def stop_preview(self):
        worker,self.worker=self.worker,None
        if self.pending:self.pending.cancel();self.pending=None
        if worker:worker.close(wait=True)
        self.preview_button.setText('プレビュー開始');self.preview.setText('プレビュー停止中')

    def tick(self):
        if self.discovery_future and self.discovery_future.done():
            try:
                self.modes,self.controls=self.discovery_future.result();self.discovery.setText(f'対応モード {len(self.modes)} 件・調整項目 {len(self.controls)} 件．列挙できない形式はAutoで取得します．')
            except Exception as exc:self.discovery.setText('自動列挙できません：'+str(exc)+'．Autoは利用できます．')
            self.discovery_future=None;self.set_modes();self.build_controls();self.save_button.setEnabled(True);self.preview_button.setEnabled(True)
        if not self.worker:return
        if self.worker.process.poll() is not None:
            self.stop_preview();self.status.setText('カメラ取得に失敗しました．端末ログを確認してください．');return
        if self.pending:
            if not self.pending.done():return
            try:
                header,data=self.pending.result();self.seq=header['sequence'];pix=QPixmap();pix.loadFromData(data)
                if not pix.isNull():self.preview.setPixmap(pix.scaled(440,200,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
                rate=header.get('measured_fps');mode=header.get('mode');source=f" / 入力設定 {mode['width']}×{mode['height']} {mode['format']}" if mode else ''
                self.status.setText(f"{header['backend']} / 配信 {header['width']}×{header['height']}"+ (f' / 実測 {rate:g} fps' if rate is not None else '')+source)
            except Exception as exc:self.status.setText('映像待ち：'+str(exc))
            self.pending=None
        try:self.pending=self.worker.request('FRAME',after_seq=self.seq)
        except Exception as exc:self.status.setText(str(exc));self.stop_preview()

    def save(self):
        try:save_profile(self.device_id,self.current_profile())
        except Exception as exc:QMessageBox.warning(self,'保存エラー',str(exc));return
        self.accept()

    def done(self,result):
        self.timer.stop();self.stop_preview();self.executor.shutdown(wait=False,cancel_futures=True);super().done(result)
