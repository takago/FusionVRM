import json
import threading
from types import SimpleNamespace as S
from unittest.mock import Mock
from test_engine_behavior import fixture,event
from test_motion_lifecycle186 import handler


def test_completion_replayed_once_and_never_clears_new_clip():
    c=S(lock=threading.RLock(),state={'motion':'engine','motion_id':'a','motion_loading':None},autonomous=None,idle_return=Mock(),motion_is_idle_return=True,pose_session=Mock())
    c.snapshot=lambda:dict(c.state)
    report=handler();c.report=lambda raw:report(c,raw)
    def heartbeat(ident):
        c.report(json.dumps({'event':'pose_wire','frame':{},'eligible':True,'revision':3,'motion_id':None,'last_motion_done':{'motion_id':ident,'reason':'finished'}}))
    heartbeat('old');assert c.state['motion_id']=='a'
    heartbeat('a');heartbeat('a');assert c.state['motion_id'] is None
    c.idle_return.motion_done.assert_called_once_with('finished')


def test_orphan_playback_requires_five_seconds_of_idle_and_cooldown():
    a,c,s,state,clock=fixture()
    s.latest_behavior.return_value={'stage':'playback','revision':0}
    def tick(t):
        clock[0]=t;c.engine_renderer_state=(t,True,3);return a.stalled_playback()
    assert not tick(10);assert not tick(14.9);assert tick(15)
    assert not tick(16);assert not tick(22)
    state['motion']='user';assert not tick(35)
    state['motion']=None;assert not tick(36);assert tick(41)


def test_no_recovery_for_real_waits_or_active_clip():
    a,c,s,state,clock=fixture()
    for stage in ('waiting','planning','generation','recognition','pose','busy'):
        s.latest_behavior.return_value={'stage':stage,'revision':0}
        for t in (10,100):
            clock[0]=t;c.engine_renderer_state=(t,True,3);assert not a.stalled_playback()
    s.latest_behavior.return_value={'stage':'prefetched','revision':0};a.active=event()
    assert not a.stalled_playback()
    a.active=None;c.engine_ui_busy=True;assert not a.stalled_playback()


def test_missing_start_and_finish_requires_fresh_renderer_evidence():
    a,c,s,state,clock=fixture();a.active=event();a.accepted_at=10
    c.engine_renderer_motion=(10,None);clock[0]=10.5;c.engine_renderer_state=(10.5,True,3);a.tick();assert a.active
    c.engine_renderer_motion=(12,'playing');clock[0]=12;c.engine_renderer_state=(12,True,3);a.tick();assert a.active
    c.engine_renderer_motion=(13,None);clock[0]=13;c.engine_renderer_state=(13,True,3);a.tick();assert a.active is None
    s.ack_behavior.assert_called_once_with(event(),'stopped')
