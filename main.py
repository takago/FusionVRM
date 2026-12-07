import argparse
import faulthandler
import asyncio
import json
import math
import struct
import signal
import threading
import time
import uuid
from pathlib import Path
from concurrent.futures import Future
from contextlib import asynccontextmanager

from PySide6.QtCore import QObject, Signal, Slot, Qt, QUrl, QPoint, QTimer
from PySide6.QtGui import QColor, QCursor, QAction, QActionGroup, QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon, QStyle, QMessageBox, QDialog, QVBoxLayout, QPlainTextEdit, QLabel
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings
from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.routing import Mount, WebSocketRoute
from starlette.websockets import WebSocketDisconnect
import uvicorn
from asset_manager import valid_model, motion_files, search_motions as catalog_search

from motion_test import MotionTest
from lipsync_test import LipSyncTest
from lipsync import mouth_level
from text_motion import TextMotion
from audio_monitor import Monitor, settings as audio_settings
from monitor_dialog import MonitorDialog
from realtime_dialog import RealtimeDialog
from realtime_preferences import write_config
from input_shape import InputShape, scaled_rects
from autonomous import Autonomous, read_config, motion_config
from mini_browser import BrowserTest
from browser_proxy import BrowserProxy
from view_geometry import DEFAULT_ASPECTS, width_for, centered_x

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / 'config.json'

class Bridge(QObject):
    command = Signal(str)
    received = Signal(str)
    initialized = Signal()
    mask_received = Signal(str)
    orbit_received = Signal(float,float)
    @Slot(float,float)
    def orbit(self,yaw,pitch): self.orbit_received.emit(yaw,pitch)
    wheel_received = Signal(float,bool,bool)
    @Slot(float,bool,bool)
    def wheel(self,k,camera,width): self.wheel_received.emit(k,camera,width)
    @Slot(str)
    def mask(self, data): self.mask_received.emit(data)
    drag_requested = Signal(str, int, int)
    @Slot(str, int, int)
    def drag(self, phase, x, y):
        self.drag_requested.emit(phase, x, y)
    @Slot(str)
    def report(self, data): self.received.emit(data)
    @Slot()
    def ready(self): self.initialized.emit()

