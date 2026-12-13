"""Board-layer policy without a Qt or compositor dependency."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

SRC=Path(__file__).resolve().parents[1]/'src/fusionvrm'

def method(file,name,**ns):
    node=next(n for n in ast.walk(ast.parse((SRC/file).read_text())) if isinstance(n,ast.FunctionDef) and n.name==name)
    exec(compile(ast.Module(body=[node],type_ignores=[]),file,'exec'),ns)
    return ns[name]

def board(number,visible=True):
    b=SimpleNamespace(board_number=number,active=visible,desired_visible=visible,shutdown=Mock())
    def hide(**kw):b.active=b.desired_visible=False
    def show(**kw):b.active=b.desired_visible=True
    b.hide_board=Mock(side_effect=hide);b.show_board=Mock(side_effect=show)
    return b

def group(*boards):
    c=SimpleNamespace(board=boards[0],layers={b.board_number:b for b in boards[1:]},restore_layers=[],group_changed=Mock(),cancel_layer_request=Mock())
    c.boards=lambda:method('board/browser_process.py','boards')(c)
    return c

def test_group_hide_restore_only_visible_and_keep_content():
    a,b,c=board(1),board(2),board(3,False);g=group(a,b,c)
    hide=method('board/browser_process.py','hide_group');show=method('board/browser_process.py','show_group')
    hide(g);hide(g)
    assert not any(x.active for x in (a,b,c));assert g.restore_layers==[a,b]
    show(g,True)
    a.show_board.assert_called_once_with(activate=True);b.show_board.assert_called_once_with(activate=False)
    c.show_board.assert_not_called();assert a.active and b.active and not c.active

def test_removed_layer_not_restored():
    a,b=board(1),board(2);g=group(a,b);g.restore_layers=[b]
    method('board/browser_process.py','remove_layer',send=Mock())(g,b)
    assert g.layers=={} and g.restore_layers==[];b.shutdown.assert_called_once_with()
    method('board/browser_process.py','show_group')(g)
    a.show_board.assert_called_once();b.show_board.assert_not_called()

def test_group_state_independent_of_main_board():
    a,b=board(1,False),board(2);g=group(a,b);send=Mock()
    method('board/browser_process.py','group_changed',send=send)(g)
    send.assert_called_once_with(group_active=True,group_desired=True,board_count=2,desired_board_ids=[2])

def test_opacity_is_background_only_per_window_and_clamped():
    appearance=method('board/board.py','appearance')
    setter=method('board/board.py','set_background_opacity')
    def fake(n):
        b=SimpleNamespace(board_number=n,glass=True,_frame=True,panel=Mock(),handle=Mock(),grips=[],opacity_slider=Mock(),opacity_label=Mock(),geometry_settings=Mock(),setWindowOpacity=Mock())
        b.appearance=lambda *args:appearance(b,*args)
        return b
    a,b=fake(1),fake(2)
    setter(a,40);setter(b,0)
    assert 'rgba(24,43,58,102)' in a.panel.setStyleSheet.call_args.args[0]
    assert 'rgba(24,43,58,0)' in b.panel.setStyleSheet.call_args.args[0]
    assert a._opacity==40 and b._opacity==0
    a.opacity_slider.setValue.assert_called_once_with(40)
    b.opacity_label.setText.assert_called_once_with('0%')
    a.geometry_settings.setValue.assert_any_call('opacity',40)
    b.geometry_settings.setValue.assert_any_call('opacity',0)
    setter(a,200);assert a._opacity==100
    a.setWindowOpacity.assert_not_called();b.setWindowOpacity.assert_not_called()

def test_copy_html_independent_and_excludes_music_and_native_media():
    source=SimpleNamespace(music_id=None,source_kind='html',original_html='<p>original</p>')
    destination=Mock();g=SimpleNamespace(new_layer=Mock(return_value=destination))
    f=method('board/browser_process.py','copy_layer');f(g,source)
    destination.html.assert_called_once_with('<p>original</p>')
    source.original_html='changed';source.music_id='music';f(g,source)
    source.music_id=None;source.source_kind='media';f(g,source)
    g.new_layer.assert_called_once_with(source)
