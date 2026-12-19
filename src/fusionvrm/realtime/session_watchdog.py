"""Monitor connection-local input and response deadlines."""
import asyncio
import json
import time
from fusionvrm.mcp.tool_diagnostics import LOG


async def watch_session(self, ws, *, activity, input_state, response_state, tool_batch,
                        camera_state, camera_tasks, interrupted, unsolicited, source, schedule_cleanup):
    while True:
        await asyncio.sleep(.1)
        now=time.monotonic()
        if activity.user_busy and activity.user_deadline is not None and now>=activity.user_deadline:
            activity.user_busy=False
            activity.user_deadline=None
            activity.user_phase=None
            activity.quiet_since=now
            LOG.add(source,'音声入力待機タイムアウト')
            self.event(self,{'type':'local.input_expired'})
        active=(input_state.text_sending or activity.user_busy or response_state.current_response or response_state.continuation_requested or (tool_batch.task and not tool_batch.task.done()) or (camera_state.turn_task and not camera_state.turn_task.done()) or camera_tasks or (camera_state.cleanup_task and not camera_state.cleanup_task.done()) or self.out.diagnostics()['control'])
        if active or not input_state.ready:
            activity.idle_since=None
            activity.idle_reported=False
        elif activity.idle_since is None:
            activity.idle_since=now
        elif not activity.idle_reported and now-activity.idle_since>=1:
            activity.idle_reported=True
            self.event(self,{'type':'local.transport_idle'})
        if response_state.response_deadline is None or now<response_state.response_deadline:continue
        rid=response_state.current_response
        if rid:interrupted.add(rid)
        unsolicited.notice_requested=False
        self.notice_active=False
        unsolicited.touch_pending=None
        response_state.clear()
        cancel={'type':'response.cancel'}
        if rid:cancel['response_id']=rid
        await ws.send(json.dumps(cancel))
        schedule_cleanup()
        self.event(self,{'type':'local.response_cancelled','response_id':rid,'reason':'timeout'})
        self.event(self,{'type':'error','error':{'message':'応答タイムアウト．再度話しかけてください．'}})
