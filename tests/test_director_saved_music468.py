"""Regression tests for local designs and the real Director controller methods."""
import copy
import json
import time
import uuid
from types import SimpleNamespace as S
from unittest.mock import Mock

import pytest

from fusionvrm.media.music_library import catalog, music_metadata, music_rows
from fusionvrm.realtime.conversation_log import ConversationLog
from fusionvrm.studio.cues import CueCursor
from fusionvrm.studio.director import DirectorProgress
from fusionvrm.studio.music_scene import load_music_scene, save_music_scene
from fusionvrm.studio.scene import validate_scene, motion_at
from test_director_music4512 import track
from test_music_controls251 import music
from test_redundancy458 import extracted, ROOT


def design(ident='track1',prompt='dance'):
    return validate_scene({'name':'星空','music':ident,'base':{'motion':{'prompt':prompt}},
                           'timeline':[{'at':10,'set':{'motion':{'prompt':'bow'}}}],
                           'cues':[{'at':4,'speech':'こんにちは'}]})


def test_roundtrip_and_separate_tracks(tmp_path):
    a,p=track(tmp_path);b,q=track(tmp_path,'track2')
    assert load_music_scene(a) is None
    save_music_scene(a,design());save_music_scene(b,design('track2','walk'))
    assert load_music_scene(a)==design()
    assert motion_at(load_music_scene(a),12)['prompt']=='bow'
    assert motion_at(load_music_scene(b),0)['prompt']=='walk'
    assert {f.name for f in p.parent.iterdir()}=={'song.mp3','song.json','director.json'}
    save_music_scene(a,design(prompt='spin'));assert load_music_scene(a)==design(prompt='spin')
    assert load_music_scene(b)==design('track2','walk')


def test_invalid_design_cannot_overwrite(tmp_path):
    row,path=track(tmp_path);save_music_scene(row,design());old=path.with_name('director.json').read_bytes()
    for scene in (design('other'),{'music':'track1','vrma':'not allowed'}):
        with pytest.raises(ValueError):save_music_scene(row,scene)
        assert path.with_name('director.json').read_bytes()==old


@pytest.mark.parametrize('invalid',['wrong_id','bad_json','symlink','too_large','unknown_field'])
def test_bad_saved_design_rejected(tmp_path,invalid):
    row,path=track(tmp_path);file=path.with_name('director.json')
    if invalid=='symlink':file.symlink_to(path.with_name('song.json'))
    else:file.write_text({'wrong_id':json.dumps(design('other')),'bad_json':'{','too_large':' '*720001,'unknown_field':json.dumps({'music':'track1','vrma':'x'})}[invalid])
    with pytest.raises(ValueError):load_music_scene(row)


def controller(root):
    row,path=track(root);other,_=track(root,'track2')
    cls=extracted('ui/ai_director.py','AIDirector',{'select_music','apply','remember_music_scene','_set','submit','completed','stop_pending','music_finished','play_scene_music'},
                  copy=copy,time=time,uuid=uuid,CueCursor=CueCursor,DirectorProgress=DirectorProgress,validate_scene=validate_scene,
                  music_rows=music_rows,music_metadata=music_metadata,catalog=catalog,load_music_scene=load_music_scene,save_music_scene=save_music_scene)
    d=cls();player=S(current=None,player=S(position=lambda:0),play_selected=Mock(),hide_lyrics=Mock())
    media=S(history_rows=lambda:[row,other],_submit=Mock(return_value={'id':'newjob'}),cancel=Mock())
    d.window=S(desktop_stage=True,walk_mode=True,studio_user=False,quitting=False,media=media,music_player=player)
    d.settings=Mock(return_value={});d.music_context=Mock(return_value={});d.current=None;d.pending=None;d.pending_proposal=False;d.pending_music_id=None
    d.undo_stack=[];d.redo_stack=[];d.history=[];d.log=ConversationLog();d.timer=Mock();d.changed=Mock();d.music_control=Mock()
    for name in ('close_cue_audio','setup_cue_audio','restore_motion','sync_renderer'):setattr(d,name,Mock())
    return d,row,path


