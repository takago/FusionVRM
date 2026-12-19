import asyncio
import json
import unittest
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS, INTERRUPTION_INSTRUCTIONS

class ReplaceText(unittest.IsolatedAsyncioTestCase):
    async def scenario(self, pending=False, timeout=False):
        events=[]
        async def handler(ws):
            async def emit(kind, **data):
                await ws.send(json.dumps(dict(type=kind, **data)))
            async def read(kind):
                e=json.loads(await asyncio.wait_for(ws.recv(),2));self.assertEqual(e['type'],kind);return e
            await emit('session.created',session={'type':'realtime'});await read('session.update');await emit('session.updated')
            await read('input_audio_buffer.clear');await emit('input_audio_buffer.cleared')
            await read('conversation.item.create');self.assertNotIn('instructions',(await read('response.create'))['response'])
            if pending:
                transport.send({'type':'local.text_turn','text':'次','replace':True,'request_id':'second'})
                await asyncio.sleep(.05)
            await emit('response.created',response={'id':'old'})
            self.assertEqual((await read('response.cancel'))['response_id'],'old')
            if timeout:
                await asyncio.sleep(.3);await ws.close();return
            await emit('response.output_text.delta',response_id='old',delta='stale')
            await emit('response.done',response={'id':'old','status':'cancelled','output':[]})
            await read('conversation.item.truncate')
            await read('input_audio_buffer.clear');await emit('input_audio_buffer.cleared')
            item=await read('conversation.item.create');self.assertEqual(item['item']['content'][0]['text'],'次')
            request=await read('response.create');self.assertIn(INTERRUPTION_INSTRUCTIONS,request['response']['instructions']);self.assertTrue(request['response']['instructions'].startswith(DEFAULTS['instructions']));await emit('response.created',response={'id':'new'});await emit('response.done',response={'id':'new','status':'completed','output':[]});await ws.close()
        def event(t,e):
            events.append(e)
            if e['type']=='session.updated':t.send({'type':'local.text_turn','text':'最初','replace':True,'request_id':'first'})
            if not pending and e['type']=='response.created' and e['response']['id']=='old':t.send({'type':'local.text_turn','text':'次','replace':True,'request_id':'second'})
            if e['type']=='local.response_cancelled' and 'local_text_ack' in e:
                e['local_text_truncations'].append({'type':'conversation.item.truncate','item_id':'audio-old','content_index':0,'audio_end_ms':20});e['local_text_ack'].set()
        async with serve(handler,'127.0.0.1',0) as server:
            transport=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test','client_audio_turns':True,'text_takeover_timeout':.15 if timeout else 2},'key',event,lambda *a:None)
            transport.text_interrupt_ack=True
            await asyncio.wait_for(transport.connect(),6)
        self.assertEqual([e['request_id'] for e in events if e['type']=='local.text_accepted'],['first'] if timeout else ['first','second'])
        self.assertFalse(any(e.get('delta')=='stale' for e in events))
        if timeout:self.assertTrue(any(e.get('request_id')=='second' and e.get('reason')=='interrupt_timeout' for e in events))
    async def test_active(self):await self.scenario()
    async def test_pending(self):await self.scenario(pending=True)
    async def test_timeout(self):await self.scenario(timeout=True)
