"""Independent text/vision inference lane. Never feeds main chat or audio."""
import asyncio
import json
import uuid
from fusionvrm.realtime.realtime_client import endpoint
from fusionvrm.network.system_proxy import resolve_proxy

class AnalysisLane:
    def __init__(self, cfg, key):
        self.url=endpoint(cfg['url'],cfg['model']);self.key=key
        self.proxy,_=resolve_proxy(self.url)
        self.lock=asyncio.Lock()

    async def analyze(self, instructions, content, timeout=30):
        # Separate connection AND out-of-band response. Unsupported servers fail
        # this request only. No automatic fallback to the main conversation.
        if self.lock.locked(): raise RuntimeError('analysis busy')
        async with self.lock:
            return await asyncio.wait_for(self._request(instructions,content),timeout)

    async def _request(self, instructions, content):
        from websockets.asyncio.client import connect
        async with connect(self.url,proxy=self.proxy,additional_headers={'Authorization':'Bearer '+self.key},open_timeout=10,close_timeout=1,max_size=4*1024*1024) as ws:
            e=json.loads(await ws.recv())
            if e.get('type')!='session.created': raise RuntimeError('analysis session unavailable')
            await ws.send(json.dumps({'type':'session.update','session':{'type':'realtime','output_modalities':['text'],'audio':{'input':{'turn_detection':None}},'tools':[],'tool_choice':'none'}}))
            while True:
                e=json.loads(await ws.recv())
                if e.get('type')=='error': raise RuntimeError('analysis session rejected')
                if e.get('type')=='session.updated': break
            response={'conversation':'none','output_modalities':['text'],'tool_choice':'none','tools':[],'instructions':instructions,'input':[{'type':'message','role':'user','content':content}]}
            await ws.send(json.dumps({'type':'response.create','event_id':'evt_'+uuid.uuid4().hex,'response':response}))
            rid=None;parts=[];size=0
            async for raw in ws:
                e=json.loads(raw);kind=e.get('type')
                if kind=='error': raise RuntimeError('analysis rejected')
                if kind=='response.created':
                    if rid is not None: raise RuntimeError('unexpected analysis response')
                    rid=e['response']['id']
                elif kind=='response.output_text.delta' and rid and e.get('response_id')==rid:
                    part=e.get('delta','');size+=len(part)
                    if size>16000: raise RuntimeError('analysis output limit')
                    parts.append(part)
                elif kind=='response.done' and rid and e.get('response',{}).get('id')==rid:
                    r=e['response']
                    if r.get('status')!='completed' or any(x.get('type')=='function_call' for x in r.get('output',[])): raise RuntimeError('analysis failed')
                    if any(x.get('type')=='mcp_call' for x in r.get('output',[])):raise RuntimeError('unexpected MCP call in tool-free analysis')
                    if not parts:
                        parts=[c.get('text','') for item in r.get('output',[]) for c in item.get('content',[]) if c.get('type')=='output_text']
                    result=''.join(parts)
                    if len(result)>16000: raise RuntimeError('analysis output limit')
                    return result
            raise RuntimeError('analysis disconnected')
