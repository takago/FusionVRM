from concurrent.futures import Future
from copy import deepcopy
import math
import os
from unittest.mock import Mock

import pytest
from test_continuous_motion320 import SAMPLES, ctl, eventually
from fusionvrm.motion.continuous import endpoint_pose, MUSIC_PROMPT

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
    ctl.first_pose['hipsOffset'][1] = -.1
    m.start(MUSIC_PROMPT, 12, owner='music')
    eventually(lambda: len(ctl.jobs)==2)
    assert m.playback_info('preview/0')[1]['move'] == 'rise'
    assert m.playback_info('preview/1') is None
    ctl.finish()
    eventually(lambda: m.playback_info('preview/1'))
    assert m.playback_info('preview/0') is None
    assert m.playback_info('preview/1')[1]['move'] != 'rise'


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
