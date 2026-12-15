"""Bounded, pose-conditioned ARDY continuation; never loops an existing clip."""
import math
import queue
import struct
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from fusionvrm.core.paths import temporary_motion_dir
from fusionvrm.motion.idle_return import BONES
from fusionvrm.motion.music_dance import Dance, MUSIC_PROMPT
from fusionvrm.motion.music_log import MusicLog
from fusionvrm.motion.text_motion import validate_vrma
from fusionvrm.motion.stream import MotionStream


def endpoint_pose(path):
    """Read the last canonical ARDY keyframe, not the avatar's current pose.

    The server writes identity rest rotations and a 0.9 m rest hip height.
    Reject other skeleton conventions instead of guessing a retarget transform.
    Horizontal travel is committed by the existing renderer between clips.
    """
    data = Path(path).read_bytes()
    doc = validate_vrma(data)
    pos = 20 + struct.unpack_from('<I', data, 12)[0]
    size, kind = struct.unpack_from('<I4s', data, pos)
    if kind != b'BIN\x00' or pos + 8 + size != len(data):
        raise ValueError('Invalid ARDY binary chunk')
    binary = memoryview(data)[pos+8:]
    bones = doc['extensions']['VRMC_vrm_animation']['humanoid']['humanBones']
    nodes = doc['nodes']
    mapping = {bones[b]['node']: b for b in BONES}
    if len(mapping) != len(BONES):
        raise ValueError('Invalid ARDY skeleton')
    for node in mapping:
        n = nodes[node]
        if ('matrix' in n or n.get('scale', [1,1,1]) != [1,1,1]
                or n.get('rotation', [0,0,0,1]) != [0,0,0,1]):
            raise ValueError('Unsupported ARDY rest transform')
    hip = nodes[bones['hips']['node']].get('translation', [0,0,0])
    if len(hip) != 3 or any(abs(x-y)>1e-5 for x,y in zip(hip,[0,.9,0])):
        raise ValueError('Unsupported ARDY hip rest height')
    animation = doc['animations'][0]
    rotations = {b:[0,0,0,1] for b in BONES}
    offsets = [0.,0.,0.]
    duration = 0.

    def last(index, count, cubic=False):
        a = doc['accessors'][index]; v = doc['bufferViews'][a['bufferView']]
        if (a['componentType'] != 5126 or a['type'] != {1:'SCALAR',3:'VEC3',4:'VEC4'}[count]
                or a['count'] < 1 or 'sparse' in a or v.get('buffer',0) != 0):
            raise ValueError('Unsupported ARDY accessor')
        stride = v.get('byteStride', 4*count)
        i = a['count']-1-int(cubic)
        base = a.get('byteOffset',0)+i*stride
        start = v.get('byteOffset',0)+base
        if i<0 or stride<4*count or base<0 or base+4*count>v['byteLength'] or start<0 or start+4*count>len(binary):
            raise ValueError('Invalid ARDY accessor bounds')
        values = list(struct.unpack_from('<'+'f'*count,binary,start))
        if not all(math.isfinite(x) for x in values):raise ValueError('Nonfinite ARDY keyframe')
        return values

    for ch in animation['channels']:
        sampler = animation['samplers'][ch['sampler']]
        duration = max(duration, last(sampler['input'],1)[0])
        target = ch['target']; bone = mapping.get(target.get('node'))
        cubic = sampler.get('interpolation') == 'CUBICSPLINE'
        if bone and target['path']=='rotation':
            q = last(sampler['output'],4,cubic); norm = math.hypot(*q)
            if abs(norm-1)>.01:raise ValueError('Invalid ARDY quaternion')
            rotations[bone] = [x/norm for x in q]
        elif bone=='hips' and target['path']=='translation':
            offsets = last(sampler['output'],3,cubic)
            offsets = [0.,offsets[1]-.9,0.]
    if not 0 < duration <= 60 or not -.9-1e-5<=offsets[1]<=2+1e-5:
        raise ValueError('Invalid ARDY duration or hip offset')
    offsets[1]=max(-.9,min(2.,offsets[1]))
    return {'rotations':rotations,'hipsOffset':offsets}, duration


def validate_repeat(prompt, total_duration):
    if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=4000:
        raise ValueError('連続モーション指示が不正です')
    if total_duration is not None and (type(total_duration) not in (int,float) or not math.isfinite(total_duration) or not 1<=total_duration<=3600):
        raise ValueError('total_duration は1～3600秒です')


