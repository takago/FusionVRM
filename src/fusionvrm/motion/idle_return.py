"""Engine behavior playback adapter. No posture classification or generation."""
import base64
import math
import time
import threading
from pathlib import Path
from fusionvrm.core.paths import temporary_motion_dir

BONES = ('hips spine chest upperChest neck head leftShoulder leftUpperArm leftLowerArm leftHand rightShoulder rightUpperArm rightLowerArm rightHand leftUpperLeg leftLowerLeg leftFoot rightUpperLeg rightLowerLeg rightFoot').split()
def standing_target():
    rotations={name:[0,0,0,1] for name in BONES}
    for side,sign in (('left',-1),('right',1)):
        rotations[side+'UpperArm']=[0,0,sign*math.sin(math.radians(40)),math.cos(math.radians(40))]
    return {'rotations':rotations,'hipsOffset':[0,0,0]}

class IdleReturn:
    """Legacy controller hook names retained while the server owns behavior."""
    def __init__(self, ctl, cfg, clock=time.monotonic):
        self.ctl=ctl;self.cfg=cfg['motion_api'];self.clock=clock
        self.seq=0;self.active=None;self.future=None;self.temp=None;self.hold_until=0.;self.lock=threading.RLock();self.renderer_revision=None;self.orphan_since=None;self.recover_after=0.;self.accepted_at=None

    def enabled(self):
        return self.cfg.get('enabled') and self.cfg.get('pose_stream',True) and self.cfg.get('pose_recognition',False)

    def mode(self):
        return self.cfg.get('behavior_mode','off') if self.enabled() else 'off'

    def invalidate(self):
        with self.lock:self.seq+=1;self.hold_until=self.clock()+2
        if getattr(getattr(self.ctl,"pose_session",None),"diagnostics",None):
            import sys
            caller=sys._getframe(1)
            self.hold_origin=caller.f_code.co_name
            if caller.f_code.co_name=="invalidate_idle_return" and caller.f_back:
                self.hold_origin+="/"+caller.f_back.f_code.co_name

    def arm(self):
        pass  # Engine observes idle state; no client recovery timer.

    def unavailable_reason(self):
        c=self.ctl;s=c.snapshot();a=c.autonomous;tm=c.text_motion
        rs=c.engine_renderer_state
        if self.mode()=='off' or not s.get('ready') or not s.get('model'):return 'inactive'
        if s.get('motion_loading'):return 'motion_loading'
        if s.get('motion'):return 'motion_playback'
        if c.direct_control:return 'direct_control'
        if c.local_lipsync and not (a and a.realtime):return 'speech_playback'
        if (a and (a.closed or a.motion_blocked() or a.motion_busy)) or c.continuous_motion.running() or tm.priority_pending() or tm.busy.locked():return 'other_motion'
        if self.clock()<max(c.manual_until,self.hold_until):return 'manual_hold'
        if c.engine_ui_busy:return 'ui_busy'
        if not rs or type(rs[2]) is not int or self.clock()-rs[0]>.75:return 'renderer_unavailable'
        if not rs[1]:return 'other_motion'
        return ''

    def available(self):
        return not self.unavailable_reason()

    def stalled_playback(self):
        """Detect an Engine waiting for an absent clip, not a normal LLM wait."""
        now=self.clock()
        info=self.ctl.pose_session.latest_behavior()
        stalled=(self.mode()=='autonomous' and self.ctl.pose_session.session_id()
                 and not self.active and self.future is None and self.available()
                 and isinstance(info,dict) and info.get('stage') in ('playback','prefetched')
                 and info.get('revision')==self.seq)
        if not stalled:
            self.orphan_since=None;return False
        if self.orphan_since is None:self.orphan_since=now
        if now-self.orphan_since<5 or now<self.recover_after:return False
        self.orphan_since=None;self.recover_after=now+20
        return True

    def valid(self, token):
        return token==self.seq and self.available() and self.active is not None and self.ctl.pose_session.session_id()==self.active['session_id'] and self.ctl.engine_renderer_state[2]==self.active.get('renderer_revision')

    def update_settings(self, values):
        with self.lock:
            if any(self.cfg.get(k)!=v for k,v in values.items()):
                self.cfg.update(values);self.ctl.invalidate_idle_return()

    def finish(self, status):
        if self.active:self.ctl.pose_session.ack_behavior(self.active,status)
        self.active=None;self.accepted_at=None

    def motion_done(self, reason):
        self.finish('finished' if reason=='finished' else 'stopped')

    def tick(self):
        session=self.ctl.pose_session
        rs=self.ctl.engine_renderer_state
        if rs and self.renderer_revision!=rs[2]:
            if self.renderer_revision is not None:self.invalidate()
            self.renderer_revision=rs[2]
        if self.future and self.future.done():
            try:
                if not self.future.result().get('ok'):self.finish('rejected')
                elif self.active:self.accepted_at=self.clock()
            except Exception:self.finish('rejected')
            self.future=None
            if self.temp:self.temp.cleanup();self.temp=None
        if self.active and (self.active['revision']!=self.seq or session.session_id()!=self.active['session_id']):self.finish('stopped')
        reason=self.unavailable_reason();available=not reason
        # A load succeeded but neither the start nor completion reached Python.
        # A fresh eligible renderer plus no tracked motion means no clip plays.
        reported=getattr(self.ctl,'engine_renderer_motion',None)
        if (self.active and self.future is None and available and self.accepted_at is not None
                and reported and reported[0]>=self.accepted_at+1 and reported[1] is None):
            self.finish('stopped')
        session.set_behavior({'type':'behavior_state','mode':self.mode(),'policy':self.cfg.get('behavior_policy',''),'revision':self.seq,'playing_id':self.active['id'] if self.active and self.active.get('revision')==self.seq else None,'busy':not available or self.active is not None or self.future is not None,'busy_reason':('engine_loading' if self.future is not None else 'engine_playback' if self.active else reason)})
        event=session.take_behavior()
        if not event:return
        if not available or self.active or self.future is not None or event.get('revision')!=self.seq or session.session_id()!=event.get('session_id') or self.clock()-event['received']>2:
            session.ack_behavior(event,'rejected');return
        try:
            data=base64.b64decode(event['vrma'],validate=True)
            if not data.startswith(b'glTF') or len(data)>8*1024**2:raise ValueError('Invalid VRMA')
            self.temp=temporary_motion_dir(prefix='fusionvrm-engine-');p=Path(self.temp.name)/'behavior.vrma';p.write_bytes(data)
            self.active={**event,'renderer_revision':rs[2]}
            self.future=self.ctl.submit('motion',idle_return_token=self.seq,return_revision=rs[2],url=p.as_uri(),name='Engine behavior',motion_prompt=event['prompt'],loop=False,fade=.6,speed=1.)
        except Exception:
            self.active=event;self.finish('rejected')
            if self.temp:self.temp.cleanup();self.temp=None
