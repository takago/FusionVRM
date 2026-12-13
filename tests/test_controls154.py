import asyncio
import json
import queue
import unittest
from websockets.asyncio.server import serve
from fusionvrm.realtime.events import EventQueue
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS
from fusionvrm.realtime.outbox import Outbox

class ControlTests(unittest.TestCase):
    def test_discard_audio_preserves_control_order(self):
        q=Outbox();a={'type':'input_audio_buffer.append'};b={'type':'response.create'};c={'type':'conversation.item.create'}
        for e in (a,b,a,c,a):q.put_nowait(e)
        q.discard_audio();self.assertEqual(q.diagnostics()['audio'],0)
        self.assertEqual([q.get_nowait(),q.get_nowait()],[b,c])
        with self.assertRaises(queue.Empty):q.get_nowait()
    def test_queue_snapshot_and_received(self):
        clock=[0];received=[];q=EventQueue(clock=lambda:clock[0],on_received=received.append)
        a=q.submit({'message':'a','expires_in':1,'dedup_key':'x'});self.assertEqual(q.snapshot(),(a,));self.assertEqual(received,[a]);self.assertIsNone(q.submit({'message':'a','dedup_key':'x'}));clock[0]=2;self.assertEqual(q.snapshot(),())
    def test_mic_gate(self):
        t=Transport(dict(DEFAULTS,model='test'),'key',lambda *_:None,lambda *_:None)
        t.audio(b'first');t.set_mic_muted(True);t.audio(b'private');self.assertEqual(t.out.diagnostics()['audio'],0);self.assertEqual(t.out.get_nowait(),{'type':'local.mic_clear'});t.set_mic_muted(False);t.audio(b'next');self.assertEqual(t.out.diagnostics()['audio'],1)

class MuteWireTests(unittest.IsolatedAsyncioTestCase):
    async def test_mute_clear_keeps_notification_lane(self):
        t=None;events=[]
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'session.updated'}))
            first=json.loads(await asyncio.wait_for(ws.recv(),2));self.assertEqual(first['type'],'input_audio_buffer.clear')
            await ws.send(json.dumps({'type':'input_audio_buffer.cleared'}))
            notice=json.loads(await asyncio.wait_for(ws.recv(),3));self.assertEqual(notice['type'],'response.create');self.assertIn('test notice',notice['response']['instructions'])
            await ws.send(json.dumps({'type':'response.created','response':{'id':'n'}}));await ws.send(json.dumps({'type':'response.done','response':{'id':'n','status':'completed','output':[]}}));await ws.close()
        def on_event(_,e):
            events.append(e)
            if e['type']=='session.updated':
                t.audio(b'queued');t.set_mic_muted(True);t.audio(b'private');t.notifications.submit({'message':'test notice','priority':'high'})
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','media_notifications':True,'model':'test'},'key',on_event,lambda *_:None);t.playback_state=lambda:(False,True)
            await asyncio.wait_for(t.connect(),5)
        self.assertTrue(any(e['type']=='local.job_notice_received' for e in events));self.assertFalse(t.notice_active)
