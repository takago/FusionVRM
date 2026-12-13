"""WebSocket regressions for missing speech events and text acceptance ordering."""
import asyncio
import json
import unittest
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def scenario(self, first_event, manual=False):
        events = []
        async def handler(ws):
            async def emit(e):
                await ws.send(json.dumps(e))
            async def read():
                return json.loads(await asyncio.wait_for(ws.recv(), 3))
            await emit({'type':'session.created','session':{'type':'realtime'}})
            await read()
            await emit({'type':'session.updated'})
            await emit({'type':first_event})
            if manual:
                self.assertEqual((await read())['type'],'response.cancel')
                self.assertEqual((await read())['type'],'input_audio_buffer.clear')
            self.assertEqual((await read())['type'],'input_audio_buffer.clear')
            self.assertEqual((await read())['item']['content'][0]['text'],'次の入力')
            self.assertEqual((await read())['type'],'response.create')
            await emit({'type':'response.created','response':{'id':'r'}})
            await emit({'type':'response.done','response':{'id':'r','status':'completed','output':[]}})
            await ws.close()
        def event(t,e):
            events.append(e)
            if manual and e['type']==first_event:
                t.cancel_response()
            if e['type']==('local.response_cancelled' if manual else 'local.input_expired'):
                t.send({'type':'local.text_turn','text':'次の入力'})
        async with serve(handler,'127.0.0.1',0) as server:
            cfg={**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test','recognition_timeout':.15,'speech_timeout':.15}
            t=Transport(cfg,'key',event,lambda *a:None)
            await asyncio.wait_for(t.connect(),5)
        kinds=[e['type'] for e in events]
        self.assertIn('local.text_accepted',kinds)
        self.assertNotIn('local.text_rejected',kinds)
        self.assertLess(kinds.index('local.text_accepted'),kinds.index('response.created'))
        self.assertIn('response.done',kinds)

    async def test_missing_transcription(self):
        await self.scenario('input_audio_buffer.speech_stopped')

    async def test_missing_speech_stop(self):
        await self.scenario('input_audio_buffer.speech_started')

    async def test_stop_recovers_same_session(self):
        await self.scenario('input_audio_buffer.speech_stopped',manual=True)

    async def test_transport_idle_after_response_done(self):
        events = []
        idle = asyncio.Event()
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}))
            await ws.recv()
            await ws.send(json.dumps({'type':'session.updated'}))
            await ws.send(json.dumps({'type':'response.created','response':{'id':'r'}}))
            await asyncio.sleep(1.2)
            self.assertFalse(idle.is_set())
            await ws.send(json.dumps({'type':'response.done','response':{'id':'r','status':'completed','output':[]}}))
            await asyncio.wait_for(idle.wait(),3)
            await ws.close()
        def event(t,e):
            events.append(e['type'])
            if e['type']=='local.transport_idle':idle.set()
        async with serve(handler,'127.0.0.1',0) as server:
            cfg={**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test'}
            t=Transport(cfg,'key',event,lambda *a:None)
            await asyncio.wait_for(t.connect(),6)
        self.assertLess(events.index('response.done'),events.index('local.transport_idle'))
        t.stop()
        with self.assertRaisesRegex(RuntimeError,'closing'):
            t.send({'type':'local.text_turn','text':'未送信'})

    async def test_late_transcription_after_auto_response(self):
        events = []
        async def handler(ws):
            async def emit(e):
                await ws.send(json.dumps(e))
            async def read():
                return json.loads(await asyncio.wait_for(ws.recv(), 3))
            await emit({'type':'session.created','session':{'type':'realtime'}})
            await read()
            await emit({'type':'session.updated'})
            await emit({'type':'input_audio_buffer.speech_started'})
            await emit({'type':'input_audio_buffer.speech_stopped'})
            await emit({'type':'response.created','response':{'id':'voice'}})
            await emit({'type':'response.done','response':{'id':'voice','status':'completed','output':[]}})
            await emit({'type':'conversation.item.input_audio_transcription.completed','transcript':'前の発話','item_id':'voice-item'})
            self.assertEqual((await read())['type'],'input_audio_buffer.clear')
            self.assertEqual((await read())['item']['content'][0]['text'],'次の入力')
            self.assertEqual((await read())['type'],'response.create')
            await ws.close()
        def event(t,e):
            events.append(e['type'])
            if e['type']=='conversation.item.input_audio_transcription.completed':
                t.send({'type':'local.text_turn','text':'次の入力'})
        async with serve(handler,'127.0.0.1',0) as server:
            cfg={**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test'}
            t=Transport(cfg,'key',event,lambda *a:None)
            await asyncio.wait_for(t.connect(),5)
        self.assertIn('local.text_accepted',events)
        self.assertNotIn('local.text_rejected',events)