class Controller(QObject):
    dispatch = Signal(object)
    def __init__(self, auto_cfg):
        super().__init__(); self.bridge=Bridge(); self.bridge.received.connect(self.report); self.bridge.initialized.connect(self.ready)
        self.dispatch.connect(self.send, Qt.ConnectionType.QueuedConnection)
        self.text_motion=TextMotion(connection=motion_config(auto_cfg),api_key=auto_cfg['text_to_vrma']['api_key']); self.lock=threading.RLock(); self.pending={}; self.state={'ready':False,'model':None,'motion':None,'expressions':[],'scale':1.0,'auto':True}; self.initial=None; self.view_window=None; self.local_lipsync=False; self.audio_mode="monitor"; self.manual_until=0.; self.manual_seconds=8.; self.autonomous=None
    def set_local_lipsync(self, enabled):
        with self.lock:
            self.local_lipsync=enabled
            self.dispatch.emit({"op":"mouth","value":0})
    def local_mouth(self, value):
        with self.lock:
            if self.local_lipsync:self.dispatch.emit({"op":"mouth","value":value})
    def remote_mouth(self, value):
        with self.lock:
            if not self.local_lipsync and self.audio_mode=="websocket":self.dispatch.emit({"op":"mouth","value":value})
    def monitor_mouth(self,value):
        with self.lock:
            if not self.local_lipsync and self.audio_mode=="monitor" and self.state["ready"]:self.dispatch.emit({"op":"mouth","value":value})
    def set_audio_mode(self,mode):
        with self.lock:
            self.audio_mode=mode
            if not self.local_lipsync:self.dispatch.emit({"op":"mouth","value":0})
    def snapshot(self):
        with self.lock: return dict(self.state)
    def ready(self):
        with self.lock: self.state['ready']=True
        if self.view_window: self.view_window.send_view();self.view_window.send_idle()
        if self.initial: self.submit('load',url=self.initial.as_uri(),model=self.initial.name)
    def submit(self,op,**kwargs):
        if op in ('load','motion','stop','expression','reset_expression','gesture','gaze') and not kwargs.get('autonomous') and 'user_motion_token' not in kwargs:
            if self.autonomous:self.autonomous.user_motion.cancel()
            self.manual_until=time.monotonic()+self.manual_seconds
            self.dispatch.emit({'op':'emotion_clear'})
        f=Future(); ident=uuid.uuid4().hex
        with self.lock: self.pending[ident]=(f,op,kwargs)
        self.dispatch.emit(dict(op=op,id=ident,**kwargs)); return f
    @Slot(object)
    def send(self,c):
        a=self.autonomous
        if ("user_motion_token" in c and (not a or not a.user_motion.valid(c["user_motion_token"]))) or ((c.get("autonomous") or c.get("realtime_gesture")) and c.get("op") in ("motion","gesture") and a and a.motion_blocked()):
            if c.get("id"):self.report(json.dumps(dict(event="result",id=c["id"],ok=False,error="user motion priority")))
            return
        if c.get('autonomous') and (self.autonomous is None or not self.autonomous.enabled or (self.local_lipsync and not self.autonomous.realtime) or time.monotonic()<self.manual_until):
            if c.get('id'):self.report(json.dumps({'event':'result','id':c['id'],'ok':False,'error':'manual control priority'}))
            return
        if c.get('autonomous') and 'auto_epoch' in c and (not self.autonomous.valid(c['auto_epoch'],c['auto_stamp']) or (c.get('op') in ('motion','gesture') and self.snapshot()['motion'])):
            self.report(json.dumps({'event':'result','id':c['id'],'ok':False,'error':'stale or busy'}));return
        if not self.snapshot()['ready']:
            self.report(json.dumps({'event':'result','id':c.get('id'),'ok':False,'error':'renderer not ready'})); return
        if c.get('op') in ('board_show_url','board_show_html','board_show','board_hide'):
            try:
                op=c['op']
                board=self.view_window.board if op=='board_hide' else self.view_window.ensure_board()
                if board is None:
                    self.report(json.dumps(dict(event='result',id=c.get('id'),ok=True)));return
                if op=='board_show_url':board.navigate(c['url'])
                elif op=='board_show_html':board.html(c['html'])
                elif op=='board_show':board.show_board()
                else:board.hide_board()
                with self.lock:self.state['board_visible']=board.active
                self.report(json.dumps(dict(event='result',id=c.get('id'),ok=True)))
            except Exception as e:self.report(json.dumps(dict(event='result',id=c.get('id'),ok=False,error=str(e))))
            return
        self.bridge.command.emit(json.dumps(c))
    @Slot(str)
    def report(self,raw):
        d=json.loads(raw); event=d.get('event')
        with self.lock:
            if event=='loaded':
                self.state['expressions']=d.get('expressions',[]); self.state['motion']=None
                if self.view_window:self.view_window.model_framing(d.get('frame_aspects',{}))
            elif event=='motion_done':
                name=self.state['motion'];self.state['motion']=None
                if self.autonomous:self.autonomous.user_motion.motion_done(name)
            elif event=='result':
                item=self.pending.pop(d.get('id'),None)
                if not item:return
                f,op,k=item
                if d.get('ok'):
                    if op=='load': self.state['model']=k['model']
                    elif op=='motion': self.state['motion']=k['name']
                    elif op=='stop': self.state['motion']=None
                    elif op=='scale': self.state['scale']=k['value']
                    elif op=='auto': self.state['auto']=k['value']
                if not f.done(): f.set_result(d)
    async def call(self,op,**kwargs):
        f=self.submit(op,**kwargs)
        try:return await asyncio.wait_for(asyncio.wrap_future(f),60)
        finally:
            with self.lock:
                for k,v in list(self.pending.items()):
                    if v[0] is f:self.pending.pop(k,None)

