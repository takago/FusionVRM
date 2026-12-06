"""Optional local-monitor -> STT -> LLM pipeline. No audio persistence."""
import io
import json
import math
import queue
import re
import threading
import tempfile
import time
import tomllib
import uuid
import wave
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from urllib.error import HTTPError
from text_motion import NoRedirect, TextMotion
from asset_manager import motion_files, motion_info

ROOT = Path(__file__).resolve().parent
GESTURES = ('none','nod','tilt','wave','bow','listen','explain')
REASONING_EFFORTS = ('none','low','medium','high','auto')
EMOTIONS = ('happy','angry','sad','relaxed','surprised','neutral')
DEFAULTS = {
    'autonomous': dict(enabled=False, emotion_enabled=True, motion_enabled=False, analysis_interval=1.5, motion_interval=3., motion_frequency="normal", max_audio_seconds=12., silence_seconds=.45, stale_seconds=5., manual_override_seconds=8., motion_cache=False, disposable=True),
    'stt': dict(enabled=True, api_key='', base_url='http://127.0.0.1:8000/v1', model='', language='ja', timeout=30.),
    'llm': dict(enabled=True, api_key='', base_url='http://127.0.0.1:8000/v1', model='', temperature=.2, reasoning_effort='auto', timeout=30.),
    'text_to_vrma': dict(enabled=False, api_key='', url='http://127.0.0.1:8787/v1/motions', engine='openai', model='', refine=False, planner='none', duration=3., use_jev=False, timeout=120.),
    'expression': dict(intensity=.7, fade_in=.4, fade_out=.8, duration=4.),
    'mcp': dict(enabled=False, host='127.0.0.1', port=17869),
    'websocket': dict(enabled=False),
    'debug': dict(enabled=True),
}

def read_config(path=ROOT/'config.toml'):
    raw=tomllib.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    cfg={k:{**v,**raw.get(k,{})} for k,v in DEFAULTS.items()}
    for section in ('stt','llm','text_to_vrma'):
        key=cfg[section]['api_key']
        if not isinstance(key,str) or any(ord(c)<32 or ord(c)>126 for c in key):
            raise ValueError(section+'.api_key must be a printable ASCII string')
    validate_reasoning_effort(cfg['llm']['reasoning_effort'])
    for key in ('disposable','motion_cache'):
        if not isinstance(cfg['autonomous'][key],bool): raise ValueError('autonomous.'+key+' must be boolean')
    a=cfg['autonomous']
    if a['motion_frequency'] not in ('low','normal','high'):raise ValueError('autonomous.motion_frequency must be low, normal or high')
    for key,lo,hi in [('analysis_interval',.5,10),('motion_interval',1,60),('max_audio_seconds',3,30),('silence_seconds',.1,2),('stale_seconds',.2,10),('manual_override_seconds',0,120)]:
        if not lo<=float(a[key])<=hi: raise ValueError('autonomous.'+key)
    if a['max_audio_seconds']<a['analysis_interval']: raise ValueError('max_audio_seconds must be >= analysis_interval')
    for key in ('stt','llm'):
        s=cfg[key]; check_url(s['base_url'])
        if not 1<=float(s['timeout'])<=300: raise ValueError(key+'.timeout')
        if a['enabled'] and s['enabled'] and not s['model'].strip(): raise ValueError(key+'.model is required')
    e=cfg['expression']
    for key,hi in [('intensity',1),('fade_in',5),('fade_out',5),('duration',30)]:
        if not 0<=float(e[key])<=hi: raise ValueError('expression.'+key)
    m=cfg['mcp']
    if m['host']!='127.0.0.1' or not 1<=int(m['port'])<=65535: raise ValueError('Only localhost MCP is supported')
    TextMotion.validate(motion_config(cfg))
    return cfg

def motion_config(cfg):
    m=cfg['text_to_vrma'];return dict(mode='generate',endpoint=m['url'],engine=m['engine'],model=m['model'],refine=m['refine'],planner=m['planner'],duration=m['duration'],use_jev=m['use_jev'],timeout=m['timeout'])

def check_url(url):
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment: raise ValueError('Invalid HTTP endpoint')

def request_json(url, body, content_type, key, timeout):
    check_url(url)
    headers={'Content-Type':content_type,'Accept':'application/json'}
    if key:headers['Authorization']='Bearer '+key
    try:
        with build_opener(NoRedirect()).open(Request(url,data=body,headers=headers,method='POST'),timeout=float(timeout)) as r:
            data=r.read(2*1024*1024+1)
    except HTTPError as exc: raise RuntimeError(f'HTTP {exc.code}') from None
    if len(data)>2*1024*1024:raise ValueError('API response too large')
    return json.loads(data)

