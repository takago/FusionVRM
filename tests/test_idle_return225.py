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


def test_explicit_waits_for_return_request(tmp_path):
    c=TextMotion(tmp_path/'config.json',tmp_path/'motions');c.update(engine='ardy',timeout=2)
    entered=threading.Event();release=threading.Event();errors=[];requests=[]
    def read(req,**kw):
        requests.append(json.loads(req.data)['input'])
        if len(requests)==1:entered.set();assert release.wait(1)
        return glb()
    def gen(prompt,**kw):
        try:c.generate(prompt,**kw)
        except Exception as exc:errors.append(exc)
    with patch('fusionvrm.motion.motion_api.read_backend',side_effect=read):
        a=threading.Thread(target=gen,args=('return',),kwargs={'autonomous':True,'idle_return':True});a.start();assert entered.wait(1)
        b=threading.Thread(target=gen,args=('user',));b.start();release.set();a.join(3);b.join(3)
    assert not errors and requests==['return','user'] and not c.busy.locked()


def test_only_normal_completed_motion_arms_return():
    from test_motion_lifecycle186 import handler
    c=SimpleNamespace(lock=threading.RLock(),state={'motion':None,'motion_id':None,'motion_loading':None},pending={},pending_deadlines={},autonomous=None,view_window=None,idle_return=Mock())
    report=handler()
    def complete(ident,reason,**kw):
        c.pending[ident]=(Future(),'motion',{'name':'test',**kw})
        report(c,json.dumps({'event':'motion_started','motion_id':ident}))
        report(c,json.dumps({'event':'motion_done','motion_id':ident,'reason':reason}))
    complete('a','finished');c.idle_return.arm.assert_called_once()
    complete('b','finished',idle_return_token=1);c.idle_return.arm.assert_called_once()
    complete('c','stopped');c.idle_return.arm.assert_called_once()
    complete('d','replaced');c.idle_return.arm.assert_called_once()
