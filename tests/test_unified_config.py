import json, tempfile, unittest, struct, stat
from pathlib import Path
from fusionvrm.core.config_store import initialize_config, read_config, read_gui_config
from fusionvrm.core.asset_manager import import_model
class UnifiedTests(unittest.TestCase):
    def test_merge_and_backup(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.json'; t=p.with_suffix('.toml')
            p.write_text(json.dumps({'realtime':{'api_key':'x'},'llm':{'temperature':0.9},'unknown':42}));t.write_text('[llm]\nmodel="test"\napi_key="secret"\n')
            self.assertTrue(initialize_config(p));cfg=read_gui_config(p)
            self.assertEqual(cfg['llm']['model'],'test');self.assertEqual(cfg['llm']['temperature'],.9);self.assertEqual(cfg['unknown'],42);self.assertEqual(cfg['realtime']['api_key'],'x')
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
            self.assertTrue(p.with_name(p.name+'.pre-v0153.bak').exists());self.assertTrue(t.with_name(t.name+'.pre-v0153.bak').exists())
            t.write_text('broken');self.assertFalse(initialize_config(p));self.assertEqual(read_config(p)['llm']['model'],'test')
    def test_import_conflict_and_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=root/'a';b=root/'b';a.mkdir();b.mkdir();dst=root/'managed'
            for folder,byte in [(a,b'a'),(b,b'b')]: (folder/'avatar.vrm').write_bytes(struct.pack('<4sII',b'glTF',2,13)+byte)
            x=import_model(a/'avatar.vrm',dst);y=import_model(b/'avatar.vrm',dst)
            self.assertNotEqual(x,y);self.assertEqual(x.read_bytes()[-1:],b'a');self.assertEqual(y.read_bytes()[-1:],b'b');self.assertEqual(import_model(a/'avatar.vrm',dst),x)
            (a/'avatar.vrm').unlink();self.assertTrue(x.exists());self.assertEqual(import_model(x,dst),x)
    def test_new_config_no_toml(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.json';self.assertTrue(initialize_config(p));self.assertFalse(p.with_suffix('.toml').exists())
