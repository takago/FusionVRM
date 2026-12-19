import json
from types import SimpleNamespace as NS
from unittest.mock import Mock
from test_board_layers2912 import method
from fusionvrm.board.ids import board_id

app=NS(platformName=lambda:'xcb')


def test_boards_share_parent_across_mode_changes():
    run=method('board/browser_process.py','run',QApplication=app,json=json,board_id=board_id,send=Mock())
    layers=[Mock(music_id=track) for track in (None,'song')]
    group=NS(owner=NS(),board=layers[0],boards=lambda:layers,suppressed=False)
    owner=NS(config={'board_avatar_front':True},winId=lambda:owner.xid)
    def deliver(raw):
        assert not {'avatar_front','stage_mode'} & json.loads(raw).keys()
        run(group,raw)
    proxy=NS(owner=owner,suppressed=False,geometry=lambda:[],process=NS(state=lambda:1,write=deliver))
    send=method('board/browser_proxy.py','send',board_id=board_id,json=json,QProcess=NS(ProcessState=NS(NotRunning=0)))
    for stage,xid in [(False,41),(True,42),(False,43)]:
        owner.walk_mode=stage
        owner.xid=xid
        send(proxy,'parent',remap=True)
        for b in layers:
            b.set_overlay_parent.assert_called_with(xid)
            b.raise_.assert_not_called()
            b.activateWindow.assert_not_called()
    assert layers[1].music_id=='song'
    for b in layers:assert b.remap_after_mode_change.call_count==3


def test_shared_menu_only_in_stage():
    action=method('ui/main_stage.py','stage_action',Slot=lambda *args:lambda fn:fn)
    owner=NS(walk_mode=True,quitting=False,menu=Mock())
    action(owner,'settings','')
    owner.walk_mode=False
    action(owner,'settings','')
    owner.menu.assert_called_once_with(None)
