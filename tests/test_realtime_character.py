import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from fusionvrm.realtime.realtime_character import RealtimeCharacter

class RealtimeCharacterTests(unittest.TestCase):
    def setUp(self):
        self.window=SimpleNamespace(ctl=Mock(),autonomy=Mock())
        self.c=RealtimeCharacter(self.window)
    def test_text_and_explicit_request(self):
        self.c.start();self.c.user('手を振って',source='Text test');self.c.boundary()
        self.window.autonomy.user_motion.feed.assert_called_once_with('手を振って')
        self.c.delta('こんにちは');self.window.autonomy.feed_realtime_text.assert_not_called()
        self.c.delta('．');self.c.flush()
        self.window.autonomy.feed_realtime_text.assert_called_once_with('こんにちは．')
        self.c.delta('元気です');self.c.flush()
        self.window.autonomy.feed_realtime_text.assert_called_once_with('こんにちは．')
    def test_boundary_and_stop(self):
        self.c.start();self.c.delta('古い');self.c.boundary();self.c.flush()
        self.window.autonomy.feed_realtime_text.assert_not_called()
        self.c.stop();self.c.delta('無視．');self.c.user('無視');self.c.flush()
        self.window.autonomy.feed_realtime_text.assert_not_called()
        self.window.autonomy.user_motion.feed.assert_not_called()
        self.window.autonomy.set_realtime.assert_called_with(False)
        self.window.ctl.set_local_lipsync.assert_called_with(False)
    def test_mouth(self):
        self.c.start();self.c.mouth(.5);self.window.ctl.local_mouth.assert_called_with(1.0)
        self.c.mouth(0);self.window.ctl.local_mouth.assert_called_with(0.0)
    def test_inactive_stop_does_not_release_other_owner(self):
        self.c.stop();self.window.autonomy.set_realtime.assert_not_called()
        self.window.ctl.set_local_lipsync.assert_not_called()

    def test_shared_wiring(self):
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        for filename in ('src/fusionvrm/ui/realtime_chat_test.py','src/fusionvrm/ui/realtime_dialog.py'):
            source=(root/filename).read_text()
            for method in ('start','stop','user','boundary','delta','flush','mouth'):
                self.assertIn('self.character.'+method+'(',source)
        main=(root/'src/fusionvrm/ui/main.py').read_text()
        self.assertIn("chat.disconnect('動作モード変更により切断')",main)
        self.assertIn("chat.disconnect('音声会話開始により切断')",main)
