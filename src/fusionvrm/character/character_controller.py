"""Qt bridge and character command dispatcher shared by UI and MCP."""
import asyncio
import json
import threading
import time
import uuid
from concurrent.futures import Future

from PySide6.QtCore import QObject, Signal, Slot, Qt, QTimer
from fusionvrm.core.config_store import motion_config
from fusionvrm.motion.text_motion import TextMotion
from fusionvrm.motion.pose_session import PoseSession, PoseConditioning
from fusionvrm.motion.idle_return import IdleReturn
from fusionvrm.motion.continuous import ContinuousMotion

class Bridge(QObject):
    command = Signal(str)
    received = Signal(str)
    initialized = Signal()
    cancel_requested = Signal()
    text_requested = Signal()
    @Slot()
    def openTextInput(self):self.text_requested.emit()
    touch_requested = Signal(str)
    @Slot(str)
    def bodyTouch(self,region):self.touch_requested.emit(region)
    mic_requested = Signal()
    camera_requested = Signal()
    board_requested = Signal()
    @Slot()
    def openBoardMenu(self): self.board_requested.emit()
    folder_requested = Signal()
    tasks_requested = Signal()
    @Slot()
    def openGeneratedFolder(self):self.folder_requested.emit()
    @Slot()
    def openMediaTasks(self):self.tasks_requested.emit()
    @Slot()
    def toggleMic(self): self.mic_requested.emit()
    @Slot()
    def toggleCamera(self): self.camera_requested.emit()
    @Slot()
    def cancelResponse(self): self.cancel_requested.emit()
    stage_requested = Signal(str,str)
    @Slot(str,str)
    def stageAction(self,op,value): self.stage_requested.emit(op,value)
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
        self._playing_prompt=None
        self.motion_records={};self.director_active=False;self.engine_control_revision=None
        self.direct_control=False;self.direct_seq=0;self.engine_renderer_state=None;self.engine_pose_owned=False;self.engine_ui_busy=True;self.engine_ui_reasons=[];self.engine_ui_phase=""
        self.text_motion=TextMotion(connection=motion_config(auto_cfg),api_key=auto_cfg['motion_api']['api_key']); self.lock=threading.RLock(); self.pending={}; self.state={'ready':False,'model':None,'motion':None,'motion_id':None,'motion_loading':None,'expressions':[],'scale':1.0,'auto':True}; self.initial=None; self.view_window=None; self.local_lipsync=False; self.music_playback=False; self.audio_mode="monitor"; self.manual_until=0.; self.manual_seconds=8.; self.autonomous=None
        self.pending_deadlines={};self.pending_timer=QTimer(self);self.pending_timer.setInterval(5000);self.pending_timer.timeout.connect(self.expire_pending);self.pending_timer.start()
        self.idle_return=IdleReturn(self,auto_cfg)
        self.continuous_motion=ContinuousMotion(self,auto_cfg['motion_api'])
        self.pose_session=PoseSession({**motion_config(auto_cfg),'pose_stream':auto_cfg['motion_api'].get('enabled',False) and auto_cfg['motion_api'].get('pose_stream',True)},auto_cfg['motion_api']['api_key'])
        self.pose_conditioning=PoseConditioning(self.pose_session,self.get_body_pose)
        self.text_motion.pose_provider=self.get_body_pose
        self.text_motion.pose_conditioning=self.pose_conditioning
        self.text_motion.stream_submit=self.submit
        self.text_motion.priority_callback=self.invalidate_idle_return
        self.idle_timer=QTimer(self);self.idle_timer.setInterval(250);self.idle_timer.timeout.connect(self.idle_return.tick)
        self.diagnostic_history = None
        if self.pose_session.diagnostics:
            from fusionvrm.motion.webengine_diagnostics import WebEngineDiagnostics
            from fusionvrm.motion.diagnostic_history import DiagnosticHistory
            self.diagnostic_history=DiagnosticHistory()
            self.webengine_diagnostics=WebEngineDiagnostics()
            self.idle_timer.timeout.connect(self.log_pose_diagnostics)
        self.idle_timer.start()
        from fusionvrm.motion.simulation_pulse import SimulationPulse
        self.simulation_pulse=SimulationPulse()
        self.simulation_timer=QTimer(self)
        self.simulation_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.simulation_timer.setInterval(25)
        self.simulation_timer.timeout.connect(self.assist_simulation)
        if self.pose_session.thread:
            self.simulation_timer.start()
    def assist_simulation(self):
        if self.pose_session.thread and not self.pose_session.stop.is_set():
            self.simulation_pulse.poll(self.view_window,self.pose_session,self.snapshot().get('ready'))
    def log_pose_diagnostics(self):
        diag=self.pose_session.diagnostics
        if diag is None:return
        now=time.monotonic();rs=self.engine_renderer_state
        from PySide6.QtWidgets import QApplication
        web=self.webengine_diagnostics.poll(self.view_window,QApplication)
        from fusionvrm.motion.motion_gate import motion_gate
        gate=motion_gate(self,now)
        self.diagnostic_history.record(web, diag.received_count(), self.webengine_diagnostics.generation, ui_busy=self.engine_ui_busy, gate=gate)
        with self.pose_session.lock:
            behavior=dict(self.pose_session.behavior_state or {})
            info=dict(self.pose_session.behavior_info or {})
            valid_ack_age=now-self.pose_session.ack_at if self.pose_session.ack_at else None
        diag.log(dict(**web,mode=behavior.get('mode'),revision=behavior.get('revision'),busy=behavior.get('busy'),
                      busy_reason=behavior.get('busy_reason'),engine_stage=info.get('stage'),
                      ui_reasons=getattr(self,'engine_ui_reasons',[]),ui_phase=getattr(self,'engine_ui_phase',''),
                      simulation_assist=self.simulation_pulse.snapshot(),
                      draw_mode=getattr(self,"draw_mode","raf"),motion_gate=gate,
                      client_phase=self.idle_return.phase,last_terminal=self.idle_return.last_terminal,
                      manual_remaining=round(max(0,self.manual_until-now),2),
                      manual_origin=getattr(self,'manual_origin',None),
                      renderer_state_age=round(now-rs[0],3) if rs else None,
                      valid_ack_age=round(valid_ack_age,3) if valid_ack_age is not None else None))
    def set_direct_control(self, enabled):
        with self.lock:
            self.direct_control=bool(enabled);self.direct_seq+=1
    def new_direct_token(self):
        with self.lock:
            self.direct_seq+=1;return self.direct_seq
    def invalidate_direct_token(self):
        with self.lock:self.direct_seq+=1
    def direct_valid(self, token):
        with self.lock:return self.direct_control and token==self.direct_seq

    def get_body_pose(self):
        # Worker thread only: the QWebChannel result arrives on the GUI thread.
        f=self.submit('get_body_pose')
        try:result=f.result(timeout=8)
        except TimeoutError:f.cancel();raise RuntimeError('姿勢取得タイムアウト')
        if not result.get('ok') or not isinstance(result.get('pose'),dict):raise RuntimeError(result.get('error','現在の姿勢を取得できません'))
        return result
    def invalidate_idle_return(self):
        revision=self.idle_return.invalidate(renderer_command=True)
        self.dispatch.emit({'op':'invalidate_idle_return','control_revision':revision})
    def expire_pending(self):
        now=time.monotonic()
        with self.lock:
            for ident,deadline in list(self.pending_deadlines.items()):
                if deadline<=now:
                    self.pending_deadlines.pop(ident,None);item=self.pending.pop(ident,None)
                    if self.state.get('motion_loading')==ident:self.state['motion_loading']=None
                    if item and not item[0].done():item[0].cancel()
                    if hasattr(self,'motion_records') and self.state.get('motion_id')!=ident and item and item[1]=='motion':
                        # Invalidate an expired renderer load before it may start.
                        self.invalidate_idle_return()
                        self.dispatch.emit({'op':'cancel_motion_load','motion_id':ident})
    def set_local_lipsync(self, enabled):
        with self.lock:
            self.local_lipsync=enabled
            self.dispatch.emit({"op":"mouth","value":0})
    def set_music_playback(self,enabled):
        with self.lock:
            self.music_playback=bool(enabled)
            if not self.local_lipsync:self.dispatch.emit({"op":"mouth","value":0})
    def local_mouth(self, value):
        with self.lock:
            if self.local_lipsync:self.dispatch.emit({"op":"mouth","value":value})
    def remote_mouth(self, value):
        with self.lock:
            if not self.local_lipsync and not getattr(self,"music_playback",False) and self.audio_mode=="websocket":self.dispatch.emit({"op":"mouth","value":value})
    def monitor_mouth(self,value):
        with self.lock:
            if not self.local_lipsync and not getattr(self,"music_playback",False) and self.audio_mode=="monitor" and self.state["ready"]:self.dispatch.emit({"op":"mouth","value":value})
    def set_audio_mode(self,mode):
        with self.lock:
            self.audio_mode=mode
            if not self.local_lipsync and not getattr(self,"music_playback",False):self.dispatch.emit({"op":"mouth","value":0})
    def playing_prompt(self, motion_id):
        # Keep spoken motion metadata out of public snapshots and renderer commands.
        with self.lock:
            if motion_id and self.state.get('motion_id') == motion_id:
                return self._playing_prompt
            return None

    def snapshot(self):
        with self.lock: return dict(self.state)
    def ready(self):
        with self.lock:
            self.state['ready']=True
            self._last_mouth_value=None
        if self.view_window: self.view_window.send_view();self.view_window.send_idle();self.view_window.send_realtime_status();self.view_window.send_receive_progress()
        if self.view_window and getattr(self.view_window,'ai_director',None):self.view_window.ai_director.sync_renderer()
        if self.initial: self.submit('load',url=self.initial.as_uri(),model=self.initial.name)
        if getattr(self,'pose_session',None) and self.pose_session.thread:self.dispatch.emit({'op':'pose_wire_config','fps':self.pose_session.fps,'diagnostics':self.pose_session.diagnostics is not None})
    def submit(self,op,**kwargs):
        command_id=kwargs.pop('command_id',None)
        transition=kwargs.pop('director_transition',False)
        if getattr(self,'director_active',False) and (kwargs.get('autonomous') or 'user_motion_token' in kwargs):
            f=Future();f.set_result({'ok':False,'error':'Director owns body motion'});return f
        if 'direct_motion_token' in kwargs and not self.direct_valid(kwargs['direct_motion_token']):
            f=Future();f.set_result({'ok':False,'error':'Studio control superseded'});return f
        jobs=getattr(self,'async_jobs',None)
        internal='continuous_motion_token' in kwargs or 'continuous_stop_token' in kwargs
        continuous=getattr(self,'continuous_motion',None)
        if continuous and not internal and not kwargs.get('autonomous') and 'async_motion_job' not in kwargs and 'idle_return_token' not in kwargs and op in ('load','motion','stop','reset_body_pose','reset_world_position','walk_home'):
            continuous.cancel()
        if not internal and jobs is not None and op in ('load','motion','stop','reset_body_pose','reset_world_position') and not kwargs.get('autonomous') and 'async_motion_job' not in kwargs and 'idle_return_token' not in kwargs:
            jobs.cancel_group('body_motion')
        if not transition and not internal and op in ('load','motion','stop','reset_world_position','reset_body_pose','walk_home') and 'idle_return_token' not in kwargs:
            self.invalidate_idle_return()
        if not transition and not internal and op in ('motion','stop','reset_world_position','reset_body_pose') and not kwargs.get('autonomous') and 'user_motion_token' not in kwargs and 'idle_return_token' not in kwargs:
            if self.autonomous:self.autonomous.user_motion.cancel()
            self.manual_until=time.monotonic()+self.manual_seconds
            self.manual_origin=op
            self.dispatch.emit({'op':'emotion_clear'})
        f=Future(); ident=command_id or uuid.uuid4().hex
        metadata = kwargs
        if op == 'motion' and 'motion_prompt' in kwargs:
            metadata = kwargs.copy()
            kwargs.pop('motion_prompt')
        with self.lock: self.pending[ident]=(f,op,metadata);self.pending_deadlines[ident]=time.monotonic()+65
        self.dispatch.emit(dict(op=op,id=ident,**kwargs)); return f
    @Slot(object)
    def send(self,c):
        ident=c.get('id')
        if ident:
            with self.lock:
                item=self.pending.get(ident)
                if item is None or item[0].cancelled():return
        if (('direct_motion_token' in c and not self.direct_valid(c['direct_motion_token'])) or
                (getattr(self,'direct_control',False) and (c.get('autonomous') or any(k in c for k in ('user_motion_token','idle_return_token','async_motion_job','continuous_motion_token'))))):
            if ident:self.report(json.dumps(dict(event='result',id=ident,ok=False,error='Studio control superseded')))
            return
        a=self.autonomous
        if getattr(self,'director_active',False) and (c.get('autonomous') or 'user_motion_token' in c):
            if ident:self.report(json.dumps(dict(event='result',id=ident,ok=False,error='Director owns body motion')))
            return
        continuous=getattr(self,'continuous_motion',None)
        if ('continuous_motion_token' in c and (not continuous or not continuous.valid(c['continuous_motion_token']))) or ('continuous_stop_token' in c and (not continuous or not continuous.valid_stop(c['continuous_stop_token']))):
            self.report(json.dumps(dict(event='result',id=ident,ok=False,error='continuous motion superseded')));return
        if continuous and continuous.running() and (c.get('autonomous') and c.get('op')=='motion' or 'idle_return_token' in c or 'async_motion_job' in c):
            self.report(json.dumps(dict(event='result',id=ident,ok=False,error='continuous motion priority')));return
        if 'async_motion_job' in c:
            jobs=getattr(self,'async_jobs',None)
            if jobs is None or not jobs.is_current(c['async_motion_job'],'body_motion'):
                if ident:self.report(json.dumps(dict(event='result',id=ident,ok=False,error='motion job superseded')))
                return
        if "idle_return_token" in c and not self.idle_return.valid(c["idle_return_token"]):
            self.report(json.dumps(dict(event="result",id=c["id"],ok=False,error="idle return superseded")));return
        if ("user_motion_token" in c and (not a or not a.user_motion.valid(c["user_motion_token"]))) or (c.get("autonomous") and c.get("op")=="motion" and a and a.motion_blocked()):
            if c.get("id"):self.report(json.dumps(dict(event="result",id=c["id"],ok=False,error="user motion priority")))
            return
        if c.get('autonomous') and (self.autonomous is None or not self.autonomous.enabled or (self.local_lipsync and not self.autonomous.realtime) or time.monotonic()<self.manual_until):
            if c.get('id'):self.report(json.dumps({'event':'result','id':c['id'],'ok':False,'error':'manual control priority'}))
            return
        if c.get('autonomous') and 'auto_epoch' in c:
            valid=self.autonomous.valid(c['auto_epoch'],c['auto_stamp'])
            state=self.snapshot() if valid and c.get('op')=='motion' else {}
            if not valid or state.get('motion') or state.get('motion_loading'):
                self.report(json.dumps({'event':'result','id':c['id'],'ok':False,'error':'stale or busy'}));return
        if not self.snapshot()['ready']:
            self.report(json.dumps({'event':'result','id':c.get('id'),'ok':False,'error':'renderer not ready'})); return
        if c.get('op') in ('board_get_state','board_get_text','board_get_html','board_list','board_set_opacity','board_show_url','board_show_html','board_show','board_hide','board_show_media'):
            op=c['op'];ident=c.get('id')
            from fusionvrm.board.ids import BOARD_IDS,board_id
            def complete(result):
                if not isinstance(result,dict):result={'ok':False,'error':'board request timeout or browser stopped'}
                self.report(json.dumps({**({'board_id':number} if op!='board_list' else {}),**result,'event':'result','id':ident},ensure_ascii=True))
            number=1
            try:
                number=board_id(c.get('board_id',1))
                board=self.view_window.board if self.view_window else None
                if op in ('board_show_url','board_show_html','board_show','board_set_opacity','board_show_media'):
                    board=self.view_window.ensure_board()
                if board is None:
                    if op=='board_list':complete({'ok':True,'boards':[dict(board_id=n,exists=False,visible=False,desired_visible=False,status='未表示',source_kind='empty') for n in BOARD_IDS]})
                    else:complete({'ok':op in ('board_get_state','board_hide'),'exists':False,'visible':False,'status':'未表示'})
                    return
                ipc={'board_show_url':'navigate','board_show_html':'html','board_show':'show','board_hide':'hide','board_show_media':'media'}.get(op,op)
                args={k:c[k] for k in ('offset','limit','html','url','opacity') if k in c}
                if op=='board_show_media':
                    if c['media_id'] in ('current_board','latest_image'):raise ValueError('use an explicit media ID')
                    media_id,ref=self.view_window.media.resolve(c['media_id'])
                    args.update(path=str(ref['path']),kind=ref['kind'],media_id=media_id,name=ref['name'])
                board.report(ipc,complete,board_id=number,**args)
            except Exception as e:complete({'ok':False,'error':str(e)})
            return
        if c.get('op')=='motion':
            if 'continuous_motion_token' in c and not continuous.mark_dispatched(c['continuous_motion_token'],c['name']):
                self.report(json.dumps(dict(event='result',id=ident,ok=False,error='continuous motion superseded')));return
            with self.lock:
                self.state['motion_loading']=ident
                item=self.pending.get(ident)
                if item:self.motion_records[ident]=item[2]
            if a:a.log(f"[MOTION] {ident} loading {c.get('name','')}")
        # Suppress redundant silence, but never suppress nonzero samples: the
        # renderer has an audio timeout and needs repeated nonzero values.
        if c.get('op')=='mouth' and not ident:
            value=c.get('value')
            if value==0 and getattr(self,'_last_mouth_value',None)==0:return
            self._last_mouth_value=value
        self.bridge.command.emit(json.dumps(c))
    @Slot(str)
    def report(self,raw):
        d=json.loads(raw); event=d.get('event')
        if event=='pose_diagnostics':
            diag=getattr(self.pose_session,'diagnostics',None)
            if diag:diag.renderer_report(d)
            return
        if event=='pose_wire':
            if getattr(self,'pose_session',None):self.pose_session.publish(d['frame'])
            self.engine_renderer_state=(time.monotonic(),d.get('eligible',False),d.get('revision'))
            self.engine_pose_owned=d.get('engine_owned') is True
            self.engine_control_revision=d.get('control_revision')
            if hasattr(self,'motion_records'):
                for terminal in d.get('motion_terminals',[]):
                    if terminal.get('motion_id') in self.motion_records:self.report(json.dumps({'event':'motion_done',**terminal}))
                start=d.get('last_motion_start')
                if isinstance(start,dict) and start.get('motion_id')==d.get('motion_id') and start.get('motion_id')!=self.snapshot().get('motion_id'):
                    self.report(json.dumps({'event':'motion_started',**start}))
            # Recover an exact completion if the standalone WebChannel event
            # was missed. Never infer completion of another/newer motion.
            if 'motion_id' in d:self.engine_renderer_motion=(time.monotonic(),d['motion_id'])
            done=d.get('last_motion_done')
            if isinstance(done,dict) and done.get('motion_id') and (done['motion_id']==self.snapshot().get('motion_id') or done['motion_id'] in getattr(self,'motion_records',{})):
                self.report(json.dumps({'event':'motion_done',**done}))
            return
        if event=='performance':
            print('[PERF] '+json.dumps({k:v for k,v in d.items() if k!='event'},ensure_ascii=True),flush=True)
            return
        with self.lock:
            if event=='loaded':
                if getattr(self,'pose_session',None):self.pose_session.reset()
                self.engine_renderer_state=None;self.engine_pose_owned=False
                if hasattr(self,'motion_records'):
                    # Model replacement is an explicit terminal boundary.
                    self.idle_return.finish('stopped')
                    self.motion_records.clear()
                if getattr(self,'idle_return',None):self.idle_return.model_changed() if hasattr(self,'motion_records') else self.idle_return.invalidate()
                self._playing_prompt=None
                self.state['expressions']=d.get('expressions',[]); self.state['motion']=None;self.state['motion_id']=None;self.state['motion_loading']=None
                if self.view_window:self.view_window.model_framing(d.get('frame_aspects',{}))
            elif event=='motion_started':
                ident=d.get('motion_id');item=self.pending.get(ident)
                records=getattr(self,'motion_records',{})
                k=records.get(ident) if hasattr(self,'motion_records') else (item[2] if item and item[1]=='motion' else None)
                if k and ident!=self.state.get('motion_id'):
                    self._playing_prompt=k.get('motion_prompt')
                    self.state['motion']=k['name'];self.state['motion_id']=ident;self.motion_user_token=k.get('user_motion_token');self.motion_is_idle_return='idle_return_token' in k;self.motion_continuous_token=k.get('continuous_motion_token')
                    if hasattr(self,'motion_records') and self.state.get('motion_loading')==ident:self.state['motion_loading']=None
                    if self.motion_is_idle_return and hasattr(self,'motion_records'):
                        self.idle_return.motion_started(ident,{key:d[key] for key in ('pose_seq','pose_time') if key in d})
                    if self.autonomous:self.autonomous.log(f"[MOTION] {ident} started {k['name']}")
            elif event=='motion_done':
                ident=d.get('motion_id');records=getattr(self,'motion_records',{})
                k=records.pop(ident,None)
                is_current=bool(ident and ident==self.state.get('motion_id'))
                if is_current or k:
                    if is_current:
                        self._playing_prompt=None;name=self.state['motion'];self.state['motion']=None;self.state['motion_id']=None
                    else:name=k['name']
                    if self.state.get('motion_loading')==ident:self.state['motion_loading']=None
                    continuous=getattr(self,'continuous_motion',None)
                    token=k.get('continuous_motion_token') if k else getattr(self,'motion_continuous_token',None)
                    if token is not None and continuous:continuous.motion_done(token,name,d.get('reason','finished'))
                    if (('idle_return_token' in k) if k else (is_current and getattr(self,'motion_is_idle_return',False))) and getattr(self,'idle_return',None):
                        if hasattr(self,'motion_records'):
                            self.idle_return.motion_done(d.get('reason','finished'),ident,{key:d[key] for key in ('pose_seq','pose_time') if key in d})
                        else:self.idle_return.motion_done(d.get('reason','finished'))
                    if self.autonomous:
                        self.autonomous.log(f"[MOTION] {ident} {d.get('reason','finished')} {name}")
                        token=k.get('user_motion_token') if k else getattr(self,'motion_user_token',None)
                        if token is not None:self.autonomous.user_motion.motion_done(name,token)
            elif event=='result':
                self.pending_deadlines.pop(d.get('id'),None);item=self.pending.pop(d.get('id'),None)
                if self.state.get('motion_loading')==d.get('id'):self.state['motion_loading']=None
                if not d.get('ok') and hasattr(self,'motion_records'):self.motion_records.pop(d.get('id'),None)
                if not item:return
                f,op,k=item
                if d.get('ok'):
                    if op=='load': self.state['model']=k['model']
                    elif op=='scale': self.state['scale']=k['value']
                    elif op=='auto': self.state['auto']=k['value']
                if not f.done():
                    from concurrent.futures import InvalidStateError
                    try:f.set_result(d)
                    except InvalidStateError:pass
    async def call(self,op,**kwargs):
        if getattr(self,'direct_control',False) and op in ('motion','stop','load','reset_body_pose','reset_world_position','expression','reset_expression','gaze','auto','walk_home'):
            return {'ok':False,'error':'Studio user control'}
        f=self.submit(op,**kwargs)
        try:return await asyncio.wait_for(asyncio.wrap_future(f),60)
        finally:
            with self.lock:
                for k,v in list(self.pending.items()):
                    if v[0] is f:self.pending.pop(k,None);self.pending_deadlines.pop(k,None)
