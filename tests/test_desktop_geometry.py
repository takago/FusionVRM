import unittest
from fusionvrm.character.view_geometry import stage_anchor, stage_height, desktop_bounds, visible_anchor
class DesktopGeometry(unittest.TestCase):
    def test_anchor(self):
        self.assertEqual(stage_anchor(-999,200,-1920,0,1920,1080),(-999,200))
        self.assertEqual(stage_anchor(3000,-10,0,30,1920,1050),(1919,30))
    def test_height(self):
        self.assertEqual(stage_height(680,1080),680)
        self.assertEqual(stage_height(2000,1080),1080)
        self.assertEqual(stage_height(30,1080),180)

    def test_multi_screen(self):
        rects=[(-1920,180,1920,1080),(0,0,2560,1440)]
        self.assertEqual(desktop_bounds(rects),(-1920,0,4480,1440))
        self.assertEqual(visible_anchor(-100,500,rects),(-100,500))
        self.assertEqual(visible_anchor(100,500,rects),(100,500))
        self.assertEqual(visible_anchor(-1000,0,rects),(-1000,180))
