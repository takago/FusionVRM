import asyncio
import json
import time
from types import SimpleNamespace

from fusionvrm.realtime.response_state import (
    ResponseState, InputActivity, ToolBatch, UnsolicitedState, SessionInput, CameraTurn,
)
from fusionvrm.realtime.session_watchdog import watch_session


def test_watchdog_cancels_expired_response_and_input():
    async def exercise():
        events, wire, cleanup = [], [], []
        finished = asyncio.Event()
        def event(owner, payload):
            events.append(payload)
            if payload['type'] == 'error':
                finished.set()
        async def send(payload):
            wire.append(json.loads(payload))
        transport = SimpleNamespace(event=event, notice_active=True,
            out=SimpleNamespace(diagnostics=lambda: {'control': 0}))
        response = ResponseState(current_response='r1', response_deadline=time.monotonic()-1)
        activity = InputActivity(quiet_since=0, user_busy=True, user_deadline=time.monotonic()-1)
        unsolicited = UnsolicitedState(notice_requested=True, touch_pending='touch')
        interrupted = set()
        task = asyncio.create_task(watch_session(transport, SimpleNamespace(send=send),
            activity=activity, input_state=SessionInput(ready=True), response_state=response,
            tool_batch=ToolBatch(), camera_state=CameraTurn(), camera_tasks=set(),
            interrupted=interrupted, unsolicited=unsolicited, source='test',
            schedule_cleanup=lambda: cleanup.append(True)))
        try:
            await asyncio.wait_for(finished.wait(), 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert wire == [{'type':'response.cancel','response_id':'r1'}]
        assert interrupted == {'r1'} and cleanup == [True]
        assert response.current_response is None and not activity.user_busy
        assert not unsolicited.notice_requested and unsolicited.touch_pending is None
        assert not transport.notice_active
        assert [x['type'] for x in events] == ['local.input_expired','local.response_cancelled','error']
    asyncio.run(exercise())
