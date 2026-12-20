import base64
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import threading
import pytest
from fusionvrm.motion.idle_return import IdleReturn
from fusionvrm.core.config_store import validate_config


def fixture():
    clock=[10.]
    session=Mock();session.session_id.return_value='session';session.take_behavior.return_value=None
    state={'ready':True,'model':'test','motion':None,'motion_loading':None}
    c=SimpleNamespace(snapshot=lambda:state,autonomous=None,text_motion=SimpleNamespace(busy=threading.Lock(),priority_pending=lambda:False),direct_control=False,local_lipsync=False,music_playback=False,continuous_motion=SimpleNamespace(running=lambda:False),manual_until=0,engine_ui_busy=False,engine_renderer_state=(10.,True,3),pose_session=session,submit=Mock())
    a=IdleReturn(c,{'motion_api':{'enabled':True,'pose_stream':True,'pose_recognition':True,'behavior_mode':'autonomous','behavior_policy':'walk'}},clock=lambda:clock[0]);c.invalidate_idle_return=a.invalidate
    return a,c,session,state,clock


def event(rev=0):
    return {'id':'motion','revision':rev,'session_id':'session','received':10.,'prompt':'walk','vrma':base64.b64encode(b'glTF test').decode()}


def test_only_play_engine_result(tmp_path,monkeypatch):
    import tempfile
    monkeypatch.setattr('fusionvrm.motion.idle_return.temporary_motion_dir',lambda **kw:tempfile.TemporaryDirectory(dir=tmp_path))
    a,c,s,_,_=fixture();s.take_behavior.side_effect=[event(),None]
    f=Future();c.submit.return_value=f
    a.tick();assert a.active and a.valid(0)
    op,=c.submit.call_args.args;kw=c.submit.call_args.kwargs
    assert op=='motion' and kw['return_revision']==3 and kw['motion_prompt']=='walk'
    file=Path(kw['url'].removeprefix('file://'));assert file.exists()
    f.set_result({'ok':True});a.tick();assert not file.exists()
    a.motion_done('finished');assert [call.args[1] for call in s.ack_behavior.call_args_list]==['started','finished']


def test_busy_stale_and_disabled():
    a,c,s,state,clock=fixture();state['motion']='manual';s.take_behavior.return_value=event();a.tick();c.submit.assert_not_called();assert s.ack_behavior.call_args.args[1]=='rejected'
    state['motion']=None;a.invalidate();a.tick();c.submit.assert_not_called()
    a.cfg['pose_recognition']=False;assert a.mode()=='off'


def test_config():
    assert validate_config({})['motion_api']['behavior_mode']=='off'
    with pytest.raises(ValueError):validate_config({'motion_api':{'behavior_mode':'invalid'}})


def test_state_reports_engine_owned_playback(tmp_path,monkeypatch):
    import tempfile
    monkeypatch.setattr('fusionvrm.motion.idle_return.temporary_motion_dir',lambda **kw:tempfile.TemporaryDirectory(dir=tmp_path))
    a,c,s,_,_=fixture();s.take_behavior.side_effect=[event(),None,None]
    f=Future();c.submit.return_value=f
    a.tick();assert s.set_behavior.call_args.args[0]['playing_id'] is None
    f.set_result({'ok':True});a.tick();assert s.set_behavior.call_args.args[0]['playing_id']=='motion'
    a.motion_done('finished');a.tick();assert s.set_behavior.call_args.args[0]['playing_id'] is None


@pytest.mark.parametrize('mode',['autonomous','recovery'])
def test_music_does_not_reject_or_interrupt_engine_clip(tmp_path,monkeypatch,mode):
    import tempfile
    monkeypatch.setattr('fusionvrm.motion.idle_return.temporary_motion_dir',lambda **kw:tempfile.TemporaryDirectory(dir=tmp_path))
    a,c,s,state,_=fixture();a.cfg['behavior_mode']=mode;c.music_playback=True
    s.take_behavior.side_effect=[event(),None,None,None]
    f=Future();c.submit.return_value=f
    a.tick();assert a.active and a.valid(0)
    c.music_playback=False;assert a.valid(0)
    c.music_playback=True;assert a.valid(0)
    f.set_result({'ok':True});a.tick()
    state['motion']='Engine behavior';c.music_playback=False;a.tick()
    assert a.active and a.seq==0
    assert [call.args[1] for call in s.ack_behavior.call_args_list]==['started']
    state['motion']=None;a.motion_done('finished');a.tick()
    assert s.ack_behavior.call_args.args[1]=='finished'
    assert not a.active
