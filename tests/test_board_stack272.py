"""Regression: hiding a Board does not lose its requested visibility."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

SRC=Path(__file__).resolve().parents[1]/'src/fusionvrm'

def method(path,name,**ns):
    n=next(n for n in ast.walk(ast.parse((SRC/path).read_text())) if isinstance(n,ast.FunctionDef) and n.name==name)
    exec(compile(ast.Module(body=[n],type_ignores=[]),str(path),'exec'),ns)
    return ns[name]

def test_suppression_preserves_visibility_intent_in_notification():
    hide=method('board/board.py','hide_board',sys=SimpleNamespace(stderr=None),print=Mock())
    suppress=method('board/board.py','set_suppressed')
    b=SimpleNamespace(active=True,desired_visible=True,suppressed=False,save_board_geometry=Mock(),exit_fullscreen=Mock(),page=lambda:Mock(),media_panel=None,hide=Mock(),show_board=Mock())
    states=[];b.owner=SimpleNamespace(board_layout=lambda active:states.append((active,b.desired_visible)))
    b.hide_board=lambda *a,**k:hide(b,*a,**k)
    suppress(b,True)
    assert states==[(False,True)]
    suppress(b,False);b.show_board.assert_called_once()
    hide(b,False);assert states[-1]==(False,False)
