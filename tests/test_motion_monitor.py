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
from fusionvrm.ui.motion_monitor import measure, MotionMonitor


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
    c = Mock()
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


def test_caption_stability_and_shared_sampling(monkeypatch, tmp_path):
    from fusionvrm.ui import motion_monitor as mm
    from PySide6.QtCore import QSettings
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(mm, 'QSettings', lambda *_: QSettings(str(tmp_path/'prefs.ini'), QSettings.IniFormat))
    c = Mock()
    c.snapshot.return_value = dict(model='a',ready=True)
    c.continuous_motion.playback_info.return_value = None
    c.submit.side_effect = lambda *_: Future()
    dialog = MotionMonitor(c)
    dialog.set_caption('simple')
    dialog.show()
    dialog.toggle.setChecked(True)
    dialog.opacity.setValue(25)
    app.processEvents()
    assert dialog.graph.compact and dialog.prompt.isHidden()
    assert dialog.percent.text()=='25%' and dialog.width()<610
    assert c.submit.call_count==1
    dialog.close()
    assert dialog.timer.isActive()
    pose = endpoint_pose(SAMPLES/'B.vrma')[0]
    for key in pose['rotations']:
        pose['rotations'][key] = [0,0,0,1]
    pose['rotations']['leftUpperArm'] = [0,0,-math.sqrt(.5),math.sqrt(.5)]
    dialog.pending.set_result(dict(ok=True,pose=pose))
    app.processEvents()
    assert not c.dispatch.emit.called
    dialog.since -= .4
    dialog.poll()
    dialog.pending.set_result(dict(ok=True,pose=pose))
    app.processEvents()
    c.dispatch.emit.assert_called_once_with(dict(op='pose_caption',text='右腕を上げている'))
    assert '腰' in mm.describe(mm.measure(pose,None,0),True)
    dialog.set_caption('off')
    assert not dialog.timer.isActive() and not dialog.graph.samples
    c.dispatch.emit.assert_called_with(dict(op='pose_caption',text=''))


def test_voice_prompt_visible_only_during_playback():
    app = QApplication.instance() or QApplication([])
    c = Mock()
    c.snapshot.return_value = dict(model='a', ready=True, motion='stream/1', motion_id='a1')
    c.playing_prompt.return_value = 'Raise your right hand.'
    c.continuous_motion.playback_info.return_value = None
    c.submit.return_value = Future()
    dialog = MotionMonitor(c)
    dialog.show()
    app.processEvents()
    assert dialog.prompt.text() == '生成プロンプト　Raise your right hand.'
    c.playing_prompt.assert_called_with('a1')
    c.continuous_motion.playback_info.assert_not_called()
    c.snapshot.return_value.update(motion=None, motion_id=None)
    dialog.poll()
    assert not dialog.prompt.text() and not dialog.prompt.toolTip()
    dialog.close()
