from concurrent.futures import Future
from copy import deepcopy
import math
import os
from unittest.mock import Mock

import pytest
from test_continuous_motion320 import SAMPLES, ctl, eventually
from fusionvrm.motion.continuous import endpoint_pose

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6.QtWidgets')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from fusionvrm.ui.motion_monitor import measure, MotionMonitor


@pytest.fixture(autouse=True)
def isolated_monitor_settings(monkeypatch, tmp_path):
    # Keep the monitor's compact/opacity settings independent of the desktop.
    monkeypatch.setattr('fusionvrm.ui.motion_monitor.QSettings',
                        lambda *_: QSettings(str(tmp_path / 'monitor.ini'), QSettings.Format.IniFormat))


def monitor_controller():
    # These optional services are absent in the manual-playback fixture.
    controller = Mock(pose_session=None, idle_return=None, diagnostic_history=None,
                      draw_mode='raf')
    controller.continuous_motion.playback_info.return_value = None
    controller.playing_prompt.return_value = None
    return controller


def test_angles_speed_and_gaps():
    p = endpoint_pose(SAMPLES/'B.vrma')[0]
    for k in p['rotations']:
        p['rotations'][k] = [0,0,0,1]
    previous = deepcopy(p)
    p['rotations']['leftLowerLeg'] = [.5,0,0,math.sqrt(.75)]
    p['rotations']['head'] = [0,0,0,-1]
    _, knees, tilt, arms, speed = measure(p, previous, .1)
    assert knees == (60,0) and tilt == [0,0] and arms == (90,90)
    assert speed[0] == pytest.approx(30)
    assert measure(p, previous, 1)[-1] == (None,)


def test_only_playing_prompt(ctl):
    m = ctl.continuous_motion
    m.start('wave', 12)
    eventually(lambda: len(ctl.jobs)==2)
    assert m.playback_info('preview/0') == 'wave'
    assert m.playback_info('preview/1') is None
    ctl.finish()
    eventually(lambda: m.playback_info('preview/1'))
    assert m.playback_info('preview/0') is None
    assert m.playback_info('preview/1') == 'wave'


def test_one_request_and_discard_late_result():
    app = QApplication.instance() or QApplication([])
    c = monitor_controller()
    c.snapshot.return_value = dict(model='a',ready=True)
    c.continuous_motion.playback_info.return_value = None
    first,second = Future(),Future()
    c.submit.side_effect = [first,second]
    dialog = MotionMonitor(c)
    dialog.show()
    dialog.poll()
    assert c.submit.call_count == 1
    dialog.close()
    assert not dialog.timer.isActive()
    dialog.show()
    result = dict(ok=True,pose=endpoint_pose(SAMPLES/'B.vrma')[0])
    first.set_result(result)
    app.processEvents()
    assert not dialog.graph.samples
    second.set_result(result)
    app.processEvents()
    assert len(dialog.graph.samples) == 1
    assert not dialog.grab().isNull()
    dialog.close()
    assert not dialog.graph.samples


def test_voice_prompt_visible_only_during_playback():
    app = QApplication.instance() or QApplication([])
    c = monitor_controller()
    c.snapshot.return_value = dict(model='a', ready=True, motion='stream/1', motion_id='a1')
    c.playing_prompt.return_value = 'Raise your right hand.'
    c.continuous_motion.playback_info.return_value = None
    c.submit.return_value = Future()
    dialog = MotionMonitor(c)
    dialog.show()
    app.processEvents()
    assert dialog.prompt.text() == 'プロンプト：Raise your right hand.'
    c.playing_prompt.assert_called_with('a1')
    c.continuous_motion.playback_info.assert_not_called()
    c.snapshot.return_value.update(motion=None, motion_id=None)
    dialog.poll()
    assert not dialog.prompt.text() and not dialog.prompt.toolTip()
    dialog.close()


def test_prompt_ja_and_original_tooltip():
    from fusionvrm.motion.prompt_label import label_for
    app = QApplication.instance() or QApplication([])
    c = monitor_controller()
    c.snapshot.return_value = dict(model='a', ready=True, motion='stream/A', motion_id='A')
    c.playing_prompt.return_value = label_for('Wave right.', '右手を振る')
    c.pose_session = Mock(recognize=True)
    c.pose_session.latest_caption.return_value = {'text': '右手を振る', 'original_text': 'Wave right.'}
    c.pose_session.latest_behavior.return_value = None
    c.submit.return_value = Future()
    dialog = MotionMonitor(c)
    dialog.show()
    app.processEvents()
    assert dialog.prompt.text() == 'プロンプト：右手を振る'
    assert 'Wave right.' in dialog.prompt.toolTip()
    assert dialog.caption.text() == '認識：右手を振る'
    assert dialog.caption.isVisible()
    c.playing_prompt.return_value = label_for('Wave your right hand.', '右手を振る')
    dialog.poll()
    assert 'Wave your right hand.' in dialog.prompt.toolTip()
    dialog.close()


