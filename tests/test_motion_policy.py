import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fusionvrm.motion.autonomous import DEFAULTS
from fusionvrm.motion.motion_policy import MotionPolicy, describe_motion
from fusionvrm.motion.text_motion import TextMotion
from test_text_motion import glb

class PolicyTests(unittest.TestCase):
    def test_always_generate_even_with_legacy_setting(self):
        cfg={'autonomous':{'generate_motion':False},'text_to_vrma':{'enabled':True}}
        p=MotionPolicy()
        self.assertTrue(p.generate_allowed(cfg))
        self.assertTrue(p.generate_allowed(cfg))
        cfg['text_to_vrma']['enabled']=False
        self.assertFalse(p.generate_allowed(cfg))
    def test_preview_save(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'preview.vrma';p.write_bytes(glb());c=TextMotion(root/'settings.json',root/'motions')
            r={'path':str(p),'prompt':'wave','duration':3}
            saved=c.save_preview(r,'wave','挨拶');self.assertEqual(saved.read_bytes(),p.read_bytes());self.assertEqual(json.loads(saved.with_suffix('.json').read_text())['description'],'挨拶')
            with self.assertRaises(FileExistsError):c.save_preview(r,'wave','other')
            with self.assertRaises(ValueError):c.save_preview(r,'../escape','other')
    def test_description_without_llm(self):
        self.assertEqual(describe_motion('wave',DEFAULTS,None),'wave')
