"""One-shot, low-priority ARDY return after a completed VRMA.
The renderer also checks a revision and actual walk/pose state before playback.
"""
import threading
import math
import time
from pathlib import Path
from fusionvrm.core.paths import temporary_motion_dir

PROMPT = 'From the current body posture, naturally get up if lying or sitting, using hands and knees as needed, then stand upright with arms relaxed at the sides. Remain in place.'

# The same canonical standing target as the successful B/C standalone tests.
BONES = ('hips spine chest upperChest neck head leftShoulder leftUpperArm leftLowerArm leftHand rightShoulder rightUpperArm rightLowerArm rightHand leftUpperLeg leftLowerLeg leftFoot rightUpperLeg rightLowerLeg rightFoot').split()
def standing_target():
    rotations={name:[0,0,0,1] for name in BONES}
    for side,sign in (('left',-1),('right',1)):
        rotations[side+'UpperArm']=[0,0,sign*math.sin(math.radians(40)),math.cos(math.radians(40))]
    return {'rotations':rotations,'hipsOffset':[0,0,0]}

class IdleReturn:
    def __init__(self, ctl, cfg, clock=time.monotonic):
        self.ctl=ctl;self.cfg=cfg['text_to_vrma'];self.clock=clock
        self.lock=threading.RLock();self.seq=0;self.due=None;self.running=False

    def enabled(self):
        return self.cfg.get('enabled') and self.cfg.get('engine')=='ardy' and self.cfg.get('pose_conditioning',True) and self.cfg.get('idle_return',True)

    def invalidate(self):
        with self.lock:self.seq+=1;self.due=None

    def arm(self):
        with self.lock:
            self.seq+=1
            self.due=self.clock()+float(self.cfg.get('idle_return_delay',10)) if self.enabled() else None

    def available(self, *, check_busy=True):
        s=self.ctl.snapshot();a=self.ctl.autonomous;tm=self.ctl.text_motion
        return (self.enabled() and s.get('ready') and s.get('model') and not s.get('motion') and not s.get('motion_loading')
                and (not a or (not a.closed and not a.motion_blocked() and not a.motion_busy))
                and not tm.priority_pending() and (not check_busy or not tm.busy.locked()) and self.clock()>=self.ctl.manual_until)

    def valid(self, token):
        with self.lock:current=token==self.seq
        return current and self.available(check_busy=False)

    def tick(self):
        with self.lock:
            if self.running or self.due is None or self.clock()<self.due:return
        if not self.available():return
        with self.lock:
            if self.running or self.due is None or self.clock()<self.due:return
            self.due=None;self.running=True;token=self.seq
        threading.Thread(target=self.run,args=(token,),daemon=True).start()

    def log(self, msg):
        if self.ctl.autonomous:self.ctl.autonomous.log(msg)

    def run(self, token):
        temp=None
        try:
            if not self.valid(token):return
            state=self.ctl.get_body_pose()
            if not state.get('eligible'):
                # Temporary obstruction: retry after it clears unless superseded.
                with self.lock:
                    if token==self.seq:self.due=self.clock()+1
                return
            if not self.valid(token):return
            temp=temporary_motion_dir(prefix='fusionvrm-idle-return-')
            settings=self.ctl.text_motion.settings();settings['planner']='none'
            self.log('自動復帰モーション生成開始')
            r=self.ctl.text_motion.generate(PROMPT,6.,override=settings,initial_pose=state['pose'],target_pose=standing_target(),save=False,preview_dir=temp.name,autonomous=True,idle_return=True)
            if not self.valid(token):return
            f=self.ctl.submit('motion',idle_return_token=token,return_revision=state['idleReturnRevision'],url=Path(r['path']).as_uri(),name=r['name'],loop=False,fade=.6,speed=1.)
            f.add_done_callback(lambda _,directory=temp:directory.cleanup());temp=None
            result=f.result(timeout=60)
            self.log('自動復帰モーション再生開始' if result.get('ok') else '自動復帰モーション見送り')
        except Exception as exc:self.log('自動復帰モーション見送り: '+str(exc)[:200])
        finally:
            if temp:temp.cleanup()
            with self.lock:self.running=False
