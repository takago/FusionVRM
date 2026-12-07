import unittest
from fusionvrm.character.input_shape import scaled_rects

class InputShapeTests(unittest.TestCase):
    def test_fractional_scaling(self):
        self.assertEqual(scaled_rects([[1,1,1,1]],3,3,10,10),[(3,3,4,4)])
    def test_full(self):
        self.assertEqual(scaled_rects([[0,0,20,10]],20,10,800,400),[(0,0,800,400)])
    def test_invalid(self):
        with self.assertRaises(ValueError):scaled_rects([[0,0,21,10]],20,10,800,400)
if __name__=='__main__':unittest.main()
