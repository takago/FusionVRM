"""Regression: worker completion must not override QDialog.done(int)."""
import ast
from pathlib import Path
import unittest

class ToolTestDialogTests(unittest.TestCase):
    def test_worker_completion_does_not_shadow_qdialog_done(self):
        tree = ast.parse((Path(__file__).resolve().parents[1] / 'src/fusionvrm/ui/tool_test.py').read_text(encoding='utf-8'))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ToolTest')
        methods = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
        self.assertNotIn('done', methods)
        self.assertIn('on_tool_completed', methods)
        self.assertIn('self.completed.connect(self.on_tool_completed)', ast.unparse(cls))
