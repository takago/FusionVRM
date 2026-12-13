import asyncio
import json
import threading
import time
import unittest
from collections import deque
from websockets.asyncio.server import serve
from fusionvrm.audio.chat_capture import ChatCapture
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS
from fusionvrm.realtime.outbox import Outbox

class CaptureTests(unittest.TestCase):
    def test_capture_worker_continuous_and_ready_gate(self):
        class Audio:
            def check(self): pass
            def read(self): return b'\x01\x00'*768
            def state(self): return False, 0
        class Filter:
            calls=0
            def process(self,raw): self.calls+=1;return raw
        class TransportStub:
            chunks=[]
            def audio(self,raw): self.chunks.append(raw)
            def stop(self): pass
        f,t=Filter(),TransportStub();w=ChatCapture(Audio(),f,t)
        w.start()
        try:
            time.sleep(.05);self.assertGreater(f.calls,0);self.assertFalse(t.chunks)
            w.ready.set();time.sleep(.05);self.assertTrue(t.chunks)
            self.assertTrue(all(len(x)==1536 for x in t.chunks))
        finally:self.assertTrue(w.close())
    def test_cancel_overtakes_audio_not_controls(self):
        q=Outbox();a={'type':'input_audio_buffer.append'};c={'type':'local.cancel_response'};r={'type':'response.create'}
        q.put_nowait(a);q.put_nowait(a);q.put_nowait(c)
        self.assertEqual(q.get_nowait(),c);self.assertEqual(q.get_nowait(),a);self.assertEqual(q.get_nowait(),a)
        for x in (a,r,a,c):q.put_nowait(x)
        self.assertEqual([q.get_nowait() for _ in range(4)],[a,r,c,a])

class CameraTools:
    async def definitions(self):return [{'name':'camera_capture','type':'function','parameters':{'type':'object'}}]
    async def execute(self,item):raise AssertionError('must not execute timed-out tool')

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def run_session(self,handler,tools=None,**cfg):
        events=[]
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test',**cfg},'key',lambda t,e:events.append(e),lambda *a:None,tools=tools)
            await asyncio.wait_for(t.connect(),5)
        return events
    async def test_rejected_create_does_not_block_next_audio_turn(self):
        received=[]
        async def handler(ws):
            async def send(e):await ws.send(json.dumps(e))
            await send({'type':'session.created','session':{'type':'realtime'}});await ws.recv()
            for i in range(2):
                await send({'type':'conversation.item.input_audio_transcription.completed','transcript':'hello','item_id':str(i)})
                r=json.loads(await ws.recv());received.append(r)
                if i==0:await send({'type':'error','error':{'event_id':r['event_id'],'message':'rejected'}})
            await send({'type':'response.created','response':{'id':'ok'}})
            await send({'type':'response.done','response':{'id':'ok','status':'completed','output':[]}});await ws.close()
        await self.run_session(handler,CameraTools(),interrupt=False)
        self.assertEqual([x['type'] for x in received],['response.create','response.create'])
    async def test_timeout_allows_next_turn(self):
        async def handler(ws):
            async def send(e):await ws.send(json.dumps(e))
            await send({'type':'session.created','session':{'type':'realtime'}});await ws.recv()
            await send({'type':'conversation.item.input_audio_transcription.completed','transcript':'first','item_id':'1'})
            self.assertEqual(json.loads(await ws.recv())['type'],'response.create')
            self.assertEqual(json.loads(await ws.recv())['type'],'response.cancel')
            await send({'type':'conversation.item.input_audio_transcription.completed','transcript':'next','item_id':'2'})
            self.assertEqual(json.loads(await ws.recv())['type'],'response.create');await ws.close()
        events=await self.run_session(handler,CameraTools(),interrupt=False,response_start_timeout=.1)
        self.assertTrue(any(e.get('reason')=='timeout' for e in events))
    async def test_preamble_timeout_returns_failure_and_final_response(self):
        class Tools:
            async def definitions(self):return []
            async def execute(self,item):raise AssertionError('must not execute')
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'response.created','response':{'id':'r'}}))
            await ws.send(json.dumps({'type':'response.done','response':{'id':'r','status':'completed','output':[{'type':'function_call','name':'test','call_id':'c','arguments':'{}'}]}}))
            result=json.loads(await ws.recv());self.assertEqual(json.loads(result['item']['output'])['error'],'preamble_playback_timeout')
            follow=json.loads(await ws.recv());self.assertEqual(follow['response']['tool_choice'],'none');await ws.close()
        events=await self.run_session(handler,Tools(),local_preamble_gate=True,preamble_timeout=.05)
        self.assertTrue(any(e['type']=='local.tool_failed' for e in events))

class MotionPriorityTests(unittest.TestCase):
    def test_autonomous_cannot_take_reserved_lane(self):
        import tempfile
        from pathlib import Path
        from fusionvrm.motion.text_motion import TextMotion
        with tempfile.TemporaryDirectory() as d:
            m=TextMotion(Path(d)/'config.json',Path(d)/'motions')
            m.begin_priority();m.begin_priority()
            with self.assertRaisesRegex(RuntimeError,'Explicit motion pending'):
                m.generate('wave',autonomous=True)
            m.end_priority();self.assertTrue(m.priority_pending())
            m.end_priority();self.assertFalse(m.priority_pending())
