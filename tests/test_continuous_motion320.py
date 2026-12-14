"""Continuous-generation behavior without Qt, GPU, or the external ARDY server."""
import asyncio
import json
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fusionvrm.motion.continuous import (BufferedMotionStream, ContinuousMotion,
    endpoint_pose, chunk_length, validate_repeat)
from fusionvrm.motion.user_motion import classify
from fusionvrm.core.config_store import DEFAULTS, validate_config
from test_motion_lifecycle186 import handler

SAMPLES=Path(__file__).resolve().parents[1]/'src/fusionvrm/resources/getup_tests'


def eventually(predicate, timeout=3):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if predicate():return
        time.sleep(.01)
    assert predicate()


class FakeController:
    def __init__(self):
        self.first_pose={'rotations':{},'hipsOffset':[0,0,0]}
        self.idle_return=Mock();self.autonomous=None;self.jobs=[];self.plays=[];self.stop_commands=[]
        self.text_motion=SimpleNamespace(settings=lambda:{'timeout':1,'engine':'ardy','stream':False},generate=self.generate,begin_priority=Mock(),end_priority=Mock())
        self.block=threading.Event();self.block.set()
        self.continuous_motion=ContinuousMotion(self,dict(enabled=True,engine='ardy',pose_conditioning=True,continuous_chunk_duration=6))
    def snapshot(self):return {'ready':True,'model':'test.vrm'}
    def invalidate_idle_return(self):pass
    def get_body_pose(self):return {'pose':self.first_pose}
    def generate(self,prompt,duration,**kw):
        n=len(self.jobs);p=Path(kw['preview_dir'])/f'{n}.vrma'
        self.jobs.append((duration,kw['initial_pose'],p))
        assert self.block.wait(3)
        p.write_bytes((SAMPLES/'B.vrma').read_bytes())
        return {'path':str(p),'name':f'preview/{n}'}
    def submit(self,op,**kw):
        if op=='motion':
            assert self.continuous_motion.mark_dispatched(kw['continuous_motion_token'],kw['name'])
            self.plays.append(kw)
        elif op=='stop':self.stop_commands.append(kw)
        else:raise AssertionError(op)
        f=Future();f.set_result({'ok':True});return f
    def finish(self,i=-1,reason='finished'):
        p=self.plays[i];self.continuous_motion.motion_done(p['continuous_motion_token'],p['name'],reason)


@pytest.fixture
def ctl():
    c=FakeController()
    try:yield c
    finally:c.block.set();c.continuous_motion.close()


def test_endpoint_canonical_and_bounds():
    for p in SAMPLES.glob('*.vrma'):
        pose,d=endpoint_pose(p);assert d==6 and len(pose['rotations'])==20
        assert pose['hipsOffset'][0]==pose['hipsOffset'][2]==0
        assert all(abs(sum(x*x for x in q)-1)<1e-6 for q in pose['rotations'].values())


def test_prefetch_endpoint_and_finite_duration(ctl):
    m=ctl.continuous_motion;token=m.start('dance',12.5)
    eventually(lambda:len(ctl.jobs)==2 and len(ctl.plays)==1)
    assert ctl.jobs[0][:2]==(6,ctl.first_pose)
    assert ctl.jobs[1][0]==6.5 and ctl.jobs[1][1]==endpoint_pose(SAMPLES/'B.vrma')[0]
    assert ctl.plays[0]['continuous_motion_token']==token
    ctl.finish();eventually(lambda:len(ctl.plays)==2)
    assert len(ctl.jobs)==2 and m.running()
    ctl.finish();eventually(lambda:not m.running() and ctl.text_motion.end_priority.called)
    ctl.idle_return.arm.assert_called_once()
    assert all(not job[2].parent.exists() for job in ctl.jobs)


def test_music_stop_during_prefetch_discards_result(ctl):
    m=ctl.continuous_motion;token=m.start('sing',owner='music')
    eventually(lambda:len(ctl.plays)==1 and len(ctl.jobs)==2)
    m.cancel(owner='music',stop=True,arm=True)
    assert not m.valid(token) and m.valid_stop(token)
    assert ctl.stop_commands==[dict(continuous_stop_token=token,continuous_arm=True)]
    ctl.finish();eventually(lambda:ctl.text_motion.end_priority.called)
    assert len(ctl.plays)==1 and all(not job[2].parent.exists() for job in ctl.jobs)


