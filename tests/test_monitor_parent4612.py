"""Motion monitor follows the managed VRM parent without stealing focus."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
from test_stage_panels271 import compile_method


def load(name, **ns):
    return compile_method('ui/motion_monitor.py', name, **ns)


def test_schedule_coalesces_and_ignores_hidden_or_non_x11():
    timer = Mock()
    app = NS(platformName=Mock(return_value='xcb'))
    monitor = NS(_parent_sync_pending=False, isVisible=Mock(return_value=True),
                 parentWidget=Mock(return_value=object()), sync_overlay_parent=Mock())
    schedule = load('schedule_parent_sync', QApplication=app, QTimer=timer)
    schedule(monitor); schedule(monitor)
    timer.singleShot.assert_called_once_with(0, monitor.sync_overlay_parent)
    monitor._parent_sync_pending = False
    monitor.isVisible.return_value = False
    schedule(monitor)
    monitor.isVisible.return_value = True
    app.platformName.return_value = 'wayland'
    schedule(monitor)
    app.platformName.return_value = 'xcb'
    monitor.parentWidget.return_value = None
    schedule(monitor)
    assert timer.singleShot.call_count == 1


def test_sync_uses_current_native_parent_and_does_not_raise():
    app = NS(platformName=Mock(return_value='xcb'))
    publish = Mock()
    parent = Mock(); parent.winId.return_value = 10
    monitor = Mock(_parent_sync_pending=True, _parent_events=object())
    monitor.parentWidget.return_value = parent
    monitor.winId.return_value = 20
    sync = load('sync_overlay_parent', QApplication=app, publish_parent=publish)
    sync(monitor)
    assert monitor._watched_xid == 20 and not monitor._parent_sync_pending
    publish.assert_called_once_with(20, 10, 'MotionMonitor')
    parent.winId.return_value = 30
    sync(monitor)
    publish.assert_called_with(20, 30, 'MotionMonitor')
    monitor.isVisible.return_value = False
    sync(monitor)
    monitor.isVisible.return_value = True
    parent.isVisible.return_value = False
    sync(monitor)
    assert publish.call_count == 2
    monitor.raise_.assert_not_called(); monitor.activateWindow.assert_not_called()


def test_mode_switch_restores_only_previously_visible_monitor():
    timer = Mock(); monitor = Mock(); monitor.isVisible.return_value = False
    w = NS(quitting=False, _tray_hidden=False, text_input=None,
           motion_monitor=monitor, board=None)
    sync = compile_method('ui/main.py', 'sync_mode_panels', QTimer=timer)
    sync(w, False, True); timer.singleShot.call_args.args[1]()
    monitor.show.assert_called_once_with(); monitor.schedule_parent_sync.assert_called_once_with()
    monitor.reset_mock()
    sync(w, False, False); timer.singleShot.call_args.args[1]()
    monitor.show.assert_not_called(); monitor.schedule_parent_sync.assert_not_called()
    monitor.raise_.assert_not_called(); monitor.activateWindow.assert_not_called()
