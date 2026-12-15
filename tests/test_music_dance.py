import json
import math

import pytest

from fusionvrm.motion.music_dance import Dance, MOVES, MUSIC_PROMPT
from test_continuous_motion320 import ctl, eventually
from test_music_log import setup_motion


def test_random_rounds():
    dance = Dance()
    moves = [dance.choose({})[1]['move'] for _ in range(80)]
    assert all(a != b for a, b in zip(moves, moves[1:]))
    for i in range(0, len(moves), 8):
        assert set(moves[i:i+8]) == set(MOVES)


def test_recovery_thresholds_and_resume():
    dance = Dance()
    a = math.radians(20)
    leg = [math.sin(a), 0, 0, math.cos(a)]
    rotations = {'leftLowerLeg': leg}
    pose = {'hipsOffset': [0, -.049, 0], 'rotations': rotations}
    assert dance.choose(pose)[1]['move'] in MOVES
    rotations['rightLowerLeg'] = leg
    assert dance.choose(pose)[1]['move'] == 'rise'
    assert dance.choose({'hipsOffset':[0, -.05, 0]})[1]['move'] == 'stretch'
    assert dance.choose({})[1]['move'] in MOVES


@pytest.mark.parametrize('owner,logging', [('music',True), ('music',False), ('explicit',True)])
def test_board_requests(ctl, monkeypatch, tmp_path, owner, logging):
    calls = setup_motion(ctl, monkeypatch, tmp_path)
    if not logging:
        monkeypatch.delenv('FUSIONVRM_MUSIC_LOG')
    ctl.first_pose['hipsOffset'][1] = -.06
    ctl.continuous_motion.start(MUSIC_PROMPT, 12, owner=owner)
    eventually(lambda: len(calls)==2)
    ctl.continuous_motion.cancel(owner=owner, stop=True)
    eventually(lambda: ctl.text_motion.end_priority.called)
    assert calls[0]['initialPose']['hipsOffset'][1] == -.06
    if owner=='explicit':
        assert all(c['input']==MUSIC_PROMPT for c in calls)
        return
    assert 'stands tall' in calls[0]['input']
    assert calls[1]['input'] != calls[0]['input']
    if logging:
        data = next(tmp_path.rglob('events.jsonl')).read_text()
        requests = [e for e in map(json.loads,data.splitlines()) if e['event']=='request']
        assert requests[0]['dance']['low'] and requests[0]['dance']['move']=='rise'
        assert [e['request'] for e in requests] == calls
