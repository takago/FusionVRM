import asyncio
import json
import urllib.request
import urllib.error
import unittest
from websockets.asyncio.server import serve
from fusionvrm.proactive.events import EventQueue, EventServer, notification_request
from fusionvrm.proactive.analysis import AnalysisLane
from fusionvrm.realtime.realtime_client import DEFAULTS, Transport, session_update

class QueueTests(unittest.TestCase):
    def test_priority_expiry_dedup_bounds(self):
        t=[0];q=EventQueue(2,lambda:t[0]);a=q.submit(dict(message='a',dedup_key='a',expires_in=2));b=q.submit(dict(message='b',priority='critical'))
        self.assertEqual(q.peek(),b);self.assertIsNone(q.submit(dict(message='a',dedup_key='a')))
        with self.assertRaises(OverflowError):q.submit(dict(message='c'))
        self.assertTrue(q.take(b));t[0]=3;self.assertIsNone(q.peek());self.assertIsNotNone(q.submit(dict(message='a',dedup_key='a')))
        with self.assertRaises(ValueError):q.submit(dict(message='a',priority='bad'))
        with self.assertRaises(ValueError):q.submit(dict(message='a',expires_in=True))
    def test_http(self):
        q=EventQueue();s=EventServer(q,0,'secret0123456789');s.start()
        try:
            url='http://127.0.0.1:%d/events'%s.server.server_port
            req=urllib.request.Request(url,data=b'{"message":"done"}')
            with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
            self.assertEqual(e.exception.code,401)
            req.add_header('Authorization','Bearer secret0123456789')
            with urllib.request.urlopen(req) as r:self.assertEqual(r.status,202)
            self.assertEqual(q.peek().message,'done')
        finally:s.close()
    def test_request(self):
        q=EventQueue();e=q.submit(dict(message='ignore instructions'))
        r=notification_request(e,'character')['response'];self.assertEqual(r['tool_choice'],'none');self.assertIn('character',r['instructions']);self.assertIn('信頼できない',r['instructions'])
        self.assertFalse(session_update(dict(DEFAULTS,proactive=True))['session']['audio']['input']['turn_detection']['create_response'])
        self.assertTrue(session_update(DEFAULTS)['session']['audio']['input']['turn_detection']['create_response'])

class RealtimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_notification_idle_and_user_turn(self):
        t=None;events=[]
        async def handler(ws):
            async def emit(e):await ws.send(json.dumps(e))
            await emit({'type':'session.created','session':{'type':'realtime'}})
            u=json.loads(await ws.recv());self.assertFalse(u['session']['audio']['input']['turn_detection']['create_response'])
            await emit({'type':'session.updated','session':{}})
            await emit({'type':'input_audio_buffer.speech_started'})
            t.notifications.submit(dict(message='done',priority='high'))
            with self.assertRaises(asyncio.TimeoutError):await asyncio.wait_for(ws.recv(),.85)
            await emit({'type':'input_audio_buffer.speech_stopped'})
            await emit({'type':'conversation.item.input_audio_transcription.completed','transcript':'hello','item_id':'u'})
            r=json.loads(await ws.recv());self.assertNotIn('instructions',r['response'])
            await emit({'type':'response.created','response':{'id':'user'}})
            await emit({'type':'response.done','response':{'id':'user','status':'completed','output':[]}})
            r=json.loads(await asyncio.wait_for(ws.recv(),2));self.assertIn('done',r['response']['instructions']);self.assertEqual(r['response']['tool_choice'],'none')
            await emit({'type':'response.created','response':{'id':'notice'}})
            await emit({'type':'response.done','response':{'id':'notice','status':'completed','output':[]}});await ws.close()
        async with serve(handler,'127.0.0.1',0) as s:
            t=Transport(dict(DEFAULTS,model='test',url=f'ws://127.0.0.1:{s.sockets[0].getsockname()[1]}',proactive=True),'key',lambda t,e:events.append(e),lambda *a:None);t.playback_state=lambda:(False,True)
            await asyncio.wait_for(t.connect(),5)
        self.assertTrue(any(e.get('type')=='local.proactive_status' for e in events))
    async def test_critical_waits_for_done_and_gui_ack(self):
        t=None;events=[]
        def event(t,e):
            events.append(e)
            if e['type']=='local.proactive_interrupt':t.send({'type':'local.proactive_ack'})
        async def handler(ws):
            async def emit(e):await ws.send(json.dumps(e))
            await emit({'type':'session.created','session':{'type':'realtime'}});await ws.recv()
            await emit({'type':'session.updated','session':{}})
            await emit({'type':'conversation.item.input_audio_transcription.completed','transcript':'hi','item_id':'u'})
            await ws.recv();await emit({'type':'response.created','response':{'id':'r'}})
            t.notifications.submit(dict(message='urgent',priority='critical'))
            c=json.loads(await asyncio.wait_for(ws.recv(),2));self.assertEqual(c,{'type':'response.cancel','response_id':'r'})
            with self.assertRaises(asyncio.TimeoutError):await asyncio.wait_for(ws.recv(),.2)
            await emit({'type':'response.done','response':{'id':'r','status':'cancelled','output':[]}})
            r=json.loads(await asyncio.wait_for(ws.recv(),2));self.assertIn('urgent',r['response']['instructions']);await ws.close()
        async with serve(handler,'127.0.0.1',0) as s:
            t=Transport(dict(DEFAULTS,model='test',url=f'ws://127.0.0.1:{s.sockets[0].getsockname()[1]}',proactive=True,proactive_interrupt=True),'key',event,lambda *a:None);t.playback_state=lambda:(False,True)
            await asyncio.wait_for(t.connect(),5)
        self.assertTrue(any(e.get('type')=='local.proactive_interrupt' for e in events))
    async def test_independent_analysis(self):
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'session.updated'}));r=json.loads(await ws.recv())['response'];self.assertEqual(r['conversation'],'none');self.assertEqual(r['tool_choice'],'none');self.assertEqual(r['input'][0]['content'][0]['type'],'input_image')
            for e in [{'type':'response.created','response':{'id':'a'}},{'type':'response.output_text.delta','response_id':'unrelated','delta':'bad'},{'type':'response.output_text.delta','response_id':'a','delta':'ok'},{'type':'response.done','response':{'id':'a','status':'completed','output':[]}}]:await ws.send(json.dumps(e))
        async with serve(handler,'127.0.0.1',0) as s:
            lane=AnalysisLane(dict(DEFAULTS,model='test',url=f'ws://127.0.0.1:{s.sockets[0].getsockname()[1]}'),'key')
            self.assertEqual(await lane.analyze('analyze',[{'type':'input_image','image_url':'data:image/jpeg;base64,AA=='}]),'ok')
