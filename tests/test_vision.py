import base64
from types import SimpleNamespace
import pytest
from fusionvrm.vision.protocol import attachment_event, attachment_status
from fusionvrm.vision.protocol import CameraHistory, operation_status, delete_event

def test_image_protocol():
    e=attachment_event(b'abc','image/png')
    assert e['item']['content'][0]['image_url']=='data:image/png;base64,YWJj'
    assert attachment_status({'type':'conversation.item.created','item':{'id':e['item']['id']}},e)=='accepted'
    assert attachment_status({'type':'conversation.item.added','item':{'id':'other'}},e) is None
    assert attachment_status({'type':'error','error':{'event_id':e['event_id']}},e)=='rejected'

def test_text_protocol():
    assert attachment_event('abc')['item']['content']==[{'type':'input_text','text':'abc'}]
    with pytest.raises(ValueError):attachment_event(' ')
    with pytest.raises(ValueError):attachment_event(b'abc','image/gif')
    with pytest.raises(ValueError):attachment_event(b'x'*(2*1024*1024+1),'image/png')

def test_delete_ack_correlation():
    req=delete_event('camera1')
    assert operation_status({'type':'conversation.item.deleted','item_id':'camera1'},req)=='accepted'
    assert operation_status({'type':'conversation.item.deleted','item_id':'other'},req) is None
    assert operation_status({'type':'error','error':{'event_id':req['event_id']}},req)=='rejected'

def test_camera_replacement_and_delete_failure():
    import asyncio
    async def run():
        h=CameraHistory();calls=[];statuses=iter(['accepted','accepted','accepted','rejected'])
        async def exchange(e):
            calls.append(e);return next(statuses)
        a,b,c=[attachment_event(x,'image/jpeg') for x in (b'a',b'b',b'c')]
        assert await h.replace(a,exchange)
        assert await h.replace(b,exchange)
        assert not await h.replace(c,exchange)
        assert calls[1]['item_id']==a['item']['id']
        assert calls[3]['item_id']==b['item']['id']
        assert len(calls)==4 and h.item_id==b['item']['id']
    asyncio.run(run())

def test_camera_create_rejected_does_not_poison_next_capture():
    import asyncio
    async def run():
        h=CameraHistory();statuses=iter(['rejected','accepted']);calls=[]
        async def exchange(e):calls.append(e);return next(statuses)
        assert not await h.replace(attachment_event(b'a','image/jpeg'),exchange)
        assert h.item_id is None
        assert await h.replace(attachment_event(b'b','image/jpeg'),exchange)
        assert all(e['type']=='conversation.item.create' for e in calls)
    asyncio.run(run())


def test_camera_tool_is_temporary_and_repeated_call_is_not_executed():
    import asyncio,json
    from concurrent.futures import Future
    from websockets.asyncio.server import serve
    from fusionvrm.realtime.realtime_client import Transport
    from fusionvrm.realtime.protocol import DEFAULTS, text_turn
    from fusionvrm.mcp.realtime_tools import LocalTools

    class Registry:
        async def list_tools(self):return []

    async def run():
        a,b=[attachment_event(x,'image/jpeg') for x in (b'first',b'second')]
        requests=iter([a,b]);events=[];captured=[]
        def capture():
            f=Future();e=next(requests);captured.append(e);f.set_result(dict(e,local_camera=True));return f
        async def recv(ws):return json.loads(await asyncio.wait_for(ws.recv(),2))
        async def send(ws,event):await ws.send(json.dumps(event))
        async def call(ws,rid,cid):
            await send(ws,{'type':'response.created','response':{'id':rid}})
            await send(ws,{'type':'response.done','response':{'id':rid,'status':'completed','output':[{'type':'function_call','status':'completed','call_id':cid,'name':'camera_capture','arguments':'{}'}]}})
        async def handler(ws):
            await send(ws,{'type':'session.created','session':{'type':'realtime'}})
            session=await recv(ws)
            assert any(t['name']=='camera_capture' for t in session['session']['tools'])
            await send(ws,{'type':'session.updated'})
            for i,expected in enumerate((a,b)):
                rid='r'+str(i);cid='c'+str(i)
                assert (await recv(ws))['type']=='conversation.item.create'
                assert (await recv(ws))['type']=='response.create'
                await call(ws,rid,cid)
                image=await recv(ws);assert image==expected
                if i==0:
                    # Unexpected auto-response during image acknowledgement must not abort the tool.
                    await send(ws,{'type':'response.created','response':{'id':'unsolicited'}})
                    assert await recv(ws)=={'type':'response.cancel','response_id':'unsolicited'}
                    await send(ws,{'type':'response.output_text.delta','response_id':'unsolicited','delta':'DO NOT SHOW'})
                    await send(ws,{'type':'response.done','response':{'id':'unsolicited','status':'cancelled','output':[]}})
                await send(ws,{'type':'conversation.item.created','item':{'id':image['item']['id']}})
                result=await recv(ws);assert result['item']['call_id']==cid and json.loads(result['item']['output'])['ok']
                continuation=await recv(ws);assert continuation['type']=='response.create'
                await call(ws,rid+'repeat',cid+'repeat')
                result=await recv(ws);assert result['item']['call_id']==cid+'repeat' and json.loads(result['item']['output'])['ok']
                assert 'Already captured' in json.loads(result['item']['output'])['message']
                continuation=await recv(ws);assert continuation['response']['tool_choice']=='none'
                await send(ws,{'type':'response.created','response':{'id':rid+'answer'}})
                await send(ws,{'type':'response.done','response':{'id':rid+'answer','status':'completed','output':[]}})
                d=await recv(ws);assert d['type']=='conversation.item.delete' and d['item_id']==expected['item']['id']
                if i==0:
                    # Client has already queued the next user message; deletion is a barrier.
                    try:await asyncio.wait_for(ws.recv(),.05)
                    except asyncio.TimeoutError:pass
                    else:raise AssertionError('next turn was sent before delete acknowledgement')
                await send(ws,{'type':'conversation.item.deleted','item_id':d['item_id']})
            await ws.close()
        def event(t,e):
            events.append(e)
            if e['type']=='session.updated' or (e['type']=='response.done' and e['response']['id']=='r0answer'):
                for msg in text_turn('何が見える？'):t.send(msg)
        async with serve(handler,'127.0.0.1',0) as server:
            port=server.sockets[0].getsockname()[1]
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{port}/v1/realtime','model':'mock','text_test':True},'key',event,lambda *a:None,LocalTools(Registry(),capture))
            await asyncio.wait_for(t.connect(),5)
        results=[e for e in events if e['type']=='local.camera_attachment']
        assert len(results)==2 and all(e['accepted'] for e in results)
        assert len(captured)==2
        assert not any(e.get('delta')=='DO NOT SHOW' for e in events)
    asyncio.run(run())


