"""Regression: never shadow QWidget.event with the Realtime callback."""
import ast
from pathlib import Path
import unittest

class BoardChatTests(unittest.TestCase):
    def test_qwidget_event_not_overridden(self):
        tree = ast.parse((Path(__file__).resolve().parents[1] / 'src/fusionvrm/ui/realtime_chat_test.py').read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'BoardChat')
        methods = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
        self.assertNotIn('event', methods)
        self.assertIn('on_realtime_event', methods)
        self.assertIn('self.received.connect(self.on_realtime_event)', ast.unparse(cls))

    def test_independent_test_windows(self):
        root = Path(__file__).resolve().parents[1]
        main = (root / 'src/fusionvrm/ui/main.py').read_text()
        board = (root / 'src/fusionvrm/board/board.py').read_text()
        chat = (root / 'src/fusionvrm/ui/realtime_chat_test.py').read_text()
        self.assertIn("tests.addAction('Realtime Chatテスト…',self.open_realtime_chat_test)", (root / 'src/fusionvrm/ui/main_menu.py').read_text())
        self.assertIn('if w.realtime_chat_test:w.realtime_chat_test.chat.disconnect()', main)
        self.assertNotIn('BoardChat', board)
        self.assertNotIn('board_test.chat', main)
        self.assertIn('class RealtimeChatTest(QDialog)', chat)
        self.assertIn('self.chat.disconnect()', chat)
