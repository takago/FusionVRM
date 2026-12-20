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


def test_no_inferred_terminal_from_missing_pose_id():
    a,c,s,state,clock=fixture();a.active={**event(),'renderer_id':'render'};a.phase='playing'
    for t in (10.,20.,100.):
        clock[0]=t;c.engine_renderer_state=(t,True,3);c.engine_renderer_motion=(t,None);a.tick()
    assert a.active and a.phase=='playing';s.ack_behavior.assert_not_called()
    assert a.motion_done('finished','render',{'pose_seq':5,'pose_time':1.})
    assert not a.active and a.phase=='idle'
    assert not a.motion_done('finished','render',{'pose_seq':5,'pose_time':1.})
    s.ack_behavior.assert_called_once()
