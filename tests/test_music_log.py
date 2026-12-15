import json
from unittest.mock import Mock

import pytest
from fusionvrm.motion import music_log
from fusionvrm.motion.motion_api import MotionAPI
from fusionvrm.motion.text_motion import TextMotion
from test_continuous_motion320 import SAMPLES, ctl, eventually


def setup_motion(ctl, monkeypatch, tmp_path, stream=True):
    monkeypatch.setattr(music_log, 'STATE_DIR', tmp_path)
    monkeypatch.setenv('FUSIONVRM_MUSIC_LOG', '1')
    ctl.text_motion = TextMotion(connection=dict(stream=stream, low_latency=True,
        steps=6, endpoint='https://private.example/v1/motions/generations'), api_key='secret-key')
    ctl.text_motion.end_priority = Mock(wraps=ctl.text_motion.end_priority)
    calls = []

    def generate(api, payload, playback):
        calls.append({**payload, **({'stream': True} if playback else {})})
        return (SAMPLES/'B.vrma').read_bytes()

    monkeypatch.setattr(MotionAPI, 'generate', generate)
    return calls


@pytest.mark.parametrize('stream', [True, False])
def test_records_prefetch_separately_from_playback(ctl, monkeypatch, tmp_path, stream):
    calls = setup_motion(ctl, monkeypatch, tmp_path, stream)
    token = ctl.continuous_motion.start('楽曲テスト', 12, owner='music')
    folder = tmp_path/'music-motion'
    eventually(lambda: len(list(folder.glob('*/*.vrma'))) == 2)
    ctl.continuous_motion.cancel(owner='music', stop=True)
    eventually(lambda: ctl.text_motion.end_priority.called)
    session, = folder.glob('*-' + token)
    data = (session/'events.jsonl').read_text()
    assert 'secret-key' not in data and 'private.example' not in data
    events = [json.loads(line) for line in data.splitlines()]
    requests = [e['request'] for e in events if e['event']=='request']
    assert requests == calls and len(calls)==2
    assert requests[0]['input']=='楽曲テスト'
    assert requests[0]['initialPose']==ctl.first_pose
    assert requests[0]['steps']==6 and requests[0]['low_latency']
    generated = [e for e in events if e['event']=='generated']
    assert [e['file'] for e in generated]==['0001.vrma','0002.vrma']
    assert generated[0]['next_pose']==requests[1]['initialPose']
    assert [e['index'] for e in events if e['event']=='play_ack']==[1]
    assert events[-1]['event']=='end'
    for event in generated:
        file = session/event['file']
        assert file.read_bytes()==(SAMPLES/'B.vrma').read_bytes()
        assert not file.stat().st_mode & 0o077


@pytest.mark.parametrize('mode', ['disabled','explicit','unwritable'])
def test_playback_independent_of_logging(ctl, monkeypatch, tmp_path, mode):
    setup_motion(ctl, monkeypatch, tmp_path)
    if mode=='disabled':
        monkeypatch.delenv('FUSIONVRM_MUSIC_LOG')
    if mode=='unwritable':
        (tmp_path/'music-motion').touch()
    ctl.continuous_motion.start('wave',6,owner='explicit' if mode=='explicit' else 'music')
    eventually(lambda: len(ctl.plays)==1)
    ctl.finish()
    eventually(lambda: ctl.text_motion.end_priority.called)
    assert not list(tmp_path.rglob('events.jsonl'))


def test_failed_generation_keeps_prompt_not_error_body(ctl, monkeypatch, tmp_path):
    setup_motion(ctl, monkeypatch, tmp_path)
    monkeypatch.setattr(MotionAPI, 'generate', Mock(side_effect=RuntimeError('sensitive details')))
    ctl.continuous_motion.start('sing',owner='music')
    eventually(lambda:ctl.text_motion.end_priority.called)
    data = next(tmp_path.rglob('events.jsonl')).read_text()
    assert 'sensitive details' not in data
    assert [json.loads(line)['event'] for line in data.splitlines()]==['start','request','error','end']
