import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fusionvrm.motion.autonomous import DEFAULTS
from fusionvrm.motion.motion_policy import MotionPolicy, choose_registered, describe_motion
from fusionvrm.motion.text_motion import TextMotion
from test_text_motion import glb

class PolicyTests(unittest.TestCase):
    def test_cooldown_and_switch(self):
        cfg={'autonomous':{'generate_motion':True},'text_to_vrma':{'enabled':True}}
        p=MotionPolicy()
        with patch('fusionvrm.motion.motion_policy.time.monotonic',return_value=100):
            self.assertTrue(p.generate_allowed(cfg));p.failed();self.assertFalse(p.generate_allowed(cfg))
        with patch('fusionvrm.motion.motion_policy.time.monotonic',return_value=131):
            self.assertTrue(p.generate_allowed(cfg));cfg['autonomous']['generate_motion']=False;self.assertFalse(p.generate_allowed(cfg))
    def test_catalog_selection(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'wave.vrma';p.write_bytes(glb());p.with_suffix('.json').write_text(json.dumps({'description':'Greeting'}))
            def reply(*args):
                self.assertIn('Greeting',args[1].decode());return {'choices':[{'message':{'content':'{"name":"wave"}'}}]}
            self.assertEqual(choose_registered('wave',DEFAULTS,reply,root)['path'],str(p))
            self.assertIsNone(choose_registered('wave',DEFAULTS,lambda *a:{'choices':[{'message':{'content':'{"name":"../other"}'}}]},root))
    def test_preview_save(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'preview.vrma';p.write_bytes(glb());c=TextMotion(root/'settings.json',root/'motions')
            r={'path':str(p),'prompt':'wave','duration':3}
            saved=c.save_preview(r,'wave','挨拶');self.assertEqual(saved.read_bytes(),p.read_bytes());self.assertEqual(json.loads(saved.with_suffix('.json').read_text())['description'],'挨拶')
            with self.assertRaises(FileExistsError):c.save_preview(r,'wave','other')
            with self.assertRaises(ValueError):c.save_preview(r,'../escape','other')
    def test_description_without_llm(self):
        self.assertEqual(describe_motion('wave',DEFAULTS,None),'wave')