def test_saved_replay_without_director_llm_or_rewrite(tmp_path):
    d,row,path=controller(tmp_path);scene=design();save_music_scene(row,scene);file=path.with_name('director.json');original=file.stat().st_mtime_ns
    d.select_music('track1','saved');assert d.current==scene and d.elapsed==0
    d.window.music_player.play_selected.assert_called_once_with(row,restart=True)
    d.window.media._submit.assert_not_called();d.sync_renderer.assert_called_once_with(fade=True)
    assert file.stat().st_mtime_ns==original
    d.music_finished(path);assert d.current is None and load_music_scene(row)==scene


def test_new_generation_is_bound_and_starts_only_when_complete(tmp_path):
    d,row,path=controller(tmp_path);save_music_scene(row,design());d.current=design('track2');d.history=[('user','old scene')]
    d.select_music('track1','new');private=d.window.media._submit.call_args.kwargs['private']
    assert private['current'] is None and private['history']==[]
    assert [t['id'] for t in private['music']['library']]==['track1']
    assert private['music']['id']=='track1' and private['music']['lyrics']=='星が光る'
    d.window.music_player.play_selected.assert_not_called();assert load_music_scene(row)==design()
    d.completed({'result':{'reply':'ok','scene':design('track2','spin'),'music_action':'pause'}},{'id':'newjob','state':'completed'})
    assert d.current==design(prompt='spin') and load_music_scene(row)==d.current
    d.window.music_player.play_selected.assert_called_once_with(row,restart=True);d.music_control.assert_not_called()


@pytest.mark.parametrize('state',['failed','cancelled','null','stale'])
def test_unsuccessful_generation_preserves_design(tmp_path,state):
    d,row,path=controller(tmp_path);save_music_scene(row,design());d.select_music('track1','new')
    if state=='stale':d.stop_pending()
    event={'result':{'reply':'ok','scene':None if state=='null' else design(prompt='new')}}
    d.completed(event,{'id':'newjob','state':'completed' if state in ('null','stale') else state})
    assert d.current is None and load_music_scene(row)==design()
    d.window.music_player.play_selected.assert_not_called()


def test_music_only_clears_director_but_keeps_saved_design(tmp_path):
    d,row,path=controller(tmp_path);save_music_scene(row,design());d.current=design();d.select_music('track1','music')
    assert d.current is None and d.status=='楽曲のみ再生' and load_music_scene(row)==design()
    d.restore_motion.assert_called_once_with(stand=True);d.window.music_player.play_selected.assert_called_once_with(row,restart=True)
    d.window.media._submit.assert_not_called()


def test_implicit_music_clock_saves_only_current_local_track(tmp_path):
    d,row,path=controller(tmp_path);d.window.music_player.current=path
    scene=validate_scene({'clock':'music','base':{'motion':{'prompt':'dance'}}});d.apply(scene)
    assert d.current==scene and load_music_scene(row)==dict(scene,music='track1')


def test_missing_scene_or_user_mode_is_not_played(tmp_path):
    d,row,path=controller(tmp_path)
    with pytest.raises(ValueError):d.select_music('track1','saved')
    d.window.studio_user=True
    with pytest.raises(ValueError):d.select_music('track1','music')
    d.window.music_player.play_selected.assert_not_called()


def test_save_failure_visible_without_undoing_applied_scene(tmp_path):
    d,row,path=controller(tmp_path);path.with_name('director.json').mkdir()
    d.apply(design());assert d.current==design() and '保存に失敗' in d.status
    assert '保存に失敗' in d.log.toPlainText()


def test_removed_controls_and_version_agreement():
    source=(ROOT/'ui/text_input.py').read_text()
    for label in ('元に戻す','やり直す','3案を提案','演出案を選択','proposal_controls','propose_button','choose_button'):
        assert label not in source
    import fusionvrm
    assert fusionvrm.__version__==(ROOT.parent.parent/'VERSION').read_text().strip()==(ROOT/'resources/VERSION').read_text().strip()
    assert fusionvrm.__version__==json.loads((ROOT.parent.parent/'package.json').read_text())['version']
