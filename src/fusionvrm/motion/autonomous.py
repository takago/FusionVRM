"""Optional local-monitor -> STT -> LLM pipeline. No audio persistence."""
from fusionvrm.core.paths import temporary_motion_dir
from fusionvrm.motion.stream import MotionStream
from fusionvrm.motion.prompt_label import japanese_text, label_for
import io
import json
import math
import queue
import re
import threading
import tempfile
import time
import uuid
import wave
from collections import deque
from pathlib import Path
from urllib.request import Request
from fusionvrm.network.backend_http import read_backend
from fusionvrm.core.config_store import check_url, validate_reasoning_effort
from fusionvrm.core.config_store import motion_config as _motion_config
from fusionvrm.motion.motion_policy import MotionPolicy

from fusionvrm.core.paths import RESOURCES as ROOT
EMOTIONS = ('happy','angry','sad','relaxed','surprised','neutral')
def request_json(url, body, content_type, key, timeout):
    check_url(url)
    headers={'Content-Type':content_type,'Accept':'application/json'}
    if key:headers['Authorization']='Bearer '+key
    data=read_backend(Request(url,data=body,headers=headers,method='POST'),
                      timeout=float(timeout), limit=2*1024*1024, label='LLM/STT API')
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

def interpret(text,cfg,expressions,prompt):
    allowed=[x for x in EMOTIONS if x=='neutral' or x in expressions]
    payload=dict(model=cfg['model'],temperature=cfg['temperature'],stream=False,messages=[{'role':'system','content':prompt+'\n使用可能な表情: '+', '.join(allowed)},{'role':'user','content':json.dumps({'transcript':text},ensure_ascii=False)}])
    effort=validate_reasoning_effort(cfg.get('reasoning_effort','auto'))
    if effort!='auto':payload['reasoning_effort']=effort
    result=request_json(cfg['base_url'].rstrip('/')+'/chat/completions',json.dumps(payload).encode(),'application/json',cfg['api_key'].strip(),cfg['timeout'])
    content=result['choices'][0]['message']['content'].strip()
    if content.startswith('```'):content=re.sub(r'^```(?:json)?\s*|\s*```$','',content,flags=re.I)
    return validate_decision(json.loads(content),allowed)

def validate_decision(d,allowed):
    if not isinstance(d,dict):raise ValueError('LLM output must be a JSON object')
    emotion=d.get('expression','neutral')
    intensity=float(d.get('intensity',.5))
    if not math.isfinite(intensity):raise ValueError('invalid intensity')
    return dict(expression=emotion if emotion in allowed else 'neutral',intensity=max(0.,min(1.,intensity)),motion_ja=japanese_text(d.get('motion_ja')),motion_description=str(d.get('motion_description') or '').strip()[:300],duration=decision_duration(d.get('duration')))


def decision_duration(value):
    if isinstance(value,bool):return None
    try:v=float(value)
    except (TypeError,ValueError):return None
    return max(1.,min(10.,v)) if math.isfinite(v) else None

def motion_frequency_prompt(level):
    return {
        "low":"身体動作は特に必要な場合だけ．普通の発話では空文字列にしてください．",
        "normal":"通常の会話でも意味に合う小さな手や前腕の身振りを積極的に選んでください．首だけの動作に偏らず，説明や挨拶では手を使います．不自然な場合だけ省略します．",
        "high":"短い相づちを除き，発話に合わせて自然な手・前腕の身振りをできるだけ指定してください．普通の説明や会話でも片手または両手を小さく動かします．毎回同じ動作にせず，移動や激しい動作は避けます．"
    }[level]

