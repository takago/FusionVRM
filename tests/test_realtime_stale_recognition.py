"""A delayed recognition from a superseded voice turn must not start inference."""
import asyncio
import json
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS


def test_superseded_stt_does_not_start_controlled_response():
    async def run():
        seen=[]
        async def handler(ws):
            async def emit(kind,**fields): await ws.send(json.dumps(dict(type=kind,**fields)))
            await emit('session.created',session={'type':'realtime'})
            update=json.loads(await ws.recv())
            assert not update['session']['audio']['input']['turn_detection']['create_response']
            await emit('session.updated')
            for iid in ('old','new'):
                await emit('input_audio_buffer.speech_started',item_id=iid)
                await emit('input_audio_buffer.speech_stopped',item_id=iid)
                await emit('input_audio_buffer.committed',item_id=iid)
            await emit('conversation.item.input_audio_transcription.completed',item_id='old',transcript='old words')
            try:
                unexpected=await asyncio.wait_for(ws.recv(),.2)
                raise AssertionError('old recognition triggered wire event: '+unexpected)
            except asyncio.TimeoutError: pass
            await emit('conversation.item.input_audio_transcription.completed',item_id='new',transcript='new words')
            request=json.loads(await asyncio.wait_for(ws.recv(),2))
            assert request['type']=='response.create'
            await emit('response.created',response={'id':'new-response'})
            await emit('response.done',response={'id':'new-response','status':'completed','output':[]})
            await ws.close()
        async with serve(handler,'127.0.0.1',0) as server:
            cfg={**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test','client_audio_turns':True}
            t=Transport(cfg,'key',lambda _,e:seen.append(e),lambda *a:None)
            await asyncio.wait_for(t.connect(),5)
        assert 'old words' not in [e.get('transcript') for e in seen]
        assert 'new words' in [e.get('transcript') for e in seen]
        assert any(e.get('type')=='response.done' for e in seen)
    asyncio.run(run())
