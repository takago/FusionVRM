import unittest
from fusionvrm.character.view_geometry import width_for, centered_x, DEFAULT_ASPECTS

class ViewGeometryTest(unittest.TestCase):
    def test_width_for_framing(self):
        widths=[width_for(500,DEFAULT_ASPECTS[m],1,1920) for m in ('full','upper','bust')]
        self.assertEqual(widths,[575,1100,1750])
    def test_zoom_and_limits(self):
        self.assertEqual(width_for(600,2,1.5,1920),1800)
        self.assertEqual(width_for(600,4,2,1920),1920)
        self.assertEqual(width_for(600,4,2,3840),2400)
    def test_center_and_screen_edges(self):
        self.assertEqual(centered_x(500,400,800,0,1920),300)
        self.assertEqual(centered_x(20,400,800,0,1920),-180)
        self.assertEqual(centered_x(1400,400,800,0,1920),1200)
        self.assertEqual(centered_x(-1500,400,800,-1920,1920),-1700)