def test_stop_during_first_http_discards_result(ctl):
    m=ctl.continuous_motion;ctl.block.clear();m.start('sing',owner='music')
    eventually(lambda:len(ctl.jobs)==1)
    assert m.cancel(owner='music',stop=True)
    ctl.block.set();eventually(lambda:ctl.text_motion.end_priority.called)
    assert not ctl.plays and not ctl.stop_commands and not ctl.jobs[0][2].parent.exists()


def test_explicit_replaces_music_but_music_cannot_stop_explicit(ctl):
    m=ctl.continuous_motion;old=m.start('sing',owner='music')
    eventually(lambda:len(ctl.plays)==1)
    new=m.start('dance',owner='explicit')
    assert old!=new and not m.valid(old) and m.valid(new)
    assert m.start('sing',owner='music') is None
    assert not m.cancel(owner='music',stop=True)
    eventually(lambda:len(ctl.plays)==2)
    ctl.finish(0,'replaced');assert m.valid(new)
    ctl.finish(1,'manual');assert not m.running()


def test_delayed_generation_holds_and_then_continues(ctl):
    m=ctl.continuous_motion
    # Block only the second generation; completion arrives before it returns.
    real=ctl.generate
    def generate(*args,**kw):
        if ctl.jobs:ctl.block.clear()
        return real(*args,**kw)
    ctl.text_motion.generate=generate
    m.start('dance',12);eventually(lambda:len(ctl.plays)==1 and len(ctl.jobs)==2)
    ctl.finish();assert m.running() and len(ctl.plays)==1
    ctl.block.set();eventually(lambda:len(ctl.plays)==2)
    ctl.finish();eventually(lambda:not m.running())


def test_report_does_not_arm_idle_between_clips():
    continuous=Mock();continuous.running.return_value=True
    f=Future();c=SimpleNamespace(lock=threading.RLock(),state={'motion':None,'motion_id':None,'motion_loading':'m'},pending={'m':(f,'motion',{'name':'clip','continuous_motion_token':'s'})},pending_deadlines={},autonomous=None,view_window=None,idle_return=Mock(),continuous_motion=continuous)
    report=handler()
    report(c,json.dumps(dict(event='motion_started',motion_id='m')))
    report(c,json.dumps(dict(event='result',id='m',ok=True)))
    report(c,json.dumps(dict(event='motion_done',motion_id='m',reason='finished')))
    continuous.motion_done.assert_called_once_with('s','clip','finished');c.idle_return.arm.assert_not_called()


def test_chunk_bounds_and_config():
    for chunk in (1,6,8,10):
        for total in (1,1.1,6.5,8.5,10.5,60,60.1):
            remaining=total
            while remaining>1e-6:
                n=chunk_length(remaining,chunk);assert 1<=n<=10;remaining-=n
            assert abs(remaining)<1e-6
    for invalid in (0,3601,float('nan'),True):
        with pytest.raises(ValueError):validate_repeat('dance',invalid)
    assert validate_config({})['motion_api']['music_motion'] is False
    with pytest.raises(ValueError):validate_config({'motion_api':{'continuous_chunk_duration':11}})


def test_buffered_transport_no_renderer_commands():
    import base64
    class Response:
        async def aiter_bytes(self):
            for event in (dict(type='meta',fps=20,numFrames=1),dict(type='chunk',index=0,startFrame=0,hips=[{'t':0,'p':[0,0,0]}],tracks={'hips':[{'r':[0,0,0]}]}),dict(type='final',vrma_base64=base64.b64encode(b'complete').decode())):
                yield ('data: '+json.dumps(event)+'\n\n').encode()
    async def run():
        stream=BufferedMotionStream(lambda:None);stream.request_started=time.monotonic()
        assert await stream.consume(Response())==b'complete';assert not stream.started
    asyncio.run(run())


