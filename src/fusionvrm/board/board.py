"""Isolated browser surface. All Qt operations run on the GUI thread."""
import re
import json
import sys
from fusionvrm.board.settings import board_settings
from fusionvrm.board.appearance import DEFAULT_OPACITY, initial_appearance, scrollbar_script
from fusionvrm.board.icons import vector_icon
from fusionvrm.ui.window_controls import CornerGrip, position_grips, request_native_move
from fusionvrm.ui.x11_transient import publish_parent
from collections import deque
from PySide6.QtCore import Qt, QUrl, QTimer, QEvent, QRect, QSize
from PySide6.QtGui import QColor, QDesktopServices, QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QHBoxLayout, QLabel, QWidget, QFrame, QMenu, QCheckBox, QSlider, QInputDialog, QMessageBox
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor
from PySide6.QtWebEngineWidgets import QWebEngineView

MAX_HTML = 512 * 1024


def validate_url(url):
    u = QUrl(url)
    if not u.isValid() or u.scheme() not in ('http', 'https') or not u.host() or u.userInfo():
        raise ValueError('HTTP/HTTPS URL only (no embedded credentials)')
    return u


class RestrictedRequests(QWebEngineUrlRequestInterceptor):
    music_only=False
    def interceptRequest(self, info):
        if self.music_only and info.requestUrl().scheme() not in ('data','about','blob'):
            info.block(True);return
        if info.requestUrl().scheme() not in ('http', 'https', 'data', 'blob', 'about'):
            info.block(True)


class BoardPage(QWebEnginePage):
    def __init__(self, *args):
        super().__init__(*args)
        self.console_log = deque(maxlen=100)
        self.music_only=False

    def javaScriptConsoleMessage(self, level, message, line, source):
        # Keep diagnostics local and bounded; do not include source URLs.
        self.console_log.append(f'{level.name}: {message[:1000]} (line {line})')

    def log_loading(self, info):
        if info.status().name == "LoadFailedStatus":
            self.console_log.append(f"Load failed: {info.errorDomain().name} ({info.errorCode()}) {info.errorString()[:300]}")

    def log_certificate(self, error):
        self.console_log.append(f"TLS certificate rejected: {error.type().name}")
        error.rejectCertificate()

    def acceptNavigationRequest(self, url, kind, main):
        return url.scheme() in (('data','about','blob') if self.music_only else ('http', 'https', 'data', 'blob', 'about'))

    def createWindow(self, kind):
        return None


