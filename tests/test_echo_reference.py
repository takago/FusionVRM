import unittest
from unittest.mock import patch
from types import SimpleNamespace
from collections import deque
import queue
import numpy as np
from fusionvrm.audio.echo_reference import ReferenceBuffer, CAPTURE_HOLD
from fusionvrm.audio.realtime_audio import AudioIO, Resampler


class EchoReferenceTests(unittest.TestCase):
    def test_reference_not_reused_or_stale(self):
        b=ReferenceBuffer();b.push(1.0,b'a',1.02);b.push(1.01,b'b',1.03)
        self.assertEqual(b.take(1.01,1.12),b'b')
        self.assertIsNone(b.take(1.01,1.12))
        b.push(2.,b'c',2.02)
        self.assertIsNone(b.take(2.,3.))
        b.clear();self.assertIsNone(b.take(2.,2.1))

    def test_no_future_or_old_outside_tolerance(self):
        b=ReferenceBuffer();b.push(1.,b'a',1.02);b.push(1.2,b'b',1.22)
        self.assertIsNone(b.take(1.1,1.24))
        self.assertEqual(b.take(1.2,1.24),b'b')

    def test_capture_waits_without_blocking_and_monitor_not_mixed(self):
        a=AudioIO.__new__(AudioIO);a.input=queue.Queue();a.notes=queue.Queue()
        a.aec_pending=deque(maxlen=128);a.reference_mode=None;a.aec_delay=10
        a.in_fmt=a.out_fmt=(48000,1);a.down=Resampler(48000,24000)
        class Fake:
            def process(self,n,f):self.far=f.copy();return n
        a.aec=Fake();a.monitor=SimpleNamespace(buffer=ReferenceBuffer())
        near=np.full(480,456,dtype='<i2').tobytes();local=np.full(480,123,dtype='<i2').tobytes()
        system=np.full(480,789,dtype='<i2').tobytes()
        a.input.put((near,local,45,1.));a.monitor.buffer.push(1.,system,1.03)
        with patch('fusionvrm.audio.realtime_audio.time.monotonic',return_value=1.+CAPTURE_HOLD/2):
            self.assertEqual(a.read(),b'')
        with patch('fusionvrm.audio.realtime_audio.time.monotonic',return_value=1.+CAPTURE_HOLD+.01):
            self.assertTrue(a.read());self.assertTrue(np.all(a.aec.far==789));self.assertEqual(a.aec.stream_delay_ms,10)
        a.input.put((near,local,45,2.))
        with patch('fusionvrm.audio.realtime_audio.time.monotonic',return_value=2.2):
            self.assertTrue(a.read());self.assertTrue(np.all(a.aec.far==123));self.assertEqual(a.aec.stream_delay_ms,45)

    def test_buffer_bounded(self):
        b=ReferenceBuffer()
        for i in range(300):b.push(i*.01,b'x',i*.01)
        self.assertEqual(len(b.frames),100)
