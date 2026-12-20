from types import SimpleNamespace as NS
from unittest.mock import Mock
from test_monitor_parent4612 import load


def test_focus_check_coalesces_and_skips_hidden():
    timer=Mock();app=NS(platformName=lambda:'xcb')
    m=Mock(_stack_check_pending=False);m.isVisible.return_value=True;m.isMinimized.return_value=False
    check=load('schedule_stack_check', QApplication=app,QTimer=timer)
    check(m,None);check(m,None)
    timer.singleShot.assert_called_once_with(100,m.check_overlay_stack)
    m._stack_check_pending=False;m.isVisible.return_value=False
    check(m,None);assert timer.singleShot.call_count==1
    m.isVisible.return_value=True;m.isMinimized.return_value=True
    check(m,None);assert timer.singleShot.call_count==1


def test_only_raise_on_confirmed_inversion_and_never_activate():
    app=NS(platformName=lambda:'xcb');below=Mock(return_value=True)
    m=Mock(_stack_check_pending=True);p=Mock();m.parentWidget.return_value=p
    m.isVisible.return_value=p.isVisible.return_value=True
    m.isMinimized.return_value=p.isMinimized.return_value=False
    m.winId.return_value=20;p.winId.return_value=10
    check=load('check_overlay_stack', QApplication=app,is_below_parent=below)
    check(m);assert not m._stack_check_pending
    m.sync_overlay_parent.assert_called_once_with();below.assert_called_once_with(20,10)
    m.raise_.assert_called_once_with();m.activateWindow.assert_not_called()
    for val in (False,None):
        below.return_value=val;check(m)
    assert m.raise_.call_count==1
    p.isMinimized.return_value=True;below.return_value=True;check(m)
    p.isMinimized.return_value=False;m.isVisible.return_value=False;check(m)
    assert below.call_count==3 and m.raise_.call_count==1
