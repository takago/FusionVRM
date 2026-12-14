import asyncio
import json
import unittest
from types import SimpleNamespace
from fusionvrm.mcp.realtime_tools import LocalTools, ToolTurns
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS, session_update, text_turn

class Registry:
    def __init__(self):self.calls=[]
    async def list_tools(self):
        return [SimpleNamespace(name=n,description=n,inputSchema={'type':'object','properties':{'html':{'type':'string'},'prompt':{'type':'string'},'save':{'type':'boolean'},'play':{'type':'boolean'}}}) for n in ('board_show_html','generate_motion','load_character','list_motions','search_motions','play_motion')]
    async def call_tool(self,name,args):
        self.calls.append((name,args));return ([],{'ok':True})

def call(cid='c1',name='board_show_html',args='{"html":"<h1>Python</h1>"}'):
    return dict(type='function_call',status='completed',call_id=cid,name=name,arguments=args)

class ToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_schema_and_policy(self):
        r=Registry();t=LocalTools(r);defs=await t.definitions();self.assertEqual({x['name'] for x in defs},{'board_show_html','generate_motion'})
        self.assertNotIn('save',next(x for x in defs if x['name']=='generate_motion')['parameters']['properties'])
        self.assertTrue(json.loads(await t.execute(call()))['ok'])
        for item in (call(name='load_character'),call(name='list_motions'),call(name='search_motions'),call(name='play_motion'),call(args='[]'),call(name='generate_motion',args='{"save":true}'),call(args=json.dumps({'html':'x'*(512*1024+1)}))):
            self.assertFalse(json.loads(await t.execute(item))['ok'])
        await t.execute(call(name='generate_motion',args='{"prompt":"wave"}'))
        self.assertEqual(r.calls[-1][1],{'prompt':'wave','save':False,'play':True})
        self.assertEqual(len(r.calls),2)
    async def test_batch_dedup_and_cancel(self):
        t=LocalTools(Registry());await t.definitions();turns=ToolTurns(t)
        e={'response':{'status':'cancelled','output':[call()]}};self.assertEqual(turns.collect(e),[])
        e['response']['status']='completed';e['response']['output'] += [call(),call('c2')]
        batch=turns.collect(e);self.assertEqual(len(batch),2);self.assertEqual(turns.collect(e),[])
        out=[x async for x in turns.outputs(batch)];self.assertEqual([x['item']['call_id'] for x in out],['c1','c2'])
    async def test_mock_realtime_both_modalities(self):
        from websockets.asyncio.server import serve
        for voice in (False,True):
            registry=Registry();received=[];events=[]
            async def handler(ws):
                await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}))
                received.append(json.loads(await ws.recv()))
                await ws.send(json.dumps({'type':'session.updated'}))
                received.extend([json.loads(await ws.recv()),json.loads(await ws.recv())])
                await ws.send(json.dumps({'type':'response.created','response':{'id':'r1'}}))
                await ws.send(json.dumps({'type':'response.done','response':{'id':'r1','status':'completed','output':[call(),call('c2')]}}))
                received.extend([json.loads(await ws.recv()) for _ in range(3)])
                await ws.send(json.dumps({'type':'response.done','response':{'id':'r2','status':'completed','output':[]}}))
                await ws.close()
            def event(t,e):
                events.append(e)
                if e['type']=='session.updated':
                    for msg in text_turn('Python',voice):t.send(msg)
            async with serve(handler,'127.0.0.1',0) as server:
                port=server.sockets[0].getsockname()[1]
                cfg={**DEFAULTS,'model':'test','url':f'ws://127.0.0.1:{port}/v1/realtime','text_test':True}
                t=Transport(cfg,'key',event,lambda *a:None,tools=LocalTools(registry));await asyncio.wait_for(t.connect(),5)
            self.assertEqual(received[0]['session']['tool_choice'],'auto');self.assertEqual(len(registry.calls),2)
            self.assertEqual([x['item']['call_id'] for x in received[3:5]],['c1','c2'])
            self.assertEqual(received[5]['response']['output_modalities'],['audio' if voice else 'text'])
            self.assertTrue(any(e.get('local_tools_pending') for e in events))
    def test_disabled_compatibility(self):
        self.assertNotIn('tools',session_update(DEFAULTS)['session'])
        self.assertIn('必ず音声回答',session_update(DEFAULTS,[{'name':'show_message'}])['session']['instructions'])


class MotionReplyTest(unittest.TestCase):
    def test_motion_reply(self):
        from fusionvrm.mcp.realtime_tools import normalize_result
        instructions=session_update(DEFAULTS,[{'name':'generate_motion'}])['session']['instructions']
        self.assertIn('進捗を実況せず',instructions)
        self.assertNotIn('検索，モーション生成，ボード操作',instructions)
        ack={'ok':True,'status':'queued','task_id':'abc','message':'old announcement'}
        self.assertEqual(normalize_result(ack,'generate_motion'),{'ok':True,'status':'queued','task_id':'abc'})
        self.assertEqual(normalize_result(ack,'generate_music')['message'],'old announcement')
        self.assertFalse(normalize_result({'ok':False},'generate_motion')['ok'])
