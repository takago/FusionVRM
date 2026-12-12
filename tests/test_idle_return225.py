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


def fake_controller():
    tm=SimpleNamespace(busy=threading.Lock(),priority_pending=Mock(return_value=False),settings=Mock(return_value={'engine':'ardy','planner':'codex'}),generate=Mock())
    state={'ready':True,'model':'test.vrm','motion':None,'motion_loading':None}
    c=SimpleNamespace(snapshot=lambda:state,text_motion=tm,manual_until=0,autonomous=None, get_body_pose=Mock(return_value={'pose':{'test':True},'eligible':True,'idleReturnRevision':3,'posture':{'standing':True}}),submit=Mock())
    cfg={'text_to_vrma':{**DEFAULTS['text_to_vrma'],'enabled':True,'engine':'ardy'}}
    clock=[0.]
    idle=IdleReturn(c,cfg,clock=lambda:clock[0]);return c,state,clock,idle


def test_timer_waits_then_consumes_one_shot():
    c,state,clock,idle=fake_controller();idle.arm();assert idle.due==7
    with patch('fusionvrm.motion.idle_return.threading.Thread') as thread:
        clock[0]=6.99;idle.tick();thread.assert_not_called()
        clock[0]=7;state['motion']='wave';idle.tick();thread.assert_not_called()
        state['motion']=None;c.text_motion.priority_pending.return_value=True;idle.tick();thread.assert_not_called()
        c.text_motion.priority_pending.return_value=False;idle.tick();thread.assert_called_once();assert idle.due is None
        idle.running=False;idle.tick();thread.assert_called_once()


def test_config_disabled():
    c,state,clock,idle=fake_controller();idle.cfg['idle_return']=False;idle.arm();assert idle.due is None
    idle.cfg['idle_return']=True;idle.cfg['pose_conditioning']=False;idle.arm();assert idle.due is None
    idle.cfg['pose_conditioning']=True;idle.cfg['engine']='openai';idle.arm();assert idle.due is None
    assert validate_config({})['text_to_vrma']['idle_return_delay']==7


def args_duration(mock):
    return mock.call_args.args[1]

def test_generation_passes_pose_and_discards_stale(tmp_path):
    c,state,clock,idle=fake_controller();idle.arm();token=idle.seq
    def generate(*args,**kw):
        p=Path(kw['preview_dir'])/'test.vrma';p.write_bytes(glb());return {'path':str(p),'name':'preview/test'}
    c.text_motion.generate.side_effect=generate
    def submit(op,**kw):
        assert kw['return_revision']==3 and kw['idle_return_token']==token
        assert op=='motion' and kw['loop'] is False
        f=Future();f.set_result({'ok':True});return f
    c.submit.side_effect=submit
    idle.run(token)
    kw=c.text_motion.generate.call_args.kwargs
    assert kw['initial_pose']=={'test':True} and kw['override']['planner']=='none' and kw['idle_return']
    assert 'target_pose' not in kw
    assert c.text_motion.generate.call_args.args[0]=='A person is standing in a relaxed posture.'
    assert args_duration(c.text_motion.generate)==3.0
    assert not Path(kw['preview_dir']).exists();c.submit.assert_called_once()
    c.submit.reset_mock();idle.arm();token=idle.seq
    def obsolete(*args,**kw):
        idle.invalidate();return generate(*args,**kw)
    c.text_motion.generate.side_effect=obsolete;idle.run(token);c.submit.assert_not_called()
    assert not Path(c.text_motion.generate.call_args.kwargs['preview_dir']).exists()


def test_renderer_ineligible_skips_generation():
    c,state,clock,idle=fake_controller();idle.arm();c.get_body_pose.return_value['eligible']=False
    idle.run(idle.seq);c.text_motion.generate.assert_not_called()


def test_http_pose_payload(tmp_path):
    c=TextMotion(tmp_path/'config.json',tmp_path/'motions');c.update(engine='ardy')
    c.pose_provider=Mock(return_value={'pose':{'rotations':{},'hipsOffset':[0,0,0]}})
    with patch('fusionvrm.motion.text_motion.read_backend',return_value=glb()) as read:
        r=c.generate('wave');payload=json.loads(read.call_args.args[0].data)
        assert payload['initialPose']==c.pose_provider.return_value['pose'];assert 'targetPose' not in payload and r['pose_conditioned']
        c.generate('wave',initial_pose=False);assert 'initialPose' not in json.loads(read.call_args.args[0].data)
        c.update(pose_conditioning=False);c.generate('wave');assert 'initialPose' not in json.loads(read.call_args.args[0].data)
        c.update(engine='openai',pose_conditioning=True);c.generate('wave');assert 'initialPose' not in json.loads(read.call_args.args[0].data)


def test_explicit_waits_for_return_request(tmp_path):
    c=TextMotion(tmp_path/'config.json',tmp_path/'motions');c.update(engine='ardy',timeout=2)
    entered=threading.Event();release=threading.Event();errors=[];requests=[]
    def read(req,**kw):
        requests.append(json.loads(req.data)['prompt'])
        if len(requests)==1:entered.set();assert release.wait(1)
        return glb()
    def gen(prompt,**kw):
        try:c.generate(prompt,**kw)
        except Exception as exc:errors.append(exc)
    with patch('fusionvrm.motion.text_motion.read_backend',side_effect=read):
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
