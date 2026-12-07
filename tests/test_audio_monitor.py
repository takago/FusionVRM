import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "src"))
from fusionvrm.audio.audio_monitor import Gate, settings, resolve_source, FRAME

class MonitorTests(unittest.TestCase):
    def test_gate(self):
        g=Gate(.5,96)
        self.assertFalse(g.update(.2,1))
        self.assertTrue(g.update(.6,2))
        self.assertTrue(g.update(.1,2.05))
        self.assertFalse(g.update(.1,2.10))
        self.assertFalse(g.update(.4,3))
    def test_source(self):
        with patch('fusionvrm.audio.audio_monitor.pactl',side_effect=['1 abc.monitor x\n2 mic x','abc']):
            self.assertEqual(resolve_source('default'),'abc.monitor')
        with patch('fusionvrm.audio.audio_monitor.pactl',return_value='1 mic x'):
            with self.assertRaises(RuntimeError):resolve_source('mic')
    def test_settings(self):
        self.assertEqual(settings(None)['mode'],'monitor')
        self.assertTrue(settings(None)['vad'])
        self.assertEqual(FRAME,1024)
        with self.assertRaises(ValueError):settings({'mode':'bad'})
