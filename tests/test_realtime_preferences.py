import unittest, tempfile, json, stat
from pathlib import Path
from fusionvrm.realtime.realtime_preferences import preferences, OLD_PROMPT, DEFAULT_PROMPT
from fusionvrm.core.config_store import write_config
from fusionvrm.realtime.protocol import DEFAULTS, session_update

class PreferencesTest(unittest.TestCase):
    def test_prompt_migration(self):
        self.assertEqual(preferences(DEFAULTS, {'instructions':OLD_PROMPT})['instructions'], DEFAULT_PROMPT)
        self.assertEqual(preferences(DEFAULTS, {'instructions':'独自設定'})['instructions'], '独自設定')
        instructions=session_update(DEFAULTS)['session']['instructions']
        self.assertTrue(instructions.startswith(DEFAULT_PROMPT+'\n'))
        self.assertIn('割り込んだ場合',instructions)
        self.assertEqual(session_update({**DEFAULTS,'interrupt':False})['session']['instructions'], DEFAULT_PROMPT)
        self.assertEqual(session_update(DEFAULTS,controlled_audio=True)['session']['instructions'], DEFAULT_PROMPT)
    def test_key_private(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.json';p.write_text('{}');p.chmod(0o644)
            write_config(p, {'realtime':{'api_key':'test'}})
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
            self.assertEqual(json.loads(p.read_text())['realtime']['api_key'],'test')
            self.assertNotIn('api_key',session_update({**DEFAULTS,'api_key':'test'})['session'])
