from types import SimpleNamespace
from unittest.mock import Mock
from fusionvrm.studio.input_policy import input_policy, DEFAULTS
from fusionvrm.character.lighting_preferences import lighting_options
from fusionvrm.studio.scene import validate_scene
from test_stage_panels271 import compile_method
import pytest


def test_defaults_and_strict_boolean():
    assert input_policy() == DEFAULTS
    assert input_policy({'rotate':False,'zoom':'false','unknown':True}) == {**DEFAULTS,'rotate':False}


def test_operation_updates_separate_user_config_and_view():
    w=SimpleNamespace(config={'stage_options':{'grid':False,'gridColor':'#010203'}},send_view=Mock(),save_timer=Mock())
    d=SimpleNamespace(window=w,changed=Mock())
    set_op=compile_method('ui/ai_director.py','set_operation',input_policy=input_policy,lighting_options=lighting_options)
    settings=compile_method('ui/ai_director.py','operation_settings',input_policy=input_policy,lighting_options=lighting_options)
    assert not settings(d)['grid']
    set_op(d,'rotate',False);set_op(d,'grid',True)
    assert not settings(d)['rotate'] and settings(d)['grid']
    assert w.config['stage_options']['gridColor']=='#010203'
    assert w.send_view.call_count==2
    w.save_timer.start.assert_called_with(400)
    set_op(d,'unknown',True);assert w.send_view.call_count==2


def test_llm_scene_cannot_set_user_permissions():
    with pytest.raises(ValueError):validate_scene({'studio_input':{'rotate':False}})


def test_native_camera_permission():
    w=SimpleNamespace(walk_mode=True,config={'studio_input':{'rotate':False}},ctl=Mock(),set_camera_mode=Mock())
    fn=compile_method('ui/main.py','select_user_camera',input_policy=input_policy)
    fn(w,'free');w.set_camera_mode.assert_not_called()
    w.config['studio_input']['rotate']=True;fn(w,'free');w.ctl.dispatch.emit.assert_called_once_with({'op':'director_manual_camera'});w.set_camera_mode.assert_called_once_with('free')


def test_director_follow_toggle_preserves_other_options():
    w=SimpleNamespace(config={'stage_options':{'grid':True,'follow':True}},send_view=Mock(),save_timer=Mock())
    d=SimpleNamespace(window=w,changed=Mock())
    set_op=compile_method('ui/ai_director.py','set_operation',input_policy=input_policy,lighting_options=lighting_options)
    settings=compile_method('ui/ai_director.py','operation_settings',input_policy=input_policy,lighting_options=lighting_options)
    set_op(d,'follow',False)
    assert not settings(d)['follow'] and settings(d)['grid']
    w.send_view.assert_called_once()
