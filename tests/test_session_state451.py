"""Connection-local state must never leak across Realtime sessions."""
from fusionvrm.realtime.response_state import ToolBatch, UnsolicitedState


def test_tool_batch_collections_are_connection_local():
    first, second = ToolBatch(), ToolBatch()
    first.calls.append({'call_id': 'one'})
    first.sent.add('one')
    assert second.task is None
    assert second.calls == []
    assert second.sent == set()


def test_notification_and_touch_state_is_connection_local():
    first, second = UnsolicitedState(), UnsolicitedState()
    first.notice_requested = True
    first.notice_response = 'notice'
    first.last_notice = 1.0
    first.touch_pending = 'happy'
    assert not second.notice_requested
    assert second.notice_response is None
    assert second.last_notice == -1e9
    assert second.touch_pending is None


def test_input_camera_and_discovery_are_connection_local():
    from fusionvrm.realtime.response_state import SessionInput, CameraTurn, ToolDiscovery
    a,b=SessionInput(),SessionInput()
    a.modality.append('audio');a.ready=True;a.voice_id='one'
    assert not b.ready and b.modality==[] and b.voice_id is None
    c,d=CameraTurn(),CameraTurn();c.for_next=True
    assert not d.for_next and d.cleanup_task is None and d.turn_task is None
    e,f=ToolDiscovery(),ToolDiscovery();e.definitions=[];e.definitions.append({'name':'test'})
    assert f.definitions is None and f.task is None
