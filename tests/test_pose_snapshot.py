import asyncio
import json
from unittest.mock import AsyncMock
from types import SimpleNamespace

from fusionvrm.mcp.control_server import create_mcp
from fusionvrm.mcp.realtime_tools import LocalTools
from fusionvrm.realtime.protocol import DEFAULTS, session_update


def test_mcp_and_realtime_pose_snapshot():
    async def run():
        sample={'ok':True,'description':'右手は頭より上にあります．','right':{'elbow_deg':170}}
        controller=SimpleNamespace(call=AsyncMock(return_value=dict(sample,event='result',id='internal')))
        local=LocalTools(create_mcp(controller,realtime=True))
        tools=await local.definitions()
        pose=next(t for t in tools if t['name']=='get_current_pose')
        assert pose['parameters']['properties']=={}
        assert 'get_current_pose' in session_update(DEFAULTS,tools)['session']['instructions']
        assert 'get_current_pose' not in session_update(DEFAULTS,[])['session']['instructions']
        call=dict(name='get_current_pose',arguments='{}')
        assert json.loads(await local.execute(call))==sample
        controller.call.assert_awaited_once_with('get_current_pose')
        bad=json.loads(await local.execute(dict(call,arguments='{"history":true}')))
        assert not bad['ok'] and controller.call.await_count==1
        controller.call.return_value={'ok':False,'error':'missing'}
        assert not json.loads(await local.execute(call))['ok']
        controller.call.side_effect=asyncio.TimeoutError()
        external=LocalTools(create_mcp(controller))
        await external.definitions()
        assert not json.loads(await external.execute(call))['ok']
    asyncio.run(run())
