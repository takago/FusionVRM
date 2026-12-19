"""Verify the shared tray feedback without requiring a desktop."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1] / 'src/fusionvrm/ui'


def test_chat_uses_same_icon_and_avoids_repeated_pixmap_conversion():
    tree = ast.parse((ROOT / 'text_input.py').read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'set_tray_feedback')
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<test>', 'exec'), ns)
    update = ns['set_tray_feedback']
    label = Mock()
    label.text.return_value = '待機'
    label.toolTip.return_value = ''
    view = SimpleNamespace(connection=label, connection_icon=Mock(), profile_switch=Mock(), agent='character', _feedback_icon_key=None)
    bright, dim = Mock(), Mock()
    bright.cacheKey.return_value = 1
    dim.cacheKey.return_value = 2
    update(view, bright, '処理中', '処理中')
    update(view, bright, '処理中', '処理中')
    bright.pixmap.assert_called_once()
    update(view, dim, '処理中', '処理中')
    dim.pixmap.assert_called_once()
    assert view.connection_icon.setPixmap.call_count == 2
    assert view._feedback_icon_key == 2


def test_tray_and_chat_share_icon_in_one_update():
    tree = ast.parse((ROOT / 'main_feedback.py').read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'refresh_feedback')
    code = ast.unparse(fn)
    assert 'self.tray.setIcon(self._tray_icons[key])' in code
    assert 'self._tray_feedback = (self._tray_icons[key], status, tooltip)' in code
    assert 'chat.set_tray_feedback(*self._tray_feedback)' in code
    chat = ast.parse((ROOT / 'text_input.py').read_text())
    refresh = next(n for n in ast.walk(chat) if isinstance(n, ast.FunctionDef) and n.name == 'refresh')
    # Director has its own status; character feedback is still shared with the tray.
    director_branch = refresh.body[0]
    assert isinstance(director_branch, ast.If)
    assert ast.unparse(director_branch.test) == "self.agent == 'director'"
    assert 'self.connection.setText' in ast.unparse(director_branch)
    assert 'self.connection.setText' not in ast.unparse(ast.Module(body=refresh.body[1:], type_ignores=[]))
