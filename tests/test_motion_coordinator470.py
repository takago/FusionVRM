from concurrent.futures import Future
from types import SimpleNamespace as NS
import json, threading
from unittest.mock import Mock
from test_engine_behavior import fixture,event
from test_motion_lifecycle186 import handler
from test_director_autonomous462 import feedback_gate
from fusionvrm.motion.pose_session import PoseSession


def test_revision_echo_does_not_reinvalidate():
    a,c,s,_,_=fixture();a.tick()
    rev=a.invalidate(renderer_command=True)
    assert a.unavailable_reason()=='renderer_revision_pending'
    c.engine_control_revision=rev;c.engine_renderer_state=(10.,True,4);a.tick()
    assert a.seq==rev and a.available()
    c.engine_renderer_state=(10.,True,5);a.tick();assert a.seq==rev+1


def test_start_and_terminal_require_matching_renderer_identity():
    a,c,s,_,_=fixture();s.take_behavior.side_effect=[event(),None,None]
    c.submit.return_value=Future();a.tick()
    assert a.phase=='loading' and a.state_message()['playing_id'] is None
    assert not a.motion_done('finished','other')
    rid=a.active['renderer_id'];assert a.motion_started(rid,{'pose_seq':3,'pose_time':.3})
    assert a.state_message()['playing_id']=='motion'
    assert not a.motion_started(rid)
    assert a.motion_done('finished',rid,{'pose_seq':40,'pose_time':2.})
    assert not a.motion_done('finished',rid)
    assert a.state_message()['last_terminal']['pose_seq']==40
    assert [call.args[1] for call in s.ack_behavior.call_args_list]==['started','finished']
    c.submit.return_value.set_result({'ok':True});a.tick();assert not a.active


def test_director_ignores_chat_feedback_and_old_generation_lock():
    a,c,s,_,_=fixture();c.director_active=True
    c.autonomous=NS(motion_blocked=lambda:True,motion_busy=True,realtime=False)
    c.text_motion.busy.acquire();c.text_motion.priority_pending=lambda:True;c.local_lipsync=True
    gate,_=feedback_gate()
    w=NS(ctl=c,isVisible=lambda:True,_tray_hidden=False,character_switching=False,quitting=False,studio_user=False,media=NS(has_active=lambda kind:True))
    gate(w,None,'respond',True,NS(transport=NS(notice_active=True),listening=True))
    assert not c.engine_ui_busy and a.available()


def test_late_renderer_result_does_not_erase_motion_metadata():
    f=Future();adapter=Mock();state={'motion':None,'motion_id':None,'motion_loading':'a'}
    c=NS(lock=threading.RLock(),state=state,pending={'a':(f,'motion',{'name':'Engine','idle_return_token':1})},pending_deadlines={},autonomous=None,motion_records={'a':{'name':'Engine','idle_return_token':1}},idle_return=adapter,pose_session=Mock())
    c.snapshot=lambda:dict(state);report=handler();c.report=lambda raw:report(c,raw)
    c.report(json.dumps({'event':'result','id':'a','ok':True}))
    assert 'a' in c.motion_records
    c.report(json.dumps({'event':'pose_wire','frame':{},'eligible':False,'revision':3,'motion_id':'a','last_motion_start':{'motion_id':'a','pose_seq':3,'pose_time':.3}}))
    assert state['motion_id']=='a';adapter.motion_started.assert_called_once()
    terminal={'motion_id':'a','reason':'finished','pose_seq':20,'pose_time':1.}
    for _ in range(2):c.report(json.dumps({'event':'pose_wire','frame':{},'eligible':True,'revision':3,'motion_id':None,'motion_terminals':[terminal]}))
    assert state['motion_id'] is None and not c.motion_records
    adapter.motion_done.assert_called_once_with('finished','a',{'pose_seq':20,'pose_time':1.})


def test_ack_queue_retains_order_until_receipt():
    s=PoseSession({'endpoint':'http://localhost:28003/v1/motions/generations','pose_stream':False},'key');s.sid='session'
    s.ack_behavior(event(),'started',{'pose_seq':1,'pose_time':.1})
    s.ack_behavior(event(),'finished',{'pose_seq':2,'pose_time':.2})
    assert [a['status'] for a in s.behavior_acks.values()]==['started','finished']
    assert list(s.behavior_acks)==[1,2]
    s.set_behavior({'mode':'autonomous','revision':1});n=s.behavior_state_seq
    s.set_behavior({'mode':'autonomous','revision':1});assert s.behavior_state_seq==n
    s.set_behavior({'mode':'autonomous','revision':2});assert s.behavior_state_seq==n+1


def test_busy_reason_reuses_diagnostic_snapshot_and_skips_unneeded_checks():
    a,c,_,state,_=fixture()
    c.snapshot=Mock(return_value=state)
    assert a.busy_reason(state)==''
    c.snapshot.assert_not_called()
    a.phase='loading'
    assert a.state_message()['busy_reason']=='engine_loading'
    a.phase='playing'
    assert a.state_message()['busy_reason']=='engine_playback'
    c.snapshot.assert_not_called()
    a.phase='idle'
    assert not a.state_message()['busy']
    c.snapshot.assert_called_once()
