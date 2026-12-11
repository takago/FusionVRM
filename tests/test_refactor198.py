"""Regression checks for shared helpers (no Qt runtime required)."""
import ast
from pathlib import Path
from unittest.mock import Mock, call
import pytest
from fusionvrm.core.numbers import bounded_float

@pytest.mark.parametrize('value,expected', [('1.25',1.25), (100,2), (-100,0), (None,1), ('bad',1), (float('nan'),1), (float('inf'),1), (10**1000,1)])
def test_bounded_float(value,expected):
    assert bounded_float(value,1,0,2)==expected


def test_show_dialog_and_grip_positions():
    path=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/window_controls.py'
    tree=ast.parse(path.read_text()); ns={}
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)],type_ignores=[]),str(path),'exec'),ns)
    dialog=Mock();ns['show_dialog'](dialog)
    assert dialog.method_calls==[call.show(),call.raise_(),call.activateWindow()]
    dialog.width.return_value=400;dialog.height.return_value=300
    dialog.grips=[Mock(left=left,top=top) for left,top in ((True,True),(False,True),(True,False),(False,False))]
    for grip in dialog.grips:grip.width.return_value=18;grip.height.return_value=18
    ns['position_grips'](dialog)
    for grip,xy in zip(dialog.grips,[(0,0),(382,0),(0,282),(382,282)]):
        grip.move.assert_called_once_with(*xy);grip.raise_.assert_called_once()
