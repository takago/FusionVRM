import asyncio,json
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS, INTERRUPTION_INSTRUCTIONS


def test_voice_interrupt_before_response_created():
    async def run():
        events=[]
        async def handler(ws):
            async def emit(kind,**data):await ws.send(json.dumps(dict(type=kind,**data)))
            async def read(kind):
                msg=json.loads(await asyncio.wait_for(ws.recv(),3));assert msg['type']==kind,msg;return msg
            await emit('session.created',session={'type':'realtime'});await read('session.update');await emit('session.updated')
            await read('input_audio_buffer.clear');await emit('input_audio_buffer.cleared');await read('conversation.item.create');await read('response.create')
            await emit('input_audio_buffer.speech_started',item_id='voice');await read('conversation.item.truncate')
            await emit('input_audio_buffer.speech_stopped',item_id='voice');await emit('conversation.item.input_audio_transcription.completed',item_id='voice',transcript='新しい指示')
            await emit('response.created',response={'id':'old'});assert (await read('response.cancel'))['response_id']=='old'
            await emit('response.done',response={'id':'old','status':'cancelled','output':[]})
            msg=await read('response.create');assert INTERRUPTION_INSTRUCTIONS in msg['response']['instructions'];assert DEFAULTS['instructions'] in msg['response']['instructions']
            await emit('response.created',response={'id':'new'});await emit('response.done',response={'id':'new','status':'completed','output':[]});await ws.close()
        def callback(t,e):
            events.append(e)
            if e['type']=='session.updated':t.send({'type':'local.text_turn','text':'最初','replace':True})
            if e.get('local_voice_ack') is not None:
                e['local_voice_truncations'].append({'type':'conversation.item.truncate','item_id':'old_audio','content_index':0,'audio_end_ms':10});e['local_voice_ack'].set()
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test','client_audio_turns':True},'key',callback,lambda *a:None)
            t.text_interrupt_ack=True
            await asyncio.wait_for(t.connect(),8)
        assert not any(x['type']=='response.created' and x['response']['id']=='old' for x in events)
        assert any(x['type']=='response.created' and x['response']['id']=='new' for x in events)
    asyncio.run(run())


def test_busy_reason():
    from test_engine_behavior import fixture
    a,c,s,state,clock=fixture()
    assert a.unavailable_reason()==''
    c.music_playback=True;a.tick()
    assert s.set_behavior.call_args.args[0]['busy_reason']==''
    assert s.set_behavior.call_args.args[0]['busy'] is False
    c.music_playback=False;c.engine_ui_busy=True
    assert a.unavailable_reason()=='ui_busy'
