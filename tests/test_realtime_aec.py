import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from fusionvrm.audio.realtime_audio import AudioIO, Resampler, PlaybackFIFO

class AECTests(unittest.TestCase):
    def test_reference_is_actual_playback_and_silence(self):
        import queue, threading
        a=AudioIO.__new__(AudioIO)
        a.lock=threading.Lock();a.input=queue.Queue();a.notes=queue.Queue();a.pending=PlaybackFIFO();a.pending.extend(np.full(240,123,dtype='<i2').tobytes());a.level=0.;a.playing=False;a.played_bytes=0
        from fusionvrm.audio.playback_ledger import PlaybackLedger
        a.ledger=PlaybackLedger();a.ledger.append(None,240)
        a.in_fmt=(48000,1);a.out_fmt=(48000,1);a.aec_delay=5;a.down=Resampler(48000,24000)
        class Fake:
            def process(self,n,f):
                self.near=n.copy();self.far=f.copy();return n
        a.aec=Fake();out=bytearray(960)
        a.duplex_callback(np.full(480,456,dtype='<i2').tobytes(),out,480,SimpleNamespace(outputBufferDacTime=1.04,inputBufferAdcTime=1),None)
        result=a.read()
        self.assertEqual(a.aec.stream_delay_ms,45)
        self.assertTrue(np.all(a.aec.far[:240]==123));self.assertTrue(np.all(a.aec.far[240:]==0))
        self.assertTrue(np.all(np.frombuffer(result,dtype='<i2')==456))
        a.duplex_callback(bytes(960),out,480,SimpleNamespace(outputBufferDacTime=1.04,inputBufferAdcTime=1),None);a.read()
        self.assertFalse(np.any(a.aec.far))
