"""Gateway Realtime protocol and bounded background WebSocket transport."""
import asyncio
import base64
import json
import queue
import threading
from realtime_preferences import DEFAULT_PROMPT
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

DEFAULTS = dict(url='wss://localhost:18765/v1/realtime', model='', voice='', api_key='', instructions=DEFAULT_PROMPT, interrupt=True, mute_playback=True, aec=True, aec_delay=0, gestures=True, threshold=.5, speech_start_ms=160, prefix_padding_ms=300, silence_duration_ms=400)

def endpoint(url, model):
    p=urlsplit(url.strip())
    if p.scheme not in ('ws','wss') or not p.hostname or p.username or p.password or p.fragment:
        raise ValueError('ws:// または wss:// の接続先を指定してください')
    if not model.strip(): raise ValueError('Realtimeモデルを指定してください')
    return urlunsplit((p.scheme,p.netloc,p.path or '/v1/realtime',urlencode([(k,v) for k,v in parse_qsl(p.query) if k!='model']+[('model',model.strip())]),''))

def session_update(cfg):
    td={k:cfg[k] for k in ('threshold','speech_start_ms','prefix_padding_ms','silence_duration_ms')}
    td.update(type='server_vad',create_response=True,interrupt_response=cfg['interrupt'])
    session=dict(type='realtime',instructions=cfg['instructions'],audio={'input':{'turn_detection':td,'transcription':{'language':'ja'}}})
    if cfg['voice'].strip():session['audio']['output']={'voice':cfg['voice'].strip()}
    return {'type':'session.update','session':session}

class Transport:
    def __init__(self,cfg,key,event,finished):
        self.cfg=cfg;self.key=key;self.event=event;self.finished=finished
        self.url=endpoint(cfg['url'],cfg['model']);self.out=queue.Queue(64);self.stop_event=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True)
    def start(self):self.thread.start()
    def stop(self):self.stop_event.set()
    def send(self,event):
        if not self.stop_event.is_set():self.out.put_nowait(event)
    def audio(self,pcm):self.send({'type':'input_audio_buffer.append','audio':base64.b64encode(pcm).decode('ascii')})
    def run(self):
        error='切断しました'
        try:asyncio.run(self.connect())
        except Exception as e:error='接続終了: '+type(e).__name__  # avoid leaking credentials
        finally:self.finished(self,error)
    async def connect(self):
        from websockets.asyncio.client import connect
        async def exchange():
            async with connect(self.url,additional_headers={'Authorization':'Bearer '+self.key},open_timeout=10,close_timeout=1,max_size=4*1024*1024) as ws:
                async def receive():
                    async for raw in ws:
                        e=json.loads(raw)
                        if e.get('type')=='session.created':
                            if e.get('session',{}).get('type')!='realtime':raise ValueError('ASR-only model')
                            await ws.send(json.dumps(session_update(self.cfg)))
                        self.event(self,e)
                async def send():
                    while True:
                        try:e=self.out.get_nowait()
                        except queue.Empty:await asyncio.sleep(.01);continue
                        await ws.send(json.dumps(e))
                tasks=[asyncio.create_task(receive()),asyncio.create_task(send())]
                try:
                    done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
                    for t in done:t.result()
                finally:
                    for t in tasks:t.cancel()
                    await asyncio.gather(*tasks,return_exceptions=True)
        task=asyncio.create_task(exchange())
        try:
            while not task.done() and not self.stop_event.is_set():await asyncio.sleep(.05)
            if task.done():await task
        finally:
            task.cancel();await asyncio.gather(task,return_exceptions=True)
