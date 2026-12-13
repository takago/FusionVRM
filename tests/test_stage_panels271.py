"""Stage panel routing and policy without requiring a Qt/GPU desktop."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'src/fusionvrm'


def method(path, name):
    tree=ast.parse((SRC/path).read_text())
    node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    node.decorator_list=[]
    return node


def compile_method(path,name,**ns):
    exec(compile(ast.Module(body=[method(path,name)],type_ignores=[]),'<test>','exec'),ns)
    return ns[name]


def test_stage_toolbar_routes_explicit_panel_show():
    js=(ROOT/'renderer/avatar.js').read_text()
    assert "case 'board':case 'chat':interruptStroll();bridge?.stageAction(op,'');break;" in js
    action=compile_method('ui/main.py','stage_action')
    owner=SimpleNamespace(quitting=False,walk_mode=True,open_stage_board=Mock(),open_text_input=Mock())
    action(owner,'board','');action(owner,'chat','')
    owner.open_stage_board.assert_called_once_with();owner.open_text_input.assert_called_once_with()
    owner.walk_mode=False;action(owner,'board','');action(owner,'chat','')
    assert owner.open_stage_board.call_count==owner.open_text_input.call_count==1


def test_stage_board_recovers_existing_window_without_hide():
    show=compile_method('ui/main.py','open_stage_board')
    board=SimpleNamespace(active=True,desired_visible=True,raise_board=Mock(),show_board=Mock())
    owner=SimpleNamespace(ensure_board=lambda:board)
    show(owner);board.show_board.assert_called_once_with(activate=True);board.raise_board.assert_not_called()
    board.active=False;show(owner);assert board.show_board.call_count==2;board.show_board.assert_called_with(activate=True)


def test_board_proxy_uses_managed_child():
    owner=SimpleNamespace(board=None,glass_browser=True,desktop_stage=True,_tray_hidden=False)
    proxy=Mock()
    ensure=compile_method('ui/main.py','ensure_board',BrowserProxy=proxy)
    ensure(owner);proxy.assert_called_once_with(owner,glass=True)
    for path in ('ui/main.py','ui/text_input.py','board/board.py','ui/window_controls.py'):
        assert 'X11BypassWindowManagerHint' not in (SRC/path).read_text()
    assert "super().__init__(window)" in (SRC/'ui/text_input.py').read_text()


def test_mode_changes_do_not_restack_auxiliary_windows():
    for name in ('set_walk_mode','restore'):
        code=ast.unparse(method('ui/main.py',name))
        assert 'raise_auxiliary' not in code
        assert 'raise_board' not in code
        assert 'singleShot' not in code


def test_proxy_syncs_parent_on_native_handle_change():
    sync=compile_method('board/browser_proxy.py','sync_parent')
    proxy=SimpleNamespace(send=Mock())
    sync(proxy);proxy.send.assert_called_once_with('parent')
    code=(SRC/'ui/main.py').read_text()
    assert 'QEvent.Type.WinIdChange' in code and 'board.sync_parent' in code
