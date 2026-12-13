import ast
import queue
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from fusionvrm.motion.autonomous import Autonomous, Segmenter
from fusionvrm.core.config_store import DEFAULTS

class RealtimeAutonomyTest(unittest.TestCase):
    def test_switch_and_invalidation(self):
        a=Autonomous.__new__(Autonomous)
        a.cfg=DEFAULTS; a.enabled=True; a.closed=False; a.realtime=False
        a.lock=threading.RLock(); a.jobs=queue.Queue(maxsize=1)
        a.segment=Segmenter(DEFAULTS['autonomous'],a.enqueue)
        a.ctl=SimpleNamespace(local_lipsync=True,manual_until=0,snapshot=lambda:{'ready':True})
        a.set_realtime(True)
        self.assertTrue(a.enabled)
        a.feed_realtime_text('  '); self.assertTrue(a.jobs.empty())
        a.feed_realtime_text('こんにちは')
        epoch,text,stamp,final=a.jobs.get_nowait()
        self.assertEqual(text,'こんにちは'); self.assertTrue(a.valid(epoch,stamp))
        a.monitor_reset(); a.feed(b'pcm',True,time.monotonic())
        self.assertTrue(a.valid(epoch,stamp)); self.assertTrue(a.jobs.empty())
        a.realtime_boundary(); self.assertFalse(a.valid(epoch,stamp))
        a.feed_realtime_text('次の発話'); epoch,_,stamp,_=a.jobs.get_nowait()
        a.set_realtime(False); self.assertTrue(a.enabled); self.assertFalse(a.valid(epoch,stamp))
        a.feed_realtime_text('無視'); self.assertTrue(a.jobs.empty())
    def test_dialog_no_done_override(self):
        tree=ast.parse((Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/monitor_dialog.py').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef))
        names={n.name for n in cls.body if isinstance(n,ast.FunctionDef)}
        self.assertNotIn('done',names); self.assertIn('on_downloaded',names)
