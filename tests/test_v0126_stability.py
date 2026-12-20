import unittest
from unittest.mock import patch
import queue
import numpy as np
from fusionvrm.audio.realtime_audio import AudioIO, pcm
from fusionvrm.realtime.protocol import session_update, DEFAULTS
from fusionvrm.realtime.outbox import Outbox, RecentIds

class StabilityTests(unittest.TestCase):
    def test_playback_keeps_stereo_aligned(self):
        with patch('fusionvrm.audio.realtime_audio.choose_format', return_value=(24000,2)):
            a=AudioIO(capture=False)
            a.write(pcm(np.arange(20)))
            a.write(pcm(np.arange(20,40)))
            self.assertEqual(a.diagnostics()['queued_seconds'],40/24000)
            self.assertEqual(a.diagnostics()['dropped_seconds'],0)
            data=bytearray(96);a.play_callback(data,24,None,None)
            self.assertEqual(np.frombuffer(data,dtype='<i2').tolist(),np.repeat(np.arange(24),2).tolist())
            data=bytearray(96);a.play_callback(data,24,None,None)
            self.assertEqual(np.frombuffer(data,dtype='<i2').tolist(),np.repeat(np.r_[24:40, np.zeros(8)],2).tolist())
            a.clear();a.reset_played();a.write(pcm(np.arange(24)));a.play_callback(bytearray(96),24,None,None)
            self.assertEqual(a.diagnostics()['played_ms'],1)
    def test_single_large_audio_chunk(self):
        with patch('fusionvrm.audio.realtime_audio.choose_format',return_value=(24000,1)):
            a=AudioIO(capture=False);source=pcm(np.arange(24000*65)%30000);a.write(source)
            self.assertEqual(a.diagnostics()['queued_seconds'],65)
            data=bytearray(len(source));a.play_callback(data,24000*65,None,None)
            self.assertEqual(data,source)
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


def test_audio_only_outbox_does_not_scan_pending_frames():
    from unittest.mock import Mock
    q=Outbox()
    frames=[{'type':'input_audio_buffer.append','audio':n} for n in range(100)]
    for frame in frames:q.put_nowait(frame)
    q.is_audio=Mock(wraps=q.is_audio)
    assert [q.get_nowait() for _ in frames]==frames
    assert q.is_audio.call_count==len(frames)
    q.put_nowait({'type':'response.create'})
    items=q.items
    q.discard_audio()
    assert q.items is items and q.get_nowait()['type']=='response.create'
