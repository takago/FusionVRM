"""Regression tests for the empty-ASR deletion and text-priority protocol."""
import asyncio
import json
import unittest
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS
from fusionvrm.realtime.outbox import Outbox


class TextPriority(unittest.IsolatedAsyncioTestCase):
    async def scenario(self, case):
        events, wire = [], []
        async def handler(ws):
            async def emit(kind, **data):
                await ws.send(json.dumps(dict(type=kind, **data)))
            async def read(expected):
                e = json.loads(await asyncio.wait_for(ws.recv(), 2))
                wire.append(e)
                self.assertEqual(e['type'], expected)
                return e
            await emit('session.created', session={'type':'realtime'})
            update = await read('session.update')
            self.assertFalse(update['session']['audio']['input']['turn_detection']['create_response'])
            await emit('session.updated')
            await emit('input_audio_buffer.speech_started', item_id='voice1')
            if case != 'listening':
                await emit('input_audio_buffer.speech_stopped', item_id='voice1')
                await emit('input_audio_buffer.committed', item_id='voice1')
            if case == 'empty':
                await emit('conversation.item.deleted', item_id='voice1')
            elif case == 'unrelated':
                await emit('conversation.item.deleted', item_id='camera1')
            await read('input_audio_buffer.clear')
            await emit('input_audio_buffer.cleared')
            if case in ('committed','unrelated'):
                # A completed STT creates a history entry even after buffer clear.
                await emit('conversation.item.input_audio_transcription.completed', item_id='voice1', transcript='discard me')
                deleted = await read('conversation.item.delete')
                self.assertEqual(deleted['item_id'], 'voice1')
                await emit('conversation.item.deleted', item_id='voice1')
            if case == 'failed':
                await emit('conversation.item.input_audio_transcription.failed', item_id='voice1', error={'message':'failed'})
            if case == 'timeout':
                # The input stays in the editor when cleanup cannot be confirmed.
                await asyncio.sleep(.35)
                self.assertIn('voice_cleanup_pending',[e.get('reason') for e in events])
                await emit('conversation.item.deleted', item_id='voice1')
                await asyncio.sleep(.05)
                transport.send({'type':'local.text_turn','text':'次の入力'})
                await read('input_audio_buffer.clear')
                await emit('input_audio_buffer.cleared')
            item = await read('conversation.item.create')
            self.assertEqual(item['item']['content'][0]['text'],'次の入力')
            await read('response.create')
            await emit('response.created', response={'id':'text1'})
            await emit('response.done', response={'id':'text1','status':'completed','output':[]})
            # A new normal voice input must still produce a response.
            await emit('input_audio_buffer.speech_started', item_id='voice2')
            await emit('input_audio_buffer.speech_stopped', item_id='voice2')
            await emit('input_audio_buffer.committed', item_id='voice2')
            await emit('conversation.item.input_audio_transcription.completed', item_id='voice2', transcript='normal voice')
            await read('response.create')
            await emit('response.created', response={'id':'voice2response'})
            await emit('response.done', response={'id':'voice2response','status':'completed','output':[]})
            await ws.close()
        def event(t,e):
            events.append(e)
            kind=e['type']
            if ((case=='listening' and kind=='input_audio_buffer.speech_started' and e.get('item_id')=='voice1') or
                (case in ('committed','failed','timeout') and kind=='input_audio_buffer.committed' and e.get('item_id')=='voice1') or
                (case=='empty' and kind=='local.input_expired') or
                (case=='unrelated' and kind=='conversation.item.deleted' and e.get('item_id')=='camera1')):
                t.send({'type':'local.text_turn','text':'次の入力'})
        async with serve(handler,'127.0.0.1',0) as server:
            cfg={**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test','client_audio_turns':True,'text_takeover_timeout':.2 if case=='timeout' else 2}
            transport=Transport(cfg,'key',event,lambda *a:None)
            await asyncio.wait_for(transport.connect(),6)
        self.assertEqual(sum(e['type']=='local.text_accepted' for e in events),1)
        self.assertNotIn('discard me',[e.get('transcript') for e in events])
        self.assertIn('normal voice',[e.get('transcript') for e in events])
        self.assertEqual(sum(e['type']=='response.create' for e in wire),2)
        if case!='timeout':self.assertNotIn('local.text_rejected',[e['type'] for e in events])
        if case=='unrelated':self.assertNotIn('local.input_expired',[e['type'] for e in events])

    async def test_empty_recognition(self): await self.scenario('empty')
    async def test_listening_takeover(self): await self.scenario('listening')
    async def test_committed_takeover(self): await self.scenario('committed')
    async def test_unrelated_delete(self): await self.scenario('unrelated')
    async def test_failed_transcription(self): await self.scenario('failed')
    async def test_timeout_retry(self): await self.scenario('timeout')

    def test_text_overtakes_only_audio(self):
        q=Outbox();a={'type':'input_audio_buffer.append'};t={'type':'local.text_turn'};c={'type':'response.create'}
        for item in (a,a,t):q.put_nowait(item)
        self.assertEqual(q.get_nowait(),t)
        q.discard_audio();self.assertEqual(q.diagnostics()['audio'],0)
        for item in (a,c,t):q.put_nowait(item)
        self.assertEqual([q.get_nowait() for _ in range(3)],[a,c,t])
