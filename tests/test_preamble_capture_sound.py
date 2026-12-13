import asyncio,json,threading,unittest
from websockets.asyncio.server import serve
from fusionvrm.realtime.preamble import PlaybackGate
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS
from fusionvrm.vision.capture_sound import capture_pcm

class Audio:
    playing=True
    def state(self):return self.playing,0
    def output_latency(self):return .1

class GateTests(unittest.TestCase):
    def test_drain_and_latency(self):
        g=PlaybackGate();e=threading.Event();a=Audio();g.arm(e)
        g.tick(a,1);self.assertFalse(e.is_set());a.playing=False
        g.tick(a,2);g.tick(a,2.05);self.assertFalse(e.is_set())
        g.tick(a,2.11);self.assertTrue(e.is_set())
    def test_cancel(self):
        g=PlaybackGate();e=threading.Event();g.arm(e);g.clear();g.tick(None,4);self.assertFalse(e.is_set())
    def test_sound(self):
        data=capture_pcm();self.assertEqual(len(data),10560);self.assertTrue(any(data))

class Tools:
    def __init__(self):self.started=asyncio.Event()
    async def definitions(self):return []
    async def execute(self,item):self.started.set();return '{"ok":true}'

class TransportGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_waits_for_playback(self):
        tools=Tools();gates=[];received=[]
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'response.created','response':{'id':'r'}}))
            await ws.send(json.dumps({'type':'response.done','response':{'id':'r','status':'completed','output':[{'type':'function_call','name':'test','call_id':'c','arguments':'{}'}]}}))
            received.extend([json.loads(await ws.recv()),json.loads(await ws.recv())]);await ws.close()
        def event(t,e):
            if e.get('local_playback_gate'):gates.append(e['local_playback_gate'])
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'local_preamble_gate':True,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test'},'key',event,lambda *a:None,tools=tools)
            task=asyncio.create_task(t.connect())
            for _ in range(100):
                if gates:break
                await asyncio.sleep(.01)
            self.assertTrue(gates);await asyncio.sleep(.08);self.assertFalse(tools.started.is_set());gates[0].set()
            await asyncio.wait_for(task,5)
        self.assertTrue(tools.started.is_set());self.assertEqual([e['type'] for e in received],['conversation.item.create','response.create'])
