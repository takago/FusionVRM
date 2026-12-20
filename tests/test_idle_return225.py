import json
import threading
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from fusionvrm.motion.idle_return import IdleReturn
from fusionvrm.motion.text_motion import TextMotion
from fusionvrm.core.config_store import DEFAULTS, validate_config
from test_text_motion import glb


def test_http_pose_payload(tmp_path):
    c=TextMotion(tmp_path/'config.json',tmp_path/'motions');c.update(engine='ardy')
    c.pose_provider=Mock(return_value={'pose':{'rotations':{},'hipsOffset':[0,0,0]}})
    with patch('fusionvrm.motion.motion_api.read_backend',return_value=glb()) as read:
        r=c.generate('wave');payload=json.loads(read.call_args.args[0].data)
        assert payload['initialPose']==c.pose_provider.return_value['pose'];assert 'targetPose' not in payload and r['pose_conditioned']
        c.generate('wave',initial_pose=False);assert 'initialPose' not in json.loads(read.call_args.args[0].data)
        c.update(pose_conditioning=False);c.generate('wave');assert 'initialPose' not in json.loads(read.call_args.args[0].data)
        c.update(pose_conditioning=True);c.generate('wave');assert 'initialPose' in json.loads(read.call_args.args[0].data)


def test_http_generation_is_fail_fast_when_busy(tmp_path):
    import pytest
    c=TextMotion(tmp_path/'config.json',tmp_path/'motions')
    with patch('fusionvrm.motion.motion_api.read_backend',return_value=glb()) as read:
        with c.busy:
            for autonomous in (False,True):
                with pytest.raises(RuntimeError,match='already in progress'):
                    c.generate('wave',autonomous=autonomous)
        read.assert_not_called()
        c.generate('wave')
    assert not c.busy.locked()


def test_completion_does_not_arm_legacy_return_timer():
    from test_motion_lifecycle186 import handler
    c=SimpleNamespace(lock=threading.RLock(),state={'motion':None,'motion_id':None,'motion_loading':None},pending={},pending_deadlines={},autonomous=None,view_window=None,idle_return=Mock())
    report=handler()
    def complete(ident,reason,**kw):
        c.pending[ident]=(Future(),'motion',{'name':'test',**kw})
        report(c,json.dumps({'event':'motion_started','motion_id':ident}))
        report(c,json.dumps({'event':'motion_done','motion_id':ident,'reason':reason}))
    complete('a','finished');c.idle_return.arm.assert_not_called()
    complete('b','finished',idle_return_token=1);c.idle_return.arm.assert_not_called()
    complete('c','stopped');c.idle_return.arm.assert_not_called()
    complete('d','replaced');c.idle_return.arm.assert_not_called()