def chunk_length(remaining, chunk):
    if remaining is None:return chunk
    # Do not leave an unrepresentable sub-second tail.
    if chunk < remaining < chunk+1:return remaining if remaining<=10 else remaining-1
    return min(chunk,remaining)


class BufferedMotionStream(MotionStream):
    """Use cancellable SSE transport without sending partial poses to the renderer."""
    def __init__(self,check):super().__init__(None,check)
    async def send(self,op,**data):self.check()
    def abort(self):self.started=False
    async def consume(self,response,expected_pose=None):
        try:return await super().consume(response,expected_pose)
        finally:self.started=False


@dataclass
class Session:
    token: str
    prompt: str
    total: float | None
    owner: str
    chunk_duration: float
    cancel: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    name: str | None = None
    submitted: bool = False
    reason: str = ''
    trace: MusicLog | None = None
    dance: Dance | None = None
    playing: tuple | None = None


class ContinuousMotion:
    def __init__(self, ctl, cfg):
        self.ctl=ctl;self.cfg=cfg;self.lock=threading.RLock();self.active=None
        self.stop_token=None;self.closed=False;self.queue=queue.Queue(maxsize=1)
        threading.Thread(target=self.work,daemon=True,name='continuous-motion').start()

    def enabled(self):
        return self.cfg.get('enabled') and self.cfg.get('pose_conditioning',True)

    def running(self):
        with self.lock:return self.active is not None

    def playback_info(self, name):
        """Only expose the acknowledged clip, never its prefetched successor."""
        with self.lock:
            s = self.active
            if s and name and s.name == name and not s.done.is_set():
                return s.playing
        return None

    def valid(self, token):
        with self.lock:return self.active is not None and self.active.token==token and not self.active.cancel.is_set()

    def mark_dispatched(self,token,name):
        with self.lock:
            if not self.valid(token) or self.active.name!=name:return False
            self.active.submitted=True
            return True

    def valid_stop(self,token):
        with self.lock:return self.active is None and self.stop_token==token

    def start(self,prompt,total_duration=None,*,owner='explicit',chunk_duration=None):
        validate_repeat(prompt,total_duration)
        if chunk_duration is None:chunk_duration=float(self.cfg.get('continuous_chunk_duration',8))
        if type(chunk_duration) not in (int,float) or not math.isfinite(chunk_duration) or not 1<=chunk_duration<=10:
            raise ValueError('1回あたりの生成区間は1～10秒です')
        if not self.enabled():raise ValueError('連続生成には姿勢指定対応のARDYが必要です')
        state=self.ctl.snapshot()
        if not state.get('ready') or not state.get('model'):raise ValueError('VRMモデルが未ロードです')
        s=Session(uuid.uuid4().hex,prompt.strip(),total_duration,owner,float(chunk_duration))
        with self.lock:
            if self.closed:raise ValueError('終了処理中です')
            if owner=='music' and self.active is not None:return None
            if self.active:
                self.active.cancel.set();self.active.done.set()
            self.active=s;self.stop_token=None
        # Reserve explicit ownership before issuing any renderer commands.
        self.ctl.invalidate_idle_return()
        jobs=getattr(self.ctl,'async_jobs',None)
        if jobs is not None:jobs.cancel_group('body_motion')
        a=getattr(self.ctl,'autonomous',None)
        if a:a.user_motion.cancel();a.realtime_boundary()
        with self.lock:
            if self.active is not s:return None
            try:self.queue.get_nowait()
            except queue.Empty:pass
            self.queue.put_nowait(s)
        return s.token

    def cancel(self, *, owner=None, token=None, stop=False, arm=False):
        with self.lock:
            s=self.active
            if s is None:
                if owner is None:self.stop_token=None
                return False
            if (owner is not None and s.owner!=owner) or (token is not None and s.token!=token):return False
            self.active=None;s.cancel.set();s.done.set()
            self.stop_token=s.token if stop and s.submitted else None
            token=self.stop_token
        if token:
            self.ctl.submit('stop',continuous_stop_token=token,continuous_arm=arm)
        return True

    def close(self):
        with self.lock:self.closed=True
        self.cancel()

    def motion_done(self, token, name, reason):
        with self.lock:
            s=self.active
            if s is None or s.token!=token or s.name!=name:return
            s.reason=reason;s.done.set()
            if reason!='finished':
                s.cancel.set();self.active=None;self.stop_token=None

    def log(self, message):
        a=getattr(self.ctl,'autonomous',None)
        if a:a.log(message)

    def work(self):
        while not self.closed:
            try:s=self.queue.get(timeout=.2)
            except queue.Empty:continue
            if self.valid(s.token):self.run(s)

    def check(self,s):
        if not self.valid(s.token):raise InterruptedError('continuous motion superseded')

    def generate(self,s,settings,duration,pose):
        # Choose once, even when the generator is busy and the request retries.
        prompt, decision = s.dance.choose(pose) if s.dance else (s.prompt, None)
        directory=temporary_motion_dir(prefix='fusionvrm-continuous-')
        try:
            deadline=time.monotonic()+float(settings['timeout'])
            while True:
                self.check(s)
                try:
                    options={}
                    if s.trace:options['on_request']=lambda payload: s.trace.request(payload, decision)
                    if settings.get('stream'):options['playback']=BufferedMotionStream(lambda:self.check(s))
                    result=self.ctl.text_motion.generate(prompt,duration,override=settings,initial_pose=pose,save=False,preview_dir=directory.name,**options)
                    break
                except RuntimeError as exc:
                    if str(exc)!='Motion generation already in progress' or time.monotonic()>=deadline:raise
                    s.cancel.wait(.05)
            if not s.trace:self.check(s)
            next_pose, actual=endpoint_pose(result['path'])
            if s.trace:
                s.trace.generated(result,next_pose,actual)
                self.check(s)
            return directory,dict(result, dance_decision=decision),next_pose,actual
        except BaseException:
            directory.cleanup();raise

    def play(self,s,clip):
        directory,result,_,_=clip
        try:
            with self.lock:
                if not self.valid(s.token):raise InterruptedError()
                s.playing=None
                s.name=result['name'];s.done.clear();s.reason=''
            f=self.ctl.submit('motion',continuous_motion_token=s.token,url=Path(result['path']).as_uri(),name=result['name'],loop=False,fade=.25,speed=1.)
        except BaseException:
            directory.cleanup();raise
        # Retain the local file until the renderer confirms its load, even on cancellation.
        f.add_done_callback(lambda _:directory.cleanup())
        deadline=time.monotonic()+65
        while not f.done():
            self.check(s)
            if time.monotonic()>=deadline:raise TimeoutError('モーション読み込みタイムアウト')
            s.cancel.wait(.05)
        self.check(s)
        if not f.result().get('ok'):raise RuntimeError('連続モーション再生失敗')

        with self.lock:
            s.playing = (result.get('prompt', s.prompt), result.get('dance_decision'))

    def wait_done(self,s,actual):
        # Renderer reports actual completion; do not assume requested duration.
        deadline=time.monotonic()+max(65,actual*4+10)
        while not s.done.wait(.1):
            self.check(s)
            if time.monotonic()>=deadline:raise TimeoutError('モーション完了通知タイムアウト')
        self.check(s)
        if s.reason!='finished':raise InterruptedError()

    def run(self,s):
        tm=self.ctl.text_motion;clip=None;prepared=None;handed=False
        tm.begin_priority()
        try:
            if s.owner == 'music' and s.prompt == MUSIC_PROMPT:
                s.dance = Dance()
            s.trace=MusicLog.open(s)
            settings=tm.settings()
            pose=self.ctl.get_body_pose()['pose'];self.check(s)
            remaining=s.total;chunk=s.chunk_duration
            self.log(f"連続モーション開始: {s.owner} / {s.prompt[:200]}")
            duration=chunk_length(remaining,chunk)
            clip=self.generate(s,settings,duration,pose)
            while True:
                self.check(s)
                handed=True;self.play(s,clip)
                if s.trace:s.trace.record('play_ack')
                _,_,pose,actual=clip
                if remaining is not None:remaining=max(0.,remaining-duration)
                if remaining is None or remaining>=1e-6:
                    duration=chunk_length(remaining,chunk)
                    prepared=self.generate(s,settings,duration,pose)
                    if s.done.is_set():self.log("連続モーション: 先行生成が間に合わず最終姿勢を保持しました")
                self.wait_done(s,actual)
                clip=prepared;prepared=None;handed=False
                if clip is None:
                    with self.lock:
                        if self.active is not s:return
                        self.active=None
                    self.ctl.idle_return.arm();self.log("連続モーション正常終了");return
        except InterruptedError:
            if s.trace:s.trace.record('interrupted')
        except Exception as exc:
            if s.trace:s.trace.record('error',kind=type(exc).__name__)
            if self.valid(s.token):
                self.log('連続モーション終了: '+str(exc)[:250])
                self.cancel(token=s.token,stop=True,arm=True)
        finally:
            if s.trace:s.trace.record('end')
            if prepared:prepared[0].cleanup()
            if clip and not handed:clip[0].cleanup()
            tm.end_priority()
