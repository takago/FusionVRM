"""Test the real controller and playback methods without Qt or a GPU."""
import copy
import time
from types import SimpleNamespace as S
from unittest.mock import Mock
import pytest
from fusionvrm.studio.scene import validate_scene
from fusionvrm.studio.cues import CueCursor
from test_redundancy458 import extracted
from test_music_controls251 import music


def controller(scene):
    cls=extracted('ui/ai_director.py','AIDirector',{'_set','sync_renderer','music_finished','music_start_blocked'},copy=copy,time=time,CueCursor=CueCursor)
    d=cls();d.window=S(quitting=False,walk_mode=True,ctl=S(dispatch=S(emit=Mock())),music_player=S(current=None,hide_lyrics=Mock()))
    d.current=scene;d.undo_stack=[];d.redo_stack=['old'];d.pending='pending-job';d.timer=Mock();d.changed=Mock();d.scene_start_at=0
    for name in ('close_cue_audio','setup_cue_audio','restore_motion','play_scene_music'):setattr(d,name,Mock())
    return d


@pytest.mark.parametrize('scene,clears',[
    ({'music':'track1'},True),({'clock':'music'},True),({'music':'other'},False),({'clock':'elapsed'},False),({'music':'track1','clock':'elapsed'},False)])
def test_natural_end_clears_only_music_clock_scenes(music,scene,clears):
    m,p,b,_,path=music;d=controller(validate_scene(scene));d.window.music_player=m;m.owner.ai_director=d
    previous=copy.deepcopy(d.current);m.status('end')
    assert m.current is None and d.pending=='pending-job'
    if clears:
        assert d.current is None and d.status=='演出終了';assert d.undo_stack==[previous] and d.redo_stack==[]
        d.restore_motion.assert_called_once_with(stand=True);d.timer.stop.assert_called_once()
        assert d.window.ctl.dispatch.emit.call_args_list[0].args[0]=={'op':'director_scene','scene':None,'fade':True}
        b.hide_music.assert_called_once_with('track1',board_id=1)
    else:
        assert d.current==previous;b.hide_music.assert_not_called()


@pytest.mark.parametrize('action',['pause','stop','invalid'])
def test_pause_manual_stop_and_failure_do_not_end_scene(music,action):
    m,p,b,_,path=music;d=controller(validate_scene({'music':'track1'}));m.owner.ai_director=d
    if action=='pause':m.pause()
    elif action=='stop':m.stop_track('track1')
    else:m.status('invalid')
    assert d.current is not None;b.hide_music.assert_not_called()


def test_start_fade_and_only_selected_song_waits(music):
    m,p,b,_,path=music;d=controller(None);d.window.music_player=m;m.owner.ai_director=d
    m.finish();m.enqueue({'id':'track1','result':str(path)})
    d._set(validate_scene({'music':'track1'}));assert d.scene_start_at>d.last_tick
    assert d.window.ctl.dispatch.emit.call_args_list[0].args[0]['fade'] is True
    m.tick();assert m.current is None
    d.scene_start_at=time.monotonic()-1;m.tick();assert m.current==path
    p.position.return_value=3000;d.window.ctl.dispatch.emit.reset_mock();d._set(validate_scene({'base':{'floor':{'glow':.5}}},d.current));assert d.window.ctl.dispatch.emit.call_args_list[0].args[0]['fade'] is False


def test_lyrics_guard_does_not_hide_replaced_board():
    cls=extracted('board/browser_proxy.py','BrowserProxy',{'hide_music'});b=cls();b.hide_board=Mock();b.music_id='other';b.source_kind='html';b.remote_token=None;b.layer_music={2:('track1',4),3:('other',5)};b.layer_remote={}
    b.hide_music('track1');b.hide_music('track1',3);b.hide_board.assert_not_called()
    b.hide_music('track1',2);b.hide_board.assert_called_once_with(2)
    b.hide_board.reset_mock();b.music_id='track1';b.remote_token='new';b.hide_music('track1');b.hide_board.assert_not_called()
