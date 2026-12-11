"""Preserve fully heard answers even when the UI still holds their response ID."""
import ast
import base64
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import time
import queue

import numpy as np
import pytest
from fusionvrm.audio.realtime_audio import AudioIO, pcm
from fusionvrm.realtime import session_audio
from fusionvrm.realtime.conversation_log import ConversationLog
from fusionvrm.realtime.preamble import PlaybackGate


def audio_io():
    with patch('fusionvrm.audio.realtime_audio.choose_format', return_value=(24000, 1)):
        return AudioIO(capture=False)


def write(audio, response='r', item='i', frames=24000, index=0):
    audio.write(pcm(np.ones(frames)), response_id=response, item_id=item,
                content_index=index)


def play(audio, frames):
    audio.play_callback(bytearray(frames * 2), frames, None, None)


@pytest.mark.parametrize('done_before_playback', [True, False])
def test_completed_answer_is_never_truncated_with_stale_id(done_before_playback):
    audio = audio_io()
    write(audio)
    if done_before_playback:
        audio.complete_response('r')
    play(audio, 24000)
    if not done_before_playback:
        audio.complete_response('r')
    assert audio.state()[0]  # last nonempty device callback
    assert audio.interrupt('r') == []
    assert not audio.state()[0]


def test_completed_generation_with_partial_playback_still_truncates():
    audio = audio_io()
    write(audio)
    audio.complete_response('r')
    assert audio.diagnostics()['queued_seconds'] == 1
    play(audio, 12000)
    assert audio.interrupt('r') == [dict(type='conversation.item.truncate',
        item_id='i', content_index=0, audio_end_ms=500)]


def test_completion_is_scoped_to_response_and_all_its_contents():
    audio = audio_io()
    write(audio, 'old', 'a', 2400)
    write(audio, 'old', 'b', 2400, 1)
    write(audio, 'new', 'c', 2400)
    audio.complete_response('old')
    play(audio, 7200)
    assert audio.interrupt('new') == [dict(type='conversation.item.truncate',
        item_id='c', content_index=0, audio_end_ms=100)]


@pytest.mark.parametrize('status', ['cancelled', 'failed', 'incomplete'])
def test_noncompleted_status_does_not_seal_active_response(status):
    audio = audio_io()
    write(audio)
    play(audio, 24000)
    session_audio.complete_response(audio, {'id': 'r', 'status': status})
    assert audio.interrupt('r')[0]['audio_end_ms'] == 1000


def handlers(filename, classname, names):
    path = Path(__file__).resolve().parents[1] / 'src/fusionvrm/ui' / filename
    cls = next(n for n in ast.parse(path.read_text()).body
               if isinstance(n, ast.ClassDef) and n.name == classname)
    ns = {'session_audio': session_audio, 'time': time, 'queue': queue}
    exec(compile(ast.Module(body=[n for n in cls.body if isinstance(n, ast.FunctionDef)
                                  and n.name in names], type_ignores=[]), str(path), 'exec'), ns)
    return ns


def normal_dialog():
    ns = handlers('realtime_dialog.py', 'RealtimeDialog', {'on_event', 'interrupt_audio'})
    t = Mock(tools=None)
    ui = SimpleNamespace(window=Mock(vision=None), ctl=Mock(), transport=t,
        audio=audio_io(), mic_muted=False, blocked=set(), progress=Mock(),
        cfg={'interrupt': True}, character=Mock(), status=Mock(),
        preamble=PlaybackGate(), system_log=Mock(), log=ConversationLog(),
        response=None, notice_playback=False, listening=False)
    ui.interrupt_audio = lambda transport: ns['interrupt_audio'](ui, transport)
    return ui, t, lambda event: ns['on_event'](ui, t, event)


def emit_answer(event, rid, text):
    event({'type': 'response.created', 'response': {'id': rid}})
    event({'type': 'response.output_audio_transcript.delta', 'response_id': rid, 'delta': text})
    event({'type': 'response.output_audio.delta', 'response_id': rid,
           'item_id': 'i'+rid, 'content_index': 0,
           'delta': base64.b64encode(pcm(np.ones(24000))).decode()})
    event({'type': 'response.done', 'response': {'id': rid, 'status': 'completed'}})


def test_normal_dialog_two_successive_voice_turns_keep_answers():
    ui, t, event = normal_dialog()
    event({'type': 'conversation.item.input_audio_transcription.completed', 'transcript': '今何時かな？'})
    emit_answer(event, 'r1', '深夜2時29分だよ．そろそろ寝たほうがいいよ．')
    play(ui.audio, 24000)
    event({'type': 'input_audio_buffer.speech_started'})
    t.send.assert_not_called()
    event({'type': 'conversation.item.input_audio_transcription.completed', 'transcript': 'そうだね．'})
    emit_answer(event, 'r2', 'うん，ゆっくり休んでね．')
    play(ui.audio, 24000)
    event({'type': 'input_audio_buffer.speech_started'})
    t.send.assert_not_called()
    assert [e[1] for e in ui.log.entries] == ['User', 'AI', 'User', 'AI']
    assert 'ゆっくり休んでね' in ui.log.toPlainText()


def test_normal_dialog_real_interruption_preserves_truncate_and_log():
    ui, t, event = normal_dialog()
    emit_answer(event, 'r1', 'まだ再生途中')
    play(ui.audio, 6000)
    event({'type': 'input_audio_buffer.speech_started'})
    t.send.assert_called_once_with(dict(type='conversation.item.truncate',
        item_id='ir1', content_index=0, audio_end_ms=250))
    assert '250ms' in ui.system_log.appendPlainText.call_args.args[0]
    assert not ui.audio.state()[0]


def test_diagnostic_chat_completed_answer_not_truncated():
    ns = handlers('realtime_chat_test.py', 'BoardChat', {'on_realtime_event', 'interrupt_audio'})
    t = Mock()
    ui = SimpleNamespace(owner=Mock(vision=None), transport=t, audio=audio_io(),
        response='r', busy=True, blocked=set(), progress=Mock(), preamble=PlaybackGate(),
        character=Mock(), status=Mock(), refresh=Mock(), system_log=Mock())
    write(ui.audio)
    ns['on_realtime_event'](ui, t, {'type':'response.done', 'response':{'id':'r','status':'completed'}})
    play(ui.audio, 24000)
    ns['interrupt_audio'](ui, t)
    t.send.assert_not_called()
