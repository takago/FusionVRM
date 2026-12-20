"""Exercise actual feedback gate without Qt/display dependencies."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from fusionvrm.character.stroll_preferences import should_pause_stroll
from fusionvrm.studio.motion_status import behavior_label, reason_label
from test_engine_behavior import fixture

ROOT=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui'


def feedback_gate():
    tree=ast.parse((ROOT/'main_feedback.py').read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='refresh_feedback')
    start=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='motion_state')
    end=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='controls')
    stub=ast.parse('def gate(self, chat, phase, playing, session):\n    pass\n    return stroll_blocked')
    stub.body[0].body=fn.body[start:end]+stub.body[0].body[-1:]
    qt=NS(activeModalWidget=Mock(return_value=None),activePopupWidget=Mock(return_value=None))
    env=dict(QApplication=qt,should_pause_stroll=should_pause_stroll,BUSY_PHASES={'respond'},time=NS(monotonic=lambda:10.))
    exec(compile(ast.fix_missing_locations(stub),'<feedback gate>','exec'),env)
    return env['gate'],qt


@pytest.mark.parametrize('director_visible',[True,False])
def test_window_focus_and_popup_do_not_block_engine(director_visible):
    a,c,_,_,_=fixture();gate,qt=feedback_gate()
    w=NS(ctl=c,isVisible=lambda:True,_tray_hidden=False,character_switching=False,quitting=False,studio_user=False,media=NS(has_active=lambda kind:False))
    chat=NS(isVisible=lambda:director_visible,isActiveWindow=lambda:director_visible)
    qt.activePopupWidget.return_value=object()
    assert gate(w,chat,'',False,None) # procedural stroll still blocked
    assert not c.engine_ui_busy and a.available()
    assert gate(w,chat,'respond',False,NS(transport=NS()))
    assert c.engine_ui_busy and a.unavailable_reason()=='ui_busy'


def test_real_exclusions_and_renderer_reason():
    a,c,_,state,clock=fixture()
    state['motion']='manual VRMA';assert a.unavailable_reason()=='motion_playback'
    state['motion']=None;c.direct_control=True;assert a.unavailable_reason()=='direct_control'
    c.direct_control=False;c.manual_until=11;assert a.unavailable_reason()=='manual_hold'
    c.manual_until=0;c.music_playback=True;assert a.available()
    c.engine_renderer_state=(10.,False,3);assert a.unavailable_reason()=='other_motion'
    clock[0]=11;assert a.unavailable_reason()=='renderer_unavailable'


def test_wait_reason_labels():
    assert '姿勢不明' in behavior_label({'stage':'waiting','detail':'posture_uncertain'})
    assert '予定された休止 2秒' in behavior_label({'stage':'waiting','detail':'2'})
    assert '操作後' in reason_label('manual_hold')
    assert '秒' not in behavior_label({'stage':'waiting','detail':'already_upright'})


def test_hidden_window_refresh_only():
    tree=ast.parse((ROOT/'text_input.py').read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='TextInput')
    fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='refresh_visible')
    env={};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<window refresh>','exec'),env)
    w=NS(isVisible=Mock(return_value=False),refresh=Mock())
    env['refresh_visible'](w);w.refresh.assert_not_called()
    w.isVisible.return_value=True;env['refresh_visible'](w);w.refresh.assert_called_once()


def test_no_secondary_pose_simulation_timer():
    source=(ROOT/'main.py').read_text()
    assert 'pose_watchdog' not in source
    assert 'fusionvrmPoseWatchdog' not in source


@pytest.mark.parametrize('chat_visible,chat_active',[(False,False),(True,False),(True,True)])
def test_chat_focus_does_not_block_idle_stroll(chat_visible,chat_active):
    a,c,_,state,_=fixture();gate,qt=feedback_gate()
    w=NS(ctl=c,isVisible=lambda:True,_tray_hidden=False,character_switching=False,quitting=False,studio_user=False,media=NS(has_active=lambda kind:False))
    chat=NS(isVisible=lambda:chat_visible,isActiveWindow=lambda:chat_active)
    assert not gate(w,chat,'',False,None)
    assert not c.engine_ui_busy and a.available()
    for phase,playing in [('respond',False),('listen',False),('recognize',False),('',True)]:
        assert gate(w,chat,phase,playing,NS(transport=NS()))
    state['motion']='manual VRMA';assert gate(w,chat,'',False,None)
    state['motion']=None
    state['motion_loading']=True;assert gate(w,chat,'',False,None)
    state['motion_loading']=False
    c.manual_until=11;assert gate(w,chat,'',False,None)
    c.manual_until=0
    qt.activeModalWidget.return_value=object();assert gate(w,chat,'',False,None)
    qt.activeModalWidget.return_value=None
    assert not gate(w,chat,'',False,None)


def test_disconnected_conversation_phase_cannot_hold_autonomous_motion():
    a,c,_,_,_=fixture();gate,_=feedback_gate()
    w=NS(ctl=c,isVisible=lambda:True,_tray_hidden=False,character_switching=False,quitting=False,studio_user=False,media=NS(has_active=lambda kind:False))
    chat=NS(isVisible=lambda:False)
    assert not gate(w,chat,'respond',False,None)
    assert a.available() and c.engine_ui_reasons==[] and c.engine_ui_phase==''
    assert gate(w,chat,'respond',False,NS(transport=NS()))
    assert c.engine_ui_reasons==['conversation_busy'] and c.engine_ui_phase=='respond'
    assert '会話処理中' in reason_label('ui_busy',c)
    assert gate(w,chat,'',False,NS(transport=NS(notice_active=True)))
    assert c.engine_ui_reasons==['notice_active'] and '通知処理中' in reason_label('ui_busy',c)