class Window(QWebEngineView):
    monitor_status_signal = Signal(str)
    monitor_meter = Signal(float,float)
    autonomy_log = Signal(str)
    def __init__(self,ctl,config,auto_cfg,safe_view=False,glass_browser=False,free_window=True):
        super().__init__();self.motion_test=None;self.lipsync_test=None;self.ctl=ctl;self.config=config;self.setWindowTitle('FusionVRM');self.setWindowFlags(Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint|Qt.WindowType.Tool);self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground);self.page().setBackgroundColor(QColor(0,0,0,0));self.resize(420,680);self.move(100,100)
        if free_window and QApplication.platformName()=='xcb':
            self.setWindowFlag(Qt.WindowType.X11BypassWindowManagerHint,True)
        self.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,True)
        self.channel=QWebChannel(self.page());self.channel.registerObject('bridge',ctl.bridge);self.page().setWebChannel(self.channel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu);self.customContextMenuRequested.connect(self.menu)
        self._drag_offset=None;ctl.bridge.drag_requested.connect(self.handle_drag)
        self.shape=None;self.shape_key=None;self.quitting=False
        self.view_cfg={"framing":"full","zoom":1.,"yaw":0.,"pitch":0.,"idle":"natural","idle_strength":100,"idle_motion":"","input_shape":True,"auto_width":True,**config.get("view",{})}
        self.view_cfg['input_shape']=True
        self.frame_aspects=dict(DEFAULT_ASPECTS);self._width_adjusting=False
        self.safe_view=safe_view;self._model_loaded=False;self._mask_resume_at=0.
        if safe_view:self.view_cfg.update(framing="full",zoom=1.,yaw=0.,pitch=0.,auto_width=False,input_shape=False,width=420,height=680)
        for key,lo,hi in [('yaw',0,360),('pitch',-65,65)]:
            try:
                v=float(self.view_cfg[key]);self.view_cfg[key]=max(lo,min(hi,v)) if math.isfinite(v) else 0.
            except (ValueError,TypeError):self.view_cfg[key]=0.
        if self.view_cfg['framing'] not in ('full','upper','bust'): self.view_cfg['framing']='full'
        try:
            z=float(self.view_cfg['zoom']);self.view_cfg['zoom']=max(.5,min(2.,z)) if math.isfinite(z) else 1.
        except (ValueError,TypeError):self.view_cfg['zoom']=1.
        if self.view_cfg['idle'] not in ('still','natural','custom'): self.view_cfg['idle']='natural'
        try: self.view_cfg['idle_strength']=max(0,min(100,int(self.view_cfg['idle_strength'])))
        except (ValueError,TypeError): self.view_cfg['idle_strength']=100
        try:
            self.resize(max(160,min(2400,int(self.view_cfg.get('width',420)))),max(180,min(2400,int(self.view_cfg.get('height',680)))))
            x,y=int(self.view_cfg.get('x',100)),int(self.view_cfg.get('y',100))
            if any(screen.availableGeometry().contains(QPoint(x+self.width()//2,y+min(40,self.height()//2))) for screen in QApplication.screens()): self.move(x,y)
        except (ValueError,TypeError): pass
        if not safe_view and QApplication.platformName()=='xcb':
            try: self.shape=InputShape()
            except Exception as e: print('X11 input shape unavailable:',e,flush=True)
        ctl.view_window=self;ctl.bridge.mask_received.connect(self.apply_mask);ctl.bridge.wheel_received.connect(self.wheel_zoom,Qt.ConnectionType.QueuedConnection);ctl.bridge.orbit_received.connect(self.save_orbit)
        self.save_timer=QTimer(self);self.save_timer.setSingleShot(True);self.save_timer.timeout.connect(self.save_view)
        self.shortcut=QShortcut(QKeySequence('Ctrl+Q'),self);self.shortcut.activated.connect(self.quit_app)

        self.board=None;self.board_test=None;self.glass_browser=glass_browser
        self.setAcceptDrops(True);self.load(QUrl.fromLocalFile(str(ROOT/'dist/index.html')))
        self.realtime_dialog=None;self.debug_dialog=None;self.debug_lines=[];self.auto_cfg=auto_cfg;self.autonomy_log.connect(self.on_autonomy_log);self.ctl.manual_seconds=auto_cfg['autonomous']['manual_override_seconds'];self.autonomy=Autonomous(auto_cfg,ctl,self.autonomy_log.emit);ctl.autonomous=self.autonomy
        self.audio_dialog=None;self.monitor_status='未起動';self.audio_cfg=audio_settings(config.get('audio'));self.monitor_status_signal.connect(self.on_monitor_status);self.monitor_meter.connect(self.on_monitor_meter);self.monitor=Monitor(self.monitor_output,self.monitor_status_signal.emit,self.autonomy.feed,self.autonomy.monitor_reset)
        self.mode='idle'
        if isinstance(config.get('ai_motion'),bool) and self.ai_available():self.autonomy.set_enabled(config['ai_motion'])
        self.tray=QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon),self);self.traymenu=QMenu();self.traymenu.aboutToShow.connect(self.refresh_tray_menu);self.tray.setContextMenu(self.traymenu);self.tray.show();self.tray.activated.connect(self.tray_activated);self.refresh_tray_menu()
        initial=config.get('operation_mode','idle' if self.audio_cfg['mode']=='off' else 'audio')
        if initial=='chat' and not config.get('realtime_auto_start',False):initial='idle'
        QTimer.singleShot(0,lambda:self.set_mode(initial if initial in ('audio','chat','idle') else 'idle'))
    def ai_available(self):
        return bool(self.auto_cfg['autonomous']['enabled'] and self.auto_cfg['llm']['enabled'] and self.auto_cfg['llm']['model'].strip())
    def populate_menu(self,m,tray=False):
        if tray:m.addAction('表示',self.restore);m.addSeparator()
        group=QActionGroup(m);group.setExclusive(True)
        for title,mode in [('音声連動モード','audio'),('リアルタイムチャットモード','chat'),('待機モード','idle')]:
            a=m.addAction(title);a.setCheckable(True);group.addAction(a);a.setChecked(self.mode==mode);a.triggered.connect(lambda checked=False,v=mode:self.set_mode(v))
        m.addSeparator();a=m.addAction('AIモーション');a.setCheckable(True);a.setChecked(self.autonomy.enabled);a.triggered.connect(self.toggle_autonomy)
        m.addSeparator();fr=m.addMenu('表示範囲');fg=QActionGroup(fr);fg.setExclusive(True)
        for title,mode in [('全身','full'),('上半身','upper'),('バストアップ','bust')]:
            a=fr.addAction(title);a.setCheckable(True);fg.addAction(a);a.setChecked(self.view_cfg['framing']==mode);a.triggered.connect(lambda checked=False,v=mode:self.set_framing(v))
        fr.addSeparator();fr.addAction('横幅を自動調整',self.reset_width)
        m.addAction('VRMモデルの変更…',self.choose);m.addAction('モーションテスト…',self.open_motion_test);m.addAction('リップシンクテスト…',self.open_lipsync_test).setEnabled(self.mode!='chat')
        m.addSeparator();m.addAction('ミニブラウザテスト…',self.open_board_test);m.addAction('ボードを非表示' if self.board and self.board.active else 'ボードを表示',self.toggle_board)
        m.addSeparator();m.addAction('音声連動設定…',self.open_audio_settings);m.addAction('リアルタイムチャット設定…',self.open_realtime);m.addAction('AIモーション設定…',self.open_ai_settings);m.addAction('MCP設定…',self.open_mcp_settings)
        m.addSeparator();m.addAction('会話ログ…',self.open_chat_log);m.addAction('AIモーションモニター…',self.open_autonomy_monitor);m.addAction('FusionVRMについて…',lambda:QMessageBox.information(self,'FusionVRM','FusionVRM v'+(ROOT/'VERSION').read_text().strip()));m.addSeparator();m.addAction('終了',self.quit_app)
    def ensure_board(self):
        if self.board is None:
            print('Creating independent browser window',flush=True)
            self.board=BrowserProxy(self,glass=self.glass_browser)
        return self.board
    def toggle_board(self):
        if self.board and self.board.active:self.board.hide_board()
        else:self.ensure_board().show_board()
    def open_board_test(self):
        self.ensure_board()
        if self.board_test is None:self.board_test=BrowserTest(self)
        self.board_test.show();self.board_test.raise_();self.board_test.activateWindow()
    def board_layout(self,visible):
        with self.ctl.lock:self.ctl.state['board_visible']=visible
    def refresh_tray_menu(self):
        self.traymenu.clear();self.populate_menu(self.traymenu,True)
    def realtime_instance(self):
        if self.realtime_dialog is None:self.realtime_dialog=RealtimeDialog(self)
        return self.realtime_dialog
    def open_realtime(self):
        d=self.realtime_instance();d.show();d.raise_();d.activateWindow()
    def open_chat_log(self):
        self.realtime_instance().open_log()
    def open_ai_settings(self):
        self.open_config_settings('AIモーション設定', 'autonomous / stt / llm / text_to_vrma / expression / debug')
    def open_mcp_settings(self):
        self.open_config_settings('MCP設定','mcp / websocket')
    def open_config_settings(self,title,sections):
        path=ROOT/'config.toml'
        if not path.exists():path.write_text((ROOT/'config.example.toml').read_text(),encoding='utf-8');path.chmod(0o600)
        QMessageBox.information(self,title,f'設定ファイル: {path}\n対象: {sections}\n変更後に再起動してください．')
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    def update_mode(self,mode):
        self.mode=mode;self.config['operation_mode']=mode
        self.tray.setToolTip('FusionVRM — '+{'audio':'音声連動','chat':'リアルタイムチャット','idle':'待機'}[mode]);self.save_view()
    def set_mode(self,mode):
        if mode==self.mode and mode=='chat' and self.realtime_dialog and self.realtime_dialog.transport:return
        try:
            if self.realtime_dialog and self.realtime_dialog.transport:self.realtime_dialog.stop()
            if self.lipsync_test:self.lipsync_test.stop()
            self.monitor.stop();self.autonomy.monitor_reset();self.ctl.set_audio_mode('off');self.update_mode('idle')
            if mode=='audio':
                cfg={**self.audio_cfg,'mode':self.audio_cfg['mode'] if self.audio_cfg['mode']!='off' else 'monitor'}
                self.audio_cfg=cfg;self.config['audio']=cfg;self.ctl.set_audio_mode(cfg['mode']);self.monitor.start(cfg);self.update_mode('audio')
            elif mode=='chat':
                d=self.realtime_instance();d.start()
                if not d.transport:self.open_realtime()
        except Exception as e:QMessageBox.warning(self,'FusionVRM',str(e))
    def prepare_realtime(self):
        self.monitor.stop();self.autonomy.monitor_reset();self.ctl.set_audio_mode('off');self.update_mode('idle')
    def realtime_stopped(self):
        if self.mode=='chat' and not self.quitting:self.update_mode('idle')
    def toggle_autonomy(self):
        if not self.ai_available():
            QMessageBox.information(self,'FusionVRM','config.toml でAIモーションとLLMを有効にし，再起動してください．');return
        self.autonomy.set_enabled(not self.autonomy.enabled);self.config['ai_motion']=self.autonomy.enabled;self.save_view()
    @Slot(str)
    def on_autonomy_log(self,msg):
        if not self.auto_cfg['debug']['enabled']:return
        msg=time.strftime("%H:%M:%S")+"  "+msg
        self.debug_lines=(self.debug_lines+[msg])[-100:]
        if self.debug_dialog:self.debug_text.appendPlainText(msg)
    def open_autonomy_monitor(self):
        if self.debug_dialog is None:
            self.debug_dialog=QDialog(self);self.debug_dialog.setWindowTitle('AIモーションモニター');self.debug_dialog.resize(650,400)
            layout=QVBoxLayout(self.debug_dialog);layout.addWidget(QLabel('STT・LLM判定・モーション生成／再生のログ（直近100行）' if self.auto_cfg['debug']['enabled'] else 'ログ収集は無効です．config.toml の [debug] enabled を true にして再起動してください．'));self.debug_text=QPlainTextEdit();self.debug_text.setReadOnly(True);self.debug_text.setMaximumBlockCount(100);layout.addWidget(self.debug_text)
        self.debug_text.setPlainText('\n'.join(self.debug_lines));self.debug_dialog.show();self.debug_dialog.raise_();self.debug_dialog.activateWindow();self.debug_text.verticalScrollBar().setValue(self.debug_text.verticalScrollBar().maximum())
    def tray_activated(self, reason):
        if reason==QSystemTrayIcon.ActivationReason.DoubleClick:
            if self.isVisible():
                if self.board:self.board.hide_board()
                self.hide()
            else: self.restore()
    def quit_app(self):
        if self.quitting:return
        self.quitting=True
        self.save_view(); QApplication.instance().quit()
    def save_view(self):
        self.view_cfg.update(x=self.x(),y=self.y(),width=self.width(),height=self.height())
        if not self.safe_view:self.config['view']=self.view_cfg.copy()
        try: write_config(CONFIG,self.config);return True
        except OSError as e: print('config save:',e,flush=True);return False
    def moveEvent(self,e):
        super().moveEvent(e)
        if getattr(self,'board',None) is not None and not self._width_adjusting:self.board.follow(e.pos()-e.oldPos())
        if hasattr(self,'save_timer') and not self.quitting:self.save_timer.start(400)
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,'save_timer') and not self.quitting:
            self.shape_key=None;self._mask_resume_at=time.monotonic()+.25;self.save_timer.start(400)
    def send_view(self):
        self.ctl.submit('view',framing=self.view_cfg['framing'],zoom=float(self.view_cfg['zoom']),yaw=self.view_cfg['yaw'],pitch=self.view_cfg['pitch'],mask=bool(self.shape and self.view_cfg['input_shape']))
    def send_idle(self):
        mode=self.view_cfg['idle'];p=motion_files().get(self.view_cfg['idle_motion']) if mode=='custom' else None
        if mode=='custom' and not p:mode='natural'
        self.ctl.submit('idle',mode=mode,url=p.as_uri() if p else None,strength=self.view_cfg['idle_strength']/100)
    def model_framing(self,aspects):
        for mode in DEFAULT_ASPECTS:
            value=aspects.get(mode)
            if isinstance(value,(int,float)) and math.isfinite(value) and .3<=value<=12:self.frame_aspects[mode]=value
        # Do not resize the native WebEngine surface during initial model load.
        # Subsequent model changes may request a deferred resize outside WebChannel.
        was_loaded=self._model_loaded;self._model_loaded=True
        if was_loaded and not self.safe_view and self.view_cfg.get('auto_width',True):
            QTimer.singleShot(300,self.adjust_width_if_enabled)
    def adjust_width_if_enabled(self):
        if not self.quitting and self.view_cfg.get('auto_width',True):self.adjust_width()
    def set_framing(self,mode):
        self.view_cfg['framing']=mode;self.view_cfg['auto_width']=True
        self.adjust_width();self.send_view();self.save_view()
    def reset_width(self):
        self.view_cfg['auto_width']=True;self.adjust_width();self.save_view()
    def adjust_width(self,width=None):
        if self.quitting:return
        native_screen=self.screen() or QApplication.primaryScreen()
        if native_screen is None:return
        screen=native_screen.availableGeometry()
        if width is None:width=width_for(self.height(),self.frame_aspects[self.view_cfg['framing']],float(self.view_cfg['zoom']),screen.width())
        else:width=max(min(160,screen.width()),min(2400,screen.width(),round(width)))
        if width==self.width():return
        x=centered_x(self.x(),self.width(),width,screen.x(),screen.width())
        self._width_adjusting=True
        try:self.resize(width,self.height());self.move(x,self.y())
        finally:self._width_adjusting=False
    def camera_zoom(self,k):
        self.view_cfg['zoom']=max(.5,min(2.,float(self.view_cfg['zoom'])*k));
        if self.view_cfg.get('auto_width',True):self.adjust_width()
        self.send_view();self.save_view()
    @Slot(float,float)
    def save_orbit(self,yaw,pitch):
        if not math.isfinite(yaw) or not math.isfinite(pitch):return
        self.view_cfg.update(yaw=yaw%360,pitch=max(-65.,min(65.,pitch)));self.save_view()
    @Slot(str)
    def apply_mask(self,raw):
        if not self.shape or not self.view_cfg['input_shape'] or self.quitting or not self.isVisible() or self._width_adjusting or time.monotonic()<self._mask_resume_at:return
        try:
            d=json.loads(raw);wid=int(self.winId());ratio=self.devicePixelRatioF()
            if d.get('full'):
                key=(wid,'full')
                if key!=self.shape_key and self.shape.reset(wid):self.shape_key=key
                return
            rects=scaled_rects(d['rects'],d['width'],d['height'],round(self.width()*ratio),round(self.height()*ratio))
            if not rects:return # retain last valid shape during loading
            key=(wid,tuple(rects))
            if key!=self.shape_key and self.shape.apply(wid,rects):self.shape_key=key
        except (ValueError,TypeError,KeyError,OverflowError) as e:print('input mask:',e,flush=True)
    def _finish_drag(self):
        self._drag_offset=None
    @Slot(str, int, int)
    def handle_drag(self, phase, x, y):
        # Only canvas pointer events reach this slot; no global Qt event filter.
        if phase == 'end':
            self._finish_drag()
            return
        if phase == 'start':
            self._finish_drag()
            if 'wayland' in QApplication.platformName().lower():
                handle=self.windowHandle()
                if handle is not None:handle.startSystemMove()
                return
            self._drag_offset=QPoint(x,y)-self.frameGeometry().topLeft()
        elif phase == 'move' and self._drag_offset is not None:
            self.move(QPoint(x,y)-self._drag_offset)
    def open_audio_settings(self):
        if self.audio_dialog is None:self.audio_dialog=MonitorDialog(self)
        self.audio_dialog.show();self.audio_dialog.raise_()
    def monitor_output(self,level,prob):
        self.ctl.monitor_mouth(level);self.monitor_meter.emit(level,prob)
    @Slot(float,float)
    def on_monitor_meter(self,level,prob):
        if self.audio_dialog and self.audio_dialog.isVisible():self.audio_dialog.level.setValue(round(level*100));self.audio_dialog.prob.setValue(round(prob*100))
    @Slot(str)
    def on_monitor_status(self,msg):
        self.monitor_status=msg
        if self.audio_dialog:self.audio_dialog.status.setText(msg)
    def apply_audio(self,cfg):
        cfg=audio_settings(cfg);self.audio_cfg=cfg;self.config['audio']=cfg;self.save_view()
        if self.mode=='audio':self.set_mode('audio' if cfg['mode']!='off' else 'idle')
    def open_lipsync_test(self):
        if self.realtime_dialog and self.realtime_dialog.transport:return
        if self.lipsync_test is None:self.lipsync_test=LipSyncTest(self.ctl,self)
        self.lipsync_test.show();self.lipsync_test.raise_();self.lipsync_test.activateWindow()
    def open_motion_test(self):
        if self.motion_test is None:self.motion_test=MotionTest(self.ctl,self)
        self.motion_test.refresh();self.motion_test.show();self.motion_test.raise_();self.motion_test.activateWindow()
    def restore(self):
        self.show();self.shape_key=None
        if self.shape:self.shape.reset(int(self.winId()))
        self.send_view()

    def choose(self):
        name,_=QFileDialog.getOpenFileName(self,'VRMを選択',str(ROOT/'characters'),'VRM (*.vrm)')
        if name:self.load_model(Path(name))
    def load_model(self,p):
        self.config['model']=str(p);write_config(CONFIG,self.config);self.ctl.submit('load',url=p.resolve().as_uri(),model=p.name)
    def menu(self,pos):
        m=QMenu(self);self.populate_menu(m);m.exec(QCursor.pos())
    def zoom(self,k):
        screen=self.screen().availableGeometry();w,h=self.width(),self.height()
        if self.view_cfg.get('auto_width',True):
            # Screen width limits the transparent margin, not vertical zoom.
            height=max(min(180,screen.height()),min(2400,screen.height(),round(h*k)))
            self.resize(w,height);self.adjust_width()
        else:
            k=min(k,screen.width()/w,screen.height()/h,2400/w,2400/h)
            k=max(k,max(160/w,180/h));self.resize(round(w*k),round(h*k))
        self.save_view()
    @Slot(float,bool,bool)
    def wheel_zoom(self,k,camera,width):
        if not math.isfinite(k) or not .5<=k<=2:return
        if width:
            self.view_cfg['auto_width']=False;self.adjust_width(self.width()*k);self.save_view()
        elif camera:self.camera_zoom(k)
        else:self.zoom(k)

    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()
    def dropEvent(self,e):
        for u in e.mimeData().urls():
            p=Path(u.toLocalFile());
            if p.suffix.lower()=='.vrm' and p.is_file():self.load_model(p);e.acceptProposedAction();break

