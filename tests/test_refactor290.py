"""Behavioural regressions for the event-driven refactor, without Qt devices."""
import asyncio
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from fusionvrm.character.input_shape import clip_rects
from fusionvrm.realtime.wakeup import LoopWakeup
from fusionvrm.ui.screen_layout import ScreenLayoutWatcher
from test_managed_windows273 import method


class Signal:
    def __init__(self): self.callbacks = []
    def connect(self, cb): self.callbacks.append(cb)
    def disconnect(self, cb): self.callbacks.remove(cb)
    def emit(self, *args):
        for cb in self.callbacks[:]: cb(*args)


def test_screen_layout_changes_coalesce_and_disconnect():
    a, b = (SimpleNamespace(geometryChanged=Signal()) for _ in range(2))
    current = [a]
    app = SimpleNamespace(screens=lambda: current[:], screenAdded=Signal(), screenRemoved=Signal())
    pending, refresh = [], Mock()
    watcher = ScreenLayoutWatcher(app, pending.append, refresh)
    a.geometryChanged.emit(None); a.geometryChanged.emit(None)
    assert len(pending) == 1
    pending.pop()(); refresh.assert_called_once()
    current.append(b); app.screenAdded.emit(b); b.geometryChanged.emit(None)
    assert len(pending) == 1
    pending.pop()(); assert refresh.call_count == 2
    current.remove(a); app.screenRemoved.emit(a)
    assert not a.geometryChanged.callbacks
    watcher.close(); watcher.close(); pending.pop()()
    assert refresh.call_count == 2 and not b.geometryChanged.callbacks


def test_remote_future_completion_ignores_superseded_request():
    finish = method('board/browser_proxy.py', 'finish_remote')
    first, second = Future(), Future()
    first.set_result('old'); second.set_result(None)
    cb = Mock()
    p = SimpleNamespace(remote_future=second, finish_layer_remote=Mock(), remote_callback=cb, remote_url='https://example.org/', cancel_remote=Mock(), _report=Mock())
    finish(p, first)
    assert p.remote_future is second and p.remote_callback is cb
    finish(p, second)
    assert p.remote_future is None
    p._report.assert_called_once_with('navigate', cb, url='https://example.org/')
    finish(p, second)
    assert p._report.call_count == 1


def test_future_callback_never_runs_after_shutdown():
    schedule = method('ui/main.py', 'when_finished')
    run = method('ui/main.py', 'run_future_callback')
    signal, cb = Mock(), Mock()
    w = SimpleNamespace(future_finished=signal, quitting=False)
    f = Future(); schedule(w, f, cb)
    signal.emit.assert_not_called()
    f.set_result({'ok': True})
    signal.emit.assert_called_once_with(cb); cb.assert_not_called()
    run(w, cb); cb.assert_called_once()
    w.quitting = True; run(w, cb); cb.assert_called_once()


def test_gamepad_timer_disabled_only_if_both_modes_do_not_need_it():
    sync = method('ui/main_stage.py', 'sync_stage_pad_timer')
    timer = Mock(); timer.isActive.return_value = False
    w = SimpleNamespace(walk_mode=False, config={'desktop_gamepad':False}, stage_pad_timer=timer, stage_gamepad=Mock(), ctl=Mock())
    sync(w); timer.stop.assert_called_once(); w.stage_gamepad.close.assert_called_once()
    w.walk_mode = True; sync(w); timer.start.assert_called_once()
    w.walk_mode = False; w.config['desktop_gamepad'] = True; sync(w)
    assert timer.start.call_count == 2


def test_clip_rects_preserves_negative_origin_and_drops_empty():
    assert clip_rects([(-5, 2, 20, 8), (15, 12, 3, 3), (30, 1, 2, 2)], (0,0,16,14)) == [(0,2,15,8),(15,12,1,2)]


def test_cross_thread_wakeup_and_timeout():
    async def scenario():
        wake = LoopWakeup(); wake.notify(); wake.bind()
        try:
            waiter = asyncio.create_task(wake.wait(2))
            await asyncio.to_thread(wake.notify)
            await asyncio.wait_for(waiter, .5)
            wake.clear()
            await wake.wait(.001)
        finally:
            wake.close(); wake.notify()
    asyncio.run(scenario())
