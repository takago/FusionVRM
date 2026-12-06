"""Optional Text-To-VRMA HTTP client; no GUI or LLM dependency."""
import json, struct, threading, uuid, math, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from asset_manager import ROOT

CONFIG = ROOT / 'text_motion.json'
DEFAULTS = dict(mode='library', endpoint='http://127.0.0.1:8787/v1/motions', engine='openai', model='', refine=False, timeout=300, planner='none', duration=3.0, use_jev=False)
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None

class TextMotion:
    def __init__(self, config_path=CONFIG, root=ROOT/'motions', *, connection=None, api_key=''):
        self.path=Path(config_path); self.root=Path(root); self.lock=threading.RLock(); self.busy=threading.Lock()
        self.config=DEFAULTS.copy()
        if self.path.exists(): self.config.update(json.loads(self.path.read_text(encoding='utf-8')))
        self.connection = dict(connection) if connection is not None else None
        self.api_key = api_key
        if self.connection is not None:
            self.config = {**DEFAULTS, **self.connection, 'mode': self.config['mode']}
        self.validate(self.config)
    @staticmethod
    def validate(c):
        u=urlsplit(c['endpoint'])
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment: raise ValueError('Invalid HTTP(S) endpoint')
        if c['mode'] not in ('library','generate') or c['engine'] not in ('openai','claude','codex','ardy'): raise ValueError('Invalid mode or engine')
        if not 1 <= float(c['timeout']) <= 1800: raise ValueError('Timeout must be 1–1800 seconds')
        if not 1 <= float(c.get('duration',3)) <= 10: raise ValueError('Duration must be 1–10 seconds')
    def settings(self):
        with self.lock: return self.config.copy()
    def update(self, **values):
        with self.lock:
            if self.connection is not None and set(values)-{'mode'}: raise ValueError('Edit config.toml and restart to change API settings')
            c={**self.config,**values}; self.validate(c)
            tmp=self.path.with_suffix('.tmp'); tmp.write_text(json.dumps({'mode':c['mode']} if self.connection is not None else c,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(self.path); self.config=c
    def generate(self,prompt,duration=None,*,override=None,api_key=None,save=True,preview_dir=None):
        c=self.settings() if override is None else dict(override)
        self.validate(c)
        if c['mode']!='generate': raise ValueError('Text-To-VRMA mode is disabled; enable it in the motion test settings')
        prompt=prompt.strip()
        if not 1<=len(prompt)<=4000: raise ValueError('Prompt must contain 1–4000 characters')
        if not self.busy.acquire(blocking=False): raise RuntimeError('Motion generation already in progress')
        try:
            started=time.monotonic()
            payload=dict(prompt=prompt,engine=c['engine'],format='vrma',use_jev=bool(c.get('use_jev',False)))
            if c['engine'] in ('openai','claude'): payload['refine']=bool(c['refine'])
            if c['engine']=='ardy':
                payload['planner']=c.get('planner','none')
                if duration is None: duration=float(c.get('duration',3))
            if c['engine']!='ardy' and c['model'].strip(): payload['model']=c['model'].strip()
            if duration is not None:
                if c['engine']!='ardy': raise ValueError('duration is supported only by ARDY')
                if not math.isfinite(duration) or duration<=0: raise ValueError('Invalid duration')
                payload['duration']=duration
            headers={'Content-Type':'application/json','Accept':'application/octet-stream, model/gltf-binary'}
            key=(self.api_key if api_key is None else api_key).strip()
            if key: headers['Authorization']='Bearer '+key
            req=Request(c['endpoint'],data=json.dumps(payload).encode(),headers=headers,method='POST')
            try:
                with build_opener(NoRedirect()).open(req,timeout=float(c['timeout'])) as r: data=r.read(64*1024*1024+1)
            except HTTPError as e: raise RuntimeError(f'Text-To-VRMA HTTP {e.code}') from None
            if len(data)>64*1024*1024: raise ValueError('Response too large')
            doc=validate_vrma(data)
            elapsed=time.monotonic()-started
            ext=doc['extensions']['VRMC_vrm_animation']
            expressions=ext.get('expressions',{})
            names=sorted(set(expressions.get('preset',{})) | set(expressions.get('custom',{})))
            result=dict(elapsed=elapsed,expressions=names,duration=duration)
            if not save:
                if preview_dir is None: raise ValueError('Preview directory is required')
                dest=Path(preview_dir);dest.mkdir(parents=True,exist_ok=True)
                p=dest/(uuid.uuid4().hex+'.vrma');p.write_bytes(data)
                return dict(result,name='preview/'+p.stem,description=prompt,path=str(p),saved=False)
            dest=self.root/'generated'; dest.mkdir(parents=True,exist_ok=True)
            p=dest/(uuid.uuid4().hex+'.vrma'); meta=p.with_suffix('.json'); temp=p.with_suffix('.part')
            try:
                temp.write_bytes(data)
                meta.write_text(json.dumps({'name':prompt[:80],'description':prompt,'kind':'generated','engine':c['engine'],'source':'Text-To-VRMA'},ensure_ascii=False,indent=2),encoding='utf-8')
                temp.replace(p)
            except Exception:
                temp.unlink(missing_ok=True); meta.unlink(missing_ok=True); raise
            return dict(result,name=p.relative_to(self.root).with_suffix('').as_posix(),description=prompt,path=str(p),saved=True)
        finally: self.busy.release()

def validate_vrma(data):
    if len(data)<20: raise ValueError('Response is not a VRMA GLB')
    magic,version,size,n,kind=struct.unpack_from('<4sIII4s',data)
    if magic!=b'glTF' or version!=2 or size!=len(data) or kind!=b'JSON' or n>len(data)-20: raise ValueError('Invalid GLB header')
    doc=json.loads(data[20:20+n])
    if 'VRMC_vrm_animation' not in doc.get('extensions',{}): raise ValueError('Missing VRMC_vrm_animation extension')
    if not doc.get('animations'): raise ValueError('No animation in VRMA')

    return doc
