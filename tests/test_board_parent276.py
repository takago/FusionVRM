"""Regression for Qt resetting Board's parent after mapping/activation."""
import ast
import ctypes as C
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

SRC=Path(__file__).resolve().parents[1]/'src/fusionvrm'


def load_definition(file,name,**namespace):
    node=next(n for n in ast.walk(ast.parse((SRC/file).read_text())) if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name==name)
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(file),'exec'),namespace)
    return namespace[name]


def test_parent_sync_is_deferred_coalesced_and_not_periodic():
    timer=SimpleNamespace(singleShot=Mock())
    schedule=load_definition('board/board.py','schedule_parent_sync',QTimer=timer)
    board=SimpleNamespace(_parent_sync_pending=False,isVisible=Mock(return_value=True),sync_overlay_parent=Mock())
    schedule(board);schedule(board)
    timer.singleShot.assert_called_once_with(0,board.sync_overlay_parent)
    board._parent_sync_pending=False;board.isVisible.return_value=False
    schedule(board);assert timer.singleShot.call_count==1


def test_native_property_filter_only_reacts_to_board_transient_hint():
    prop=load_definition('ui/x11_parent_events.py','PropertyNotify',C=C)
    filter_class=load_definition('ui/x11_parent_events.py','ParentHintEvents',QAbstractNativeEventFilter=object,PropertyNotify=prop)
    board=SimpleNamespace(_watched_xid=0x600002b,schedule_parent_sync=Mock())
    f=filter_class(board)
    def emit(kind=28,win=0x600002b,atom=68,protocol=b'xcb_generic_event_t'):
        event=prop(kind,0,0,win,atom)
        assert f.nativeEventFilter(protocol,C.addressof(event))==(False,0)
    emit(kind=9);emit(win=0x5000026);emit(atom=69);emit(protocol=b'other')
    board.schedule_parent_sync.assert_not_called()
    emit();emit(kind=28|128)
    assert board.schedule_parent_sync.call_count==2
    board._watched_xid=0;emit()
    assert board.schedule_parent_sync.call_count==2


def test_hidden_board_never_republishes_parent():
    publish=Mock()
    sync=load_definition('board/board.py','sync_overlay_parent',QApplication=SimpleNamespace(platformName=lambda:'xcb'),publish_parent=publish)
    board=SimpleNamespace(_parent_sync_pending=True,_overlay_parent_id=10,_parent_events=object(),isVisible=lambda:False,winId=lambda:20)
    sync(board);assert not board._parent_sync_pending;publish.assert_not_called()
