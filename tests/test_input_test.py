import unittest
import tempfile
import wave
from pathlib import Path
import numpy as np
from fusionvrm.audio.input_test import LocalVad, InputTest, save_wav, peak

class InputTests(unittest.TestCase):
    def test_vad_prefix_and_end(self):
        probs=iter([0.,0.,.8,.9,.9,0.,0.,0.])
        v=LocalVad(.5,64,64,32,model=lambda raw:next(probs))
        for i in range(8):v.feed(bytes(1536))
        self.assertEqual(v.intervals(),[(768,5376)])
        self.assertEqual(len(v.speech()),(5376-768)*2)
    def test_vad_partial_chunks(self):
        v=LocalVad(.5,32,64,0,model=lambda raw: .9)
        v.feed(bytes(1000));v.feed(bytes(2000))
        self.assertEqual(v.intervals(),[(0,1500)])
    def test_replay_no_filter(self):
        out=[];mic=np.full(2400,100,dtype='<i2').tobytes();aec=bytes(len(mic))
        t=InputTest(None,None,dict(aec=True,voxlock=False,local_vad=False),lambda x:None,out.append,replay=dict(mic=mic,aec=aec));t.run()
        self.assertFalse(out[0]['error']);self.assertEqual(out[0]['audio']['vox'],aec);self.assertEqual(out[0]['audio']['mic'],mic)
    def test_wav(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.wav';save_wav(p,bytes(4800))
            with wave.open(str(p),'rb') as w:self.assertEqual((w.getframerate(),w.getnframes()),(24000,2400))
        self.assertEqual(peak(bytes(2)),0)
