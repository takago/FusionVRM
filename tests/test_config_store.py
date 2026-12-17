"""Check that the shared configuration store preserves existing user state."""
import json
import stat
import tempfile
import unittest
from pathlib import Path
from fusionvrm.core.config_store import read_gui_config, write_config, read_config, motion_config


class ConfigStoreTests(unittest.TestCase):
    def test_ardy_defaults_and_saved_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            fresh = read_config(path)
            example = json.loads((Path(__file__).parents[1] / 'src/fusionvrm/resources/config.example.json').read_text())
            for cfg in (fresh, example):
                settings = cfg['motion_api']
                self.assertNotIn('engine',settings)
                self.assertEqual(settings['url'], 'http://127.0.0.1:28003/v1/motions/generations')
                self.assertEqual(settings['steps'], 4)
                for key in ('low_latency', 'stream', 'pose_conditioning', 'pose_stream'):
                    self.assertIs(settings[key], True)
                self.assertEqual(settings['behavior_mode'],'off')
                self.assertIs(settings['pose_recognition'],False)
            for saved, expected in [
                ({}, (4, True, True)),
                ({'steps': 10, 'low_latency': False, 'stream': False}, (10, False, False)),
                ({'steps': 6, 'stream': False}, (6, True, False)),
            ]:
                raw = {'unified_config_version': 1, 'motion_api': saved}
                write_config(path, raw)
                active = motion_config(read_config(path))
                self.assertEqual((active['steps'], active['low_latency'], active['stream']), expected)
                self.assertEqual(read_gui_config(path), raw)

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
        text = '[llm]\nmodel = "local-model"\nreasoning_effort = "low"\n[motion_api]\nengine = "ardy"\nduration = 4.0\n'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.toml'
            path.write_text(text, encoding='utf-8')
            cfg = read_config(path)
            self.assertEqual(cfg['llm']['model'], 'local-model')
            self.assertEqual(cfg['llm']['reasoning_effort'], 'low')
            self.assertEqual(motion_config(cfg)['duration'], 4.0)
            self.assertEqual(cfg['mcp']['host'], '127.0.0.1')
            self.assertEqual(path.read_text(encoding='utf-8'), text)


def test_retire_board_order_only():
    from fusionvrm.core.config_store import remove_retired_settings
    for value in (True,False):
        data={'board_avatar_front':value,'view':{'zoom':1.2},'stage_options':{'follow':True}}
        assert remove_retired_settings(data)
        assert data=={'view':{'zoom':1.2},'stage_options':{'follow':True}}
        assert not remove_retired_settings(data)


def test_motion_api_migration(tmp_path):
    path=tmp_path/'config.json'
    old=dict(enabled=True,api_key='direct',url='http://old:8787/v1/motions',steps=6)
    write_config(path,dict(unified_config_version=1,text_to_vrma=old))
    motion=read_config(path)['motion_api']
    assert not motion['enabled'] and not motion['api_key'] and motion['steps']==6
    assert read_gui_config(tmp_path/'config.json.pre-motion-api.bak')['text_to_vrma']==old
    assert 'text_to_vrma' not in read_gui_config(path)
    assert read_config(path)['motion_api']==motion
    other=tmp_path/'other.json'
    old.update(url='https://example.org/prefix/v1/motions/generations',api_key='gateway')
    write_config(other,dict(unified_config_version=1,text_to_vrma=old))
    migrated=read_config(other)['motion_api']
    assert all(migrated[k]==v for k,v in old.items())