def select_motion(d,cfg):
    m=cfg['motion_api'];prompt=d['motion_description']
    if not m['enabled'] or not prompt:return None
    if d['expression']!='neutral':prompt+=' Facial expression: '+d['expression']+'.'
    return 'generate',prompt,d.get('duration') or float(m['duration'])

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
        self.cfg=cfg;self.policy=MotionPolicy();self.ctl=ctl;self.notify=notify;self.enabled=bool(cfg['autonomous']['enabled'] and cfg['llm']['enabled']);self.closed=False;self.realtime=False;self.lock=threading.RLock();self.jobs=queue.Queue(maxsize=1);self.motions=queue.Queue(maxsize=1);self.segment=Segmenter(cfg['autonomous'],self.enqueue);self.last_text='';self.last_epoch=-1;self.last_motion=0.;self.motion_busy=False;self.latest=0.;self.prompt=(ROOT/'prompts/emotion.txt').read_text(encoding='utf-8');self.threads=[]
        from fusionvrm.motion.user_motion import UserMotion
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
            if self.enabled and self.cfg['stt']['enabled'] and not self.closed and not self.realtime and not self.ctl.local_lipsync and not getattr(self.ctl,"music_playback",False):self.segment.feed(pcm,voice,now)
    def reset(self):
        with self.lock:self.segment.reset();self.latest=0.
    def monitor_reset(self):
        with self.lock:
            if not self.realtime:self.reset()
    def motion_blocked(self):
        return ((getattr(self.ctl,"continuous_motion",None) is not None and self.ctl.continuous_motion.running()) or
                (getattr(self,"user_motion",None) is not None and self.user_motion.blocked()) or
                bool(getattr(getattr(self.ctl,"text_motion",None),"priority_pending",lambda:False)()))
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
                if self.cfg['autonomous']['motion_enabled'] and self.cfg['motion_api']['enabled']:
                    prompt+='\nARDYモード: 身体動作が必要なら motion_description に感情と具体的な控えめな動作を発話と同じ言語で記述してください．duration は1〜10秒（通常2〜4秒）です．'
                if self.cfg['autonomous']['motion_enabled']:
                    prompt+='\n動作頻度の追加指示（通常指示より優先）: '+motion_frequency_prompt(self.cfg['autonomous']['motion_frequency'])
                d=interpret(text,self.cfg['llm'],self.ctl.snapshot()['expressions'],prompt);self.log(f'LLM {time.monotonic()-t:.2f}s: '+json.dumps(d,ensure_ascii=False))
                if not self.valid(epoch,stamp):continue
                self.last_epoch=epoch;self.last_text=text
                a=self.cfg['autonomous'];e=self.cfg['expression']
                if a['emotion_enabled']:self.ctl.dispatch.emit(dict(op='emotion',autonomous=True,auto_epoch=epoch,auto_stamp=stamp,name=d['expression'],value=d['intensity']*e['intensity'],duration=e['duration'],fade_in=e['fade_in'],fade_out=e['fade_out']))
                if a['motion_enabled'] and not self.motion_blocked() and time.monotonic()-self.last_motion>=a['motion_interval'] and not (self.ctl.snapshot()['motion'] or self.ctl.snapshot().get('motion_loading')):
                    choice=select_motion(d,self.cfg)
                    if not choice:self.log('動作見送り: 動作指定なし，または生成API無効')
                    if choice:
                        kind,prompt,duration=choice
                        with self.lock:
                            if not self.motion_busy:
                                self.last_motion=time.monotonic()
                                ja=d.get('motion_ja','')
                                expression={'happy':'笑顔','angry':'怒った表情','sad':'悲しい表情','relaxed':'穏やかな表情','surprised':'驚いた表情'}.get(d['expression'])
                                if ja and expression:ja+='（'+expression+'）'
                                self.replace(self.motions,(epoch,stamp,prompt,duration,ja))
                            else:self.log('動作見送り: 生成中')
                elif a['motion_enabled']:
                    self.log('動作見送り: 再生中' if self.ctl.snapshot()['motion'] else '動作見送り: 生成間隔の制限')
            except Exception as exc:self.log('自律解析エラー: '+type(exc).__name__+' '+str(exc)[:250])
    def motion_work(self):
        while not self.closed:
            try:epoch,stamp,prompt,duration,ja=self.motions.get(timeout=.2)
            except queue.Empty:continue
            if not self.valid(epoch,stamp) or self.motion_blocked() or self.ctl.snapshot()['motion'] or self.ctl.snapshot().get('motion_loading'):continue
            with self.lock:self.motion_busy=True
            temp=None
            try:
                a=self.cfg['autonomous'];m=self.cfg['motion_api']
                r=None
                policy=getattr(self,'policy',None) or MotionPolicy()
                if policy.generate_allowed(self.cfg):
                    temp=temporary_motion_dir(prefix='fusionvrm-auto-')
                    try:
                        t=time.monotonic()
                        options={}
                        if m.get('stream'):
                            def check():
                                if self.closed or not self.enabled or self.motion_blocked():raise RuntimeError('Motion superseded')
                            options['playback']=MotionStream(self.ctl.submit,check,autonomous=True,auto_epoch=epoch,auto_stamp=stamp,motion_prompt=label_for(prompt,ja))
                        r=self.ctl.text_motion.generate(prompt,duration,override=_motion_config(self.cfg),api_key=m['api_key'],save=False,preview_dir=temp.name,autonomous=True,**options)
                        self.log(f'VRMA 生成成功 {time.monotonic()-t:.2f}s: {prompt}')
                    except Exception as exc:
                        self.log('生成失敗: '+str(exc)[:200])
                if r is None or r.get("streamed"):continue
                name,p=r['name'],Path(r['path'])
                if self.valid(epoch,stamp) and not self.motion_blocked() and not (self.ctl.snapshot()['motion'] or self.ctl.snapshot().get('motion_loading')):
                    f=self.ctl.submit('motion',autonomous=True,auto_epoch=epoch,auto_stamp=stamp,motion_prompt=label_for(r.get('prompt') or prompt,ja),url=p.as_uri(),name=name,loop=False,fade=.6,speed=1.)
                    # The renderer has loaded all VRMA bytes when it acknowledges playback.
                    # Transfer ownership to the future; never delete while the loader is reading.
                    if temp is not None:
                        f.add_done_callback(lambda _, directory=temp:directory.cleanup());temp=None
                    try:
                        result=f.result(timeout=60)
                        if not result.get('ok'):self.log('VRMA 再生見送り: '+str(result.get('error','')))
                    except TimeoutError:self.log('VRMA 再生応答タイムアウト')
                else:self.log('古い動作は再生せず破棄'+': '+prompt)
            except Exception as exc:self.log('VRMA エラー: '+type(exc).__name__+' '+str(exc)[:250])
            finally:
                if temp is not None:temp.cleanup()
                with self.lock:self.motion_busy=False
