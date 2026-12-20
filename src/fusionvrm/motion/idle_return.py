"""Client-side Engine motion coordinator; renderer events are authoritative.

The historical IdleReturn name is retained for callers, not for recovery logic.
All lifecycle transitions run on the Qt thread. No inferred successful playback.
"""
import base64
import math
import threading
import time
import uuid
from pathlib import Path
from fusionvrm.core.paths import temporary_motion_dir


# Canonical ARDY joint order, also used by explicit VRMA endpoint tests.
BONES = ('hips spine chest upperChest neck head leftShoulder leftUpperArm leftLowerArm leftHand rightShoulder rightUpperArm rightLowerArm rightHand leftUpperLeg leftLowerLeg leftFoot rightUpperLeg rightLowerLeg rightFoot').split()

def standing_target():
    """Explicit target-pose utility only; not an automatic correction."""
    rotations={name:[0,0,0,1] for name in BONES}
    for side,sign in (('left',-1),('right',1)):
        rotations[side+'UpperArm']=[0,0,sign*math.sin(math.radians(40)),math.cos(math.radians(40))]
    return {'rotations':rotations,'hipsOffset':[0,0,0]}


class MotionCoordinator:
    def __init__(self, ctl, cfg, clock=time.monotonic):
        self.ctl=ctl; self.cfg=cfg['motion_api']; self.clock=clock
        self.seq=0; self.active=None; self.future=None; self.temp=None
        self.lock=threading.RLock(); self.renderer_revision=None
        self.renderer_control_revision=None; self.expected_control_revision=None
        self.phase='idle'; self.last_terminal=None

    def enabled(self):
        return self.cfg.get('enabled') and self.cfg.get('pose_stream',True) and self.cfg.get('pose_recognition',False)

    def mode(self):
        return self.cfg.get('behavior_mode','off') if self.enabled() else 'off'

    def invalidate(self, renderer_command=False):
        with self.lock:
            self.seq+=1
            if renderer_command:self.expected_control_revision=self.seq
            return self.seq

    def observe_renderer(self, revision, control_revision):
        # The renderer echoes Python invalidation; do not increment twice.
        if self.renderer_revision is not None and revision!=self.renderer_revision:
            if control_revision==self.renderer_control_revision:
                self.invalidate()
        self.renderer_revision=revision
        self.renderer_control_revision=control_revision
        if self.expected_control_revision is not None and type(control_revision) is int and control_revision>=self.expected_control_revision:
            self.expected_control_revision=None

    def model_changed(self):
        self.renderer_revision=None;self.renderer_control_revision=None;self.expected_control_revision=None
        self.invalidate()

    def unavailable_reason(self, state=None):
        c=self.ctl;s=c.snapshot() if state is None else state;a=c.autonomous;tm=c.text_motion;rs=c.engine_renderer_state
        if self.mode()=='off' or not s.get('ready') or not s.get('model'):return 'inactive'
        if c.direct_control:return 'direct_control'
        if s.get('motion_loading'):return 'motion_loading'
        if s.get('motion'):return 'motion_playback'
        if c.local_lipsync and not (a and a.realtime) and not getattr(c,'director_active',False):return 'speech_playback'
        if c.continuous_motion.running():return 'other_motion'
        if not getattr(c,'director_active',False) and ((a and (a.motion_blocked() or a.motion_busy)) or tm.priority_pending()):return 'other_motion'
        if self.clock()<c.manual_until:return 'manual_hold'
        if c.engine_ui_busy:return 'ui_busy'
        if self.expected_control_revision is not None:return 'renderer_revision_pending'
        if not rs or type(rs[2]) is not int or self.clock()-rs[0]>.75:return 'renderer_unavailable'
        if not rs[1]:return 'other_motion'
        return ''

    def available(self):
        return not self.unavailable_reason()

    def valid(self, token):
        return (token==self.seq and self.active is not None and self.phase=='loading'
                and self.available() and self.ctl.pose_session.session_id()==self.active['session_id']
                and self.ctl.engine_renderer_state[2]==self.active.get('renderer_revision'))

    def update_settings(self, values):
        with self.lock:
            if any(self.cfg.get(k)!=v for k,v in values.items()):
                self.cfg.update(values);self.ctl.invalidate_idle_return()

    def motion_started(self, renderer_id, boundary=None):
        if not self.active or renderer_id!=self.active.get('renderer_id') or self.phase!='loading':return False
        self.phase='playing'
        self.ctl.pose_session.ack_behavior(self.active,'started',boundary)
        return True

    def finish(self, status, boundary=None):
        if not self.active:return False
        active=self.active;self.active=None;self.phase='idle'
        self.last_terminal={'id':active['id'],'status':status,'revision':active['revision'],'session_id':active['session_id'],**(boundary or {})}
        if boundary is None:self.ctl.pose_session.ack_behavior(active,status)
        else:self.ctl.pose_session.ack_behavior(active,status,boundary)
        return True

    def motion_done(self, reason, renderer_id=None, boundary=None):
        if renderer_id is not None and (not self.active or renderer_id!=self.active.get('renderer_id')):return False
        return self.finish('finished' if reason=='finished' else 'stopped',boundary)

    def busy_reason(self, state=None):
        # The wire state and diagnostics share the same ownership priority.
        if self.phase=='loading' or self.future is not None:return 'engine_loading'
        if self.phase=='playing':return 'engine_playback'
        return self.unavailable_reason(state)

    def state_message(self):
        reason=self.busy_reason()
        return {'type':'behavior_state','mode':self.mode(),'policy':self.cfg.get('behavior_policy',''),
                'revision':self.seq,'playing_id':self.active['id'] if self.active and self.phase=='playing' and self.active['revision']==self.seq else None,
                'loading_id':self.active['id'] if self.active and self.phase=='loading' and self.active['revision']==self.seq else None,
                'busy':bool(reason),'busy_reason':reason,'client_phase':self.phase,
                'last_terminal':self.last_terminal}

    def tick(self):
        session=self.ctl.pose_session;rs=self.ctl.engine_renderer_state
        # Compatibility for renderer integrations that have not sent an echo.
        if rs and (self.renderer_revision!=rs[2] or self.renderer_control_revision!=getattr(self.ctl,'engine_control_revision',None)):
            self.observe_renderer(rs[2],getattr(self.ctl,'engine_control_revision',None))
        if self.future is not None and self.future.done():
            try:
                result=self.future.result()
                if not result.get('ok') and self.phase=='loading':self.finish('rejected')
                elif self.active and self.phase=='loading':
                    # Successful renderer result is emitted only after actual start.
                    self.motion_started(self.active['renderer_id'],result.get('motion_boundary'))
            except Exception:
                if self.phase=='loading':self.finish('rejected')
            self.future=None
            if self.temp:self.temp.cleanup();self.temp=None
        # A policy or connection change invalidates planning, not actual playback.
        # Retain the execution record until the renderer reports a terminal event.
        state=self.state_message();session.set_behavior(state)
        event=session.take_behavior()
        if not event:return
        if state['busy'] or self.active or event.get('revision')!=self.seq or session.session_id()!=event.get('session_id') or self.clock()-event['received']>2:
            session.ack_behavior(event,'rejected');return
        try:
            data=base64.b64decode(event['vrma'],validate=True)
            if not data.startswith(b'glTF') or len(data)>8*1024**2:raise ValueError('Invalid VRMA')
            self.temp=temporary_motion_dir(prefix='fusionvrm-engine-');p=Path(self.temp.name)/'behavior.vrma';p.write_bytes(data)
            ident=uuid.uuid4().hex
            self.active={**event,'renderer_revision':rs[2],'renderer_id':ident};self.phase='loading'
            self.future=self.ctl.submit('motion',command_id=ident,idle_return_token=self.seq,return_revision=rs[2],url=p.as_uri(),name='Engine behavior',motion_prompt=event['prompt'],loop=False,fade=.6,speed=1.)
        except Exception:
            if not self.active:self.active=event
            self.finish('rejected')
            if self.temp:self.temp.cleanup();self.temp=None
        session.set_behavior(self.state_message())


IdleReturn = MotionCoordinator