def transcribe(pcm,cfg):
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(pcm)
    boundary=uuid.uuid4().hex;parts=[]
    for k,v in [('model',cfg['model']),('language',cfg['language']),('response_format','json')]:
        if v:parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode(),buf.getvalue(),f'\r\n--{boundary}--\r\n'.encode()])
    result=request_json(cfg['base_url'].rstrip('/')+'/audio/transcriptions',b''.join(parts),'multipart/form-data; boundary='+boundary,cfg['api_key'].strip(),cfg['timeout'])
    return str(result.get('text','')).strip()[:4000]

def validate_reasoning_effort(value):
    if value not in REASONING_EFFORTS:
        raise ValueError('llm.reasoning_effort must be one of: '+', '.join(REASONING_EFFORTS))
    return value

def interpret(text,cfg,expressions,prompt):
    allowed=[x for x in EMOTIONS if x=='neutral' or x in expressions]
    payload=dict(model=cfg['model'],temperature=cfg['temperature'],stream=False,messages=[{'role':'system','content':prompt+'\n使用可能な表情: '+', '.join(allowed)+'\n使用可能な仕草: '+', '.join(GESTURES)},{'role':'user','content':json.dumps({'transcript':text},ensure_ascii=False)}])
    effort=validate_reasoning_effort(cfg.get('reasoning_effort','auto'))
    if effort!='auto':payload['reasoning_effort']=effort
    result=request_json(cfg['base_url'].rstrip('/')+'/chat/completions',json.dumps(payload).encode(),'application/json',cfg['api_key'].strip(),cfg['timeout'])
    content=result['choices'][0]['message']['content'].strip()
    if content.startswith('```'):content=re.sub(r'^```(?:json)?\s*|\s*```$','',content,flags=re.I)
    return validate_decision(json.loads(content),allowed)

def validate_decision(d,allowed):
    if not isinstance(d,dict):raise ValueError('LLM output must be a JSON object')
    emotion=d.get('expression','neutral');gesture=d.get('gesture','none')
    intensity=float(d.get('intensity',.5))
    if not math.isfinite(intensity):raise ValueError('invalid intensity')
    return dict(expression=emotion if emotion in allowed else 'neutral',intensity=max(0.,min(1.,intensity)),gesture=gesture if gesture in GESTURES else 'none',motion_description=str(d.get('motion_description') or '').strip()[:300],duration=decision_duration(d.get('duration')))


def decision_duration(value):
    if isinstance(value,bool):return None
    try:v=float(value)
    except (TypeError,ValueError):return None
    return max(1.,min(10.,v)) if math.isfinite(v) else None

GESTURE_PROMPTS={
    'nod':'A person gently nods while standing still.',
    'tilt':'A person slightly tilts their head while standing still.',
    'wave':'A person gently waves their right hand while standing still.',
    'bow':'A person bows slightly without moving their feet.',
    'listen':'A person tilts their head attentively while standing still.',
    'explain':'A person makes a small explanatory hand gesture while standing still.',
}
def motion_frequency_prompt(level):
    return {
        "low":"身体動作は特に必要な場合だけ．普通の発話では空文字列にしてください．",
        "normal":"通常の会話でも意味に合う小さな手や前腕の身振りを積極的に選んでください．首だけの動作に偏らず，説明や挨拶では手を使います．不自然な場合だけ省略します．",
        "high":"短い相づちを除き，発話に合わせて自然な手・前腕の身振りをできるだけ指定してください．普通の説明や会話でも片手または両手を小さく動かします．毎回同じ動作にせず，移動や激しい動作は避けます．"
    }[level]

def select_motion(d,cfg):
    """Prefer ARDY when enabled; retain built-in gestures as the non-ARDY fallback."""
    m=cfg['text_to_vrma']; gesture=d['gesture']; prompt=d['motion_description']
    if m['enabled'] and m['engine']=='ardy':
        prompt=prompt or GESTURE_PROMPTS.get(gesture,'')
        if prompt:
            emotion=d['expression']
            if emotion!='neutral':prompt+= ' Facial expression: '+emotion+'.'
            return 'generate',prompt,d.get('duration') or float(m['duration'])
    if gesture!='none':return 'gesture',gesture,None
    if m['enabled'] and prompt:return 'generate',prompt,None
    return None

