import threading
import unittest
from unittest.mock import Mock, patch
import numpy as np
from fusionvrm.audio.realtime_audio import AudioIO, RATE
from fusionvrm.audio.calibration import play_guide, wizard_steps, GUIDES, GAIN_PHRASE
from fusionvrm.realtime.realtime_client import DEFAULTS

class Calibration222Tests(unittest.TestCase):
    def test_playback_drains_before_close(self):
        audio=Mock();audio.state.side_effect=[(True,0),(False,0)];calls=[]
        audio.sink.stop.side_effect=lambda:calls.append('drain');audio.close.side_effect=lambda:calls.append('close')
        factory=Mock(return_value=audio)
        play_guide(bytes(4800),None,.65,threading.Event(),factory)
        self.assertEqual(calls,['drain','close']);factory.assert_called_once_with(speaker=None,capture=False,speaker_gain=.65)
        audio.write.assert_called_once();audio.start.assert_called_once()
    def test_cancel_does_not_drain(self):
        stop=threading.Event();audio=Mock();audio.state.return_value=(True,0);audio.check.side_effect=stop.set
        with self.assertRaises(InterruptedError):play_guide(bytes(4800),None,1.,stop,Mock(return_value=audio))
        audio.sink.stop.assert_not_called();audio.close.assert_called_once()
    def test_cancel_before_open(self):
        stop=threading.Event();stop.set();factory=Mock()
        with self.assertRaises(InterruptedError):play_guide(bytes(4800),None,1.,stop,factory)
        factory.assert_not_called()
    def test_separate_instructions(self):
        plan=wizard_steps(True,True,True)
        self.assertEqual(plan[1][3],GAIN_PHRASE);self.assertNotIn(GAIN_PHRASE,GUIDES.values())
        for kind,seconds,msg,phrase in plan:
            if kind in ('quiet','negative','echo'):self.assertEqual(phrase,'')
            if kind in ('positive','overlap','after'):self.assertIsInstance(phrase,int)
        self.assertGreaterEqual(plan[1][1],10)
    def test_default_speaker_gain(self):self.assertEqual(DEFAULTS['speaker_gain'],1.)

    def test_speaker_gain_scales_pcm_before_queue(self):
        with patch('fusionvrm.audio.realtime_audio.choose_format',return_value=(RATE,1)):
            audio=AudioIO(capture=False,speaker_gain=.5)
        audio.write(np.array([10000,-10000,8000,0],dtype='<i2').tobytes())
        output=audio.pending.read(8)
        self.assertEqual(np.frombuffer(output,dtype='<i2').tolist(),[5000,-5000,4000,0])
