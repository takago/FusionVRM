"""Check that the shared configuration store preserves existing user state."""
import json
import stat
import tempfile
import unittest
from pathlib import Path
from fusionvrm.core.config_store import read_gui_config, write_config, read_config, motion_config


class ConfigStoreTests(unittest.TestCase):
    def test_missing_gui_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            self.assertEqual(read_gui_config(path), {})
            self.assertFalse(path.exists())

    def test_existing_gui_state_round_trip(self):
        data = {
            'model': '/tmp/キャラクター.vrm',
            'view': {'framing': 'upper', 'zoom': 1.2},
            'realtime': {'voice': 'sakura', 'instructions': '自然に会話する．', 'api_key': 'test'},
            'operation_mode': 'chat',
            'generate_motion': False,
            'future_setting': {'preserve': True},
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            loaded = read_gui_config(path)
            self.assertEqual(loaded, data)
            write_config(path, loaded)
            self.assertEqual(read_gui_config(path), data)
            self.assertIn('自然に会話する．', path.read_text(encoding='utf-8'))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_toml_is_read_only_and_defaults_preserved(self):
        text = '[llm]\nmodel = "local-model"\nreasoning_effort = "low"\n[text_to_vrma]\nengine = "ardy"\nduration = 4.0\n'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.toml'
            path.write_text(text, encoding='utf-8')
            cfg = read_config(path)
            self.assertEqual(cfg['llm']['model'], 'local-model')
            self.assertEqual(cfg['llm']['reasoning_effort'], 'low')
            self.assertEqual(motion_config(cfg)['duration'], 4.0)
            self.assertEqual(cfg['mcp']['host'], '127.0.0.1')
            self.assertEqual(path.read_text(encoding='utf-8'), text)

    def test_legacy_config_imports(self):
        import fusionvrm.motion.autonomous as autonomous
        import fusionvrm.realtime.realtime_preferences as realtime_preferences
        self.assertIs(autonomous.read_config, read_config)
        self.assertIs(autonomous.motion_config, motion_config)
        self.assertIs(realtime_preferences.write_config, write_config)