class Segmenter:
    """Bounded rolling PCM window with pre-roll; latest partial/final only."""
    def __init__(self,cfg,emit):
        self.cfg=cfg;self.emit=emit;self.pre=deque(maxlen=8);self.frames=deque(maxlen=int(cfg['max_audio_seconds']/.032));self.epoch=0;self.active=False;self.last_voice=0.;self.last_emit=0.;self.start=0.
    def feed(self,pcm,voice,now):
        if voice:
            if not self.active:
                self.epoch+=1;self.active=True;self.frames.clear();self.frames.extend(self.pre);self.start=self.last_emit=now
            self.last_voice=now
        if self.active:
            self.frames.append(pcm)
            final=not voice and now-self.last_voice>=self.cfg['silence_seconds']
            if final or now-self.last_emit>=self.cfg['analysis_interval']:
                if now-self.start>=.35:self.emit((self.epoch,b''.join(self.frames),now,final))
                self.last_emit=now
            if final:self.active=False;self.frames.clear();self.pre.clear()
        else:self.pre.append(pcm)
    def reset(self):
        self.active=False;self.frames.clear();self.pre.clear();self.epoch+=1;self.last_voice=0.

class Autonomous:
    def __init__(self,cfg,ctl,notify):
        self.cfg=cfg;self.ctl=ctl;self.notify=notify;self.enabled=bool(cfg['autonomous']['enabled'] and cfg['llm']['enabled']);self.closed=False;self.realtime=False;self.lock=threading.RLock();self.jobs=queue.Queue(maxsize=1);self.motions=queue.Queue(maxsize=1);self.segment=Segmenter(cfg['autonomous'],self.enqueue);self.last_text='';self.last_epoch=-1;self.last_motion=0.;self.motion_busy=False;self.latest=0.;self.prompt=(ROOT/'prompts/emotion.txt').read_text(encoding='utf-8');self.threads=[]
        from user_motion import UserMotion
        self.user_motion=UserMotion(self)
        for target in (self.work,self.motion_work):
            t=threading.Thread(target=target,daemon=True);t.start();self.threads.append(t)
    def log(self,s):
        if not self.closed:self.notify(s)
    @staticmethod
    def replace(q,item):
        try:q.get_nowait()
        except queue.Empty:pass
        try:q.put_nowait(item)
        except queue.Full:pass
    def enqueue(self,item):
        self.latest=item[2];self.replace(self.jobs,item)
    def feed(self,pcm,voice,now):
        with self.lock:
            if self.enabled and self.cfg['stt']['enabled'] and not self.closed and not self.realtime and not self.ctl.local_lipsync:self.segment.feed(pcm,voice,now)
    def reset(self):
        with self.lock:self.segment.reset();self.latest=0.
    def monitor_reset(self):
        with self.lock:
            if not self.realtime:self.reset()
    def motion_blocked(self):
        return getattr(self,"user_motion",None) is not None and self.user_motion.blocked()
    def set_realtime(self,value):
        if not value and hasattr(self,"user_motion"):self.user_motion.cancel()
        with self.lock:
            self.realtime=bool(value);self.reset()
    def realtime_boundary(self):
        with self.lock:
            if self.realtime:self.reset()
    def feed_realtime_text(self,text):
        text=text.strip()[:4000]
        with self.lock:
            if not text or not self.realtime or not self.enabled or self.closed:return
            now=time.monotonic();self.segment.last_voice=now
            self.enqueue((self.segment.epoch,text,now,True))

    def set_enabled(self,value):
        self.enabled=bool(value);self.reset();self.ctl.dispatch.emit({'op':'emotion_clear'});self.log('AIモーション '+('ON' if value else 'OFF'))
    def close(self):self.closed=True;self.reset()
    def valid(self,epoch,stamp):
        with self.lock:
            return (self.enabled and not self.closed and (self.realtime or not self.ctl.local_lipsync) and self.ctl.snapshot()['ready'] and epoch==self.segment.epoch and time.monotonic()-self.segment.last_voice<=self.cfg['autonomous']['stale_seconds'] and time.monotonic()-stamp<=self.cfg['autonomous']['max_audio_seconds'] and time.monotonic()>=self.ctl.manual_until)
    def work(self):
        while not self.closed:
            try:epoch,pcm,stamp,final=self.jobs.get(timeout=.2)
            except queue.Empty:continue
            if not self.valid(epoch,stamp):continue
            try:
                t=time.monotonic();text=pcm if isinstance(pcm,str) else transcribe(pcm,self.cfg['stt']);self.log(('Realtime: ' if isinstance(pcm,str) else f'STT {time.monotonic()-t:.2f}s: ')+text)
                if not text or not self.valid(epoch,stamp) or (epoch==self.last_epoch and text==self.last_text):continue
                t=time.monotonic();prompt=self.prompt
                if self.cfg['autonomous']['motion_enabled'] and self.cfg['text_to_vrma']['enabled'] and self.cfg['text_to_vrma']['engine']=='ardy':
                    prompt+='\nARDYモード: 身体動作が必要なら gesture より motion_description を優先し，感情と具体的な控えめな動作を英語で記述してください．duration は1〜10秒（通常2〜4秒）です．'
                if self.cfg['autonomous']['motion_enabled']:
                    prompt+='\n動作頻度の追加指示（通常指示より優先）: '+motion_frequency_prompt(self.cfg['autonomous']['motion_frequency'])
                d=interpret(text,self.cfg['llm'],self.ctl.snapshot()['expressions'],prompt);self.log(f'LLM {time.monotonic()-t:.2f}s: '+json.dumps(d,ensure_ascii=False))
                if not self.valid(epoch,stamp):continue
                self.last_epoch=epoch;self.last_text=text
                a=self.cfg['autonomous'];e=self.cfg['expression']
                if a['emotion_enabled']:self.ctl.dispatch.emit(dict(op='emotion',autonomous=True,auto_epoch=epoch,auto_stamp=stamp,name=d['expression'],value=d['intensity']*e['intensity'],duration=e['duration'],fade_in=e['fade_in'],fade_out=e['fade_out']))
                if a['motion_enabled'] and not self.motion_blocked() and time.monotonic()-self.last_motion>=a['motion_interval'] and not self.ctl.snapshot()['motion']:
                    choice=select_motion(d,self.cfg)
                    if not choice:self.log('動作見送り: LLMが動作不要と判断')
                    if choice:
                        kind,prompt,duration=choice
                        with self.lock:
                            if not self.motion_busy:
                                self.last_motion=time.monotonic()
                                if kind=='gesture':self.ctl.dispatch.emit(dict(op='gesture',autonomous=True,auto_epoch=epoch,auto_stamp=stamp,name=prompt,duration=1.5))
                                else:self.replace(self.motions,(epoch,stamp,prompt,duration))
                            else:self.log('動作見送り: 生成中')
                elif a['motion_enabled']:
                    self.log('動作見送り: 再生中' if self.ctl.snapshot()['motion'] else '動作見送り: 生成間隔の制限')
            except Exception as exc:self.log('自律解析エラー: '+type(exc).__name__+' '+str(exc)[:250])
    def motion_work(self):
        while not self.closed:
            try:epoch,stamp,prompt,duration=self.motions.get(timeout=.2)
            except queue.Empty:continue
            if not self.valid(epoch,stamp) or self.motion_blocked() or self.ctl.snapshot()['motion']:continue
            with self.lock:self.motion_busy=True
            temp=None
            try:
                a=self.cfg['autonomous'];m=self.cfg['text_to_vrma'];found=None
                # Do not reuse older files when disposable or when duration can differ.
                if not a['disposable'] and a['motion_cache'] and m['engine']!='ardy':
                    key=' '.join(prompt.casefold().split())
                    for name,p in motion_files().items():
                        if name.startswith('generated/') and ' '.join(str(motion_info(name,p)['description']).casefold().split())==key:found=(name,p);break
                if found:name,p=found;self.log('VRMA キャッシュ: '+prompt)
                else:
                    if a['disposable']:temp=tempfile.TemporaryDirectory(prefix='vrm-body-auto-')
                    t=time.monotonic()
                    r=self.ctl.text_motion.generate(prompt,duration,override=motion_config(self.cfg),api_key=m['api_key'],save=not a['disposable'],preview_dir=temp.name if temp else None)
                    name,p=r['name'],Path(r['path']);self.log(f'VRMA {time.monotonic()-t:.2f}s: {prompt} / duration={duration or m["duration"]}s / 表情={r.get("expressions",[])}')
                if self.valid(epoch,stamp) and not self.motion_blocked() and not self.ctl.snapshot()['motion']:
                    f=self.ctl.submit('motion',autonomous=True,auto_epoch=epoch,auto_stamp=stamp,url=p.as_uri(),name=name,loop=False,fade=.3,speed=1.)
                    # The renderer has loaded all VRMA bytes when it acknowledges playback.
                    # Transfer ownership to the future; never delete while the loader is reading.
                    if temp is not None:
                        f.add_done_callback(lambda _, directory=temp:directory.cleanup());temp=None
                    try:
                        result=f.result(timeout=60)
                        if not result.get('ok'):self.log('VRMA 再生見送り: '+str(result.get('error','')))
                    except TimeoutError:self.log('VRMA 再生応答タイムアウト')
                else:self.log('古い動作は再生せず'+('破棄' if a['disposable'] else '保存')+': '+prompt)
            except Exception as exc:self.log('VRMA エラー: '+type(exc).__name__+' '+str(exc)[:250])
            finally:
                if temp is not None:temp.cleanup()
                with self.lock:self.motion_busy=False
