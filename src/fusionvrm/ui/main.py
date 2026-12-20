import argparse
import faulthandler
import json
import math
import signal
import threading
import time
from pathlib import Path

from PySide6.QtCore import Signal, Slot, Qt, QUrl, QUrlQuery, QPoint, QRect, QTimer, QEvent
from PySide6.QtGui import QIcon, QColor, QCursor, QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon, QMessageBox
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings
import uvicorn
from fusionvrm.core.asset_manager import valid_model, motion_files, import_model

from fusionvrm.ui.window_controls import show_dialog, cached_dialog
from fusionvrm.ui.screen_layout import ScreenLayoutWatcher
from fusionvrm.ui.footstep_sound import FootstepSound
from fusionvrm.ui.motion_test import MotionTest
from fusionvrm.ui.lipsync_test import LipSyncTest
from fusionvrm.audio.audio_monitor import Monitor, settings as audio_settings
from fusionvrm.ui.monitor_dialog import MonitorDialog
from fusionvrm.ui.realtime_dialog import RealtimeDialog
from fusionvrm.core.config_store import ROOT, CONFIG, read_gui_config, write_config, read_config
from fusionvrm.core.paths import DATA_DIR
from fusionvrm.character.view_preferences import initial_view, normalize_view
from fusionvrm.character.performance import renderer_performance
from fusionvrm.character.lighting_preferences import lighting_options
from fusionvrm.character.sway_preferences import sway_options
from fusionvrm.character.stroll_preferences import stroll_options
from fusionvrm.character.input_shape import InputShape, scaled_rects
from fusionvrm.studio.input_policy import input_policy
from fusionvrm.motion.autonomous import Autonomous
from fusionvrm.board.board import BrowserTest
from fusionvrm.board.ids import BOARD_IDS
from fusionvrm.ui.realtime_chat_test import RealtimeChatTest
from fusionvrm.board.browser_proxy import BrowserProxy
from fusionvrm.character.view_geometry import DEFAULT_ASPECTS, width_for, centered_x, stage_height, desktop_bounds, visible_anchor

from fusionvrm.character.character_controller import Controller
from fusionvrm.character.character_profiles import active, migrate, model_path
from fusionvrm.character.touch_reactions import touch_settings, reaction_event
from fusionvrm.character.touch_physics import physics_settings
from fusionvrm.ui.character_manager import CharacterManager
from fusionvrm.mcp.control_server import create_app
from fusionvrm.ui.tool_test import ToolTest
from fusionvrm.ui.unified_log import UnifiedLog
from fusionvrm.realtime.receive_progress import BUSY_PHASES

from fusionvrm.ui.main_menu import populate_menu

from fusionvrm.ui.main_feedback import refresh_feedback
from fusionvrm.ui import main_stage