def assets(folder,suffix):return {p.stem:p for p in sorted((ROOT/folder).glob('*'+suffix)) if p.is_file()}
def bounded(v,lo,hi):
    if not math.isfinite(v) or not lo<=v<=hi:raise ValueError(f'expected {lo}..{hi}')
    return v

def create_app(c,mcp_enabled=True,ws_enabled=True):
    m=FastMCP('FusionVRM',stateless_http=True,json_response=True)
    @m.tool()
    def get_state()->dict: return {**c.snapshot(), "motion_mode":c.text_motion.settings()["mode"], "audio_mode":c.audio_mode}
    @m.tool()
    async def board_show_url(url:str)->dict:
        """Open an HTTP(S) page on the local desktop avatar's browser board. Returns after accepting navigation, not after the page finishes loading."""
        return await c.call('board_show_url',url=url)
    @m.tool()
    async def board_show_html(html:str)->dict:
        """Show HTML (up to 512 KiB) in an isolated browser, including JavaScript. Do not pass secrets."""
        return await c.call('board_show_html',html=html)
    @m.tool()
    async def board_show()->dict:
        """Show the browser board with its previous content."""
        return await c.call('board_show')
    @m.tool()
    async def board_hide()->dict:
        """Hide the browser board, mute its audio."""
        return await c.call('board_hide')
    @m.tool()
    async def generate_motion(prompt:str,play:bool=True,duration:float|None=None)->dict:
        """Generate and save a VRMA via the configured external API (only in generate mode). Duration is ARDY-only. Existing motions remain available."""
        result=await asyncio.to_thread(c.text_motion.generate,prompt,duration)
        path=Path(result.pop("path"))
        if play: result["playback"]=await c.call("motion",url=path.as_uri(),name=result["name"],loop=False,fade=.25,speed=1.0)
        return result
    @m.tool()
    def list_characters()->list[str]:return list(assets('characters','.vrm'))
    @m.tool()
    async def load_character(name:str)->dict:
        p=assets('characters','.vrm').get(name)
        if not p:raise ValueError('unknown character')
        return await c.call('load',url=p.as_uri(),model=p.name)
    @m.tool()
    def list_motions(limit:int=50,offset:int=0)->dict:
        """List installed motions with metadata and pagination."""
        return catalog_search(limit=int(bounded(limit,1,100)),offset=int(bounded(offset,0,1000000)))
    @m.tool()
    def search_motions(query:str='',kind:str='',max_energy:int=5,limit:int=30,offset:int=0,quiet_only:bool=False)->dict:
        """Search installed motions by keywords, kind (idle/gesture/etc.) and maximum energy (1..5). quiet_only selects low-energy idle/gesture/pose metadata. Use returned name for play_motion."""
        return catalog_search(query,kind,int(bounded(max_energy,1,5)),int(bounded(limit,1,100)),int(bounded(offset,0,1000000)),quiet_only=quiet_only)
    @m.tool()
    async def play_motion(name:str,loop:bool=False,fade:float=.25,speed:float=1.0)->dict:
        p=motion_files().get(name)
        if not p:raise ValueError('unknown motion')
        return await c.call('motion',url=p.as_uri(),name=name,loop=loop,fade=bounded(fade,0,5),speed=bounded(speed,.1,3))
    @m.tool()
    async def stop_motion(fade:float=.25)->dict:return await c.call('stop',fade=bounded(fade,0,5))
    @m.tool()
    async def set_expression(name:str,value:float)->dict:
        if name not in c.snapshot()['expressions']:raise ValueError('expression not supported')
        return await c.call('expression',name=name,value=bounded(value,0,1))
    @m.tool()
    async def reset_expression()->dict:
        """Clear manual facial expression overrides; keep automatic blink and lip sync."""
        return await c.call("reset_expression")
    @m.tool()
    async def look_at(yaw:float=0,pitch:float=0)->dict:
        """Turn head in degrees and hold the direction until another look_at command, including during VRMA playback."""
        return await c.call('gaze',yaw=bounded(yaw,-45,45),pitch=bounded(pitch,-30,30))
    @m.tool()
    async def gesture(name:str,duration:float=1.2)->dict:
        """Procedural nod, tilt, wave, bow, listen or explain. Applies outside VRMA playback."""
        if name not in ('nod','tilt','wave','bow','listen','explain'):raise ValueError('unknown gesture')
        if c.snapshot()['motion']:raise ValueError('stop VRMA first')
        return await c.call('gesture',name=name,duration=bounded(duration,.2,10))
    @m.tool()
    async def set_scale(value:float)->dict:return await c.call('scale',value=bounded(value,.25,4))
    @m.tool()
    async def set_auto_motion(enabled:bool)->dict:return await c.call('auto',value=enabled)
    async def audio(ws):
        # No browser-origin clients; native local PCM producer only.
        if ws.headers.get('origin') or ws.headers.get('host','').split(':')[0] not in ('127.0.0.1','localhost'):
            await ws.close(code=1008);return
        await ws.accept()
        try:
            while True:
                b=await ws.receive_bytes()
                if not b or len(b)%2 or len(b)>9600:await ws.close(code=1003);return
                c.remote_mouth(mouth_level(b))
        except WebSocketDisconnect:pass
    routes=[WebSocketRoute('/audio',audio)] if ws_enabled else []
    if not mcp_enabled:return Starlette(routes=routes)
    app=m.streamable_http_app()
    @asynccontextmanager
    async def lifespan(_):
        async with m.session_manager.run():yield
    return Starlette(routes=routes+[Mount('/',app=app)],lifespan=lifespan)

