"""Mode switches preserve the requested Board set and native parent hints."""
import json
from types import SimpleNamespace
from unittest.mock import Mock
from test_board_layers2912 import method
from fusionvrm.board.ids import board_id


def test_remap_does_not_change_content_or_raise_or_focus():
    events=[]
    publish=lambda *args:events.append(('parent',*args))
    app=SimpleNamespace(platformName=lambda:'xcb')
    remap=method('board/board.py','remap_after_mode_change',QApplication=app,publish_parent=publish)
    b=SimpleNamespace(desired_visible=True,suppressed=False,active=True,_overlay_parent_id=42,
        winId=lambda:100,hide=lambda:events.append(('hide',)),show=lambda:events.append(('show',)),
        schedule_parent_sync=lambda:events.append(('sync',)),hide_board=Mock(),show_board=Mock(),
        raise_=Mock(),activateWindow=Mock(),source_kind='html',revision=7)
    remap(b)
    assert events==[('hide',),('parent',100,42,'Board'),('show',),('sync',)]
    assert b.desired_visible and b.active and b.revision==7 and b.source_kind=='html'
    b.hide_board.assert_not_called();b.show_board.assert_not_called()
    b.raise_.assert_not_called();b.activateWindow.assert_not_called()
    events.clear();b.desired_visible=False;remap(b);assert not events
    b.desired_visible=True;b.suppressed=True;remap(b);assert not events


def test_mode_parent_ipc_visits_existing_slots_only_even_for_same_xid():
    app=SimpleNamespace(platformName=lambda:'xcb')
    run=method('board/browser_process.py','run',QApplication=app,json=json,board_id=board_id,send=Mock())
    boards=[Mock() for _ in range(3)]
    g=SimpleNamespace(board=boards[0],boards=lambda:boards,overlay_window=42,suppressed=False,owner=SimpleNamespace(geometry=[]))
    # Routine parent sync and WinIdChange must never remap.
    run(g,json.dumps(dict(op='parent',overlay_window=42)))
    for b in boards:b.set_overlay_parent.assert_called_once_with(42);b.remap_after_mode_change.assert_not_called()
    # Both directions use the same one-shot request, without creating slots.
    for _ in range(2):run(g,json.dumps(dict(op='parent',overlay_window=42,remap=True)))
    for b in boards:assert b.remap_after_mode_change.call_count==2
    run(g,json.dumps(dict(op='parent',overlay_window=42,remap=True,suppressed=True)))
    for b in boards:assert b.remap_after_mode_change.call_count==2
    run(g,json.dumps(dict(op='parent',overlay_window=42,avatar_front=True)))
    for b in boards:b.set_avatar_front.assert_called_once_with(True)
    assert g.avatar_front
    g.board=None
    run(g,json.dumps(dict(op='parent',overlay_window=43,remap=True,suppressed=False)))
    for b in boards:assert b.remap_after_mode_change.call_count==2