class Window(QWebEngineView):
    vision_capture_requested = Signal(object)
    monitor_status_signal = Signal(str)
    monitor_meter = Signal(float,float)
    autonomy_log = Signal(str)
    media_changed = Signal(object)
    media_show_requested = Signal(str)
    music_requested = Signal(object)
    future_finished = Signal(object)
    def __init__(self,ctl,config,auto_cfg,safe_view=False,glass_browser=False,free_window=True,desktop_stage=True):
        super().__init__();self.motion_test=None;self.lipsync_test=None;self.ctl=ctl;self.config=config;self.setWindowTitle('FusionVRM');self.setWindowFlags(Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint|Qt.WindowType.Tool);self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground);self.page().setBackgroundColor(QColor(0,0,0,0));self.resize(420,680);self.move(100,100)
        # Keep the transparent overlay under the desktop window manager.
        # Input shaping is independent of the window stacking policy.
        self.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,True)
        self.channel=QWebChannel(self.page());self.channel.registerObject('bridge',ctl.bridge);self.page().setWebChannel(self.channel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu);self.customContextMenuRequested.connect(self.menu)
        self._drag_offset=None;ctl.bridge.drag_requested.connect(self.handle_drag);ctl.bridge.cancel_requested.connect(self.cancel_realtime_response);ctl.bridge.mic_requested.connect(self.toggle_mic);ctl.bridge.text_requested.connect(self.toggle_text_input);ctl.bridge.touch_requested.connect(self.body_touch);ctl.bridge.camera_requested.connect(self.toggle_camera_permission)
        self.touch_enabled=bool(config.get("touch_enabled",False));self.last_touch=-1e9
        self.shape=None;self.shape_key=None;self.quitting=False;self.desktop_stage=False
        self.view_cfg = initial_view(config)
        self.walk_mode=False
        self.studio_user=False;self.motion_control=None;self._studio_agent_enabled=False
        self.footstep_sound=FootstepSound(self)
        self._stage_screen_name=None;self._view_geometry_pending=False
        from fusionvrm.character.stage_gamepad import GamepadHub
        self.stage_gamepad=GamepadHub();self._stage_pad=None;self._stage_pad_sent=0.;self._stage_pad_log=0.
        self.stage_pad_timer=QTimer(self);self.stage_pad_timer.setInterval(30);self.stage_pad_timer.timeout.connect(self.poll_stage_pad)
        ctl.bridge.stage_requested.connect(self.stage_action,Qt.ConnectionType.QueuedConnection)
        self.frame_aspects=dict(DEFAULT_ASPECTS);self._width_adjusting=False
        self.safe_view=safe_view;self._model_loaded=False;self._mask_resume_at=0.
        normalize_view(self.view_cfg, safe_view)
        try:
            self.resize(max(160,min(2400,int(self.view_cfg.get('width',420)))),max(180,min(2400,int(self.view_cfg.get('height',680)))))
            x,y=int(self.view_cfg.get('x',100)),int(self.view_cfg.get('y',100))
            if any(screen.availableGeometry().contains(QPoint(x+self.width()//2,y+min(40,self.height()//2))) for screen in QApplication.screens()): self.move(x,y)
        except (ValueError,TypeError): pass
        if not safe_view and QApplication.platformName()=='xcb':
            try: self.shape=InputShape()
            except Exception as e: print('X11 input shape unavailable:',e,flush=True)
        # Only enable a desktop-sized window when native input shaping is available.
        self.avatar_height=self.height()
        self._projection_offset=QPoint()
        self.avatar_anchor=QPoint(self.x()+self.width()//2,self.y()+self.height()//2)
        if desktop_stage and not safe_view and free_window and self.shape:
            try:
                saved=QPoint(int(self.view_cfg['stage_x']),int(self.view_cfg['stage_y']))
                if QApplication.screenAt(saved):self.avatar_anchor=saved
            except (KeyError,TypeError,ValueError,OverflowError):pass
        if desktop_stage and self.shape and free_window and not safe_view and QSystemTrayIcon.isSystemTrayAvailable():
            screen=QApplication.screenAt(self.avatar_anchor) or QApplication.primaryScreen()
            if screen is not None:
                rects=self.screen_rects()
                area=QRect(*desktop_bounds(rects))
                self.avatar_anchor=QPoint(*visible_anchor(self.avatar_anchor.x(),self.avatar_anchor.y(),rects))
                # Install an empty input region before exposing a screen-sized surface.
                if self.shape.apply(int(self.winId()),[]):
                    self.desktop_stage=True
                    self.setGeometry(area)
                    if not self.shape.apply(int(self.winId()),[]):
                        self.desktop_stage=False
                        self.resize(420,680);self.move(100,100)
                        self.shape.reset(int(self.winId()))
        ctl.view_window=self;ctl.bridge.mask_received.connect(self.apply_mask);ctl.bridge.wheel_received.connect(self.wheel_zoom,Qt.ConnectionType.QueuedConnection);ctl.bridge.orbit_received.connect(self.save_orbit)
        self.save_timer=QTimer(self);self.save_timer.setSingleShot(True);self.save_timer.timeout.connect(self.save_view)
        self.shortcut=QShortcut(QKeySequence('Ctrl+Q'),self);self.shortcut.activated.connect(self.quit_app)
        self.stage_escape=QShortcut(QKeySequence('Esc'),self);self.stage_escape.activated.connect(lambda:self.set_walk_mode(False));self.stage_escape.setEnabled(False)

        self.camera_mode = 'track' if config.get('front_follow', False) else 'free'
        self.vision=None;self.vision_capture_requested.connect(self.vision_capture,Qt.ConnectionType.QueuedConnection);self.tool_test=None;self.log_dialog=None;self.board=None;self.board_test=None;self.realtime_chat_test=None;self.glass_browser=glass_browser
        self.realtime_status_state=('',0.0);self.realtime_status_stamp=time.monotonic()
        self.realtime_status_enabled=bool(config.get('realtime_status_enabled',True))
        self.receive_progress_enabled=bool(config.get('receive_progress_enabled',True));self._receive_label=None;self._can_cancel=False;self._controls=None;self._tray_key=None;self._tray_icons={}
        self.body_mask=None;self._media_dialog=None;self._quit_confirming=False
        from fusionvrm.ui.job_events import JobEventDispatcher
        from fusionvrm.job_bridge import TaskManager
        from fusionvrm.media.tools import MediaTools
        self.media=TaskManager(DATA_DIR,config.get('media'),auto_cfg['llm'])
        self.media.register_motion(ctl.text_motion);ctl.async_jobs=self.media
        from fusionvrm.ui.music_player import MusicPlayer
        self.music_player=MusicPlayer(self)
        self.job_events=JobEventDispatcher(self)
        from fusionvrm.ui.ai_director import AIDirector
        self.ai_director=AIDirector(self)
        self.media_tools=MediaTools(self.media,self.media_show_requested.emit,self.music_requested.emit)
        self.media_changed.connect(self.on_job_event,Qt.ConnectionType.QueuedConnection);self.media_show_requested.connect(self.show_media,Qt.ConnectionType.QueuedConnection)
        self.music_requested.connect(self.on_music_request,Qt.ConnectionType.QueuedConnection)
        self.media.subscribe(self.media_changed.emit)
        ctl.bridge.board_requested.connect(self.open_board_menu,Qt.ConnectionType.QueuedConnection);ctl.bridge.folder_requested.connect(self.open_generated_folder);ctl.bridge.tasks_requested.connect(self.open_media_tasks)
        self.setAcceptDrops(True)
        from fusionvrm.character.draw_mode import draw_mode
        self.ctl.draw_mode=draw_mode()
        renderer_url=QUrl.fromLocalFile(str(ROOT/'dist/index.html'))
        query=QUrlQuery();query.addQueryItem('draw_mode',self.ctl.draw_mode);renderer_url.setQuery(query)
        print('VRM draw mode: '+self.ctl.draw_mode,flush=True)
        self.load(renderer_url)
        self.realtime_dialog=None;self.debug_lines=[];self.auto_cfg=auto_cfg;self.autonomy_log.connect(self.on_autonomy_log);self.ctl.manual_seconds=auto_cfg['autonomous']['manual_override_seconds'];self.autonomy=Autonomous(auto_cfg,ctl,self.autonomy_log.emit);ctl.autonomous=self.autonomy
        self.audio_dialog=None;self.last_monitor_meter=(0.,0.);self.monitor_status='未起動';self.audio_cfg=audio_settings(config.get('audio'));self.monitor_status_signal.connect(self.on_monitor_status);self.monitor_meter.connect(self.on_monitor_meter);self.monitor=Monitor(self.monitor_output,self.monitor_status_signal.emit,self.autonomy.feed,self.autonomy.monitor_reset)
        self.mode='idle';self.character_switching=False
        if isinstance(config.get('ai_motion'),bool) and self.ai_available():self.autonomy.set_enabled(config['ai_motion'])
        self._tray_hidden=False
        self.tray=QSystemTrayIcon(QIcon(str(ROOT/'assets/fusionvrm.png')),self);self.traymenu=QMenu();self.traymenu.aboutToShow.connect(self.refresh_tray_menu);self.tray.setContextMenu(self.traymenu);self.tray.show();self.tray.activated.connect(self.tray_activated);self.refresh_tray_menu()
        self._tray_feedback=(self.tray.icon(),'待機','FusionVRM — 待機')
        from fusionvrm.ui.motion_prompts import MotionPrompts
        self.config.pop('pose_caption',None)
        self.motion_prompts = MotionPrompts(ctl,self)
        self.motion_prompts.set_enabled(self.config.get('foot_prompt',True))
        self.feedback_timer=QTimer(self);self.feedback_timer.setInterval(200);self.feedback_timer.timeout.connect(self.refresh_feedback);self.feedback_timer.start()
        self._stage_layout=None
        self.future_finished.connect(self.run_future_callback, Qt.ConnectionType.QueuedConnection)
        self.screen_layout = ScreenLayoutWatcher(QApplication.instance(), lambda cb: QTimer.singleShot(0, cb), self.refresh_stage_geometry) if self.desktop_stage else None
        self.sync_stage_pad_timer()
        if self.desktop_stage:self.refresh_stage_geometry()
        initial=config.get('operation_mode','idle' if self.audio_cfg['mode']=='off' else 'audio')
        if initial=='chat' and not config.get('realtime_auto_start',False):initial='idle'
        QTimer.singleShot(0,lambda:self.set_mode(initial if initial in ('audio','chat','idle') else 'idle'))
    def ai_available(self):
        return bool(self.auto_cfg['autonomous']['enabled'] and self.auto_cfg['llm']['enabled'] and self.auto_cfg['llm']['model'].strip())
    def populate_menu(self,m,tray=False):
        return populate_menu(self, m, tray)
    def open_media_settings(self):
        from fusionvrm.ui.media_dialog import MediaSettings
        MediaSettings(self).exec()
    def open_media_tasks(self):
        from fusionvrm.ui.media_dialog import MediaTasks
        if self._media_dialog is None:self._media_dialog=MediaTasks(self)
        if self._media_dialog.isVisible():self._media_dialog.refresh()
        show_dialog(self._media_dialog)
    def open_generated_folder(self):
        # An external file manager is not a transient child of the fullscreen stage.
        if self.walk_mode:self.set_walk_mode(False)
        from PySide6.QtGui import QDesktopServices
        try:
            p=self.media.output_dir();p.mkdir(parents=True,exist_ok=True,mode=0o700);QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        except OSError as e:QMessageBox.warning(self,'生成物フォルダ',str(e))
    @Slot(str)
    def show_media(self,ident):
        if self.quitting:return
        try:
            ident,r=self.media.resolve(ident);self.ensure_board().media(r['path'],r['kind'],ident,r['name'])
        except Exception as e:self.ctl.dispatch.emit(dict(op='show_message',text='メディアを表示できません',duration=3.,style='normal'))
    @Slot(object)
    def on_music_request(self,request):
        if self.quitting:return
        if self.studio_user and request['action']!='stop':return
        if request['action']=='stop':self.music_player.stop();return
        if request['action']=='pause':self.music_player.pause();return
        if request['action']=='resume':self.music_player.resume();return
        if request['action']!='play':return
        try:
            row=next(r for r in self.media.history_rows() if r['id']==request['id'] and r['kind'] in ('music','music_download','music_mcp') and r['state']=='completed')
            self.music_player.enqueue(row, **{k:request[k] for k in ('board_id','display_css','visual_html') if k in request})
        except (StopIteration,ValueError,OSError):self.ctl.dispatch.emit(dict(op='show_message',text='楽曲が見つかりません',duration=3.,style='normal'))
    def show_job_result(self,row):
        if row['kind'] in ('music','music_download','music_mcp'):self.on_music_request({'action':'play','id':row['id']})
        elif row['kind']=='motion':
            # Historical temporary motions are not replayed as fresh body commands.
            self.ctl.dispatch.emit(dict(op='show_message',text='モーションは完了時に再生されます',duration=3.,style='normal'))
        else:self.show_media(row.get('media_id') or row['id'])
    @Slot(object)
    def on_job_event(self,event):
        self.job_events.dispatch(event)

    def flush_media_notices(self):
        self.job_events.flush_notices()

    def vision_capture(self,future):
        if future.cancelled():return
        try:
            if self.vision is None:raise ValueError('Vision is disabled')
            self.vision.request_capture(future)
        except Exception as e:future.set_exception(e)
    def request_vision_capture(self):
        from concurrent.futures import Future
        future=Future();self.vision_capture_requested.emit(future);return future
    def camera_tool_enabled(self):
        return bool(self.vision and self.vision.camera_ready())
    def camera_permission_changed(self):
        session=self.active_realtime()
        if session and session.transport:session.transport.set_camera_enabled(self.camera_tool_enabled())
    def populate_camera_menu(self,menu):
        from fusionvrm.vision.camera_controller import camera_devices
        menu.clear()
        try:devices=camera_devices()
        except Exception:devices=[]
        if not devices:
            menu.addAction('利用可能なカメラがありません').setEnabled(False);return
        current=self.vision.camera_id if self.vision and self.vision.camera else None
        for key,label in devices:
            action=menu.addAction(label);action.setCheckable(True);action.setChecked(key==current)
            action.triggered.connect(lambda checked=False,k=key:self.select_camera_device(k))
        menu.addSeparator();configuration=menu.addMenu('カメラ設定…')
        for key,label in devices:
            configuration.addAction(label,lambda checked=False,k=key:self.configure_camera_device(k))
    def configure_camera_device(self,device_id):
        from fusionvrm.ui.camera_settings import CameraSettings
        if getattr(self,'motion_control',None) and getattr(self.motion_control,'job',None):return
        active=self.vision.camera_id if self.vision and self.vision.camera else None
        if active:self.vision.stop_camera(wait=True)
        try:CameraSettings(self,device_id).exec()
        finally:
            if active:self.vision.start_camera(active)
            self.refresh_feedback()
    def select_camera_device(self,device_id):
        if self.studio_user:self.open_motion_control(tab=2);return
        if self.vision is None:
            from fusionvrm.vision.camera_controller import CameraController
            self.vision=CameraController(self)
        self.vision.start_camera(device_id)
        self.refresh_feedback()
    def toggle_camera_permission(self):
        if self.studio_user:self.open_motion_control(tab=2);return
        if self.vision is None:
            from fusionvrm.vision.camera_controller import CameraController
            self.vision=CameraController(self)
        self.vision.toggle_camera()
        self.refresh_feedback()
    def toggle_text_input(self):
        if getattr(self,'text_input',None) and self.text_input.isVisible():self.text_input.hide()
        else:self.open_text_input()
    def toggle_touch(self,checked):
        self.touch_enabled=bool(checked);self.config['touch_enabled']=self.touch_enabled
        self.save_view();self.refresh_feedback()
    def toggle_touch_physics(self,checked):
        self.config['touch_physics']={**physics_settings(self.config),'enabled':bool(checked)}
        self.save_view();self.refresh_feedback()
    def open_touch_physics_settings(self):
        from fusionvrm.ui.touch_physics_settings import TouchPhysicsSettings
        d=TouchPhysicsSettings(self,self.config)
        if d.exec():
            self.config['touch_physics']={**physics_settings(self.config),**d.options()}
            self.save_view();self.refresh_feedback()
    def open_touch_settings(self):
        p=active(self.config)
        if not p:return
        from fusionvrm.ui.touch_settings import TouchSettings
        d=TouchSettings(self,p)
        if d.exec():
            p['touch_reactions']=d.reactions();p['touch_settings']=d.options();self.save_view();self.refresh_feedback()
    def touch_available(self):
        if getattr(self.ctl,'director_active',False):return False
        d=self.realtime_dialog
        return bool(self.touch_enabled and not self.quitting and not self.character_switching and not self._tray_hidden and d and d.transport and d.ready and d.cfg.get('interrupt') and not d.listening and d.progress.phase not in BUSY_PHASES|{'listen','recognize'} and not (d.audio and d.audio.state()[0]) and not self.music_player.playing.is_set() and not (getattr(self.ctl,'continuous_motion',None) and self.ctl.continuous_motion.running()) and not getattr(d.transport,'notice_active',False) and not self.ctl.snapshot().get('motion') and not self.ctl.snapshot().get('motion_loading') and not (getattr(self,'text_input',None) and self.text_input.isActiveWindow()))
    @Slot(str)
    def body_touch(self,region):
        profile=active(self.config) or {};settings=touch_settings(profile)
        if not self.touch_available() or time.monotonic()-self.last_touch<settings['interval']:return
        d=self.realtime_dialog
        event=reaction_event(profile,region,d.log.entries)
        if not event:return
        try:
            d.transport.send({**event,'expires':time.monotonic()+1.5})
            self.last_touch=time.monotonic()
        except Exception:pass
    def open_text_input(self):
        if getattr(self,'studio_user',False):self.open_motion_control();return
        if self.quitting or self.character_switching:return
        if not getattr(self.ctl,'director_active',False) and getattr(getattr(self,'text_input',None),'agent','character')!='director' and (not self.realtime_dialog or not self.realtime_dialog.transport):self.set_mode('chat')
        if not getattr(self,'text_input',None):
            from fusionvrm.ui.text_input import TextInput
            self.text_input=TextInput(self)
            if not self.text_input.has_geometry:
                anchor=self.avatar_anchor if self.desktop_stage else self.geometry().center()
                screen=QApplication.screenAt(anchor) or QApplication.primaryScreen()
                if screen:
                    area=screen.availableGeometry();w=self.text_input.width();h=self.text_input.height()
                    x=anchor.x()+140 if anchor.x()+140+w<=area.right() else anchor.x()-140-w
                    self.text_input.move(max(area.left(),min(x,area.right()-w+1)),max(area.top(),min(anchor.y()-h//2,area.bottom()-h+1)))
        if getattr(self.ctl,'director_active',False):self.text_input.switch_agent('director')
        show_dialog(self.text_input);self.text_input.entry.setFocus();self.refresh_feedback()
    def toggle_mic(self):
        if getattr(self.ctl,'director_active',False):return
        if self.studio_user:self.open_motion_control(tab=1);return
        if self.realtime_dialog and self.realtime_dialog.transport:
            if self.realtime_dialog.ready:self.realtime_dialog.toggle_mic()
        else:self.set_mode('chat')
        self.refresh_feedback()
    def ensure_board(self):
        if self.board is None:
            print('Creating independent browser window',flush=True)
            self.board=BrowserProxy(self,glass=self.glass_browser)
            self.board.set_suppressed(self._tray_hidden)
        return self.board
    def populate_board_menu(self,menu):
        actions={}
        for number in BOARD_IDS:
            action=menu.addAction(f'Board {number}');action.setCheckable(True)
            action.triggered.connect(lambda checked,n=number:self.set_board_visible(n,checked))
            actions[number]=action
        menu.addSeparator()
        group=menu.addAction('一括表示切替',self.toggle_board)
        def sync():
            desired=self.board.desired_board_ids if self.board else set()
            for number,action in actions.items():action.setChecked(number in desired)
            group.setText('表示中のボードを一括非表示' if desired else '直前のボードを再表示（初回はBoard 1）')
        menu.aboutToShow.connect(sync);sync()
    def open_board_menu(self):
        if self.quitting:return
        menu=QMenu(self);self.populate_board_menu(menu)
        try:menu.exec(QCursor.pos())
        finally:menu.deleteLater()
    def set_board_visible(self,number,visible):
        if self.quitting:return
        if visible:self.ensure_board().show_board(number=number,activate=True)
        elif self.board:self.board.hide_board(number=number)
    def toggle_board(self):
        if self.board and self.board.group_desired:self.board.hide_group()
        else:self.ensure_board().show_group(activate=True)
    def toggle_stage_chat(self):
        if self.quitting or self.character_switching:return
        chat=getattr(self,'text_input',None)
        if chat and chat.isVisible():
            chat.hide();self.refresh_feedback()
        else:self.open_text_input()
    def open_board_test(self):
        self.ensure_board()
        show_dialog(cached_dialog(self, 'board_test', lambda: BrowserTest(self)))
    def open_input_test(self):
        if getattr(self.ctl,'director_active',False):return
        if self.studio_user:return
        d=self.realtime_instance()
        if self.active_realtime() or d.enrolling:
            QMessageBox.information(self,'音声入力調整・診断','リアルタイムチャットと音声登録を停止してください．');return
        self.set_mode('idle')
        from fusionvrm.ui.input_test import AudioInputTest
        test=AudioInputTest(self,d.devices['mic'].currentData(),d.devices['speaker'].currentData(),d.config(),realtime=d)
        d.enrolling=True;d.set_fields_enabled(False)
        try:test.exec()
        finally:
            d.enrolling=False;d.set_fields_enabled(True);d.refresh_enrollment();test.deleteLater()
    def open_realtime_chat_test(self):
        if getattr(self.ctl,'director_active',False):return
        if self.studio_user:return
        if self.realtime_dialog and self.realtime_dialog.enrolling:return
        show_dialog(cached_dialog(self, 'realtime_chat_test', lambda: RealtimeChatTest(self)))
    def open_tool_test(self):
        show_dialog(cached_dialog(self, 'tool_test', lambda: ToolTest(self)))
    def board_layout(self,visible):
        with self.ctl.lock:self.ctl.state['board_visible']=visible
    def refresh_tray_menu(self):
        self.traymenu.clear();self.populate_menu(self.traymenu,True)
    def realtime_instance(self):
        if self.realtime_dialog is None:self.realtime_dialog=RealtimeDialog(self)
        return self.realtime_dialog
    def open_realtime(self):
        if getattr(self.ctl,'director_active',False):return
        if getattr(self,'studio_user',False):return
        d=self.realtime_instance();show_dialog(d)
    def open_backend_settings(self,kind):
        from fusionvrm.ui.settings_dialogs import BackendSettings
        BackendSettings(self,kind).exec()
    def open_pose_recovery_settings(self):
        from fusionvrm.ui.settings_dialogs import PoseRecoverySettings
        dialog=cached_dialog(self, 'pose_recovery_dialog', lambda: PoseRecoverySettings(self))
        if not dialog.isVisible():dialog.refresh()
        show_dialog(dialog)
    def open_about(self):
        from fusionvrm.ui.about_dialog import AboutDialog
        show_dialog(cached_dialog(self, 'about_dialog', lambda: AboutDialog(self)))
    def open_logs(self,checked=False,tab=None):
        if self.log_dialog is None:self.log_dialog=UnifiedLog(self)
        if tab is not None:self.log_dialog.select(tab)
        show_dialog(self.log_dialog)
    def update_mode(self,mode):
        self.mode=mode
        if not getattr(self,'studio_user',False) and not getattr(self.ctl,'director_active',False):self.config['operation_mode']=mode
        self.tray.setToolTip('FusionVRM — '+{'audio':'音声連動','chat':'リアルタイムチャット','idle':'待機'}[mode]);self.save_view()
    def set_director_active(self, enabled):
        enabled=bool(enabled)
        if enabled==getattr(self.ctl,'director_active',False):return
        self.ctl.director_active=enabled
        self.ctl.invalidate_idle_return()
        if enabled:
            self._director_chat_autonomy=self.autonomy.enabled
            self.set_mode('idle')
            # Even when a UI mode transition is inhibited, close the actual live chat.
            if self.realtime_dialog and self.realtime_dialog.transport:self.realtime_dialog.stop()
            if self.realtime_chat_test and self.realtime_chat_test.chat.transport:self.realtime_chat_test.chat.disconnect('演出モードに切替')
            self.autonomy.set_enabled(False);self.autonomy.user_motion.cancel()
            self.media.cancel_group('body_motion')
            self.ctl.continuous_motion.cancel()
            # Stop a prior body's clip without resetting the current pose.
            self.ctl.manual_until=0.
            state=self.ctl.snapshot()
            if state.get('motion') or state.get('motion_loading'):
                self.ctl.submit('stop',director_transition=True)
            for dialog in (self.realtime_dialog,self.realtime_chat_test):
                if dialog:dialog.hide()
            chat=getattr(self,'text_input',None)
            if chat:chat.switch_agent('director')
        else:
            if not self.studio_user:self.autonomy.set_enabled(getattr(self,'_director_chat_autonomy',False))
        self.refresh_feedback()

    def set_mode(self,mode):
        if mode!='idle' and getattr(getattr(self,'ctl',None),'director_active',False):return
        if mode!='idle' and getattr(self,'studio_user',False):return
        if mode!='idle' and getattr(self,'motion_control',None) and self.motion_control.job:
            QMessageBox.information(self,'FusionVRM','直接制御の終了処理中です．完了後に開始してください．');return
        if self.character_switching or (self.realtime_dialog and self.realtime_dialog.enrolling):return
        if mode==self.mode and mode=='chat' and self.realtime_dialog and self.realtime_dialog.transport:return
        try:
            if self.realtime_chat_test and self.realtime_chat_test.chat.transport:self.realtime_chat_test.chat.disconnect('動作モード変更により切断')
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
        if self.realtime_chat_test and self.realtime_chat_test.chat.transport:self.realtime_chat_test.chat.disconnect('音声会話開始により切断')
        self.monitor.stop();self.autonomy.monitor_reset();self.ctl.set_audio_mode('off');self.update_mode('idle')
    def realtime_stopped(self):
        if self.mode=='chat' and not self.quitting:self.update_mode('idle')
    def show_realtime_status(self,phase,elapsed):
        self.realtime_status_state=(phase,elapsed);self.realtime_status_stamp=time.monotonic()
        self.send_realtime_status()
    def send_realtime_status(self):
        phase,elapsed=self.realtime_status_state
        self.ctl.dispatch.emit(dict(op='realtime_status',phase=phase if self.realtime_status_enabled else '',elapsed=elapsed+time.monotonic()-self.realtime_status_stamp))
    def toggle_realtime_status(self,checked):
        self.realtime_status_enabled=bool(checked);self.config['realtime_status_enabled']=bool(checked)
        self.send_realtime_status();self.save_view()
    def toggle_autonomy(self):
        if getattr(self.ctl,'director_active',False):return
        if self.studio_user:return
        if not self.ai_available():
            QMessageBox.information(self,'FusionVRM','設定メニューのLLM設定でAIモーションとLLMを有効にし，再起動してください．');return
        self.autonomy.set_enabled(not self.autonomy.enabled);self.config['ai_motion']=self.autonomy.enabled;self.save_view()
    @Slot(str)
    def on_autonomy_log(self,msg):
        if not self.auto_cfg['debug']['enabled']:return
        msg=time.strftime("%H:%M:%S")+"  "+msg
        self.debug_lines=(self.debug_lines+[msg])[-100:]
    def tray_activated(self, reason):
        if reason==QSystemTrayIcon.ActivationReason.Trigger:self.toggle_tray_visibility()
    def toggle_tray_visibility(self):
        self._tray_hidden=not self._tray_hidden
        if self._tray_hidden:
            if self.studio_user and self.motion_control:self.motion_control.stop(leave=True);self.motion_control.hide()
            if self.board:self.board.set_suppressed(True)
            self.hide()
        else:
            self.restore()
            if self.board:self.board.set_suppressed(False)
        self.refresh_feedback()
    def active_realtime(self):
        if self.realtime_dialog and self.realtime_dialog.transport:return self.realtime_dialog
        if self.realtime_chat_test and self.realtime_chat_test.chat.transport:return self.realtime_chat_test.chat
        return None
    def cancel_realtime_response(self):
        if self.music_player.playing.is_set():self.music_player.stop();self.refresh_feedback();return
        session=self.active_realtime()
        if session and (session.progress.phase in BUSY_PHASES or (session.audio and session.audio.state()[0])):session.cancel_response()
    def show_cancel_notice(self):
        self.refresh_feedback()
        if self.realtime_status_enabled:self.ctl.dispatch.emit(dict(op="show_message",text="中断しました",duration=2.0,style="normal"))
    def toggle_receive_progress(self,checked):
        self.receive_progress_enabled=bool(checked);self.config['receive_progress_enabled']=bool(checked)
        self.refresh_feedback();self.save_view()
    def send_receive_progress(self):
        self.ctl.dispatch.emit(dict(op="receive_progress",text=self._receive_label or "",can_cancel=self._can_cancel,**(self._controls or {})))
    @staticmethod
    def screen_rects():
        return [(r.x(),r.y(),r.width(),r.height()) for screen in QApplication.screens() for r in [screen.geometry()] if r.width()>0 and r.height()>0]
    def refresh_stage_geometry(self):
        if not self.desktop_stage or self.quitting:return
        rects=self.screen_rects()
        if not rects:return
        layout=tuple(sorted(rects))
        if layout==self._stage_layout:return
        self._stage_layout=layout
        # A fullscreen stage belongs to one monitor. Never resize it to the
        # virtual desktop in response to a display-layout change.
        if self.walk_mode:
            if not any(screen.name()==self._stage_screen_name for screen in QApplication.screens()):
                self.set_walk_mode(False)
            else:
                self.send_view()
                return
        area=QRect(*desktop_bounds(rects))
        point=QPoint(*visible_anchor(self.avatar_anchor.x(),self.avatar_anchor.y(),rects))
        self.shape_key=None
        if not self.shape.apply(int(self.winId()),[]):
            self.hide();print('Desktop stage input shaping failed; use --compact-window',flush=True);return
        self.setGeometry(area)
        if not self.shape.apply(int(self.winId()),[]):
            self.hide();print('Desktop stage input shaping failed; use --compact-window',flush=True);return
        self.move_avatar(point)
    def refresh_feedback(self):
        return refresh_feedback(self)
    def quit_app(self):
        if self.quitting or self._quit_confirming:return
        if self.media.count():
            self._quit_confirming=True
            try:
                if QMessageBox.question(self,'FusionVRM終了',f'実行中・待機中の作業が{self.media.count()}件あります．中止して終了しますか？（サーバ側は継続する場合があります）')!=QMessageBox.StandardButton.Yes:return
            finally:self._quit_confirming=False
        self.quitting=True
        self.ai_director.stop_pending();self.ai_director.close_cue_audio();self.ai_director.timer.stop()
        if self.motion_control:self.motion_control.stop(leave=True)
        self.motion_prompts.timer.stop()
        self.stage_pad_timer.stop();self.stage_gamepad.close()
        if self.screen_layout:self.screen_layout.close()
        QApplication.instance().quit()
    def save_view(self):
        if self.desktop_stage:
            # Keep the old geometry fields usable when falling back to compact mode.
            width=min(2400,max(160,round(self.avatar_height*self.frame_aspects[self.view_cfg['framing']]*self.view_cfg['zoom'])))
            self.view_cfg.update(x=self.avatar_anchor.x()-width//2,y=self.avatar_anchor.y()-self.avatar_height//2,width=min(2400,width),height=self.avatar_height,stage_x=self.avatar_anchor.x(),stage_y=self.avatar_anchor.y())
        else:
            self.view_cfg.update(x=self.x(),y=self.y(),width=self.width(),height=self.height())
            if not self.safe_view:self.view_cfg.pop("stage_x",None);self.view_cfg.pop("stage_y",None)
        if not self.safe_view:
            self.config['view']=self.view_cfg.copy()
            p=active(self.config)
            if p:p['view']={k:self.view_cfg[k] for k in ('framing','zoom','height')}
        try:
            write_config(CONFIG,self.config)
        except OSError as e: print('config save:',e,flush=True);return False
        self.save_timer.stop()
        return True
    def moveEvent(self,e):
        super().moveEvent(e)
        if getattr(self,'board',None) is not None and not self._width_adjusting and not self.desktop_stage:self.board.follow(e.pos()-e.oldPos())
        if hasattr(self,'save_timer') and not self.quitting:
            self.save_timer.start(400);self.schedule_view_geometry()
    def event(self,e):
        result=super().event(e)
        if e.type()==QEvent.Type.WinIdChange:
            if not getattr(self,'quitting',False):
                board=getattr(self,'board',None)
                chat=getattr(self,'text_input',None)
                if board is not None:QTimer.singleShot(0,board.sync_parent)
                if chat is not None:QTimer.singleShot(0,chat.sync_overlay_parent)
                monitor=getattr(self,'motion_monitor',None)
                if monitor is not None:monitor.schedule_parent_sync()
        return result
    def showEvent(self,e):
        super().showEvent(e)
        if getattr(self,'desktop_stage',False) and self.shape:
            self.shape_key=None
            if not self.shape.apply(int(self.winId()),[]):
                QTimer.singleShot(0,self.hide)
                print('Desktop stage input shaping failed; use --compact-window',flush=True)
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,'save_timer') and not self.quitting:
            self.shape_key=None;self._mask_resume_at=time.monotonic()+.25;self.save_timer.start(400)
            self.schedule_view_geometry()
    def schedule_view_geometry(self):
        # The WM completes fullscreen geometry asynchronously. Coalesce native
        # move/resize events; do not poll or restack any windows.
        if not self.desktop_stage or self.quitting or self._view_geometry_pending:return
        self._view_geometry_pending=True
        QTimer.singleShot(0,self.sync_view_geometry)
    def sync_view_geometry(self):
        self._view_geometry_pending=False
        if not self.quitting and self.desktop_stage:self.send_view()
    def stage_screen(self):
        if self.walk_mode and self._stage_screen_name is not None:
            for screen in QApplication.screens():
                if screen.name()==self._stage_screen_name:return screen
        return QApplication.screenAt(self.avatar_anchor) or QApplication.primaryScreen()
    def stage_area(self):
        screen=self.stage_screen()
        return (screen.geometry() if self.walk_mode else screen.availableGeometry()) if screen else self.geometry()
    def send_view(self, *, recenter=False):
        area=self.stage_area()
        projection=self.avatar_anchor+self._projection_offset
        self.refresh_studio_controls()
        self.ctl.submit('view',front_follow=self.camera_mode=='track',camera_mode=self.camera_mode,camera_sway=sway_options(self.config.get('camera_sway')),recenter=recenter,desktop_gamepad=self.config.get('desktop_gamepad',True),studio_input=input_policy(self.config.get('studio_input')),stage_options=lighting_options(self.config),stage_viewport=dict(x=area.x()-self.x(),y=area.y()-self.y(),width=area.width(),height=area.height()),performance=renderer_performance(),framing=self.view_cfg['framing'],zoom=float(self.view_cfg['zoom']),yaw=self.view_cfg['yaw'],pitch=self.view_cfg['pitch'],mask=bool(self.shape and self.view_cfg['input_shape']),stage=self.desktop_stage,walk_mode=self.walk_mode,anchor_x=projection.x()-self.x(),anchor_y=projection.y()-self.y(),avatar_height=self.avatar_height)
    def set_stroll_enabled(self,on):
        self.config['stage_options']={**lighting_options(self.config),**stroll_options(self.config.get('stage_options')),'stroll':bool(on)}
        self.send_view();self.save_view();self.refresh_feedback()
    def open_sway_settings(self):
        from fusionvrm.ui.sway_settings import SwaySettings
        dialog = SwaySettings(self, self.config.get('camera_sway'))
        if dialog.exec():
            self.config['camera_sway'] = dialog.options()
            self.send_view()
            self.save_view()

    def open_stroll_settings(self):
        from fusionvrm.ui.stroll_settings import StrollSettings
        d=StrollSettings(self,self.config.get('stage_options'))
        if d.exec():
            self.config['stage_options']={**lighting_options(self.config),**d.options()}
            self.send_view();self.save_view();self.refresh_feedback()
    def set_lighting_mode(self,mode):
        self.config['stage_options']={**lighting_options(self.config),'lightMode':mode}
        self.send_view();self.save_view()
    def select_user_camera(self, mode):
        if self.walk_mode:
            if not input_policy(self.config.get('studio_input'))['rotate']:return
            self.ctl.dispatch.emit({'op':'director_manual_camera'})
        self.set_camera_mode(mode)

    def set_camera_mode(self, mode):
        if mode not in ('free','track','fps','tps','orbit','live'):
            return
        if mode == 'fps' and not self.walk_mode:
            return
        self.camera_mode = mode
        if mode in ('free', 'track'):
            self.config['front_follow'] = mode == 'track'
            self.save_view()
        self.send_view()
        self.refresh_feedback()

    def set_desktop_option(self,key,on):
        self.config[key]=bool(on)
        if key=='desktop_gamepad':self.sync_stage_pad_timer()
        self.send_view();self.save_view()
    def refresh_studio_controls(self):
        panel=getattr(self,'motion_control',None)
        job=panel.job if panel else None
        status={'text':'テキスト生成中','mic':'音声処理中','audio':'音声処理中','camera':'カメラ使用中','video':'動画処理中'}.get(job['kind'],'') if job else ''
        if job and job['kind']=='mic':
            phase=job.get('phase','')
            status=next((label for prefix,label in (('発話待機中','マイク待機中'),('音声入力再開中','マイク再開中'),('発話中','マイク入力中'),('停止処理中','停止処理中'),('モーション生成中','モーション生成中'),('音声認識','音声解析中')) if phase.startswith(prefix)), '音声制御中')
        self.ctl.dispatch.emit(dict(op='studio_control',user=self.studio_user,busy=bool(job),status=status))

    def set_studio_user(self,enabled):
        enabled=bool(enabled)
        if enabled==self.studio_user:return
        if enabled:
            if not self.walk_mode or self.character_switching or (self.realtime_dialog and self.realtime_dialog.enrolling):
                self.refresh_studio_controls();return
            self._studio_agent_enabled=getattr(self,'_director_chat_autonomy',self.autonomy.enabled) if getattr(self.ctl,'director_active',False) else self.autonomy.enabled
            self.studio_user=True;self.ctl.set_direct_control(True)
            self.set_mode('idle')
            if self.realtime_dialog:self.realtime_dialog.hide()
            if self.realtime_chat_test:self.realtime_chat_test.hide()
            self.autonomy.set_enabled(False);self.autonomy.user_motion.cancel()
            self.music_player.stop()
            if self.vision:self.vision.stop_camera()
            if self.motion_test:self.motion_test.stop();self.motion_test.hide()
            chat=getattr(self,'text_input',None)
            if chat:chat.hide()
            self.ctl.submit('stop',fade=.25)
        else:
            if self.motion_control:self.motion_control.stop(leave=True);self.motion_control.hide()
            self.ctl.set_direct_control(False);self.studio_user=False
            self.autonomy.set_enabled(self._studio_agent_enabled and not getattr(self.ctl,'director_active',False))
            # A new microphone connection is always an explicit user action.
            self.update_mode('idle')
        self.refresh_studio_controls();self.refresh_feedback()

    def open_motion_control(self,checked=False,*,tab=None):
        if not self.studio_user:return
        from fusionvrm.ui.motion_control import MotionControl
        if self.motion_control is None:self.motion_control=MotionControl(self)
        if tab is not None:self.motion_control.tabs.setCurrentIndex(tab)
        show_dialog(self.motion_control)

    def stop_studio_motion(self):
        if not self.studio_user:return
        if self.motion_control:self.motion_control.stop()
        else:self.ctl.submit('stop',fade=.25)

    def set_walk_mode(self,enabled):
        enabled=bool(enabled and self.desktop_stage)
        if enabled==self.walk_mode:return
        screen=self.stage_screen() if enabled else None
        if enabled and screen is None:return
        chat=getattr(self,'text_input',None)
        chat_visible=bool(chat and chat.isVisible())
        chat_active=bool(chat_visible and chat.isActiveWindow())
        monitor=getattr(self,'motion_monitor',None)
        monitor_visible=bool(monitor and monitor.isVisible())
        monitor_active=bool(monitor_visible and monitor.isActiveWindow())
        self._drag_offset=None
        self.body_mask=None
        self._mask_raw=None
        if not enabled and self.studio_user:self.set_studio_user(False)
        self.walk_mode=enabled
        if not enabled and getattr(self, 'camera_mode', None) == 'fps':
            self.camera_mode = 'free'
        if not enabled:self.footstep_sound.stop()
        self.shape_key=None
        self._mask_resume_at=time.monotonic()+.25
        # Avoid an old desktop-sized input region during the native resize.
        if self.shape and not self.shape.apply(int(self.winId()),[]):
            self.hide();print('Desktop stage input shaping failed; use --compact-window',flush=True)
            self.walk_mode=False;self.stage_escape.setEnabled(False);return
        # Some WMs reject fullscreen requests for UTILITY (Qt.Tool) windows.
        # Change only the window type at the mode boundary, retaining the
        # QWidget/WebEngine instance and the transient-parent event handling.
        flags=Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags|(Qt.WindowType.Window if enabled else Qt.WindowType.Tool))
        if enabled:
            self._stage_screen_name=screen.name()
            # Select the avatar's monitor before requesting EWMH fullscreen.
            handle=self.windowHandle()
            if handle is not None and handle.screen()!=screen:handle.setScreen(screen)
            self.setGeometry(screen.geometry())
            if self._tray_hidden:self.setWindowState(Qt.WindowState.WindowFullScreen)
            else:self.showFullScreen()
        else:
            self._stage_screen_name=None
            if self._tray_hidden:self.setWindowState(Qt.WindowState.WindowNoState)
            else:self.showNormal()
            rects=self.screen_rects()
            if rects:self.setGeometry(QRect(*desktop_bounds(rects)))
        self.stage_escape.setEnabled(self.walk_mode)
        if self.walk_mode:
            self._stage_pad=None;self._stage_pad_sent=0.
            if not self._tray_hidden and not (chat_active or monitor_active):self.activateWindow();self.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self._stage_pad=None;self._stage_pad_sent=0.
            self.ctl.dispatch.emit({'op':'stage_pad','pad':None,'paused':True})
        self.sync_stage_pad_timer()
        self.send_view()
        # Rebind existing panels after the native fullscreen transition.
        self.schedule_view_geometry()
        self.sync_mode_panels(chat_visible,monitor_visible)
    def sync_mode_panels(self,chat_visible,monitor_visible=False):
        # Changing Qt window flags may temporarily unmap the parent. Keep
        # panel contents and visibility intent; rebind and remap desired
        # Boards once after Qt has requested the new native window state.
        def sync():
            if self.quitting or self._tray_hidden:return
            chat=getattr(self,'text_input',None)
            if chat is not None and chat_visible:
                if not chat.isVisible():chat.show()
                chat.sync_overlay_parent()
            monitor=getattr(self,'motion_monitor',None)
            if monitor is not None and monitor_visible:
                if not monitor.isVisible():monitor.show()
                monitor.schedule_parent_sync()
                monitor.schedule_stack_check()
            if self.board is not None:self.board.sync_parent(remap=True)
        QTimer.singleShot(0,sync)
    def sync_stage_pad_timer(self):
        main_stage.sync_stage_pad_timer(self)

    def poll_stage_pad(self):
        main_stage.poll_stage_pad(self)

    @Slot(str,str)
    def stage_action(self,op,value):
        main_stage.stage_action(self,op,value)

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
        if self.quitting or self.desktop_stage:return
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
        self.view_cfg.update(yaw=yaw%360,pitch=max(-89.9,min(89.9,pitch)));self.save_view()
    @Slot(str)
    def apply_mask(self,raw):
        # Retain the decoded mask for body hit tests, and avoid scaling identical
        # geometry again. Native window replacement / shape reset must retry.
        try:
            if raw == getattr(self, '_mask_raw', None):
                d = self._mask_data
            else:
                d = json.loads(raw)
                if not isinstance(d, dict):
                    raise ValueError('invalid input mask')
                if d.get('walk_mode', self.walk_mode) != self.walk_mode:return
                self.body_mask = (d['width'], d['height'], d['body_rects']) if 'body_rects' in d else None
                self._mask_raw, self._mask_data = raw, d
        except (ValueError,TypeError,KeyError):
            self.body_mask = None
            self._mask_raw = None
            return
        if not self.shape or not self.view_cfg['input_shape'] or self.quitting or not self.isVisible() or self._width_adjusting or time.monotonic()<self._mask_resume_at:return
        try:
            wid = int(self.winId()); ratio = self.devicePixelRatioF()
            if d.get('full'):
                if self.desktop_stage:return
                key = (wid,'full')
                if key != self.shape_key and self.shape.reset(wid):self.shape_key=key
                return
            width, height = round(self.width()*ratio), round(self.height()*ratio)
            stamp = (raw, wid, width, height)
            if self.shape_key is not None and getattr(self, '_applied_mask_stamp', None) == stamp and self.shape_key == getattr(self, '_applied_mask_key', None):
                return
            rects = scaled_rects(d['rects'],d['width'],d['height'],width,height)
            # Fullscreen stage uses the selected monitor including the former
            # panel area. Keep input confined to that monitor.
            if self.walk_mode:
                from fusionvrm.character.input_shape import clip_rects
                a=self.stage_area()
                bounds=(round((a.x()-self.x())*ratio),round((a.y()-self.y())*ratio),round(a.width()*ratio),round(a.height()*ratio))
                rects=clip_rects(rects,bounds)
            if not rects and not self.desktop_stage:return
            key = (wid,tuple(rects))
            if key != self.shape_key and self.shape.apply(wid,rects):self.shape_key=key
            if key == self.shape_key:
                self._applied_mask_stamp, self._applied_mask_key = stamp, key
        except (ValueError,TypeError,KeyError,OverflowError) as e:print('input mask:',e,flush=True)
    def _finish_drag(self):
        self._drag_offset=None
    @Slot(str, int, int)
    def handle_drag(self, phase, x, y):
        # Only canvas pointer events reach this slot; no global Qt event filter.
        if phase == 'end':
            self._finish_drag()
            return
        if self.walk_mode:return
        if phase == 'start':
            self._finish_drag()
            if 'wayland' in QApplication.platformName().lower():
                handle=self.windowHandle()
                if handle is not None:handle.startSystemMove()
                return
            origin=self.avatar_anchor if self.desktop_stage else self.frameGeometry().topLeft()
            if self.desktop_stage and self.body_mask:
                # Stage panning can put the visible body far from the optical
                # axis. Clamp the body, keeping the projection unchanged.
                w,h,rects=self.body_mask
                if rects and w>0 and h>0:
                    cx=(min(r[0] for r in rects)+max(r[0]+r[2] for r in rects))/2
                    cy=(min(r[1] for r in rects)+max(r[1]+r[3] for r in rects))/2
                    origin=QPoint(self.x()+round(cx*self.width()/w),self.y()+round(cy*self.height()/h))
            self._drag_origin=origin
            self._drag_offset=QPoint(x,y)-origin
        elif phase == 'move' and self._drag_offset is not None:
            if self.desktop_stage:
                point=QPoint(x,y)-self._drag_offset
                if self._drag_origin is not None:
                    if point==self._drag_origin:return
                    self._projection_offset+=self.avatar_anchor-self._drag_origin
                    self.avatar_anchor=self._drag_origin
                    self._drag_origin=None
                self.move_avatar(point)
            else:self.move(QPoint(x,y)-self._drag_offset)
    def move_avatar(self,point, *, recenter=False):
        rects=self.screen_rects()
        if rects:point=QPoint(*visible_anchor(point.x(),point.y(),rects))
        delta=point-self.avatar_anchor;self.avatar_anchor=point
        if self.board is not None and not delta.isNull():self.board.follow(delta)
        self.send_view(recenter=recenter);self.save_timer.start(400)
    def reset_world_position(self):
        self._projection_offset=QPoint()
        self.ctl.submit('reset_world_position')
        self.send_view()
    def reset_position(self):
        self._projection_offset=QPoint()
        if self.desktop_stage:
            screen=QApplication.primaryScreen()
            area=self.stage_area() if self.walk_mode else (screen.availableGeometry() if screen else self.geometry())
            self.move_avatar(area.center(),recenter=True)
        else:
            area=(self.screen() or QApplication.primaryScreen()).availableGeometry()
            self.move(area.center()-QPoint(self.width()//2,self.height()//2))
            self.send_view(recenter=True)
    def browser_geometry(self):
        if not self.desktop_stage:return [self.x(),self.y(),self.width(),self.height()]
        width=round(self.avatar_height*.65*self.view_cfg['zoom'])
        return [self.avatar_anchor.x()-width//2,self.avatar_anchor.y()-self.avatar_height//2,width,self.avatar_height]
    def open_audio_settings(self):
        if self.audio_dialog is None:self.audio_dialog=MonitorDialog(self)
        self.audio_dialog.show();self.audio_dialog.raise_()
    def monitor_output(self,level,prob):
        self.ctl.monitor_mouth(level);self.monitor_meter.emit(level,prob)
    @Slot(float,float)
    def on_monitor_meter(self,level,prob):
        self.last_monitor_meter=(level,prob)
        if self.audio_dialog and self.audio_dialog.isVisible():self.audio_dialog.level.setValue(round(level*100));self.audio_dialog.prob.setValue(round(prob*100))
    @Slot(str)
    def on_monitor_status(self,msg):
        self.monitor_status=msg
        if self.audio_dialog:self.audio_dialog.status.setText(msg)
    def apply_audio(self,cfg):
        cfg=audio_settings(cfg);self.audio_cfg=cfg;self.config['audio']=cfg;self.save_view()
        if self.mode=='audio':self.set_mode('audio' if cfg['mode']!='off' else 'idle')
    def open_lipsync_test(self):
        if getattr(self.ctl,'director_active',False):return
        if self.studio_user:return
        if self.realtime_chat_test and self.realtime_chat_test.chat.transport:return
        if self.realtime_dialog and self.realtime_dialog.transport:return
        if self.lipsync_test is None:self.lipsync_test=LipSyncTest(self.ctl,self)
        show_dialog(self.lipsync_test)
    def set_foot_prompt(self, enabled):
        self.config['foot_prompt'] = bool(enabled)
        self.motion_prompts.set_enabled(enabled)
        self.save_view()

    def open_motion_monitor(self):
        show_dialog(self.pose_monitor())

    def pose_monitor(self):
        from fusionvrm.ui.motion_monitor import MotionMonitor
        return cached_dialog(self, 'motion_monitor', lambda: MotionMonitor(self.ctl, self))

    def open_motion_test(self):
        if self.studio_user:self.open_motion_control();return
        if self.motion_test is None:self.motion_test=MotionTest(self.ctl,self)
        self.motion_test.refresh();show_dialog(self.motion_test)
    def restore(self):
        if self.walk_mode:self.showFullScreen()
        else:self.show()
        self.shape_key=None
        if self.shape and not self.desktop_stage:self.shape.reset(int(self.winId()))
        self.send_view()

    def manage_characters(self):
        if self.character_switching:return
        self.save_view();d=CharacterManager(self)
        if d.exec():self.switch_character(d.selected,d.profiles)
    @Slot(object)
    def run_future_callback(self, callback):
        if not self.quitting:callback()
    def when_finished(self, future, callback):
        def notify(_):
            try:self.future_finished.emit(callback)
            except RuntimeError:pass  # Window destroyed during shutdown
        future.add_done_callback(notify)
    def switch_character(self,ident,profiles=None):
        if self.character_switching:return
        if self.studio_user and self.motion_control and self.motion_control.job:self.motion_control.stop(leave=True)
        target=next((p for p in (profiles if profiles is not None else self.config['characters']) if p['id']==ident),None)
        if not target or not valid_model(model_path(target['vrm'])):
            QMessageBox.warning(self,'FusionVRM','有効なVRMファイルが見つかりません．');return
        if profiles is None and ident==self.config['active_character']:return
        previous=self.mode;test=self.realtime_chat_test.chat if self.realtime_chat_test and self.realtime_chat_test.chat.transport else None
        if not self.ctl.snapshot()['ready']:
            QMessageBox.information(self,'FusionVRM','モデルの読み込み完了後に切り替えてください．');return
        self.music_player.stop();self.save_view();self.set_mode('idle');self.autonomy.reset()
        self.ctl.submit('stop');self.ctl.submit('reset_expression');self.ctl.submit('gaze',yaw=0,pitch=0,hold=False)
        self.character_switching=True
        path=model_path(target['vrm']);future=self.ctl.submit('load',url=path.as_uri(),model=path.name)
        def resume():
            if test and self.realtime_chat_test.isVisible():test.toggle()
            elif previous!='idle':self.set_mode(previous)
        def finish():
            if self.quitting:return
            self.character_switching=False
            try:ok=future.result().get('ok')
            except Exception:ok=False
            if not ok:
                QMessageBox.warning(self,'FusionVRM','VRMの読み込みに失敗しました．');resume();return
            if profiles is not None:self.config['characters']=profiles
            self._projection_offset=QPoint()
            self.config['active_character']=ident;self.ctl.initial=path
            v=target['view'];self.view_cfg.update(framing=v['framing'],zoom=v['zoom'])
            if self.desktop_stage:self.avatar_height=stage_height(v['height'],self.height())
            else:self.resize(self.width(),v['height']);self.adjust_width()
            self.send_view();self.save_view()
            if self.realtime_dialog:self.realtime_dialog.log.clear()
            if self.realtime_chat_test:self.realtime_chat_test.chat.log.clear()
            resume()
        self.when_finished(future,finish)
    def load_model(self,p):
        if self.character_switching or not valid_model(p):return
        self.save_view()
        from copy import deepcopy
        profiles=deepcopy(self.config['characters']);ident=self.config['active_character']
        try: next(q for q in profiles if q['id']==ident)['vrm']=str(import_model(p))
        except (OSError,ValueError) as e: QMessageBox.warning(self,'VRMコピー失敗',str(e));return
        self.switch_character(ident,profiles)
    def menu(self,pos):
        if self.walk_mode and pos is not None:return
        m=QMenu(self);self.populate_menu(m);m.exec(QCursor.pos())
    def zoom(self,k):
        if self.desktop_stage:
            self.avatar_height=stage_height(round(self.avatar_height*k),self.height());self.send_view();self.save_view();return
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
        if width and self.desktop_stage:return
        if width:
            self.view_cfg['auto_width']=False;self.adjust_width(self.width()*k);self.save_view()
        elif camera:self.camera_zoom(k)
        else:self.zoom(k)

    def drop_paths(self,e):
        from fusionvrm.media.client import IMAGE_EXT,VIDEO_EXT
        if not e.mimeData().hasUrls() or not (e.possibleActions() & Qt.DropAction.CopyAction):return []
        return [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in IMAGE_EXT|VIDEO_EXT|{'.vrm','.vrma'}][:16]
    def on_body(self,e):
        if not self.body_mask:return self.safe_view # explicitly selected diagnostic mode only
        w,h,rects=self.body_mask;p=e.position();x=p.x()*w/max(1,self.width());y=p.y()*h/max(1,self.height())
        return any(a<=x<a+c and b<=y<b+d for a,b,c,d in rects)
    def dragEnterEvent(self,e):
        if self.drop_paths(e):e.setDropAction(Qt.DropAction.CopyAction);e.accept()
        else:e.ignore()
    def dragMoveEvent(self,e):
        if self.drop_paths(e) and self.on_body(e):e.setDropAction(Qt.DropAction.CopyAction);e.accept()
        else:e.ignore()
    def dropEvent(self,e):
        paths=self.drop_paths(e)
        if not paths or not self.on_body(e):e.ignore();return
        try:
            vrm=next((p for p in paths if p.suffix.lower()=='.vrm'),None)
            motion=next((p for p in paths if p.suffix.lower()=='.vrma'),None)
            if self.studio_user and self.motion_control and self.motion_control.job:self.motion_control.stop(leave=True)
            if vrm:self.load_model(vrm)
            elif motion:
                from fusionvrm.character.capture_storage import import_motion
                motion=import_motion(self.media.output_dir(),motion)
                future=self.ctl.submit('motion',url=motion.resolve().as_uri(),name=motion.name,loop=False,fade=.25,speed=1.)
                def done():
                    if self.quitting:return
                    try:
                        result=future.result()
                        if not result.get('ok'):raise ValueError(result.get('error','再生できません'))
                    except Exception as e:QMessageBox.warning(self,'VRMA再生',str(e))
                self.when_finished(future,done)
            else:
                if self.board:self.board.cancel_remote()
                self.media.import_files(paths)
            e.setDropAction(Qt.DropAction.CopyAction);e.accept();self.refresh_feedback()
        except Exception as ex:QMessageBox.warning(self,'ファイル取り込み',str(ex));e.ignore()

def main(argv=None):
    faulthandler.enable()
    p=argparse.ArgumentParser();p.add_argument('--model',type=Path);p.add_argument('--no-download',action='store_true',help=argparse.SUPPRESS);p.add_argument('--port',type=int,default=None);p.add_argument('--no-monitor',action='store_true',help='disable PC audio monitoring for this run');p.add_argument('--safe-view',action='store_true',help='start with basic geometry and disable native X11 input shaping for diagnosis');p.add_argument('--glass-browser',action=argparse.BooleanOptionalAction,default=True,help='translucent browser surface (default: enabled; --no-glass-browser for opaque fallback)');p.add_argument('--free-window',action=argparse.BooleanOptionalAction,default=True,help='X11: desktop-sized transparent avatar (default: enabled; --no-free-window selects compact placement)');p.add_argument('--compact-window',action='store_true',help='use legacy compact avatar window');a=p.parse_args(argv)
    if not (ROOT/'dist/index.html').exists():p.error('run npm install && npm run build first')
    auto_cfg=read_config()
    config=read_gui_config(CONFIG);app=QApplication([]);app.setApplicationName('FusionVRM');app.setWindowIcon(QIcon(str(ROOT/'assets/fusionvrm.png')));app.setApplicationVersion((ROOT/'VERSION').read_text().strip());app.setQuitOnLastWindowClosed(False);c=Controller(auto_cfg);profile=migrate(config);initial=a.model or (model_path(profile['vrm']) if profile['vrm'] else None)
    config.setdefault('view',{}).update(profile['view'])
    # Reuse the saved local model; otherwise ask the user to choose one.
    # No character or motion files are downloaded, even on first launch.
    if a.model is not None and not valid_model(a.model):
        p.error('指定されたVRMファイルが存在しないか，不正な形式です．')
    if initial is None or not valid_model(initial):
        while True:
            name,_=QFileDialog.getOpenFileName(None,'使用するVRMモデルを選択',str(DATA_DIR/'characters'),'VRM (*.vrm)')
            if not name:
                return
            initial=Path(name)
            if valid_model(initial):break
            QMessageBox.warning(None,'FusionVRM','有効なVRMファイルを選択してください．')
    try: c.initial=import_model(initial)
    except (OSError,ValueError) as e:
        QMessageBox.warning(None,'VRMコピー失敗',str(e));return
    for entry in config['characters']:
        if entry is profile or not entry.get('vrm'):continue
        try: entry['vrm']=str(import_model(model_path(entry['vrm'])))
        except (OSError,ValueError): pass  # preserve unavailable old references
    
    profile['vrm']=str(c.initial)
    if not profile['name'] or profile['name']=='新しいキャラクター':profile['name']=c.initial.stem
    write_config(CONFIG,config)  # persist managed model references before starting
    if a.no_monitor:
        config["operation_mode"]="idle"
    w=Window(c,config,auto_cfg,safe_view=a.safe_view,glass_browser=a.glass_browser,free_window=a.free_window,desktop_stage=not a.compact_window);server=None;t=None
    if auto_cfg['mcp']['enabled'] or auto_cfg['websocket']['enabled']:
        server=uvicorn.Server(uvicorn.Config(create_app(c,auto_cfg['mcp']['enabled'],auto_cfg['websocket']['enabled']),host='127.0.0.1',port=a.port or auto_cfg['mcp']['port'],log_level='info'));t=threading.Thread(target=server.run,daemon=True);t.start()
    w.show()
    # Keep Python signal delivery active while Qt is in its native event loop.
    heartbeat=QTimer();heartbeat.timeout.connect(lambda:None);heartbeat.start(100)
    signal.signal(signal.SIGINT,lambda *_:w.quit_app());signal.signal(signal.SIGTERM,lambda *_:w.quit_app())
    def cleanup():
        w.quitting=True
        if w.motion_control:w.motion_control.stop(leave=True)
        if not w.save_view():w.save_view()  # retry a failed shutdown save
        if w.screen_layout:w.screen_layout.close()
        w.stage_pad_timer.stop();w.stage_gamepad.close()
        if w.realtime_chat_test:w.realtime_chat_test.chat.disconnect()
        if w.vision:w.vision.shutdown()
        if w.board:w.board.shutdown()
        w.music_player.stop()
        w.ctl.continuous_motion.close()
        w.ctl.pose_session.close()
        if not w.media.close():print('メディア処理が終了していないため一時ファイルを保持します',flush=True)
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
