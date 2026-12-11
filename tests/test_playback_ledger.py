import unittest
from unittest.mock import patch
import numpy as np
from fusionvrm.audio.realtime_audio import AudioIO, pcm

class ItemPlaybackTests(unittest.TestCase):
    def audio(self, rate=24000, channels=1):
        with patch('fusionvrm.audio.realtime_audio.choose_format',return_value=(rate,channels)):
            return AudioIO(capture=False)
    def write(self,a,key,frames,index=0):
        a.write(pcm(np.zeros(frames)),response_id='r'+key,item_id='i'+key,content_index=index)
    def play(self,a,frames):
        a.play_callback(bytearray(frames*a.out_fmt[1]*2),frames,None,None)
    def test_two_items_and_partial_callback(self):
        a=self.audio();self.write(a,'A',2400);self.write(a,'B',4800,1)
        self.play(a,3600)
        d=a.item_diagnostics()
        self.assertEqual(d[('rA','iA',0)]['continuous_ms'],100)
        self.assertEqual(d[('rB','iB',1)]['continuous_ms'],50)
        self.assertEqual(a.interrupt(),[dict(type='conversation.item.truncate',item_id='iB',content_index=1,audio_end_ms=50)])
        self.assertFalse(a.pending);self.assertEqual(a.interrupt(),[])
    def test_continuous_prefix_with_multiple_chunks(self):
        a=self.audio();self.write(a,'A',2400);self.play(a,1200);self.write(a,'A',2400)
        self.play(a,2400)
        d=a.item_diagnostics()[('rA','iA',0)]
        self.assertEqual(d,dict(received_ms=200,played_ms=150,dropped_ms=0,queued_ms=50,continuous_ms=150))
        self.assertEqual(a.interrupt()[0]['audio_end_ms'],150)
    def test_long_backlog_spans_across_items(self):
        a=self.audio(channels=2)
        for _ in range(40):self.write(a,'A',24000)
        for _ in range(35):self.write(a,'B',24000)
        self.assertEqual(a.diagnostics()['queued_seconds'],75)
        d=a.item_diagnostics();self.assertEqual(d[('rA','iA',0)]['dropped_ms'],0)
        self.assertEqual(d[('rB','iB',0)]['dropped_ms'],0)
        self.play(a,24000*40+12000)
        self.assertEqual(a.interrupt(),[dict(type='conversation.item.truncate',item_id='iB',content_index=0,audio_end_ms=500)])
        self.assertFalse(a.state()[0]);self.assertEqual(len(a.pending),0)
    def test_active_response_all_received_played(self):
        a=self.audio();self.write(a,'A',2400);self.play(a,2400)
        self.assertEqual(a.interrupt('rA')[0]['audio_end_ms'],100)
    def test_anonymous_audio_not_truncated(self):
        a=self.audio();a.write(pcm(np.zeros(2400)));self.assertEqual(a.interrupt(),[])
    def test_resampled_stereo_frame_time(self):
        a=self.audio(48000,2);self.write(a,'A',2400);self.play(a,2400)
        self.assertEqual(a.interrupt()[0]['audio_end_ms'],50)
