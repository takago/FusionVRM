"""Read-only diagnostics: why a new autonomous clip cannot start.

A blocked start is not a fault (e.g. a clip already playing). Pose freshness
is independent of the gate and remains observable during playback.
"""
import time


def motion_gate(ctl, now=None):
    now = time.monotonic() if now is None else now
    adapter = ctl.idle_return
    session = ctl.pose_session
    state = ctl.snapshot()
    pose_stale = None
    if session.enabled and session.thread and not session.stop.is_set() and state.get('ready') and state.get('model'):
        with session.lock:
            pose_stale = session.frame is None or now-session.frame_at >= .75
    mode = adapter.mode()
    reason = ''
    if mode != 'off':
        # Same priority as the behavior_state that IdleReturn sends to Engine.
        reason = ('engine_loading' if adapter.future is not None else
                  'engine_playback' if adapter.active else adapter.unavailable_reason())
        if not reason:
            if not session.session_id():
                reason = 'pose_connection_wait'
            elif not session.behavior_supported:
                reason = 'behavior_unsupported'
            else:
                info = session.latest_behavior() or {}
                if info.get('stage') in ('pose','recognition','stale_recognition','busy'):
                    reason = info.get('detail') or 'engine_not_ready'
    return {'mode': mode, 'start_blocked': bool(reason) if mode != 'off' else None,
            'reason': reason, 'pose_stale': pose_stale}
