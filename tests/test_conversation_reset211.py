"""Session reset and token display regression tests without Qt or audio hardware."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from fusionvrm.realtime.conversation_log import ConversationLog


def method(name):
    path = Path(__file__).resolve().parents[1] / 'src/fusionvrm/ui/realtime_dialog.py'
    cls = next(n for n in ast.parse(path.read_text()).body if isinstance(n, ast.ClassDef) and n.name == 'RealtimeDialog')
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), ns)
    return ns[name]


def test_estimate_keeps_session_total_beyond_display_limit():
    log = ConversationLog(limit=2)
    log.append_user('abcd')
    log.append_user('日本語')
    log.delta('r', 'a')
    log.delta('r', 'bcd')
    assert len(log.entries) == 2
    assert log.estimated_tokens == 5
    log.clear()
    assert log.estimated_tokens == 0 and log.usage is None


def test_api_usage_is_latest_not_sum_and_falls_back_on_new_text():
    log = ConversationLog()
    log.append_user('abcd')
    log.record_usage({'input_tokens': 1000, 'output_tokens': 20})
    assert log.token_label() == '直近応答（API）：1,020 tokens'
    log.record_usage({'input_tokens': 1010, 'output_tokens': 30})
    assert log.token_label() == '直近応答（API）：1,040 tokens'
    log.delta('r', '日本語')
    assert log.token_label() == '会話トークン数（概算）：4'
    for invalid in (None, {}, {'input_tokens': 0, 'output_tokens': 0}, {'input_tokens': True, 'output_tokens': 1}, {'input_tokens': 20, 'output_tokens': -1}):
        log.record_usage(invalid)
        assert log.usage is None


def reset_fixture(joined=True, still_alive=False):
    calls = []
    old = SimpleNamespace(stop=lambda: calls.append('old stop'), thread=Mock())
    old.thread.is_alive.side_effect = [True, still_alive]
    d = SimpleNamespace(transport=old, mic_muted=True, log=ConversationLog(), report_error=Mock())
    d.log.append_user('過去の会話')
    d.log.record_usage({'input_tokens': 100, 'output_tokens': 10})
    d.clear_audio = lambda: calls.append('audio clear')
    def stop():
        calls.append('stop'); d.transport = None; return joined
    def start(**kwargs):
        calls.append(('start', kwargs)); d.transport = object()
        assert not d.log.entries and d.log.estimated_tokens == 0 and d.log.usage is None
    d.stop = stop
    d.start = start
    return d, old, calls


def test_reset_stops_old_session_then_reconnects_preserving_mute():
    d, old, calls = reset_fixture()
    assert method('clear_conversation')(d)
    assert calls == ['old stop', 'audio clear', 'stop', ('start', {'reconnect': True, 'mic_muted': True})]
    old.thread.join.assert_called_once_with(timeout=2)
    assert d.transport is not old


def test_reset_does_not_reconnect_when_shutdown_incomplete():
    for kwargs in ({'joined': False}, {'still_alive': True}):
        d, _, calls = reset_fixture(**kwargs)
        assert not method('clear_conversation')(d)
        assert d.transport is None and not d.log.entries
        assert calls == ['old stop', 'audio clear', 'stop']
        d.report_error.assert_called_once()


def test_disconnected_reset_clears_without_connecting():
    d, _, calls = reset_fixture()
    d.transport = None
    assert method('clear_conversation')(d)
    assert not calls and d.log.estimated_tokens == 0 and not d.log.entries


def test_late_old_transport_event_ignored():
    d = SimpleNamespace(window=SimpleNamespace(), transport=object())
    # Missing all other GUI state intentionally: must return before touching it.
    method('on_event')(d, object(), {'type': 'response.output_audio.delta', 'delta': 'old'})
    method('on_finished')(d, object(), 'old disconnected')
