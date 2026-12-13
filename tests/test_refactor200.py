"""Regression tests for v0.20.0 refactoring boundaries, without native devices."""
import ast
import base64
import queue
from pathlib import Path
from unittest.mock import Mock, patch
import pytest
from fusionvrm.audio.realtime_audio import AudioIO
from fusionvrm.realtime import session_audio
from fusionvrm.realtime.response_state import ResponseState
from fusionvrm.character.view_preferences import initial_view, normalize_view


def test_capture_queue_is_bounded_independently_of_playback():
    with patch('fusionvrm.audio.realtime_audio.choose_format', return_value=(24000, 1)):
        audio = AudioIO()
    audio.input = queue.Queue(2)
    for packet in (b'aa', b'bb', b'cc'):
        audio.capture_callback(packet, 1, None, None)
    assert [audio.input.get_nowait(), audio.input.get_nowait()] == [b'bb', b'cc']
    assert '破棄' in audio.notes.get_nowait()
    audio.capture_muted = True
    audio.capture_callback(b'dd', 1, None, None)
    assert audio.input.get_nowait() == b'\0\0'


def test_shared_audio_decode_and_write():
    event = {'delta': base64.b64encode(b'\x01\x02').decode(), 'item_id': 'i', 'content_index': 2}
    raw = session_audio.decode_audio(event)
    audio = Mock()
    session_audio.write_audio(audio, event, 'r', raw)
    audio.write.assert_called_once_with(b'\x01\x02', response_id='r', item_id='i', content_index=2)
    for bad in ('!', 'YQ=='):
        with pytest.raises(ValueError):
            session_audio.decode_audio({'delta': bad})


def test_interrupt_sends_all_events_even_if_queue_full():
    audio = Mock(); audio.interrupt.return_value = [{'n': 1}, {'n': 2}]
    transport = Mock(); transport.send.side_effect = [queue.Full, None]
    log = Mock()
    assert not session_audio.interrupt_audio(audio, transport, 'r', log)
    assert transport.send.call_count == 2
    log.assert_called_once_with('制御送信キュー満杯')


def test_queue_log_and_notes():
    audio = Mock(); audio.notes = queue.Queue(); audio.notes.put('a'); audio.notes.put('b')
    notes = []; session_audio.drain_notes(audio, notes.append)
    assert notes == ['a', 'b']
    d = dict(queued_seconds=0., dropped_seconds=0., peak_seconds=90.)
    assert session_audio.queue_log(d) is None
    assert '送信破棄 1件' in session_audio.queue_log(d, dict(audio=0, dropped=1))
    d['queued_seconds'] = 90.
    assert '未再生 90.0秒' in session_audio.queue_log(d)


def test_response_state_request_and_full_reset():
    state = ResponseState('r', True, 'evt', 123.)
    state.clear_request()
    assert state == ResponseState('r')
    state.clear()
    assert state == ResponseState()


def test_view_normalization_and_safe_mode():
    config = {'view': {'yaw': 'bad', 'pitch': 200, 'zoom': 20, 'idle': 'bad', 'idle_strength': -1, 'framing': 'bad', 'input_shape': False}}
    view = initial_view(config); normalize_view(view)
    assert (view['yaw'], view['pitch'], view['zoom'], view['idle'], view['idle_strength'], view['framing'], view['input_shape']) == (0., 89.9, 2., 'natural', 0, 'full', True)
    normalize_view(view, True)
    assert (view['width'], view['height'], view['input_shape'], view['auto_width']) == (420, 680, False, False)
    assert config['view']['pitch'] == 200


def test_cached_dialog():
    path = Path(__file__).resolve().parents[1] / 'src/fusionvrm/ui/window_controls.py'
    fn = next(n for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == 'cached_dialog')
    ns = {}; exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), ns)
    from types import SimpleNamespace
    owner = SimpleNamespace(); factory = Mock()
    first = ns['cached_dialog'](owner, 'dialog', factory)
    assert first is ns['cached_dialog'](owner, 'dialog', factory)
    factory.assert_called_once_with()
