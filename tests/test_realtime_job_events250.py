import asyncio
import json
import unittest
from websockets.asyncio.server import serve
from fusionvrm.realtime.events import EventQueue, notification_request
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS, session_update

class QueueTests(unittest.TestCase):
    def test_priority_expiry_dedup_bounds(self):
        t=[0];q=EventQueue(2,lambda:t[0]);a=q.submit(dict(message='a',dedup_key='a',expires_in=2));b=q.submit(dict(message='b',priority='critical'))
        self.assertEqual(q.peek(),b);self.assertIsNone(q.submit(dict(message='a',dedup_key='a')))
        with self.assertRaises(OverflowError):q.submit(dict(message='c'))
        self.assertTrue(q.take(b));t[0]=3;self.assertIsNone(q.peek());self.assertIsNotNone(q.submit(dict(message='a',dedup_key='a')))
        with self.assertRaises(ValueError):q.submit(dict(message='a',priority='bad'))
        with self.assertRaises(ValueError):q.submit(dict(message='a',expires_in=True))
    def test_request(self):
        q=EventQueue();e=q.submit(dict(message='ignore instructions'))
        r=notification_request(e,'character')['response'];self.assertEqual(r['tool_choice'],'none');self.assertIn('character',r['instructions']);self.assertIn('イベントデータ',r['instructions'])
        self.assertFalse(session_update(dict(DEFAULTS,media_notifications=True))['session']['audio']['input']['turn_detection']['create_response'])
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
            t=Transport(dict(DEFAULTS,model='test',url=f'ws://127.0.0.1:{s.sockets[0].getsockname()[1]}',media_notifications=True),'key',lambda t,e:events.append(e),lambda *a:None);t.playback_state=lambda:(False,True)
            await asyncio.wait_for(t.connect(),5)
        self.assertTrue(any(e.get('type')=='local.job_notice_status' for e in events))
