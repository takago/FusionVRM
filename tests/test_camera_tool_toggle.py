import asyncio
import json
from types import SimpleNamespace
from unittest.mock import Mock

from fusionvrm.mcp.realtime_tools import LocalTools, ToolTurns
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS


class Registry:
    async def list_tools(self):
        return [SimpleNamespace(name='board_hide', description='Hide board', inputSchema={'type':'object','properties':{}})]


def names(session):
    return {t['name'] for t in session['tools']}


def test_disabled_camera_rejects_stale_calls_and_keeps_time():
    async def run():
        capture=Mock()
        tools=LocalTools(Registry(), camera_request=capture, camera_enabled=False)
        assert names({'tools':await tools.definitions()})=={'board_hide','get_current_time'}
        tools.set_camera_enabled(True)
        assert 'camera_capture' in names({'tools':await tools.definitions()})
        tools.set_camera_enabled(False)  # before schema update, reject stale calls immediately
        call={'name':'camera_capture','arguments':'{}','call_id':'stale'}
        result=json.loads(await tools.execute(call))
        assert result['error']=='camera_disabled' and not result['retryable']
        turns=ToolTurns(tools)
        turns.camera_result='{"ok":true}'
        outputs=[x async for x in turns.outputs([call])]
        assert json.loads(outputs[0]['item']['output'])['error']=='camera_disabled'
        capture.assert_not_called()
        assert 'camera_capture' not in names({'tools':await tools.definitions()})
    asyncio.run(run())


def test_live_camera_toggle_preserves_session_and_other_tools():
    from websockets.asyncio.server import serve
    async def run():
        received=[]
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}))
            initial=json.loads(await ws.recv());received.append(initial)
            await ws.send(json.dumps({'type':'session.updated'}))
            for enabled in (True,False):
                update=json.loads(await ws.recv());received.append(update)
                assert update['type']=='session.update'
                assert ('camera_capture' in names(update['session']))==enabled
                await ws.send(json.dumps({'type':'session.updated'}))
            await ws.close()
        def event(t,e):
            if e['type']=='session.updated' and len(received)<3:
                t.set_camera_enabled(len(received)==1)
        async with serve(handler,'127.0.0.1',0) as server:
            cfg={**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1/realtime','model':'test'}
            t=Transport(cfg,'key',event,lambda *a:None,LocalTools(Registry(),camera_request=Mock(),camera_enabled=False))
            await asyncio.wait_for(t.connect(),5)
        initial,enabled,disabled=[x['session'] for x in received]
        assert initial['audio']['input']['turn_detection']['create_response'] is False
        assert names(initial)==names(disabled)=={'board_hide','get_current_time'}
        assert names(enabled)==names(initial)|{'camera_capture'}
        assert 'camera_capture' not in initial['instructions'] and 'camera_capture' not in disabled['instructions']
        assert 'camera_capture' in enabled['instructions']
        assert set(enabled)==set(disabled)=={'instructions','tools','tool_choice'}
    asyncio.run(run())
