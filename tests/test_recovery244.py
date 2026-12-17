"""Exercise the nonblocking settings request without requiring Qt."""
import ast
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]


def test_dialog_is_modeless_and_reused():
    main=ast.parse((ROOT/'src/fusionvrm/ui/main.py').read_text())
    method=next(n for n in ast.walk(main) if isinstance(n,ast.FunctionDef) and n.name=='open_pose_recovery_settings')
    attrs=[n.attr for n in ast.walk(method) if isinstance(n,ast.Attribute)]
    assert 'exec' not in attrs and 'refresh' in attrs
    assert {'cached_dialog','show_dialog'} <= {n.id for n in ast.walk(method) if isinstance(n,ast.Name)}
    assert 'self.setModal(False)' in (ROOT/'src/fusionvrm/ui/settings_dialogs.py').read_text()