class MiniBrowser(QWidget):
    """Native floating browser. No screen capture or synthetic browser input."""
    def __init__(self, owner, glass=False, board_number=1):
        # Match Chat's non-modal dialog window type, while retaining this
        # independent browser process and the native transient parent.
        super().__init__(None, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self._overlay_parent_id=0
        self._watched_xid=0
        self._parent_sync_pending=False
        self._parent_events=None
        self.owner = owner
        self.glass = glass
        self.board_number=board_number
        self.original_html=None
        self.new_board_callback=None
        self.copy_board_callback=None
        self.remove_board_callback=None
        self.select_board_callback=None
        self.manual_hide_callback=None
        self.manual_edit_callback=None
        self.active = False
        self.suppressed = False
        self.desired_visible = False
        self._positioned = False
        self._drag_offset = None
        self._page_fullscreen = False
        self.setWindowTitle(f'FusionVRM Board {board_number}')
        if glass:self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMinimumSize(320, 210)
        self.resize(800, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(self)
        self.panel = panel
        panel.setObjectName('glassPanel')
        panel.setStyleSheet('QFrame#glassPanel { background: rgba(24, 43, 58, 185); border: 1px solid rgba(140, 215, 245, 105); border-radius: 9px; } QLabel { color: #e5f4ff; } QPushButton { color: #e5f4ff; background: transparent; border: 0; padding: 3px 9px; } QPushButton:hover { background: rgba(140, 215, 245, 55); border-radius: 4px; }')
        layout.addWidget(panel)
        content = QVBoxLayout(panel)
        content.setContentsMargins(18, 5, 18, 18)
        content.setSpacing(3)
        header = QHBoxLayout()
        self.handle = QLabel('FusionVRM  ·  Board', panel)
        self.handle.setFixedHeight(22)
        self.handle.setToolTip('左ドラッグで移動／ダブルクリックで位置リセット')
        self.handle.setCursor(Qt.CursorShape.SizeAllCursor)
        header.addWidget(self.handle, 1)
        self.opacity_slider=QSlider(Qt.Orientation.Horizontal,panel)
        self.opacity_slider.setRange(0,100);self.opacity_slider.setValue(DEFAULT_OPACITY)
        self.opacity_slider.setFixedWidth(70);self.opacity_slider.setAccessibleName('ボード背景の不透明度')
        self.opacity_slider.setToolTip('ボード背景の不透明度（0–100%，文字・画像は変化しません）')
        self.opacity_label=QLabel(f'{DEFAULT_OPACITY}%',panel);self.opacity_label.setFixedWidth(36)
        self.opacity_slider.valueChanged.connect(self.set_background_opacity)
        header.addWidget(self.opacity_slider);header.addWidget(self.opacity_label)
        self.add_button=QPushButton('＋',panel);self.add_button.setFixedSize(28,24)
        self.add_button.setToolTip('新規ボードを追加');self.add_button.setAccessibleName('新規ボードを追加')
        self.add_button.clicked.connect(lambda:self.new_board_callback(self) if self.new_board_callback else None)
        header.addWidget(self.add_button)
        self.layer_menu_button=QPushButton('⋮',panel);self.layer_menu_button.setFixedSize(28,24)
        self.layer_menu_button.setToolTip('ボードメニュー');self.layer_menu_button.setAccessibleName('ボードメニュー')
        self.layer_menu_button.clicked.connect(lambda:self.board_menu(self.handle.rect().bottomLeft()))
        header.addWidget(self.layer_menu_button)
        self.hide_button=QPushButton(panel);self.hide_button.setIcon(vector_icon("close"));self.hide_button.setIconSize(QSize(18,18));self.hide_button.setAccessibleName("ボードを非表示");self.hide_button.setFixedSize(28,24);self.hide_button.setToolTip("ボードを非表示");self.hide_button.clicked.connect(self.close_layer);header.addWidget(self.hide_button);self.hide_button.setStyleSheet("QPushButton { background: transparent; padding: 0; border: none; } QPushButton:hover { background: rgba(255,255,255,35); border-radius: 4px; }")
        content.addLayout(header)
        self.view = QWebEngineView(panel)
        if glass:self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        content.addWidget(self.view, 1)
        # Native controls, not executable HTML or a new HTTP endpoint.
        self.music_controls = QFrame(panel); self.music_controls.setObjectName('musicControls')
        music_row = QHBoxLayout(self.music_controls); music_row.setContentsMargins(5, 2, 5, 2)
        self.music_buttons = {}; self.music_label = QLabel('停止中', self.music_controls)
        self.music_id = None; self.music_seq = None; self.music_callback = None
        for action, label in (('play', '再生／再開'), ('pause', '一時停止'), ('stop', '停止（先頭に戻る）')):
            button = QPushButton(self.music_controls); button.setIcon(vector_icon(action)); button.setIconSize(QSize(22,22))
            button.setFixedSize(36,32); button.setToolTip(label); button.setAccessibleName(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, a=action: self.music_clicked(a))
            music_row.addWidget(button); self.music_buttons[action] = button
        self.music_seek=QSlider(Qt.Orientation.Horizontal,self.music_controls);self.music_seek.setRange(0,0);self.music_seek.setEnabled(False)
        self.music_seek.setToolTip('再生位置');self.music_seek.sliderReleased.connect(lambda:self.music_clicked('seek:'+str(self.music_seek.value())))
        self.music_clock=QLabel('0:00 / 0:00',self.music_controls)
        music_row.addWidget(self.music_label);music_row.addWidget(self.music_seek,1);music_row.addWidget(self.music_clock)
        self.music_controls.setStyleSheet('QFrame#musicControls { background: rgba(24,43,58,100); border-radius: 6px; } QPushButton:hover { background: rgba(235,242,255,48); border-radius: 4px; }')
        content.addWidget(self.music_controls); self.music_controls.hide()
        self.content_layout = content
        self.media_panel=None;self.media_type=None;self.media_id=None
        self.grips=[CornerGrip(self,left,top) for left,top in ((True,True),(False,True),(True,False),(False,False))]
        self.handle.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.handle.customContextMenuRequested.connect(self.board_menu)
        self.position_grips()
        self.profile = QWebEngineProfile(self)
        # Preserve the actual Chromium version; remove only the Qt marker.
        self.original_user_agent = self.profile.httpUserAgent()
        self.profile.setHttpUserAgent(re.sub(r'\s+QtWebEngine/[^\s]+', '', self.original_user_agent))
        self.interceptor = RestrictedRequests(self.profile)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.profile.downloadRequested.connect(lambda d: d.cancel())
        self.view.setPage(BoardPage(self.profile, self.view))
        self.page().setBackgroundColor(QColor(0, 0, 0, 0) if glass else QColor(24,43,58))
        s = self.view.settings()
        for name in ('LocalContentCanAccessFileUrls', 'JavascriptCanOpenWindows', 'AllowRunningInsecureContent', 'ScreenCaptureEnabled', 'PluginsEnabled'):
            attr = getattr(QWebEngineSettings.WebAttribute, name, None)
            if attr is not None: s.setAttribute(attr, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        self.page().fullScreenRequested.connect(self.on_fullscreen_request)
        self.fullscreen_shortcut = QShortcut(QKeySequence("F11"), self)
        self.fullscreen_shortcut.activated.connect(self.toggle_fullscreen)
        self.escape_shortcut = QShortcut(QKeySequence("Esc"), self)
        self.escape_shortcut.setEnabled(False)
        self.escape_shortcut.activated.connect(self.exit_fullscreen)
        self.page().featurePermissionRequested.connect(lambda origin, feature: self.page().setFeaturePermission(origin, feature, QWebEnginePage.PermissionPolicy.PermissionDeniedByUser))
        self.view.loadFinished.connect(self.on_loaded)
        self.view.loadStarted.connect(self.on_load_started)
        self.page().loadingChanged.connect(self.page().log_loading)
        self.page().certificateError.connect(self.page().log_certificate)
        from PySide6.QtWebEngineCore import QWebEngineScript
        script = QWebEngineScript()
        script.setName('fusionvrm-media-diagnostics')
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        script.setRunsOnSubFrames(True)
        script.setSourceCode("""document.addEventListener('error', e => {
          const m = e.target;
          if (m instanceof HTMLImageElement) console.warn('[FusionVRM image] image load failed');
          if (m instanceof HTMLMediaElement) console.warn('[FusionVRM media] ' + JSON.stringify({code:m.error?.code, message:m.error?.message, networkState:m.networkState, readyState:m.readyState}));
        }, true);""")
        self.page().scripts().insert(script)
        scrollbar = QWebEngineScript()
        scrollbar.setName('fusionvrm-board-scrollbar')
        scrollbar.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        scrollbar.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        scrollbar.setRunsOnSubFrames(True)
        scrollbar.setSourceCode(scrollbar_script())
        self.page().scripts().insert(scrollbar)
        self.status = '未表示'
        self.revision = 0
        self.source_kind = 'empty'
        # In the isolated board process, only explicit clicks inside this panel
        # request keyboard focus. Automatic Board display does not steal focus.
        self.handle.installEventFilter(self)
        self.geometry_settings=board_settings()
        opacity, frame = initial_appearance(self.geometry_settings, board_number)
        self.geometry_timer=QTimer(self);self.geometry_timer.setSingleShot(True);self.geometry_timer.setInterval(300);self.geometry_timer.timeout.connect(self.save_board_geometry)
        self.appearance(opacity,frame)
        saved=self.geometry_settings.value('geometry')
        if isinstance(saved,QRect) and saved.width()>=320 and saved.height()>=210 and any(screen.availableGeometry().intersected(saved).width()>=80 and screen.availableGeometry().intersected(saved).height()>=40 for screen in QApplication.screens()):
            self.setGeometry(saved);self._positioned=True

    def set_overlay_parent(self, xid):
        """Remember the actual avatar XID passed through the existing IPC."""
        if QApplication.platformName()!='xcb':return
        xid=int(xid)
        if xid==self._overlay_parent_id:return
        self._overlay_parent_id=xid
        if self.isVisible():self.schedule_parent_sync()

    def remap_after_mode_change(self):
        """Re-map only requested panels after their parent changes window type.

        A WM may retain a stale transient stacking relationship even when
        QWidget.isVisible() is true and the parent's XID has not changed.
        Do not use hide_board()/show_board(): those are content/visibility
        operations, not a native window transition.
        """
        if not self.desired_visible or self.suppressed:return
        self.hide()
        # Install the actual parent before mapping, then repair any hint Qt
        # replaces during show. Let the WM place the transient; no restacking.
        if QApplication.platformName()=='xcb' and self._overlay_parent_id:
            publish_parent(int(self.winId()),self._overlay_parent_id,'Board')
        self.show()
        self.schedule_parent_sync()

    def schedule_parent_sync(self):
        # One queued call per event batch, not a repeating timer. Qt may
        # overwrite the X11 hint during its own show/activation processing.
        if self._parent_sync_pending or not self.isVisible():return
        self._parent_sync_pending=True
        QTimer.singleShot(0,self.sync_overlay_parent)

    def sync_overlay_parent(self):
        self._parent_sync_pending=False
        if QApplication.platformName()=='xcb' and self.isVisible() and self._overlay_parent_id:
            self._watched_xid=int(self.winId())
            if self._parent_events is None:
                from fusionvrm.ui.x11_parent_events import ParentHintEvents
                self._parent_events=ParentHintEvents(self)
                QApplication.instance().installNativeEventFilter(self._parent_events)
            publish_parent(self._watched_xid,self._overlay_parent_id,'Board')

    def event(self,event):
        result=super().event(event)
        if event.type()==QEvent.Type.WinIdChange and getattr(self,'_overlay_parent_id',0) and self.isVisible():
            self.schedule_parent_sync()
        return result

    def showEvent(self,event):
        super().showEvent(event)
        self.schedule_parent_sync()

    def hideEvent(self,event):
        self._watched_xid=0
        super().hideEvent(event)

    def appearance(self, opacity, frame):
        opacity=max(0,min(100,int(opacity)))
        frame=bool(frame)
        self._opacity=opacity;self._frame=frame
        blocked=self.opacity_slider.blockSignals(True)
        try:self.opacity_slider.setValue(opacity)
        finally:self.opacity_slider.blockSignals(blocked)
        self.opacity_label.setText(f'{opacity}%')
        alpha=round(255*opacity/100) if self.glass else 255
        border='1px solid rgba(140,215,245,105)' if frame else 'none'
        self.panel.setStyleSheet(f'QFrame#glassPanel {{ background: rgba(24,43,58,{alpha}); border: {border}; border-radius: {9 if frame else 0}px; }} QLabel {{ color: #e5f4ff; }} QPushButton {{ color: #e5f4ff; background: transparent; border: 0; padding: 3px 9px; }}')
        self.handle.setText(f'Board {self.board_number}')
        for grip in self.grips:grip.raise_()
        self.geometry_settings.setValue('opacity',opacity)
        self.geometry_settings.setValue('frame',frame)
        self.geometry_settings.sync()

    def set_background_opacity(self,value):
        self.appearance(value,self._frame)

    def edit_layer_url(self):
        url,ok=QInputDialog.getText(self,'Board URL','HTTP/HTTPS URL',text=self.page().url().toString() if self.source_kind=='url' else '')
        if ok:
            try:
                if self.manual_edit_callback:self.manual_edit_callback(self.board_number)
                self.navigate(url)
            except ValueError as e:QMessageBox.warning(self,'Board',str(e))

    def edit_layer_html(self):
        html,ok=QInputDialog.getMultiLineText(self,'Board HTML','HTML',self.original_html or '<body style="background:transparent;color:white"> </body>')
        if ok:
            try:
                if self.manual_edit_callback:self.manual_edit_callback(self.board_number)
                self.html(html)
            except ValueError as e:QMessageBox.warning(self,'Board',str(e))

    def position_grips(self):
        position_grips(self)
    def board_menu(self,pos):
        menu=QMenu(self)
        if self.select_board_callback:
            from fusionvrm.board.ids import BOARD_IDS
            slots=menu.addMenu('Board IDを指定して表示')
            for number in BOARD_IDS:slots.addAction(f'Board {number}',lambda checked=False,n=number:self.select_board_callback(n))
        if self.new_board_callback:menu.addAction('新規ボード',lambda:self.new_board_callback(self))
        if self.copy_board_callback:
            copy=menu.addAction('このボードを複製',lambda:self.copy_board_callback(self))
            copy.setEnabled((self.source_kind=='url' or (self.source_kind=='html' and self.original_html is not None)) and not self.music_id)
        if self.board_number!=1:menu.addAction('URLを表示…',self.edit_layer_url);menu.addAction('HTMLを編集…',self.edit_layer_html)
        if self.remove_board_callback:menu.addAction('このボードを削除',lambda:self.remove_board_callback(self))
        menu.addAction('ボードを非表示',self.close_layer);menu.addAction('位置リセット',self.reset_position);menu.exec(self.handle.mapToGlobal(pos))
    def save_board_geometry(self):
        if self._positioned:
            self.geometry_settings.setValue('geometry',self.geometry());self.geometry_settings.sync()

    def moveEvent(self,event):
        super().moveEvent(event)
        if hasattr(self,'geometry_timer'):self.geometry_timer.start()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.position_grips()
        if hasattr(self,'geometry_timer'):self.geometry_timer.start()

    def on_fullscreen_request(self, request):
        # Chromium expands the requested element to the WebEngine viewport.
        # The containing floating window must remain unchanged.
        if request.toggleOn() and not self.active:
            request.reject()
            return
        request.accept()
        self._page_fullscreen = request.toggleOn()
        self.escape_shortcut.setEnabled(self._page_fullscreen)

    def exit_fullscreen(self):
        if self._page_fullscreen:
            self.page().triggerAction(QWebEnginePage.WebAction.ExitFullScreen)

    def toggle_fullscreen(self):
        if self._page_fullscreen:
            self.exit_fullscreen()
        elif self.active and self.source_kind!='media':
            self.page().runJavaScript("""(() => {
                const video = document.querySelector('video');
                const target = video || document.documentElement;
                if (target.requestFullscreen) target.requestFullscreen().catch(e => console.warn(String(e)));
            })()""")

    def on_load_started(self):
        if self.source_kind=='media':return
        self.revision += 1
        self.status = '読込中'

    def on_loaded(self, ok):
        if self.source_kind=='media':return
        if self.page().url().scheme() in ('http','https') and self.source_kind!='url':
            self.clear_music_controls();self.source_kind='url';self.appearance(self._opacity,self._frame)
        self.status = '読込完了' if ok else '読込失敗（URL・埋め込み制限等を確認）'

    def page(self):
        return self.view.page()

    def reset_position(self):
        self.exit_fullscreen()
        area = self.owner.screen().availableGeometry()
        self.resize(min(800, area.width()), min(480, area.height()))
        x = self.owner.x() + self.owner.width() + 12
        if x + self.width() > area.right() + 1:
            x = self.owner.x() - self.width() - 12
        x = max(area.left(), min(x, area.right() - self.width() + 1))
        y = max(area.top(), min(self.owner.y(), area.bottom() - self.height() + 1))
        self.move(x, y)
        self._positioned = True

    def follow(self, delta):
        if self._positioned:
            target=self.pos()+delta
            # Keep the drag header reachable if avatar dragging would move it off-screen.
            areas=[screen.availableGeometry() for screen in QApplication.screens()]
            header=QRect(target.x(),target.y(),self.width(),min(30,self.height()))
            if areas and not any(area.intersected(header).width()>=min(80,self.width()) and area.intersected(header).height()>=min(20,header.height()) for area in areas):
                area=self.owner.screen().availableGeometry()
                target.setX(max(area.left(),min(target.x(),area.right()-min(self.width(),area.width())+1)))
                target.setY(max(area.top(),min(target.y(),area.bottom()-min(self.height(),area.height())+1)))
            self.move(target)

    def set_suppressed(self,value):
        value=bool(value)
        if self.suppressed==value:return
        self.suppressed=value
        if value:
            self.hide_board(preserve_desired=True,reason='suppressed')
        elif self.desired_visible:self.show_board()

    def show_board(self, *, activate=False):
        self.desired_visible=True
        if self.suppressed:
            self.owner.board_layout(False)
            return
        if not self._positioned:
            self.reset_position()
        self.active = True
        newly_visible=not self.isVisible()
        self.show()
        # Defer until Qt completes mapping, just like Chat. Also recheck
        # after an explicit activation of an already visible Board.
        if newly_visible or activate:self.schedule_parent_sync()
        self.page().setVisible(True)
        self.page().setAudioMuted(self.source_kind=='media')
        if newly_visible or activate:self.raise_()
        # Only an explicit user action requests focus. Content updates and
        # tray restoration retain the non-activating presentation policy.
        if activate:self.activateWindow()
        if self.source_kind=='media' and self.media_panel:self.media_panel.schedule_video()
        self.owner.board_layout(True)

    def hide_board(self,checked=False,*,preserve_desired=False,reason='user'):
        # Qt clicked(bool) may supply checked; only explicit suppression preserves intent.
        if self.active:print('Board: hide requested ('+reason+')',file=sys.stderr,flush=True)
        if not preserve_desired:self.desired_visible=False
        self.save_board_geometry()
        self._drag_offset = None
        self.active = False
        self.exit_fullscreen()
        self.page().setAudioMuted(True)
        if self.media_panel:self.media_panel.pause()
        self.hide()
        self.owner.board_layout(False)

    def music_clicked(self, action):
        if self.music_id is not None and self.music_callback and self.source_kind == 'html':
            self.music_callback(self.music_id, self.music_seq, action)

    def clear_music_controls(self):
        self.music_id = None; self.music_seq = None; self.music_controls.hide()
        self.interceptor.music_only=False;self.page().music_only=False

    def show_music_controls(self, ident, seq):
        self.music_id = ident; self.music_seq = seq
        self.music_seek.setRange(0,0);self.music_seek.setEnabled(False);self.music_clock.setText('0:00 / 0:00')
        self.music_controls.show(); self.update_music_controls(ident, seq, 'playing')

    def update_music_frame(self,ident,seq,data):
        if (ident,seq)!=(self.music_id,self.music_seq) or not self.active:return
        duration=max(0,min(3600000,int(data['duration']*1000)))
        seek=self.music_seek
        if seek.minimum()!=0 or seek.maximum()!=duration:seek.setRange(0,duration)
        enabled=bool(duration>0 and data.get('seekable',False))
        if seek.isEnabled()!=enabled:seek.setEnabled(enabled)
        if not seek.isSliderDown():
            position=max(0,min(duration,int(data['position']*1000)))
            if seek.value()!=position:seek.setValue(position)
        def fmt(ms):
            seconds=max(0,int(ms)//1000)
            return f'{seconds//60}:{seconds%60:02d}'
        clock=fmt(self.music_seek.value())+' / '+fmt(duration)
        if self.music_clock.text()!=clock:self.music_clock.setText(clock)
        payload=json.dumps(data,ensure_ascii=True,allow_nan=False)
        self.page().runJavaScript('if(window.fusionMusicFrame)window.fusionMusicFrame('+payload+');')

    def update_music_controls(self, ident, seq, state):
        if (ident, seq) != (self.music_id, self.music_seq): return
        labels = {'playing':'再生中', 'paused':'一時停止中', 'waiting':'会話終了待ち', 'stopped':'停止中'}
        if state not in labels: return
        self.music_label.setText(labels[state])
        if state=='stopped':
            self.music_seek.setRange(0,0);self.music_seek.setEnabled(False);self.music_clock.setText('0:00 / 0:00')
            self.page().runJavaScript('if(window.fusionMusicFrame)window.fusionMusicFrame({type:"fusionvrm.music",position:0,duration:0,playing:false,volume:0,rms:0,spectrum:Array(32).fill(0),waveform:Array(64).fill(0),analysis_available:false});')
        self.music_buttons['play'].setEnabled(state in ('paused','stopped'))
        self.music_buttons['pause'].setEnabled(state in ('playing','waiting'))
        self.music_buttons['stop'].setEnabled(state != 'stopped')

    def clear_media(self):
        self.clear_music_controls()
        if self.media_panel:self.media_panel.clear();self.media_panel.hide()
        self.media_type=None;self.media_id=None;self.view.show()

    def media_failed(self,message):
        self.status=message;self.owner.board_layout(self.active)

    def media(self,path,kind,ident,name=None):
        from fusionvrm.board.media_panel import MediaPanel
        self.original_html=None;self.clear_music_controls();self.exit_fullscreen();self.revision+=1;self.source_kind='media';self.media_type=kind;self.media_id=ident
        self.view.stop();self.page().setAudioMuted(True);self.view.hide()
        if self.media_panel is None:
            self.media_panel=MediaPanel(self.panel,self.media_failed);self.content_layout.insertWidget(1,self.media_panel,1)
        try:
            self.media_panel.set_media(path,kind,name);self.media_panel.show();self.status='読込完了';self.show_board()
        except Exception:
            self.media_panel.clear();self.media_panel.hide();self.status='メディア表示失敗';self.show_board();raise

    def navigate(self, url):
        u = validate_url(url)
        self.clear_media()
        self.exit_fullscreen()
        self.status = '読込中'
        self.page().console_log.clear()
        self.revision += 1
        self.source_kind = 'url'
        self.original_html=None
        self.appearance(self._opacity,self._frame)
        self.view.setUrl(u)
        self.show_board()

    def html(self, source, *, music=False):
        if len(source.encode('utf-8')) > MAX_HTML: raise ValueError('HTML exceeds 512 KiB')
        self.clear_media()
        self.exit_fullscreen()
        self.status = '読込中'
        self.page().console_log.clear()
        self.revision += 1
        self.source_kind = 'html'
        self.original_html=source
        self.interceptor.music_only=music;self.page().music_only=music
        self.appearance(self._opacity,self._frame)
        self.view.setHtml(source)
        self.show_board()

    def eventFilter(self, obj, event):
        # Intercept only the browser's own widgets, never avatar or other apps.
        kind = event.type()
        if kind not in (QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
            return False
        if not isinstance(obj, QWidget) or not (obj is self or self.isAncestorOf(obj)):
            return False
        if kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton and (obj is self.handle or event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._drag_offset = None
            self.reset_position()
            return True
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton and (obj is self.handle or event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            if request_native_move(self):
                return True
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            return True
        if kind == QEvent.Type.MouseMove and self._drag_offset is not None:
            if event.buttons() & Qt.MouseButton.LeftButton:
                self.move(event.globalPosition().toPoint() - self._drag_offset)
                return True
            self._drag_offset = None
        if kind == QEvent.Type.MouseButtonRelease and self._drag_offset is not None:
            self._drag_offset = None
            return True
        return False

    def close_layer(self,checked=False):
        if self.manual_hide_callback:self.manual_hide_callback(self.board_number)
        self.hide_board()

    def closeEvent(self, event):
        event.ignore()
        self.close_layer()

    def shutdown(self):
        if self._parent_events is not None:
            QApplication.instance().removeNativeEventFilter(self._parent_events)
            self._parent_events=None
        self.handle.removeEventFilter(self)
        self.page().setAudioMuted(True)
        self.view.stop()
        self.hide()
        self.page().deleteLater()
        self.deleteLater()


class BrowserTest(QDialog):
    def __init__(self, owner):
        super().__init__(owner); self.setWindowTitle('ボード表示テスト'); self.resize(650,540)
        root=QVBoxLayout(self)
        layout=QVBoxLayout();root.addLayout(layout)
        self.url=QLineEdit('https://example.org'); layout.addWidget(self.url)
        self.source=QPlainTextEdit('<body style="color:white;font:28px sans-serif;background:transparent"><h1>FusionVRM</h1><p>操作テスト</p><button onclick="this.textContent=\'クリック成功\'">クリック</button><p><input placeholder="文字入力"></p><input type="range"></body>'); layout.addWidget(self.source)
        row=QHBoxLayout(); layout.addLayout(row)
        for label,op in [('URL表示',lambda:owner.board.navigate(self.url.text())),('HTML表示',lambda:owner.board.html(self.source.toPlainText())),('非表示',owner.board.hide_board)]:
            b=QPushButton(label);row.addWidget(b);b.clicked.connect(lambda checked=False,f=op:self.run(f))
        extra=QHBoxLayout();layout.addLayout(extra)
        for label,op in [('位置リセット',owner.board.reset_position),('外部ブラウザで開く',lambda:QDesktopServices.openUrl(validate_url(self.url.text())))]:
            b=QPushButton(label);extra.addWidget(b);b.clicked.connect(lambda checked=False,f=op:self.run(f))
        details=QPushButton('詳細診断…');layout.addWidget(details);details.clicked.connect(lambda:self.diagnostics(owner))
        hint=QLabel('上端の透明領域：左ドラッグで移動／四隅：サイズ変更／F11：ウィンドウ内最大表示（対応ページ）／Esc：解除');hint.setWordWrap(True);layout.addWidget(hint)
        self.status=QLabel();root.addWidget(self.status)
        settings=board_settings()
        row=QHBoxLayout();root.addLayout(row)
        row.addWidget(QLabel('ボードの背景不透明度'))
        opacity=QSlider(Qt.Orientation.Horizontal);opacity.setRange(0,100);opacity.setValue(settings.value('opacity',DEFAULT_OPACITY,type=int));row.addWidget(opacity)
        percent=QLabel(f'{opacity.value()}%');row.addWidget(percent)
        frame=QCheckBox('フレームを表示');frame.setChecked(settings.value('frame',True,type=bool));root.addWidget(frame)
        def appearance(*args):
            percent.setText(f'{opacity.value()}%');owner.board.appearance(opacity.value(),frame.isChecked())
        opacity.valueChanged.connect(appearance);frame.toggled.connect(appearance)

        self.timer=QTimer(self);self.timer.timeout.connect(lambda:self.status.setText(owner.board.status));self.timer.start(500)
    def diagnostics(self,owner):
        dialog=QDialog(self);dialog.setWindowTitle('詳細診断');layout=QVBoxLayout(dialog)
        for label,fn in [('動画対応確認',lambda:self.media_check(owner)),('ブラウザログ',lambda:self.show_logs(owner))]:
            button=QPushButton(label);layout.addWidget(button);button.clicked.connect(fn)
        dialog.exec()
    def media_check(self,owner):
        script = """(() => {
          const types = ['video/mp4; codecs="avc1.42E01E, mp4a.40.2"','video/mp4; codecs="avc1.42E01E"','audio/mp4; codecs="mp4a.40.2"','video/webm; codecs="vp8, vorbis"','video/webm; codecs="vp9, opus"','video/webm; codecs="vp9"','audio/webm; codecs="opus"','video/mp4; codecs="av01.0.05M.08"'];
          const v = document.createElement('video');
          return JSON.stringify({userAgent:navigator.userAgent, codecs:Object.fromEntries(types.map(t=>[t,v.canPlayType(t)||'unsupported'])), mediaSource:typeof MediaSource !== 'undefined', mseCodecs:Object.fromEntries(types.map(t=>[t,typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported(t)])), mediaElements:Array.from(document.querySelectorAll('video,audio')).map(m=>({error:m.error?{code:m.error.code,message:m.error.message}:null,readyState:m.readyState,networkState:m.networkState,paused:m.paused,videoWidth:m.videoWidth,videoHeight:m.videoHeight}))},null,2);
        })()"""
        owner.board.report('diagnose',lambda result: self.show_report('動画対応確認', str(result or '診断結果なし')) if self.isVisible() else None,script=script)
    def show_logs(self, owner):
        owner.board.report('logs',lambda result:self.show_report('ブラウザログ',result or 'ログなし') if self.isVisible() else None)
    def show_report(self, title, report):
        dialog=QDialog(self);dialog.setWindowTitle(title);dialog.resize(720,480)
        layout=QVBoxLayout(dialog);out=QPlainTextEdit(report);out.setReadOnly(True);layout.addWidget(out)
        row=QHBoxLayout();layout.addLayout(row)
        copy=QPushButton('コピー');copy.clicked.connect(lambda:QApplication.clipboard().setText(out.toPlainText()));row.addWidget(copy)
        close=QPushButton('閉じる');close.clicked.connect(dialog.accept);row.addWidget(close)
        dialog.exec()
    def run(self,f):
        try:f()
        except Exception as e:self.status.setText(str(e))
