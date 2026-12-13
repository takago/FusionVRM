"""Checkable fixed-slot menu and per-board IPC, independent of Qt."""
from types import SimpleNamespace
from unittest.mock import Mock
from fusionvrm.board.ids import BOARD_IDS, board_id
from test_board_layers2912 import method

class Signal:
    def connect(self, cb):self.cb=cb
    def emit(self,*args):self.cb(*args)

class Action:
    def __init__(self,text,callback=None):
        self.text=text;self.triggered=Signal();self.checked=False;self.checkable=False
        if callback:self.triggered.connect(callback)
    def setCheckable(self,on):self.checkable=on
    def setChecked(self,on):self.checked=on
    def setText(self,text):self.text=text

class Menu:
    def __init__(self):self.actions=[];self.aboutToShow=Signal();self.submenus=[]
    def addAction(self,text,callback=None):
        a=Action(text,callback);self.actions.append(a);return a
    def addSeparator(self):pass
    def addMenu(self,title):
        menu=Menu();self.submenus.append(menu);return menu

def test_menu_fixed_ids_and_current_state():
    menu=Menu();owner=SimpleNamespace(board=None,config={},set_board_visible=Mock(),toggle_board=Mock(),set_board_avatar_front=Mock())
    method('ui/main.py','populate_board_menu',BOARD_IDS=BOARD_IDS,QActionGroup=Mock())(owner,menu)
    assert [a.text for a in menu.actions[:5]]==[f'Board {i}' for i in BOARD_IDS]
    assert all(a.checkable and not a.checked for a in menu.actions[:5])
    assert owner.board is None
    owner.board=SimpleNamespace(desired_board_ids={2,5})
    menu.aboutToShow.emit()
    assert [a.checked for a in menu.actions[:5]]==[False,True,False,False,True]
    menu.actions[1].triggered.emit(False);menu.actions[3].triggered.emit(True)
    assert owner.set_board_visible.call_args_list[0].args==(2,False)
    assert owner.set_board_visible.call_args_list[1].args==(4,True)
    menu.actions[-1].triggered.emit();owner.toggle_board.assert_called_once()
    order=menu.submenus[0].actions
    assert order[0].checked and not order[1].checked
    order[1].triggered.emit(True);owner.set_board_avatar_front.assert_called_once_with(True)
    owner.config['board_avatar_front']=True
    owner.board.desired_board_ids={1};menu.aboutToShow.emit()
    assert order[1].checked
    assert [a.checked for a in menu.actions[:5]]==[True,False,False,False,False]

def test_visibility_action_only_targets_selected_slot():
    b=SimpleNamespace(show_board=Mock(),hide_board=Mock())
    owner=SimpleNamespace(quitting=False,board=None,ensure_board=Mock(return_value=b))
    f=method('ui/main.py','set_board_visible')
    f(owner,5,False);owner.ensure_board.assert_not_called()
    f(owner,4,True);b.show_board.assert_called_once_with(number=4,activate=True)
    owner.board=b;f(owner,2,False);b.hide_board.assert_called_once_with(number=2)
    owner.quitting=True;f(owner,3,True);assert b.show_board.call_count==1

def test_proxy_only_cancels_selected_remote_request():
    p=SimpleNamespace(send=Mock(),cancel_remote=Mock(),cancel_layer_remote=Mock())
    show=method('board/browser_proxy.py','show_board',board_id=board_id)
    hide=method('board/browser_proxy.py','hide_board',board_id=board_id)
    show(p,number=5,activate=True);p.send.assert_called_once_with('show',board_id=5,activate=True)
    hide(p,2);p.cancel_layer_remote.assert_called_once_with(2);p.cancel_remote.assert_not_called()
    p.send.assert_called_with('hide',board_id=2)
    hide(p);p.cancel_remote.assert_called_once_with();p.send.assert_called_with('hide',board_id=1)

def test_suppressed_show_notifies_intent_without_mapping_window():
    b=SimpleNamespace(suppressed=True,desired_visible=False,owner=SimpleNamespace(board_layout=Mock()),show=Mock())
    method('board/board.py','show_board')(b,activate=True)
    assert b.desired_visible;b.owner.board_layout.assert_called_once_with(False);b.show.assert_not_called()
