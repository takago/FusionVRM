import unittest
import numpy as np
from fusionvrm.audio.realtime_audio import Resampler,pcm
class AudioTests(unittest.TestCase):
    def test_chunks(self):
        x=np.sin(np.arange(10000)*.02)*10000
        for a,b in [(48000,24000),(44100,24000),(24000,48000),(24000,44100),(24000,24000)]:
            r=Resampler(a,b);y=np.concatenate([r.process(z) for z in np.array_split(x,137)])
            np.testing.assert_allclose(y,Resampler(a,b).process(x))
            self.assertLessEqual(abs(len(y)-len(x)*b/a),2)
    def test_pcm(self):
        self.assertEqual(np.frombuffer(pcm([-40000,0,40000]),dtype='<i2').tolist(),[-32768,0,32767])
