import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from fusionvrm.core.paths import xdg

ROOT=Path(__file__).resolve().parents[1]

class TestMigration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.old=self.root/'old';self.old.mkdir()
        self.env={**os.environ,'HOME':str(self.root),'XDG_CONFIG_HOME':str(self.root/'cfg'),
                  'XDG_DATA_HOME':str(self.root/'data'),'XDG_CACHE_HOME':str(self.root/'cache'),
                  'XDG_STATE_HOME':str(self.root/'state'),'PYTHONPATH':str(ROOT/'src')}
        self.cfg=self.root/'cfg/fusionvrm';self.data=self.root/'data/fusionvrm'
        (self.old/'characters').mkdir();(self.old/'characters/a.vrm').write_bytes(b'legacy model')
        (self.old/'motions/sub').mkdir(parents=True);(self.old/'motions/sub/wave.vrma').write_bytes(b'legacy animation')
        (self.old/'motions/sub/wave.json').write_text('{"description":"挨拶"}')
        self.legacy={'characters':[{'vrm':'characters/a.vrm','name':'テスト'},{'vrm':'/external/model.vrm'}],'realtime':{'api_key':'private'},'unknown':{'future':1}}
        (self.old/'config.json').write_text(json.dumps(self.legacy))
        (self.old/'config.toml').write_text('[llm]\nmodel="old"\n')
    def cli(self,*args,code=0):
        p=subprocess.run([sys.executable,'-m','fusionvrm',*map(str,args)],cwd=self.root,env=self.env,text=True,capture_output=True)
        self.assertEqual(p.returncode,code,p.stdout+p.stderr);return p.stdout
    def test_paths_and_version_from_another_directory(self):
        self.assertIn(str(self.cfg),self.cli('--paths'));self.assertEqual((ROOT/'VERSION').read_text().strip(),self.cli('--version').strip())
        self.assertFalse(self.cfg.exists())
    def test_migration_and_idempotence(self):
        self.cli('--migrate',self.old)
        cfg=json.loads((self.cfg/'config.json').read_text())
        self.assertEqual(cfg['characters'][0]['vrm'],str(self.data/'characters/a.vrm'))
        self.assertEqual(cfg['characters'][1]['vrm'],'/external/model.vrm')
        self.assertEqual(cfg['unknown'],self.legacy['unknown'])
        self.assertEqual((self.data/'motions/sub/wave.json').read_text(),'{"description":"挨拶"}')
        self.assertEqual(stat.S_IMODE((self.cfg/'config.json').stat().st_mode),0o600)
        self.assertEqual(json.loads((self.old/'config.json').read_text()),self.legacy)
        self.assertIn('conflicts=0',self.cli('--migrate',self.old))
        self.cli('--init');self.assertEqual((self.cfg/'config.toml').read_text(),'[llm]\nmodel="old"\n');self.assertEqual(json.loads((self.cfg/'config.json').read_text())['llm']['model'],'old')
    def test_conflicting_model_never_referenced_or_overwritten(self):
        (self.data/'characters').mkdir(parents=True);(self.data/'characters/a.vrm').write_bytes(b'other model')
        self.assertIn('CONFLICT',self.cli('--migrate',self.old,code=1))
        cfg=json.loads((self.cfg/'config.json').read_text())
        self.assertEqual(cfg['characters'][0]['vrm'],str(self.old/'characters/a.vrm'))
        self.assertEqual((self.data/'characters/a.vrm').read_bytes(),b'other model')
    def test_existing_configuration_not_overwritten(self):
        self.cli('--init');p=self.cfg/'config.json';before=p.read_bytes()
        self.cli('--migrate',self.old,code=1);self.assertEqual(p.read_bytes(),before)
    def test_relative_xdg_is_ignored(self):
        from unittest.mock import patch
        with patch.dict(os.environ,{'XDG_CONFIG_HOME':'relative'}):
            self.assertEqual(xdg('XDG_CONFIG_HOME','.config'),Path.home()/'.config/fusionvrm')
