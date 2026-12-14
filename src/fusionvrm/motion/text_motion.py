"""Optional Text-To-VRMA HTTP client; no GUI or LLM dependency."""
import asyncio, json, struct, threading, uuid, math, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request
from fusionvrm.network.backend_http import read_backend, NoRedirect
from fusionvrm.core.asset_manager import ROOT
from fusionvrm.motion.stream import LegacyPoseStream

from fusionvrm.core.paths import CONFIG_DIR
CONFIG = CONFIG_DIR / 'text_motion.json'
DEFAULTS = dict(endpoint='http://127.0.0.1:8787/v1/motions', engine='openai', model='', refine=False, timeout=300, planner='none', duration=3.0, use_jev=False)

def normalize_segments(segments):
    """Validate the ARDY sequence contract before reserving the HTTP lane."""
    if not isinstance(segments,list) or not 1<=len(segments)<=16:
        raise ValueError('segments must contain 1–16 motions')
    result=[]
    for item in segments:
        if not isinstance(item,dict) or set(item)!={'text','duration'}:
            raise ValueError('Each segment requires text and duration')
        text,duration=item['text'],item['duration']
        if not isinstance(text,str) or not 1<=len(text.strip())<=1000:
            raise ValueError('Segment text must contain 1–1000 characters')
        if type(duration) not in (int,float) or not math.isfinite(duration) or not 1<=duration<=10:
            raise ValueError('Segment duration must be 1–10 seconds')
        result.append({'text':text.strip(),'duration':float(duration)})
    if sum(s['duration'] for s in result)>60:raise ValueError('Sequence duration must not exceed 60 seconds')
    return result

