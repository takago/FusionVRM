import asyncio,json,unittest
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS

class SlowTools:
    def __init__(self):self.started=asyncio.Event();self.cancelled=False
    async def definitions(self):return []
    async def execute(self,item):
        self.started.set()
        try:await asyncio.sleep(30)
        finally:self.cancelled=True

class CancelTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_active_response(self):
        received=[];events=[]
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'response.created','response':{'id':'r'}}))
            received.append(json.loads(await ws.recv()));await ws.send(json.dumps({'type':'response.done','response':{'id':'r','status':'cancelled'}}));await ws.close()
        def event(t,e):
            events.append(e)
            if e['type']=='response.created':t.cancel_response()
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test'},'key',event,lambda *a:None)
            await asyncio.wait_for(t.connect(),5)
        self.assertEqual(received,[{'type':'response.cancel','response_id':'r'}]);self.assertTrue(any(e['type']=='local.response_cancelled' for e in events))
    async def test_cancel_pending_batch_returns_error_without_followup(self):
        tools=SlowTools();received=[];events=[]
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'response.created','response':{'id':'r'}}))
            calls=[dict(type='function_call',status='completed',call_id=cid,name='test',arguments='{}') for cid in ('c1','c2')]
            await ws.send(json.dumps({'type':'response.done','response':{'id':'r','status':'completed','output':calls}}))
            received.extend([json.loads(await ws.recv()),json.loads(await ws.recv())]);await asyncio.sleep(.05);await ws.close()
        def event(t,e):events.append(e)
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test'},'key',event,lambda *a:None,tools=tools)
            task=asyncio.create_task(t.connect());await asyncio.wait_for(tools.started.wait(),3);t.cancel_response();await asyncio.wait_for(task,5)
        self.assertTrue(tools.cancelled);self.assertEqual([e['item']['call_id'] for e in received],['c1','c2']);self.assertTrue(all(json.loads(e['item']['output'])['error']=='cancelled by user' for e in received));self.assertTrue(any(e['type']=='local.response_cancelled' for e in events))