def main():
    faulthandler.enable()
    p=argparse.ArgumentParser();p.add_argument('--model',type=Path);p.add_argument('--no-download',action='store_true',help=argparse.SUPPRESS);p.add_argument('--port',type=int,default=None);p.add_argument('--no-monitor',action='store_true',help='disable PC audio monitoring for this run');p.add_argument('--safe-view',action='store_true',help='start with basic geometry and disable native X11 input shaping for diagnosis');p.add_argument('--glass-browser',action='store_true',help='enable experimental translucent browser surface');p.add_argument('--free-window',action=argparse.BooleanOptionalAction,default=True,help='X11: bypass window manager placement constraints (default: enabled)');a=p.parse_args()
    if not (ROOT/'dist/index.html').exists():p.error('run npm install && npm run build first')
    auto_cfg=read_config()
    config=json.loads(CONFIG.read_text()) if CONFIG.exists() else {};app=QApplication([]);app.setApplicationName('FusionVRM');app.setApplicationVersion('0.9.8');app.setQuitOnLastWindowClosed(False);c=Controller(auto_cfg);initial=a.model or (Path(config['model']) if config.get('model') else None)
    # Reuse the saved local model; otherwise ask the user to choose one.
    # No character or motion files are downloaded, even on first launch.
    if a.model is not None and not valid_model(a.model):
        p.error('指定されたVRMファイルが存在しないか，不正な形式です．')
    if initial is None or not valid_model(initial):
        while True:
            name,_=QFileDialog.getOpenFileName(None,'使用するVRMモデルを選択',str(ROOT/'characters'),'VRM (*.vrm)')
            if not name:
                return
            initial=Path(name)
            if valid_model(initial):break
            QMessageBox.warning(None,'FusionVRM','有効なVRMファイルを選択してください．')
    c.initial=initial.resolve()
    config['model']=str(c.initial)
    if a.no_monitor:
        config["operation_mode"]="idle"
    w=Window(c,config,auto_cfg,safe_view=a.safe_view,glass_browser=a.glass_browser,free_window=a.free_window);server=None;t=None
    if auto_cfg['mcp']['enabled'] or auto_cfg['websocket']['enabled']:
        server=uvicorn.Server(uvicorn.Config(create_app(c,auto_cfg['mcp']['enabled'],auto_cfg['websocket']['enabled']),host='127.0.0.1',port=a.port or auto_cfg['mcp']['port'],log_level='info'));t=threading.Thread(target=server.run,daemon=True);t.start()
    w.show()
    # Keep Python signal delivery active while Qt is in its native event loop.
    heartbeat=QTimer();heartbeat.timeout.connect(lambda:None);heartbeat.start(100)
    signal.signal(signal.SIGINT,lambda *_:w.quit_app());signal.signal(signal.SIGTERM,lambda *_:w.quit_app())
    def cleanup():
        w.quitting=True;w.save_view()
        if w.board:w.board.shutdown()
        if w.realtime_dialog:w.realtime_dialog.stop()
        w.autonomy.close();w.tray.hide()
        if server:server.should_exit=True
        if w.lipsync_test:
            try:w.lipsync_test.stop()
            except Exception as e:print("test shutdown:",e,flush=True)
        if w.shape:w.shape.close();w.shape=None
        try:w.monitor.stop()
        except Exception as e:print('monitor shutdown:',e,flush=True)
    app.aboutToQuit.connect(cleanup)
    app.exec()
    if t:t.join(2)
if __name__=='__main__':main()
