"""Exercise the existing Realtime wire protocol while an independent song plays."""
import asyncio
import json
import unittest
from threading import Event
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS


class MusicConversation(unittest.IsolatedAsyncioTestCase):
    async def test_text_and_voice_while_music_plays(self):
        playing=Event();playing.set();events=[]
        async def handler(ws):
            async def emit(kind,**fields):await ws.send(json.dumps(dict(type=kind,**fields)))
            async def read(kind):
                e=json.loads(await asyncio.wait_for(ws.recv(),2));self.assertEqual(e['type'],kind);return e
            await emit('session.created',session={'type':'realtime'})
            await read('session.update');await emit('session.updated')
            t.notifications.submit(dict(message='another task finished'))
            t.send({'type':'local.text_turn','text':'歌を止めて'})
            await read('input_audio_buffer.clear');await emit('input_audio_buffer.cleared')
            item=await read('conversation.item.create');self.assertEqual(item['item']['content'][0]['text'],'歌を止めて')
            await read('response.create');await emit('response.created',response={'id':'text'})
            await emit('response.done',response={'id':'text','status':'completed','output':[]})
            await emit('input_audio_buffer.speech_started',item_id='voice')
            await emit('input_audio_buffer.speech_stopped',item_id='voice')
            await emit('input_audio_buffer.committed',item_id='voice')
            await emit('conversation.item.input_audio_transcription.completed',item_id='voice',transcript='一時停止して')
            await read('response.create');await emit('response.created',response={'id':'voice-response'})
            await emit('response.done',response={'id':'voice-response','status':'completed','output':[]})
            self.assertTrue(playing.is_set())
            with self.assertRaises(asyncio.TimeoutError):await asyncio.wait_for(ws.recv(),.85)
            playing.clear()
            r=await read('response.create');self.assertIn('another task finished',r['response']['instructions'])
            await emit('response.created',response={'id':'notice'});await emit('response.done',response={'id':'notice','status':'completed','output':[]});await ws.close()
        async with serve(handler,'127.0.0.1',0) as server:
            cfg=dict(DEFAULTS,url=f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}',model='test',client_audio_turns=True,media_notifications=True)
            t=Transport(cfg,'key',lambda _,e:events.append(e),lambda *_:None)
            t.playback_state=lambda:(False,True);t.music_playing=playing.is_set
            await asyncio.wait_for(t.connect(),8)
        self.assertIn('local.text_accepted',[e['type'] for e in events]);self.assertNotIn('local.text_rejected',[e['type'] for e in events])
        self.assertIn('一時停止して',[e.get('transcript') for e in events])
