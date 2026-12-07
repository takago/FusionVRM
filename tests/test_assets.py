import sys
from pathlib import Path
import tempfile
import unittest
import json
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "src"))
import fusionvrm.core.asset_manager as a

class Assets(unittest.TestCase):
    def test_catalog(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for group in ('ual1','ual2'):
                p=root/'motions'/group/'idle.vrma'; p.parent.mkdir(parents=True); p.touch()
                p.with_suffix('.motion.json').write_text(json.dumps({'name':'Idle','description':'Standing quietly','tags':{'kind':'idle','energy':1},'license':{'spdx':'CC0-1.0'}}))
            with patch.object(a,'ROOT',root):
                self.assertEqual(len(a.motion_files()),2)
                r=a.search_motions('idle',1,1)
                self.assertEqual(r['total'],2)
                self.assertEqual(r['motions'][0]['name'],'ual2/idle')
                self.assertEqual(r['motions'][0]['license']['spdx'],'CC0-1.0')
                self.assertEqual(a.search_motions('dance')['total'],0)
    def test_no_external_asset_downloaders(self):
        self.assertFalse(hasattr(a, "download_model"))
        self.assertFalse(hasattr(a, "download_motions"))
        self.assertFalse(hasattr(a, "MODEL_URL"))
    def test_header(self):
        import struct
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.vrm';p.write_bytes(struct.pack('<4sII',b'glTF',2,12));self.assertTrue(a.valid_model(p));p.write_bytes(b'bad');self.assertFalse(a.valid_model(p))

if __name__=='__main__': unittest.main()
