import unittest
from fusionvrm.character.view_geometry import stage_anchor, stage_height
class DesktopGeometry(unittest.TestCase):
    def test_anchor(self):
        self.assertEqual(stage_anchor(-999,200,-1920,0,1920,1080),(-999,200))
        self.assertEqual(stage_anchor(3000,-10,0,30,1920,1050),(1919,30))
    def test_height(self):
        self.assertEqual(stage_height(680,1080),680)
        self.assertEqual(stage_height(2000,1080),1080)
        self.assertEqual(stage_height(30,1080),180)
