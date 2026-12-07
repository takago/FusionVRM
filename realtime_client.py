"""Gateway Realtime protocol and bounded background WebSocket transport."""
import asyncio
import base64
import json
import queue
import threading
from realtime_preferences import DEFAULT_PROMPT
from system_proxy import resolve_proxy
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

DEFAULTS = dict(url='wss://localhost:18765/v1/realtime', model='', voice='', api_key='', instructions=DEFAULT_PROMPT, interrupt=True, mute_playback=True, aec=True, aec_delay=0, threshold=.5, speech_start_ms=160, prefix_padding_ms=300, silence_duration_ms=400)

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
    if cfg.get('text_test'):
        session['audio']['input']['turn_detection']=None
        session['output_modalities']=['text']
    if cfg['voice'].strip():session['audio']['output']={'voice':cfg['voice'].strip()}
    return {'type':'session.update','session':session}

def text_turn(text, audio=False):
    text=text.strip()
    if not text:raise ValueError('テキストを入力してください')
    return [dict(type='conversation.item.create',item=dict(type='message',role='user',content=[dict(type='input_text',text=text)])),dict(type='response.create',response=dict(output_modalities=['audio' if audio else 'text']))]

def connection_error(exc):
    # Never display raw exception messages, headers, URLs or proxy credentials.
    from websockets.exceptions import InvalidProxyStatus, InvalidStatus
    name=type(exc).__name__
    if isinstance(exc, (InvalidProxyStatus, InvalidStatus)):
        code=exc.response.status_code
        if isinstance(exc, InvalidProxyStatus):
            hint={403:'プロキシが接続を拒否しました（接続先・ポート制限を確認）',407:'プロキシ認証が必要です',502:'プロキシから接続先に到達できません',503:'プロキシが利用できません'}.get(code,'システムプロキシの設定・接続制限を確認してください')
            return f'接続終了: {name} (HTTP {code}) - {hint}'
        return f'接続終了: {name} (HTTP {code}) - Realtime APIの接続設定を確認してください'
    return '接続終了: '+name

class Transport:
    def __init__(self,cfg,key,event,finished):
        self.cfg=cfg;self.key=key;self.event=event;self.finished=finished
        self.url=endpoint(cfg['url'],cfg['model']);self.out=queue.Queue(64);self.stop_event=threading.Event()
        self.proxy,self.proxy_diagnostic=resolve_proxy(self.url)
        self.thread=threading.Thread(target=self.run,daemon=True)
    def start(self):
        print("Realtime proxy: "+self.proxy_diagnostic,flush=True)
        self.thread.start()
    def stop(self):self.stop_event.set()
    def send(self,event):
        if not self.stop_event.is_set():self.out.put_nowait(event)
    def audio(self,pcm):self.send({'type':'input_audio_buffer.append','audio':base64.b64encode(pcm).decode('ascii')})
    def run(self):
        error='切断しました'
        try:asyncio.run(self.connect())
        except Exception as e:error=connection_error(e)+" ["+self.proxy_diagnostic+"]"
        finally:self.finished(self,error)
    async def connect(self):
        from websockets.asyncio.client import connect
        async def exchange():
            # Apply the desktop proxy resolved on the GUI thread.
            async with connect(self.url,proxy=self.proxy,additional_headers={'Authorization':'Bearer '+self.key},open_timeout=10,close_timeout=1,max_size=4*1024*1024) as ws:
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