def test_classifier_repeat(monkeypatch):
    monkeypatch.setattr('fusionvrm.motion.user_motion.request_json',lambda *a:{'choices':[{'message':{'content':'{"action":"repeat","motion_prompt":"Dance","total_duration":30}'}}]})
    assert classify('30秒踊って',DEFAULTS['llm'])==('repeat','Dance',30)


def test_music_controller_start_stop_only_on_transitions():
    import ast
    from fusionvrm.motion.continuous import MUSIC_PROMPT
    path=SAMPLES.parents[1]/'character/character_controller.py'
    node=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='Controller')
    method=next(n for n in node.body if isinstance(n,ast.FunctionDef) and n.name=='set_music_playback')
    ns={'MUSIC_PROMPT':MUSIC_PROMPT};exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),ns)
    motion=Mock();motion.enabled.return_value=True;motion.cfg={'music_motion':True}
    c=SimpleNamespace(lock=threading.RLock(),music_playback=False,local_lipsync=False,dispatch=Mock(),continuous_motion=motion)
    set_music=ns['set_music_playback']
    set_music(c,True);set_music(c,True);motion.start.assert_called_once_with(MUSIC_PROMPT,owner='music')
    set_music(c,False);set_music(c,False);motion.cancel.assert_called_once_with(owner='music',stop=True,arm=True)
    motion.cfg['music_motion']=False;set_music(c,True);assert motion.start.call_count==1


def test_music_switch_during_playback():
    import ast
    from fusionvrm.motion.continuous import MUSIC_PROMPT
    path=SAMPLES.parents[1]/'character/character_controller.py'
    node=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='Controller')
    methods=[n for n in node.body if isinstance(n,ast.FunctionDef) and n.name in ('set_music_motion','music_motion_options','set_music_playback')]
    ns={'MUSIC_PROMPT':MUSIC_PROMPT};exec(compile(ast.Module(body=methods,type_ignores=[]),str(path),'exec'),ns)
    motion=Mock();motion.enabled.return_value=True;motion.cfg={'music_motion':False}
    c=SimpleNamespace(lock=threading.RLock(),music_playback=False,local_lipsync=False,dispatch=Mock(),continuous_motion=motion)
    ns['set_music_playback'](c,True);motion.start.assert_not_called()
    ns['set_music_motion'](c,True);ns['set_music_motion'](c,True)
    motion.start.assert_called_once_with(MUSIC_PROMPT,owner='music')
    assert ns['music_motion_options'](c)==(True,True)
    ns['set_music_motion'](c,False);motion.cancel.assert_called_once_with(owner='music',stop=True,arm=True)
    assert c.music_playback and ns['music_motion_options'](c)==(False,True)
    ns['set_music_playback'](c,False);ns['set_music_motion'](c,True);assert motion.start.call_count==1
    ns['set_music_playback'](c,True);assert motion.start.call_count==2
    motion.enabled.return_value=False;ns['set_music_motion'](c,True);assert ns['music_motion_options'](c)==(False,False)


def test_session_chunk_override_does_not_change_default(ctl):
    m=ctl.continuous_motion
    m.start('dance',12,chunk_duration=4)
    eventually(lambda:len(ctl.jobs)==2 and len(ctl.plays)==1)
    assert [job[0] for job in ctl.jobs]==[4,4]
    ctl.finish();eventually(lambda:len(ctl.plays)==2 and len(ctl.jobs)==3)
    assert [job[0] for job in ctl.jobs]==[4,4,4]
    ctl.finish();eventually(lambda:len(ctl.plays)==3)
    ctl.finish();eventually(lambda:not m.running())
    assert m.cfg['continuous_chunk_duration']==6
    m.start('sing',6,owner='music')
    eventually(lambda:len(ctl.jobs)==4 and len(ctl.plays)==4)
    assert ctl.jobs[-1][0]==6
    ctl.finish();eventually(lambda:not m.running())


@pytest.mark.parametrize('value',[0,10.01,float('nan'),float('inf'),True,'4'])
def test_invalid_chunk_override(ctl,value):
    with pytest.raises(ValueError,match='1回あたりの生成区間'):
        ctl.continuous_motion.start('dance',30,chunk_duration=value)
    assert not ctl.continuous_motion.running()
