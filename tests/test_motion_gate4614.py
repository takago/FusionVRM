from types import SimpleNamespace as NS
from threading import Lock, Event
from fusionvrm.motion.motion_gate import motion_gate
from fusionvrm.motion.idle_return import MotionCoordinator
from fusionvrm.character.draw_mode import draw_mode


def setup():
    state={'ready':True,'model':'avatar'}
    adapter=NS(mode=lambda:'autonomous',active=None,future=None,phase='idle',unavailable_reason=lambda state=None:'')
    adapter.busy_reason=lambda state=None:MotionCoordinator.busy_reason(adapter,state)
    session=NS(enabled=True,thread=object(),stop=Event(),lock=Lock(),frame={},frame_at=10.,
               session_id=lambda:'id',behavior_supported=True,latest_behavior=lambda:{})
    ctl=NS(idle_return=adapter,pose_session=session,snapshot=lambda:state)
    return ctl,adapter,session,state


def test_gate_ready_ui_and_normal_playback():
    c,a,s,_=setup()
    assert motion_gate(c,10.)==dict(mode='autonomous',start_blocked=False,reason='',pose_stale=False)
    a.unavailable_reason=lambda state=None:'ui_busy'
    assert motion_gate(c,10.)['reason']=='ui_busy'
    a.active={'id':'clip'};a.phase='playing'
    assert motion_gate(c,10.)['reason']=='engine_playback'
    assert not motion_gate(c,10.)['pose_stale']
    assert motion_gate(c,10.75)['pose_stale']
    a.future=object();assert motion_gate(c,10.)['reason']=='engine_loading'


def test_engine_wait_for_data_distinguished_from_planned_wait():
    c,a,s,_=setup()
    s.latest_behavior=lambda:{'stage':'recognition','detail':'awaiting_full_idle_window'}
    assert motion_gate(c,10.)['reason']=='awaiting_full_idle_window'
    for stage in ('waiting','planning','generation','prefetched'):
        s.latest_behavior=lambda:{'stage':stage,'detail':'2'}
        assert not motion_gate(c,10.)['start_blocked']
    s.session_id=lambda:None
    assert motion_gate(c,10.)['reason']=='pose_connection_wait'
    s.session_id=lambda:'id';s.behavior_supported=False
    assert motion_gate(c,10.)['reason']=='behavior_unsupported'


def test_disabled_mode_and_missing_pose_are_not_confused():
    c,a,s,state=setup();a.mode=lambda:'off'
    assert motion_gate(c,10.)['start_blocked'] is None
    assert motion_gate(c,11.)['pose_stale']
    s.frame=None
    assert motion_gate(c,10.)['pose_stale']
    s.enabled=False
    assert motion_gate(c,11.)['pose_stale'] is None
    s.enabled=True;state['ready']=False
    assert motion_gate(c,11.)['pose_stale'] is None


def test_draw_mode_env(monkeypatch):
    monkeypatch.delenv('FUSIONVRM_DRAW_MODE',raising=False)
    assert draw_mode()=='raf'
    monkeypatch.setenv('FUSIONVRM_DRAW_MODE',' timer ')
    assert draw_mode()=='timer'
    assert draw_mode('anything')=='raf'