class TextMotion:
    def __init__(self, config_path=CONFIG, root=ROOT/'motions', *, connection=None, api_key=''):
        self.path=Path(config_path); self.root=Path(root); self.lock=threading.RLock(); self.busy=threading.Lock(); self.priority_count=0
        self.config=DEFAULTS.copy()
        if connection is None and self.path.exists(): self.config.update(json.loads(self.path.read_text(encoding='utf-8')))
        self.connection = dict(connection) if connection is not None else None
        self.api_key = api_key
        self.pose_provider = None
        self.stream_submit = None
        self.priority_callback = None
        self.return_inflight = False
        if self.connection is not None:
            self.config = {**DEFAULTS, **self.connection}
        self.config.pop('mode',None)
        self.validate(self.config)
    @staticmethod
    def validate(c):
        if type(c.get('steps',10)) is not int or not 1<=c.get('steps',10)<=10:
            raise ValueError('ARDY steps must be 1–10')
        if any(type(c.get(k,False)) is not bool for k in ('stream','low_latency')):
            raise ValueError('Invalid ARDY streaming options')
        u=urlsplit(c['endpoint'])
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment: raise ValueError('Invalid HTTP(S) endpoint')
        if c['engine'] not in ('openai','claude','codex','ardy'): raise ValueError('Invalid engine')
        if not 1 <= float(c['timeout']) <= 1800: raise ValueError('Timeout must be 1–1800 seconds')
        if not 1 <= float(c.get('duration',3)) <= 10: raise ValueError('Duration must be 1–10 seconds')
    def settings(self):
        with self.lock: return self.config.copy()
    def update(self, **values):
        with self.lock:
            values.pop('mode',None)
            if self.connection is not None and values: raise ValueError('Edit config.json and restart to change API settings')
            c={**self.config,**values}; self.validate(c)
            self.path.parent.mkdir(parents=True,exist_ok=True); tmp=self.path.with_suffix('.tmp'); tmp.write_text(json.dumps({} if self.connection is not None else c,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(self.path); self.config=c
    def begin_priority(self):
        with self.lock:self.priority_count+=1
        if self.priority_callback:self.priority_callback()
    def end_priority(self):
        with self.lock:self.priority_count=max(0,self.priority_count-1)
    def priority_pending(self):
        with self.lock:return self.priority_count>0
    def generate(self,prompt="",duration=None,*,segments=None,continuous=True,override=None,api_key=None,save=True,preview_dir=None,autonomous=False,initial_pose=None,target_pose=None,idle_return=False,playback=None):
        c=self.settings() if override is None else dict(override)
        self.validate(c)
        if not isinstance(prompt,str):raise ValueError('Invalid prompt')
        prompt=prompt.strip()
        if type(continuous) is not bool:raise ValueError('continuous must be boolean')
        sequence=None
        if segments is not None:
            if c['engine']!='ardy':raise ValueError('segments are supported only by ARDY')
            sequence=normalize_segments(segments)
            if duration is not None:raise ValueError('Specify duration per segment, not at the top level')
            prompt=prompt or ' → '.join(s['text'] for s in sequence)[:4000]
        if not 1<=len(prompt)<=4000: raise ValueError('Prompt must contain 1–4000 characters')
        # An explicit request may wait for an in-flight idle HTTP request to finish.
        # Do not queue ordinary autonomous requests or change existing busy semantics otherwise.
        deadline=time.monotonic()+float(c['timeout'])
        while True:
            with self.lock:
                if autonomous and self.priority_count:raise RuntimeError('Explicit motion pending')
                if self.busy.acquire(blocking=False):
                    self.return_inflight=idle_return
                    break
                if autonomous or not self.return_inflight or time.monotonic()>=deadline:
                    raise RuntimeError('Motion generation already in progress')
            time.sleep(.05)
        try:
            started=time.monotonic()
            payload=dict(prompt=prompt,engine=c['engine'],format='vrma',use_jev=bool(c.get('use_jev',False)))
            if c['engine'] in ('openai','claude'): payload['refine']=bool(c['refine'])
            if c['engine']=='ardy':
                if c.get('steps',10)!=10:payload['steps']=c['steps']
                if c.get('low_latency'):payload['low_latency']=True
                if initial_pose is None and continuous and c.get('pose_conditioning',True) and self.pose_provider is not None:
                    initial_pose=self.pose_provider()['pose']
                if initial_pose is not None and initial_pose is not False:
                    payload['initialPose']=initial_pose
                if target_pose is not None:
                    payload['targetPose']=target_pose
                payload['planner']=c.get('planner','none')
                if sequence is None and duration is None: duration=float(c.get('duration',3))
            if c['engine']!='ardy' and c['model'].strip(): payload['model']=c['model'].strip()
            if duration is not None:
                if c['engine']!='ardy': raise ValueError('duration is supported only by ARDY')
                if not math.isfinite(duration) or duration<=0: raise ValueError('Invalid duration')
                payload['duration']=duration
            if sequence is not None:
                payload.pop('prompt',None);payload.update(segments=sequence,continuous=continuous)
                duration=sum(s['duration'] for s in sequence)
            headers={'Content-Type':'application/json','Accept':'application/octet-stream, model/gltf-binary'}
            key=(self.api_key if api_key is None else api_key).strip()
            if key: headers['Authorization']='Bearer '+key
            req=Request(c['endpoint'],data=json.dumps(payload).encode(),headers=headers,method='POST')
            live = (playback is not None and c.get('stream') and c['engine']=='ardy'
                    and continuous and not idle_return)
            if live:
                try:
                    data=asyncio.run(playback.receive(c['endpoint'],headers,payload,float(c['timeout'])))
                except LegacyPoseStream:
                    playback.check()
                    live=False
            if not live:
                data=read_backend(req,timeout=float(c['timeout']),limit=64*1024*1024,label='Text-To-VRMA')
            if len(data)>64*1024*1024: raise ValueError('Response too large')
            doc=validate_vrma(data)
            elapsed=time.monotonic()-started
            ext=doc['extensions']['VRMC_vrm_animation']
            expressions=ext.get('expressions',{})
            names=sorted(set(expressions.get('preset',{})) | set(expressions.get('custom',{})))
            result=dict(elapsed=elapsed,expressions=names,duration=duration,prompt=prompt,pose_conditioned=('initialPose' in payload or 'targetPose' in payload))
            if live and playback.started:
                playback.check()
                asyncio.run(playback.send('stream_end'))
                result.update(streamed=True,first_chunk_ms=playback.first_ms)
            if sequence is not None:result.update(segments=sequence,continuous=continuous)
            if not save:
                if preview_dir is None: raise ValueError('Preview directory is required')
                dest=Path(preview_dir);dest.mkdir(parents=True,exist_ok=True)
                p=dest/(uuid.uuid4().hex+'.vrma');p.write_bytes(data)
                return dict(result,name='preview/'+p.stem,description=prompt,path=str(p),saved=False)
            dest=self.root/'generated'; dest.mkdir(parents=True,exist_ok=True)
            p=dest/(uuid.uuid4().hex+'.vrma'); meta=p.with_suffix('.json'); temp=p.with_suffix('.part')
            try:
                temp.write_bytes(data)
                meta.write_text(json.dumps({'name':prompt[:80],'description':prompt,'prompt':prompt,'duration':duration,'kind':'generated','engine':c['engine'],'source':'Text-To-VRMA',**({'segments':sequence,'continuous':continuous} if sequence is not None else {})},ensure_ascii=False,indent=2),encoding='utf-8')
                temp.replace(p)
            except Exception:
                temp.unlink(missing_ok=True); meta.unlink(missing_ok=True); raise
            return dict(result,name=p.relative_to(self.root).with_suffix('').as_posix(),description=prompt,path=str(p),saved=True)
        except BaseException:
            if playback is not None:playback.abort()
            raise
        finally:
            with self.lock:
                self.return_inflight=False
                self.busy.release()

    def save_preview(self,result,filename,description):
        name=filename.strip()
        if not name.lower().endswith('.vrma'):name+='.vrma'
        if Path(name).name!=name or '/' in name or '\\' in name or name in ('.vrma','..vrma'):raise ValueError('Invalid filename')
        data=Path(result['path']).read_bytes();validate_vrma(data)
        dest=self.root/'generated';dest.mkdir(parents=True,exist_ok=True)
        p=dest/name;meta=p.with_suffix('.json')
        if p.exists() or meta.exists():raise FileExistsError(name)
        info={'name':p.stem,'prompt':result.get('prompt',result.get('description','')),'description':description.strip() or result.get('prompt','') or p.stem,'duration':result.get('duration'),'source':'Text-To-VRMA'}
        if result.get('segments') is not None:info.update(segments=result['segments'],continuous=result.get('continuous',True))
        with p.open('xb') as f:f.write(data)
        try:
            with meta.open('x',encoding='utf-8') as f:json.dump(info,f,ensure_ascii=False,indent=2)
        except Exception:p.unlink(missing_ok=True);raise
        return p

def validate_vrma(data):
    if len(data)<20: raise ValueError('Response is not a VRMA GLB')
    magic,version,size,n,kind=struct.unpack_from('<4sIII4s',data)
    if magic!=b'glTF' or version!=2 or size!=len(data) or kind!=b'JSON' or n>len(data)-20: raise ValueError('Invalid GLB header')
    doc=json.loads(data[20:20+n])
    if 'VRMC_vrm_animation' not in doc.get('extensions',{}): raise ValueError('Missing VRMC_vrm_animation extension')
    if not doc.get('animations'): raise ValueError('No animation in VRMA')

    return doc
