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


def test_camera_tool_replaces_previous_image_before_response():
    import asyncio,json
    from concurrent.futures import Future
    from websockets.asyncio.server import serve
    from fusionvrm.realtime.realtime_client import Transport,DEFAULTS
    from fusionvrm.mcp.realtime_tools import LocalTools

    class Registry:
        async def list_tools(self):return []

    async def run():
        a,b=[attachment_event(x,'image/jpeg') for x in (b'first',b'second')]
        requests=iter([a,b]);events=[]
        def capture():
            f=Future();f.set_result(dict(next(requests),local_camera=True));return f
        async def recv(ws):return json.loads(await ws.recv())
        async def send(ws,event):await ws.send(json.dumps(event))
        async def handler(ws):
            await send(ws,{'type':'session.created','session':{'type':'realtime'}})
            session=await recv(ws)
            assert any(t['name']=='camera_capture' for t in session['session']['tools'])
            for i,expected in enumerate((a,b)):
                rid='r'+str(i);cid='c'+str(i)
                await send(ws,{'type':'response.created','response':{'id':rid}})
                await send(ws,{'type':'response.done','response':{'id':rid,'status':'completed','output':[{'type':'function_call','status':'completed','call_id':cid,'name':'camera_capture','arguments':'{}'}]}})
                if i:
                    d=await recv(ws);assert d['type']=='conversation.item.delete' and d['item_id']==a['item']['id']
                    await send(ws,{'type':'conversation.item.deleted','item_id':d['item_id']})
                image=await recv(ws);assert image==expected
                await send(ws,{'type':'conversation.item.created','item':{'id':image['item']['id']}})
                result=await recv(ws);assert result['item']['call_id']==cid and json.loads(result['item']['output'])['ok']
                continuation=await recv(ws);assert continuation['type']=='response.create'
                await send(ws,{'type':'response.created','response':{'id':rid+'answer'}})
                await send(ws,{'type':'response.done','response':{'id':rid+'answer','status':'completed','output':[]}})
            await ws.close()
        async with serve(handler,'127.0.0.1',0) as server:
            port=server.sockets[0].getsockname()[1]
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{port}/v1/realtime','model':'mock','text_test':True},'key',lambda _,e:events.append(e),lambda *a:None,LocalTools(Registry(),capture))
            await asyncio.wait_for(t.connect(),5)
        results=[e for e in events if e['type']=='local.camera_attachment']
        assert len(results)==2 and all(e['accepted'] for e in results)
    asyncio.run(run())
