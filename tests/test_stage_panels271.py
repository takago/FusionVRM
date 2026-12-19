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


def test_stage_toolbar_routes_panel_toggles():
    js=(ROOT/'renderer/avatar.js').read_text()
    assert "case 'board':case 'chat':interruptStroll();bridge?.stageAction(op,'');break;" in js
    action=compile_method('ui/main_stage.py','stage_action')
    owner=SimpleNamespace(quitting=False,walk_mode=True,open_board_menu=Mock(),toggle_stage_chat=Mock())
    action(owner,'board','');action(owner,'chat','')
    owner.open_board_menu.assert_called_once_with();owner.toggle_stage_chat.assert_called_once_with()
    owner.walk_mode=False;action(owner,'board','');action(owner,'chat','')
    assert owner.open_board_menu.call_count==owner.toggle_stage_chat.call_count==1


def test_stage_board_toggle_preserves_process():
    toggle=compile_method('ui/main.py','toggle_board')
    board=SimpleNamespace(group_desired=False,show_group=Mock(),hide_group=Mock())
    owner=SimpleNamespace(board=board,ensure_board=Mock(return_value=board))
    toggle(owner);board.show_group.assert_called_once_with(activate=True)
    board.group_desired=True;toggle(owner);board.hide_group.assert_called_once_with()
    owner.ensure_board.assert_called_once_with()


def test_stage_chat_toggle_preserves_dialog():
    toggle=compile_method('ui/main.py','toggle_stage_chat')
    owner=SimpleNamespace(quitting=False,character_switching=False,text_input=None,open_text_input=Mock(),refresh_feedback=Mock())
    toggle(owner);owner.open_text_input.assert_called_once_with()
    chat=SimpleNamespace(isVisible=Mock(return_value=True),hide=Mock())
    owner.text_input=chat;toggle(owner);chat.hide.assert_called_once_with();owner.refresh_feedback.assert_called_once_with()
    chat.isVisible.return_value=False;toggle(owner);assert owner.open_text_input.call_count==2
    owner.quitting=True;toggle(owner);assert owner.open_text_input.call_count==2
    assert owner.text_input is chat


def test_folder_leaves_stage_before_launching(tmp_path,monkeypatch):
    import sys
    calls=[]
    qtgui=SimpleNamespace(QDesktopServices=SimpleNamespace(openUrl=lambda url:calls.append(('open',url))))
    monkeypatch.setitem(sys.modules,'PySide6.QtGui',qtgui)
    open_folder=compile_method('ui/main.py','open_generated_folder',QUrl=SimpleNamespace(fromLocalFile=lambda path:path))
    owner=SimpleNamespace(walk_mode=True,media=SimpleNamespace(output_dir=lambda:tmp_path/'generated'),set_walk_mode=lambda on:calls.append(('stage',on)))
    open_folder(owner)
    assert calls==[('stage',False),('open',str(tmp_path/'generated'))]
    assert (tmp_path/'generated').is_dir()
    calls.clear();owner.walk_mode=False;open_folder(owner)
    assert calls==[('open',str(tmp_path/'generated'))]


def test_stage_buttons_reflect_window_visibility():
    stage=(ROOT/'renderer/stage.js').read_text()
    avatar=(ROOT/'renderer/avatar.js').read_text()
    main=(SRC/'ui/main_feedback.py').read_text()
    assert 'panelVisibility(c.board,c.chat)' in avatar
    assert 'aria-pressed' in stage
    assert 'chat=bool(chat and chat.isVisible())' in main
    assert "callback('folder')" not in stage


def test_stage_hides_generated_folder_shortcut_only_in_stage():
    avatar=(ROOT/'renderer/avatar.js').read_text()
    html=(ROOT/'index.html').read_text()
    assert "case 'folder':" not in avatar
    assert 'folderButton.hidden=on' in avatar
    assert 'if(!walkMode)bridge?.openGeneratedFolder()' in avatar
    assert '#generated-folder[hidden]{display:none;}' in html
    assert '生成物フォルダを開く' in (SRC/'ui/main_menu.py').read_text()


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
    sync(proxy,remap=True);proxy.send.assert_called_with('parent',remap=True)
    code=(SRC/'ui/main.py').read_text()
    assert 'QEvent.Type.WinIdChange' in code and 'board.sync_parent' in code
