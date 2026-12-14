"""Exercise the mode selection policy without loading native Qt."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]/'src/fusionvrm'


def methods(file,cls,names):
    p=ROOT/file
    c=next(x for x in ast.parse(p.read_text()).body if isinstance(x,ast.ClassDef) and x.name==cls)
    ns={}
    exec(compile(ast.Module(body=[x for x in c.body if isinstance(x,ast.FunctionDef) and x.name in names],type_ignores=[]),str(p),'exec'),ns)
    return ns


def test_generation_modes_show_only_relevant_fields():
    ns=methods('ui/motion_test.py','MotionTest',{'update_generation'})
    d=SimpleNamespace(**{name:Mock() for name in ('prompt','generate_button','duration_row','duration','repeat_row','repeat_duration','chunk_row','chunk_duration','duration_label','mode_help','replay_button','save_button','loop','speed')})
    d.gateway=True;d.describing=False;d.describe_button=Mock();d.caption=Mock()
    d.ctl=SimpleNamespace(text_motion=Mock(),continuous_motion=Mock())
    d.ctl.text_motion.settings.return_value={'engine':'ardy'};d.ctl.continuous_motion.enabled.return_value=True
    d.modes={mode:Mock() for mode in ('single','sequence','repeat')};d.gen_busy=False;d.repeat_token=None;d.last_result={}
    for mode in d.modes:
        d.generation_mode=lambda:mode
        ns['update_generation'](d)
        d.describe_button.setVisible.assert_called_with(mode!='repeat')
        d.duration_row.setVisible.assert_called_with(mode!='repeat')
        d.repeat_row.setVisible.assert_called_with(mode=='repeat')
        d.chunk_row.setVisible.assert_called_with(mode=='repeat')
        d.duration_label.setText.assert_called_with('各動作の既定の長さ' if mode=='sequence' else 'モーションの長さ')
        d.chunk_duration.setEnabled.assert_called_with(True)
        d.loop.setVisible.assert_called_with(mode!='repeat')
        d.generate_button.setEnabled.assert_called_with(True)
    d.repeat_token='active';ns['update_generation'](d);d.generate_button.setEnabled.assert_called_with(False)
    d.chunk_duration.setEnabled.assert_called_with(False)
    d.repeat_token=None;d.ctl.continuous_motion.enabled.return_value=False;ns['update_generation'](d);d.generate_button.setEnabled.assert_called_with(False)
    d.modes['repeat'].setEnabled.assert_called_with(False)


def test_board_music_state_does_not_emit_user_action():
    ns=methods('board/board.py','MiniBrowser',{'update_music_controls'})
    b=SimpleNamespace(music_id='track',music_seq=9,motion_switch=Mock(),music_label=Mock(),music_buttons={key:Mock() for key in ('play','pause','stop')})
    f=ns['update_music_controls'];f(b,'track',8,'playing',True,True)
    b.motion_switch.setChecked.assert_not_called()
    f(b,'track',9,'playing',True,True);b.motion_switch.setChecked.assert_called_with(True);b.motion_switch.setEnabled.assert_called_with(True)
    f(b,'track',9,'paused',True,False);b.motion_switch.setChecked.assert_called_with(False);b.motion_switch.setEnabled.assert_called_with(False)


def test_repeat_passes_local_chunk_and_total():
    ns=methods('ui/motion_test.py','MotionTest',{'start_repeat'})
    d=SimpleNamespace(prompt=Mock(),gen_busy=False,ctl=SimpleNamespace(continuous_motion=Mock()),repeat_duration=Mock(),chunk_duration=Mock(),plan_label=Mock(),gen_status=Mock(),update_generation=Mock())
    d.prompt.toPlainText.return_value='dance';d.repeat_duration.value.return_value=30;d.chunk_duration.value.return_value=4.5
    ns['start_repeat'](d)
    d.ctl.continuous_motion.start.assert_called_once_with('dance',30,chunk_duration=4.5)
    d.repeat_duration.value.return_value=0
    ns['start_repeat'](d)
    d.ctl.continuous_motion.start.assert_called_with('dance',None,chunk_duration=4.5)
