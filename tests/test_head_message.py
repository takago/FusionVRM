import unittest
from fusionvrm.core.head_message import validate_message
from fusionvrm.mcp.realtime_tools import ALLOWED

class HeadMessageTests(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(validate_message(' ガーン！ ',5,'comic'),dict(text='ガーン！',duration=5.,style='comic'))
        for args in [('',5,'normal'),('x'*41,5,'summary'),('ok',float('nan'),'normal'),('ok',16,'normal'),('ok',5,'html')]:
            with self.assertRaises(ValueError):validate_message(*args)
    def test_allowlist(self):
        self.assertIn('show_message',ALLOWED)