def test_monitor_displays_supplied_language_without_translation():
    from fusionvrm.ui.motion_prompts import MotionPrompts
    from PySide6.QtWidgets import QWidget
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    ctl = monitor_controller()
    prompts = MotionPrompts(ctl,parent)
    assert prompts.display_text('Jump.') == ('Jump.','Jump.')
    assert prompts.display_text('右手を振る') == ('右手を振る','右手を振る')
    assert prompts.display_text('Levez la main droite.') == ('Levez la main droite.','Levez la main droite.')


def test_repeat_keeps_english_and_japanese_separate(ctl):
    from fusionvrm.motion.prompt_label import PromptLabel
    m = ctl.continuous_motion
    m.start('wave',12,display_ja='手を振る')
    eventually(lambda:len(ctl.jobs)==2)
    assert m.playback_info('preview/0')==PromptLabel('wave','手を振る')
    assert m.playback_info('preview/1') is None


def test_foot_prompt_is_independent_of_pose_sampling():
    from fusionvrm.ui.motion_prompts import MotionPrompts
    from fusionvrm.motion.prompt_label import label_for
    from PySide6.QtWidgets import QWidget
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    parent.camera_mode = 'free'
    ctl = monitor_controller()
    ctl.snapshot.return_value = dict(model='vrm',ready=True,motion='wave',motion_id='one')
    ctl.playing_prompt.return_value = label_for('Wave right.', '右手を振る')
    parent.motion_prompts = prompts = MotionPrompts(ctl, parent)
    prompts.set_enabled(True)
    prompts.refresh()
    ctl.dispatch.emit.assert_called_once_with(dict(op='foot_prompt',motion_id='one',text='右手を振る'))
    ctl.submit.assert_not_called()
    ctl.submit.return_value = Future()
    dialog = MotionMonitor(ctl,parent)
    dialog.show()
    app.processEvents()
    assert dialog.prompts is prompts
    assert dialog.prompt.text() == 'プロンプト：右手を振る'
    dialog.toggle.setChecked(True)
    assert dialog.graph.compact and dialog.prompt.isHidden()
    dialog.toggle.setChecked(False)
    dialog.close()
    assert not dialog.timer.isActive() and prompts.timer.isActive()
    ctl.submit.reset_mock()
    parent.camera_mode = 'fps'
    prompts.refresh()
    ctl.dispatch.emit.assert_called_with(dict(op='foot_prompt',motion_id=None,text=''))
    parent.camera_mode = 'free'
    ctl.snapshot.return_value.update(motion_id='two')
    prompts.refresh()
    ctl.dispatch.emit.assert_called_with(dict(op='foot_prompt',motion_id='two',text='右手を振る'))
    ctl.playing_prompt.return_value = 'Untranslated.'
    prompts.refresh()
    ctl.dispatch.emit.assert_called_with(dict(op='foot_prompt',motion_id='two',text='Untranslated.'))
    prompts.set_enabled(False)
    assert not prompts.timer.isActive()
    ctl.submit.assert_not_called()


def test_diagnostic_waveforms_independent_of_pose_reply():
    from fusionvrm.motion.diagnostic_history import DiagnosticHistory
    app = QApplication.instance() or QApplication([])
    c = monitor_controller()
    c.snapshot.return_value = dict(model='a', ready=True)
    c.submit.return_value = Future()
    c.diagnostic_history = DiagnosticHistory()
    dialog = MotionMonitor(c)
    dialog.show()
    c.diagnostic_history.record({'qt': {'minimized': True, 'page_visible': False, 'active': False}}, 0, 0)
    dialog.poll()
    assert not dialog.graph.samples and dialog.graph.diagnostics.recent()[-1][1][:3] == ((1,), (0,), (0,))
    assert dialog.graph.show_diagnostics and not dialog.grab().isNull()
    dialog.diagnostic_toggle.setChecked(False)
    assert not dialog.graph.show_diagnostics
    dialog.close()
    assert c.diagnostic_history.recent()
    dialog.show()
    dialog.diagnostic_toggle.setChecked(True)
    dialog.toggle.setChecked(True)
    assert not dialog.grab().isNull()
    dialog.close()
