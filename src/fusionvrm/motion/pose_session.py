"""One latest-frame mailbox; networking never blocks the Qt/render thread."""
import json, threading, time
from collections import OrderedDict
from fusionvrm.network.system_proxy import resolve_proxy
from fusionvrm.motion.pose_diagnostics import PoseDiagnostics, enabled as diagnostics_enabled

class PoseSession:
    def __init__(self, settings, key):
        self.endpoint=settings['endpoint']; self.key=key.strip();self.recognize=settings.get('pose_recognition',False)
        self.enabled=settings.get('pose_stream',True);self.fps=settings.get('pose_fps',20)
        self.lock=threading.Lock();self.stop=threading.Event();self.changed=threading.Event();self.frame=None;self.frame_at=0.;self.sid=None;self.ack_at=0.;self.caption=None;self.caption_at=0.;self.error=None
        self.thread=None;self.epoch=0;self.behavior_state=None;self.behavior_event=None;self.behavior_supported=False;self.behavior_info=None;self.behavior_acks=OrderedDict();self.behavior_version=1;self.behavior_state_seq=0;self.behavior_event_seq=0
        self.diagnostics=PoseDiagnostics() if diagnostics_enabled() else None
        if self.enabled and self.key:
            self.thread=threading.Thread(target=self.run,name='motion-pose-session',daemon=True);self.thread.start()
    def publish(self, frame):
        with self.lock:self.frame=frame;self.frame_at=time.monotonic()
        if self.diagnostics:self.diagnostics.receive(frame)
        self.changed.set()
    def reset(self):
        with self.lock:self.epoch+=1;self.frame=None;self.sid=None;self.caption=None;self.ack_at=0.;self.behavior_event=None;self.behavior_info=None;self.behavior_acks.clear()
        if self.diagnostics:self.diagnostics.reset_model()
        self.changed.set()
    def session_id(self, endpoint=None, key=None):
        if endpoint is not None and endpoint.rstrip('/')!=self.endpoint.rstrip('/'):return None
        if key is not None and key.strip()!=self.key:return None
        with self.lock:return self.sid if time.monotonic()-self.ack_at<.75 and time.monotonic()-self.frame_at<.75 else None
    def connected_id(self):
        """Connection identity is distinct from pose freshness."""
        with self.lock:return self.sid
    def latest_caption(self):
        with self.lock:return {**self.caption,"received_age_seconds":round(time.monotonic()-self.caption_at,2)} if self.caption and self.sid and time.monotonic()-self.caption_at<30 else None
    def set_behavior(self, state):
        with self.lock:
            if self.behavior_state and self.behavior_state.get('revision')!=state.get('revision'):self.behavior_info=None
            if state==self.behavior_state:return
            self.behavior_state_seq+=1;self.behavior_state=dict(state)
        self.changed.set()
    def latest_behavior(self):
        with self.lock:
            info=self.behavior_info
            if not self.sid or not info or not self.behavior_state or self.behavior_state.get('mode')=='off' or info.get('revision')!=self.behavior_state.get('revision'):return None
            return dict(info)
    def take_behavior(self):
        with self.lock:
            event=self.behavior_event;self.behavior_event=None;return event
    def ack_behavior(self,event,status,boundary=None):
        with self.lock:
            if event.get('session_id')!=self.sid:return
            if status=='started' and self.behavior_version<2:return
            self.behavior_event_seq+=1
            ack={'type':'behavior_ack','id':event['id'],'revision':event['revision'],'status':status,
                 'event_seq':self.behavior_event_seq,**(boundary or {})}
            self.behavior_acks[self.behavior_event_seq]=ack
        self.changed.set()
    def close(self):
        self.stop.set();self.changed.set()
        if self.thread:self.thread.join(timeout=2)
    def run(self):
        from websockets.sync.client import connect
        url='ws'+self.endpoint[4:].rsplit('/',1)[0]+'/poses/realtime'
        diag=self.diagnostics
        def send(ws,payload,phase):
            if diag:diag.network_phase(phase)
            ws.send(payload)
            if diag:diag.network_phase("connected")
        while not self.stop.is_set():
            if diag:diag.network_phase("waiting_frame")
            self.changed.wait(.25)
            with self.lock:available=self.frame is not None and time.monotonic()-self.frame_at<1;epoch=self.epoch
            if not available: self.changed.clear();continue
            reason="shutdown"
            try:
                if diag:diag.network_phase("connecting")
                proxy,_=resolve_proxy(url)
                if isinstance(proxy,str) and '://' not in proxy:proxy='http://'+proxy
                with connect(url,additional_headers={'Authorization':'Bearer '+self.key},proxy=proxy,open_timeout=4,close_timeout=1,max_size=12*1024*1024) as ws:
                    send(ws,json.dumps({'type':'start','version':1,'recognize':self.recognize,'behavior_version':2}), 'handshake_send')
                    if diag:diag.network_phase('handshake_receive')
                    ready=json.loads(ws.recv(timeout=5));sid=ready['session_id'];last=-1;last_state=None;sent_at=0.
                    if diag:diag.connected(sid);diag.network_phase('connected')
                    supported='behavior-v1' in ready.get('features',[]);version=2 if 'behavior-v2' in ready.get('features',[]) else 1;repeat_acks={};ack_sent={}
                    with self.lock:self.behavior_supported=supported;self.behavior_version=version
                    while not self.stop.is_set():
                        self.changed.wait(.05);self.changed.clear()
                        with self.lock:frame=self.frame;age=time.monotonic()-self.frame_at;changed_model=self.epoch!=epoch
                        if changed_model:
                            reason="model_reset";break
                        if age>2:
                            reason='renderer_frame_timeout'
                            print(f'Pose stream: renderer frame timeout ({age:.2f}s); reconnecting',flush=True)
                            break
                        if frame and frame['seq']!=last and age<.5:
                            started=time.monotonic() if diag else 0
                            send(ws,json.dumps(frame,separators=(',',':'),allow_nan=False),'pose_send');last=frame['seq']
                            if diag:diag.sent(last,time.monotonic()-started)
                        if self.recognize and supported:
                            with self.lock:
                                state=dict(self.behavior_state) if self.behavior_state else None
                                if state is not None and version>=2:state['state_seq']=self.behavior_state_seq
                                acks=list(self.behavior_acks.values())
                                if version<2:self.behavior_acks.clear()
                            heartbeat=state and (state!=last_state or time.monotonic()-sent_at>.4)
                            # v2 terminal events precede the new idle/revision snapshot.
                            # Keep them until the server confirms receipt; retransmission
                            # is idempotent and cannot make an old motion finish twice.
                            if version>=2:
                                for ack in acks:
                                    ident=ack['event_seq']
                                    if time.monotonic()-ack_sent.get(ident,-1e9)>=.4:
                                        send(ws,json.dumps(ack),'behavior_ack_send');ack_sent[ident]=time.monotonic()
                            if heartbeat:
                                send(ws,json.dumps(state),'state_send');last_state=state;sent_at=time.monotonic()
                            if version<2:
                                for ack in acks:
                                    send(ws,json.dumps(ack),'behavior_ack_send')
                                    if state and ack['revision']==state['revision']:repeat_acks[ack['id']]=(ack,2)
                                if heartbeat:
                                    for ident,(ack,left) in list(repeat_acks.items()):
                                        if ack['revision']!=state['revision'] or state['mode']=='off' or left<=0:repeat_acks.pop(ident,None);continue
                                        if ack in acks:continue
                                        send(ws,json.dumps(ack),'behavior_ack_send');repeat_acks[ident]=(ack,left-1)
                        # ACK/caption receive is nonblocking, independent of sampling.
                        while True:
                            try:event=json.loads(ws.recv(timeout=0))
                            except TimeoutError:break
                            if diag and event.get('type')=='pose_ready':diag.acknowledged(event.get('seq'))
                            with self.lock:
                                if event.get('type')=='pose_ready' and self.epoch==epoch and self.frame and self.frame['time']-event.get('time',-1)<.75:self.sid=sid;self.ack_at=time.monotonic()
                                elif event.get('type')=='behavior_ack_received':
                                    ident=event.get('event_seq');self.behavior_acks.pop(ident,None);ack_sent.pop(ident,None)
                                elif event.get('type')=='caption':self.caption=event;self.caption_at=time.monotonic()
                                elif event.get('type')=='behavior_motion':
                                    # A session has at most one outstanding Engine clip.
                                    # Never silently overwrite an unconsumed different clip.
                                    if self.behavior_event is not None and self.behavior_event.get('id')!=event.get('id'):
                                        self.behavior_event_seq+=1
                                        self.behavior_acks[self.behavior_event_seq]={'type':'behavior_ack','id':event['id'],'revision':event['revision'],'status':'rejected','event_seq':self.behavior_event_seq}
                                    elif self.behavior_event is None:self.behavior_event={**event,'session_id':sid,'received':time.monotonic()}
                                elif event.get('type') in ('behavior_status','behavior_error'):
                                    self.behavior_info=event
                                    if event.get('type')=='behavior_error':self.error=event.get('detail')
                                elif event.get('type')=='recognition_error':self.error=event.get('detail')
            except Exception as exc:
                reason=type(exc).__name__
                with self.lock:self.error=reason
            finally:
                if diag:diag.disconnected(reason);diag.network_phase("backoff")
                with self.lock:self.sid=None;self.caption=None;self.ack_at=0.;self.behavior_event=None;self.behavior_info=None;self.behavior_acks.clear();self.behavior_supported=False;self.behavior_version=1
            self.stop.wait(2)

class PoseConditioning:
    """One decision point for generated motions and capture starts."""
    def __init__(self, session, provider):self.session=session;self.provider=provider
    def fields(self, settings, key, explicit=None, enabled=True):
        if explicit is False:return {}
        if explicit is not None:return {'initialPose':explicit}
        if not enabled:return {}
        sid=self.session.session_id(settings['endpoint'],key)
        if sid:return {'session_id':sid}
        return {'initialPose':self.provider()['pose']}
