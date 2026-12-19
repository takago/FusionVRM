"""Director music integration: no Qt device or remote model is required."""
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as S
from unittest.mock import Mock

import pytest

from fusionvrm.media.music_library import catalog, music_rows
from fusionvrm.studio.cues import CueCursor
from fusionvrm.studio.director import DirectorError, parse_response
from fusionvrm.studio.scene import motion_at, validate_scene
from fusionvrm.studio.motion_status import motion_progress
from test_engine_behavior import fixture as engine_fixture
from test_music_controls251 import music
from test_redundancy458 import extracted


def track(root, ident='track1', title='星空の歌'):
    path = root / 'music' / ident / 'song.mp3'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    path.with_name('song.json').write_text(json.dumps({'title': title, 'lyrics': '星が光る', 'style': 'pop'}), encoding='utf-8')
    return {'id': ident, 'kind': 'music_mcp', 'state': 'completed', 'result': str(path), 'title': title}, path


def response(**value):
    return json.dumps({'choices': [{'message': {'content': json.dumps(value, ensure_ascii=False)}}]})


def test_library_has_only_local_completed_tracks_and_no_paths(tmp_path):
    row,path=track(tmp_path)
    failed,_=track(tmp_path,'failed');failed['state']='failed'
    missing={**row,'id':'missing'}
    link=tmp_path/'music'/'linked';link.mkdir();(link/'song.mp3').symlink_to(path)
    linked={**row,'id':'linked','result':str(link/'song.mp3')}
    rows=music_rows([row,failed,missing,linked,row])
    assert list(rows)==['track1']
    assert catalog(rows)==[{'id':'track1','title':'星空の歌','style':'pop','lyrics_excerpt':'星が光る'}]
    assert str(tmp_path) not in json.dumps(catalog(rows))


def test_scene_preserves_song_and_legacy_scenes_and_detaches():
    legacy=validate_scene({'name':'legacy'})
    assert 'music' not in legacy and legacy['clock']=='elapsed'
    scene=validate_scene({'music':'track1'},legacy)
    assert scene['music']=='track1' and scene['clock']=='music'
    assert validate_scene({'base':{'floor':{'glow':1.0}}},scene)['music']=='track1'
    assert validate_scene(scene)==scene
    detached=validate_scene({'music':None},scene)
    assert detached['music'] is None and detached['clock']=='elapsed'


@pytest.mark.parametrize('ident',['../song.mp3','https://example.org/song','/tmp/song.mp3',42,'', 'x'*81])
def test_scene_rejects_paths_and_invalid_identifiers(ident):
    with pytest.raises(ValueError):validate_scene({'music':ident})


def test_llm_can_only_select_listed_track():
    music={'library':[{'id':'track1'}]}
    assert parse_response(response(reply='ok',scene={'music':'track1'}),None,music)['scene']['music']=='track1'
    with pytest.raises(DirectorError):parse_response(response(reply='ok',scene={'music':'unknown'}),None,music)
    assert parse_response(response(reply='ok',scene=None,music_action='pause'),None,music)['music_action']=='pause'
    with pytest.raises(DirectorError):parse_response(response(reply='ok',scene=None,music_action='download'),None,music)


def test_audio_band_validation_and_defaults():
    scene=validate_scene({'base':{'lighting':{'audio':.5,'audio_band':'low'},'floor':{'audio_band':'high'}}})
    assert scene['base']['lighting']['audio_band']=='low'
    assert scene['base']['floor']['audio_band']=='high'
    assert validate_scene({})['base']['lighting']['audio']==0
    with pytest.raises(ValueError):validate_scene({'base':{'floor':{'audio_band':'unknown'}}})


def test_explicit_selection_prioritizes_song_and_preserves_queue(music):
    m,p,_,_,path=music
    row2,path2=track(path.parent.parent.parent,'track2')
    row3,path3=track(path.parent.parent.parent,'track3')
    m.enqueue(row3);m.play_selected(row2)
    assert m.current is None and list(m.queue)==[path2,path3]
    m.tick(busy=True);assert m.current is None
    m.tick();assert m.current==path2 and list(m.queue)==[path3]
    calls=p.play.call_count;m.play_selected(row2);assert p.play.call_count==calls and m.current==path2
    m.play_selected(row2,restart=True);assert m.current is None and list(m.queue)==[path2,path3]
    m.tick();assert m.current==path2 and p.play.call_count==calls+1
    m.stop_track('track2');assert m.current is None and list(m.queue)==[path3]
    m.tick();assert m.current==path3
    m.stop_track('track2');assert m.current==path3


def test_natural_end_records_final_clock(music):
    m,p,_,_,path=music;p.position.return_value=4999;p.duration.return_value=5000
    m.status('end');assert m.last_ended==(path,5.) and m.current is None
    m.play_selected({'id':'track1','result':str(path)},restart=True);assert m.last_ended is None


