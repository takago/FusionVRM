import unittest
from unittest.mock import patch
import queue
import numpy as np
from fusionvrm.audio.realtime_audio import AudioIO, pcm
from fusionvrm.realtime.realtime_client import Outbox, RecentIds, session_update, DEFAULTS

class StabilityTests(unittest.TestCase):
    def test_playback_overflow_drops_oldest_aligned(self):
        with patch('fusionvrm.audio.realtime_audio.choose_format', return_value=(24000,2)), patch('fusionvrm.audio.realtime_audio.PLAYBACK_SECONDS', .001):
            # integer 24 frames, stereo; test small capacity without allocating 600s.
            a=AudioIO(capture=False)
            a.write(pcm(np.arange(20)))
            a.write(pcm(np.arange(20,40)))
            self.assertEqual(np.frombuffer(a.pending,dtype='<i2').tolist(),np.repeat(np.arange(16,40),2).tolist())
            self.assertAlmostEqual(a.diagnostics()['dropped_seconds'],16/24000)
            self.assertIsNone(a.diagnostics()['played_ms'])
            data=bytearray(16);a.play_callback(data,4,None,None)
            self.assertEqual(np.frombuffer(data,dtype='<i2').tolist(),[16,16,17,17,18,18,19,19])
            a.clear();a.reset_played();a.write(pcm(np.arange(24)));a.play_callback(bytearray(96),24,None,None)
            self.assertEqual(a.diagnostics()['played_ms'],1)
    def test_single_oversized_audio_chunk(self):
        with patch('fusionvrm.audio.realtime_audio.choose_format',return_value=(24000,1)),patch('fusionvrm.audio.realtime_audio.PLAYBACK_SECONDS',.001):
            a=AudioIO(capture=False);a.write(pcm(np.arange(100)))
            self.assertEqual(np.frombuffer(a.pending,dtype='<i2').tolist(),list(range(76,100)))
    def test_outbox_preserves_controls_and_order(self):
        q=Outbox(2,2)
        def audio(n):return {'type':'input_audio_buffer.append','audio':n}
        control={'type':'response.create'}
        q.put_nowait(audio(1));q.put_nowait(control);q.put_nowait(audio(2));q.put_nowait(audio(3))
        self.assertEqual(q.diagnostics(),{'audio':2,'control':1,'dropped':1})
        self.assertEqual([q.get_nowait() for _ in range(3)],[control,audio(2),audio(3)])
        with self.assertRaises(queue.Empty):q.get_nowait()
        q.put_nowait(control);q.put_nowait(control)
        with self.assertRaises(queue.Full):q.put_nowait(control)
    def test_recent_ids_bounded(self):
        s=RecentIds(2)
        for i in range(3):s.add(i)
        self.assertNotIn(0,s);self.assertIn(2,s);s.clear();self.assertNotIn(2,s)
    def test_transparent_hint(self):
        cfg={**DEFAULTS,'instructions':'test'}
        self.assertIn('背景を原則透明',session_update(cfg,[{'name':'board_show_html'}])['session']['instructions'])
        self.assertEqual(cfg['instructions'],'test')
