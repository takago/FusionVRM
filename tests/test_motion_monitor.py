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


def test_prompt_ja_and_original_tooltip():
    from fusionvrm.motion.prompt_label import label_for
    app = QApplication.instance() or QApplication([])
    c = Mock()
    c.snapshot.return_value = dict(model='a', ready=True, motion='stream/A', motion_id='A')
    c.playing_prompt.return_value = label_for('Wave right.', '右手を振る')
    c.submit.return_value = Future()
    dialog = MotionMonitor(c)
    dialog.show()
    app.processEvents()
    assert dialog.prompt.text() == '生成プロンプト　右手を振る'
    assert 'Wave right.' in dialog.prompt.toolTip()
    c.playing_prompt.return_value = label_for('Wave your right hand.', '右手を振る')
    dialog.poll()
    assert 'Wave your right hand.' in dialog.prompt.toolTip()
    dialog.close()


def test_translation_never_overwrites_next_motion(monkeypatch):
    import threading
    from fusionvrm.ui import motion_monitor as mm
    from PySide6.QtWidgets import QWidget
    from PySide6.QtTest import QTest
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    parent.auto_cfg = {'llm': {'enabled':True, 'model':'test'}}
    c = Mock()
    c.submit.return_value = Future()
    c.snapshot.return_value = dict(model='a', ready=True, motion='stream/A', motion_id='A')
    c.playing_prompt.return_value = 'Jump.'
    started, release = threading.Event(), threading.Event()
    calls = []
    def translate(text, cfg):
        calls.append(text)
        started.set()
        release.wait(2)
        return 'ジャンプする'
    monkeypatch.setattr(mm, 'translate_prompt', translate)
    dialog = MotionMonitor(c, parent)
    dialog.toggle.setChecked(False)
    dialog.show()
    dialog.poll()
    assert started.wait(1)
    c.snapshot.return_value.update(motion='stream/B',motion_id='B')
    c.playing_prompt.return_value = '左を向く'
    dialog.poll()
    release.set()
    for _ in range(100):
        app.processEvents()
        if dialog.translating is None:
            break
        QTest.qWait(5)
    dialog.poll()
    assert '左を向く' in dialog.prompt.text()
    assert dialog.display_text('Jump.') == ('ジャンプする','Jump.')
    assert calls == ['Jump.']
    dialog.close()


def test_repeat_keeps_english_and_japanese_separate(ctl):
    from fusionvrm.motion.prompt_label import PromptLabel
    m = ctl.continuous_motion
    m.start('wave',12,display_ja='手を振る')
    eventually(lambda:len(ctl.jobs)==2)
    assert m.playback_info('preview/0')==PromptLabel('wave','手を振る')
    assert m.playback_info('preview/1') is None
