"""One-shot window policy and persistent global ordering preference."""
from types import SimpleNamespace
from unittest.mock import Mock
from test_board_layers2912 import method


def test_change_order_preserves_visibility_geometry_and_content():
    app=SimpleNamespace(platformName=lambda:'xcb')
    qt=SimpleNamespace(WindowType=SimpleNamespace(FramelessWindowHint=1,Window=2,Dialog=4,WindowStaysOnTopHint=8))
    publish=Mock()
    set_order=method('board/board.py','set_avatar_front',QApplication=app,Qt=qt,publish_parent=publish)
    board=SimpleNamespace(_avatar_front=False,_overlay_parent_id=42,isVisible=lambda:True,geometry=lambda:'rect',setWindowFlags=Mock(),setGeometry=Mock(),winId=lambda:100,show=Mock(),schedule_parent_sync=Mock(),suppressed=False,desired_visible=True,revision=17)
    set_order(board,True)
    board.setWindowFlags.assert_called_once_with(3);board.setGeometry.assert_called_once_with('rect');publish.assert_called_once_with(100,0,'Board');board.show.assert_called_once();board.schedule_parent_sync.assert_called_once()
    assert board._avatar_front and board.desired_visible and board.revision==17
    set_order(board,True);assert board.setWindowFlags.call_count==1
    set_order(board,False);publish.assert_called_with(100,42,'Board');board.setWindowFlags.assert_called_with(13)
    board.isVisible=lambda:False;board.show.reset_mock();set_order(board,True);board.show.assert_not_called()


def test_parent_repair_removes_hint_when_avatar_is_front():
    publish=Mock();app=SimpleNamespace(platformName=lambda:'xcb')
    sync=method('board/board.py','sync_overlay_parent',QApplication=app,publish_parent=publish)
    b=SimpleNamespace(_overlay_parent_id=42,_avatar_front=True,winId=lambda:100,isVisible=lambda:True,_parent_events=object())
    sync(b);publish.assert_called_once_with(100,0,'Board')
    b._avatar_front=False;sync(b);publish.assert_called_with(100,42,'Board')


def test_setting_is_saved_and_sync_does_not_create_board():
    fn=method('ui/main.py','set_board_avatar_front')
    w=SimpleNamespace(config={},save_view=Mock(),board=None)
    fn(w,True);assert w.config['board_avatar_front'] is True;w.save_view.assert_called_once()
    w.board=Mock();fn(w,False);assert w.config['board_avatar_front'] is False;w.board.sync_parent.assert_called_once_with()