def test_camera_voice_turn_waits_for_deletion_and_preserves_manual_attachment():
    import asyncio,json
    from concurrent.futures import Future
    from websockets.asyncio.server import serve
    from fusionvrm.realtime.realtime_client import Transport
    from fusionvrm.realtime.protocol import DEFAULTS
    from fusionvrm.mcp.realtime_tools import LocalTools
    class Registry:
        async def list_tools(self):return []
    async def run():
        camera=attachment_event(b'manual','image/jpeg');events=[]
        def capture():raise AssertionError('no autonomous camera capture requested')
        async def recv(ws):return json.loads(await asyncio.wait_for(ws.recv(),2))
        async def send(ws,e):await ws.send(json.dumps(e))
        async def speech(ws,id,text):
            await send(ws,{'type':'input_audio_buffer.speech_started','item_id':id})
            await send(ws,{'type':'input_audio_buffer.speech_stopped','item_id':id})
            await send(ws,{'type':'conversation.item.input_audio_transcription.completed','item_id':id,'transcript':text})
        async def handler(ws):
            await send(ws,{'type':'session.created','session':{'type':'realtime'}})
            session=await recv(ws)
            assert session['session']['audio']['input']['turn_detection']['create_response'] is False
            await send(ws,{'type':'session.updated'})
            assert await recv(ws)==camera
            await send(ws,{'type':'conversation.item.created','item':{'id':camera['item']['id']}})
            await speech(ws,'empty','')
            await speech(ws,'u1','これを説明して')
            assert (await recv(ws))['type']=='response.create'
            await send(ws,{'type':'response.created','response':{'id':'r1'}})
            await send(ws,{'type':'response.done','response':{'id':'r1','status':'completed','output':[]}})
            d=await recv(ws);assert d['type']=='conversation.item.delete' and d['item_id']==camera['item']['id']
            await speech(ws,'u2','今何時？')
            try:await asyncio.wait_for(ws.recv(),.05)
            except asyncio.TimeoutError:pass
            else:raise AssertionError('response before cleanup')
            await send(ws,{'type':'conversation.item.deleted','item_id':d['item_id']})
            assert (await recv(ws))['type']=='response.create'
            await send(ws,{'type':'response.created','response':{'id':'r2'}})
            await send(ws,{'type':'response.done','response':{'id':'r2','status':'completed','output':[]}})
            await ws.close()
        def event(t,e):
            events.append(e)
            if e['type']=='session.updated':t.send(dict(camera,local_camera=True))
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1/realtime','model':'mock'},'key',event,lambda *a:None,LocalTools(Registry(),capture))
            await asyncio.wait_for(t.connect(),5)
        assert any(e.get('accepted') for e in events if e['type']=='local.camera_attachment')
    asyncio.run(run())
