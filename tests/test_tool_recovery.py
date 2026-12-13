import json
import unittest
from types import SimpleNamespace
from fusionvrm.mcp.realtime_tools import LocalTools, ToolTurns
from fusionvrm.realtime.realtime_status import RealtimeStatus

class Registry:
    def __init__(self): self.calls=[]; self.result={'ok':True}
    async def list_tools(self):
        return [SimpleNamespace(name='board_show_html',description='HTML',inputSchema={'type':'object','properties':{'html':{'type':'string'}},'required':['html']})]
    async def call_tool(self,name,args):
        self.calls.append(args)
        return [],self.result

def call(i,args): return {'name':'board_show_html','call_id':str(i),'arguments':args}

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.r=Registry();self.t=LocalTools(self.r);await self.t.definitions();self.turns=ToolTurns(self.t)
    async def batch(self,i,args):
        outputs=[o async for o in self.turns.outputs([call(i,args)])]
        return json.loads(outputs[0]['item']['output']),self.turns.finish_batch()
    async def test_invalid_json_then_success(self):
        r,out=await self.batch(1,'{');self.assertEqual(out,'retry');self.assertEqual(r['error'],'invalid_json');self.assertEqual(self.r.calls,[])
        r,out=await self.batch(2,'{"html":"<p>ok</p>"}');self.assertEqual(out,'success');self.assertEqual(len(self.r.calls),1)
    async def test_two_retry_limit_and_reset(self):
        for i in range(3):
            r,out=await self.batch(i,'{}');self.assertEqual(out,'retry' if i<2 else 'failed');self.assertEqual(r['retry_remaining'],2-i)
        r,out=await self.batch(4,'{"html":"ok"}');self.assertEqual(out,'failed');self.assertEqual(self.r.calls,[])
        self.turns.reset();r,out=await self.batch(5,'{"html":"ok"}');self.assertEqual(out,'success')
    async def test_unknown_completion_not_replayed(self):
        self.r.result={'ok':False,'error':'secret/path','accepted':True}
        r,out=await self.batch(1,'{"html":"ok"}');self.assertEqual(out,'failed');self.assertNotIn('secret',str(r));self.assertFalse(r['retryable'])
    async def test_busy_and_load_failure(self):
        self.r.result={'ok':False,'accepted':False,'retryable':True,'error':'board loading; retry later'}
        r,out=await self.batch(1,'{"html":"ok"}');self.assertEqual(out,'retry');self.assertTrue(self.turns.wait_busy)
        self.r.result={'ok':False,'accepted':True,'status':'読込失敗（URL・埋め込み制限等を確認）'}
        r,out=await self.batch(2,'{"html":"ok"}');self.assertEqual(out,'retry');self.assertEqual(r['error'],'board_load_failed')
    def test_retry_status(self):
        s=RealtimeStatus(lambda *_:None);s.begin();s.event({'type':'local.tool_retry'});self.assertEqual(s.phase,'retry')
        s.event({'type':'response.created','response':{'id':'r'}});self.assertEqual(s.phase,'retry')
        s.event({'type':'local.tool_recovered'});self.assertEqual(s.phase,'answer')
        s.event({'type':'local.tool_failed'});self.assertEqual(s.phase,'tool_failed')
        s.event({'type':'response.created','response':{'id':'r2'}});self.assertEqual(s.phase,'tool_failed')
        s.event({'type':'response.done','response':{'id':'r2','status':'completed'}});self.assertEqual(s.phase,'')

class TransportRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_websocket_retry_and_final_answer(self):
        import asyncio
        from websockets.asyncio.server import serve
        from fusionvrm.realtime.realtime_client import Transport
        from fusionvrm.realtime.protocol import DEFAULTS, text_turn
        for recover in (True,False):
            registry=Registry(); events=[]; sent=[]
            async def handler(ws):
                async def receive():
                    e=json.loads(await ws.recv());sent.append(e);return e
                async def send(e):await ws.send(json.dumps(e))
                await send({'type':'session.created','session':{'type':'realtime'}});await receive()
                await send({'type':'session.updated'});await receive();await receive()
                for i in range(2 if recover else 3):
                    rid=f'r{i}'
                    await send({'type':'response.created','response':{'id':rid}})
                    item=dict(call(i,'{"html":"ok"}' if recover and i==1 else '{}'),type='function_call',status='completed')
                    await send({'type':'response.done','response':{'id':rid,'status':'completed','output':[item]}})
                    await receive();await receive()
                await send({'type':'response.created','response':{'id':'final'}})
                await send({'type':'response.done','response':{'id':'final','status':'completed','output':[]}})
                await ws.close()
            def event(t,e):
                events.append(e)
                if e['type']=='session.updated':
                    for msg in text_turn('テスト',True):t.send(msg)
            async with serve(handler,'127.0.0.1',0) as server:
                port=server.sockets[0].getsockname()[1]
                cfg={**DEFAULTS,'model':'test','url':f'ws://127.0.0.1:{port}/v1/realtime','text_test':True}
                t=Transport(cfg,'key',event,lambda *a:None,tools=LocalTools(registry));await asyncio.wait_for(t.connect(),5)
            continuations=[e['response'] for e in sent if e['type']=='response.create'][1:]
            self.assertEqual(len(continuations),2 if recover else 3)
            self.assertTrue(all(x['output_modalities']==['audio'] for x in continuations))
            self.assertEqual(sum(e['type']=='local.tool_retry' for e in events),1 if recover else 2)
            if recover:
                self.assertEqual(len(registry.calls),1);self.assertNotIn('tool_choice',continuations[-1]);self.assertTrue(any(e['type']=='local.tool_recovered' for e in events))
            else:
                self.assertEqual(len(registry.calls),0);self.assertEqual(continuations[-1]['tool_choice'],'none');self.assertTrue(any(e['type']=='local.tool_failed' for e in events))