def make_director(path):
    a,c,session,state,clock=engine_fixture();c.idle_return=a;c.dispatch=S(emit=Mock());c.music_playback=True
    session.latest_behavior.return_value={'stage':'generation'}
    player=S(current=path,paused=False,playing=S(is_set=lambda:True),player=S(position=lambda:3000),analysis={'rms':.4,'spectrum':[.2]*32},queue=[],last_ended=None)
    cls=extracted('ui/ai_director.py','AIDirector',{'tick','suspend_music_motion','update_motion','stand_if_owned','restore_motion','check_motion_fault'},time=time,motion_at=motion_at,motion_blocker=lambda *_:'',motion_progress=motion_progress)
    d=cls();d.window=S(ctl=c,music_player=player,quitting=False,walk_mode=True,studio_user=False)
    d.current=validate_scene({'music':'track1','duration':2,'base':{'motion':{'mode':'autonomous','prompt':'dance'}}})
    d.last_motion=None;d.original_motion=None;d.last_tick=time.monotonic();d.elapsed=0;d.cue_audio=None;d.execute_cues=Mock();d.motion_ended=False;d.motion_fault_since=None;d.music_motion_active=False
    return d,c,a,player,state,clock


def test_bound_track_runs_engine_and_uses_actual_clock_past_scene_duration(tmp_path):
    _,path=track(tmp_path);d,c,a,p,_,clock=make_director(path)
    d.tick();assert d.elapsed==3 and d.last_audio==.4 and d.last_motion==('autonomous','dance')
    assert d.music_motion_active
    clock[0]=13;c.engine_renderer_state=(13,True,3)
    assert a.unavailable_reason()==''
    assert c.dispatch.emit.call_args.args[0]['spectrum']==[.2]*32
    c.direct_control=True;assert a.unavailable_reason()=='direct_control'


def test_pause_and_unrelated_track_freeze_and_resume(tmp_path):
    _,path=track(tmp_path);_,other=track(tmp_path,'track2');d,c,a,p,_,_=make_director(path)
    d.tick();p.paused=True;d.tick()
    assert d.elapsed==3 and a.mode()=='autonomous'
    assert not any(x.args==({'op':'director_stand'},) for x in c.dispatch.emit.call_args_list)
    p.paused=False;p.current=other;p.player.position=lambda:123000;d.tick()
    assert d.elapsed==3 and a.mode()=='off'
    p.current=path;p.player.position=lambda:4000;d.tick()
    assert d.elapsed==4 and a.mode()=='autonomous'
    p.last_ended=(path,6.);p.current=other;d.tick()
    assert d.elapsed==6 and a.mode()=='off'


@pytest.mark.parametrize('mode',['autonomous','recovery'])
def test_ordinary_music_does_not_block_engine(mode):
    a,c,s,state,clock=engine_fixture();a.cfg['behavior_mode']=mode
    for playing in (False,True,False,True):
        c.music_playback=playing;a.tick()
        assert a.available()
        assert s.set_behavior.call_args.args[0]['busy'] is False
    for key,reason in [('motion','motion_playback'),('motion_loading','motion_loading')]:
        state[key]='manual';assert a.unavailable_reason()==reason;state[key]=None
    c.direct_control=True;assert a.unavailable_reason()=='direct_control'
    c.direct_control=False;c.continuous_motion.running=lambda:True;assert a.unavailable_reason()=='other_motion'
    c.continuous_motion.running=lambda:False;a.cfg['behavior_mode']='off';assert a.unavailable_reason()=='inactive'


def test_same_track_edit_does_not_restart_and_invalid_selection_not_applied(tmp_path):
    _,path=track(tmp_path)
    cls=extracted('ui/ai_director.py','AIDirector',{'_set','apply'},copy=copy,time=time,validate_scene=validate_scene,CueCursor=CueCursor)
    d=cls();d.window=S(desktop_stage=True,walk_mode=True,music_player=S(current=path,player=S(position=lambda:4500)))
    d.current=validate_scene({'music':'track1'});d.undo_stack=[];d.redo_stack=[];d.timer=Mock();d.changed=Mock()
    for name in ('close_cue_audio','setup_cue_audio','restore_motion','sync_renderer','play_scene_music','remember_music_scene'):setattr(d,name,Mock())
    d.apply(validate_scene({'name':'updated'},d.current));d.play_scene_music.assert_not_called()
    assert d.elapsed==4.5 and d.cue_cursor.previous==4.5
    old=d.current;d.play_scene_music.side_effect=ValueError('missing')
    with pytest.raises(ValueError):d.apply(validate_scene({'music':'missing'},d.current))
    assert d.current==old and len(d.undo_stack)==1
