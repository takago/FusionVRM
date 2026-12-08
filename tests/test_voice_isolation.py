import tempfile
import time
import unittest
import wave
from pathlib import Path
import numpy as np
from fusionvrm.audio.voice_isolation import VoiceIsolation, save_sample

class Passthrough:
    def __init__(self): self.sizes=[]
    def push(self,x): self.sizes.append(len(x)); return x

class TestVoiceIsolation(unittest.TestCase):
    def test_registration(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'voice.wav'
            save_sample(np.full(80000,.1,np.float32),p)
            with wave.open(str(p),'rb') as w:
                self.assertEqual((w.getframerate(),w.getnchannels(),w.getnframes()),(16000,1,80000))
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            with self.assertRaises(ValueError):save_sample(np.zeros(80000),p)
            self.assertTrue(p.exists())
    def test_stream(self):
        stream=Passthrough();v=VoiceIsolation(factory=lambda:stream)
        try:
            self.assertEqual(v.process(b''),b'')
            v.process(np.full(2400,1000,dtype='<i2').tobytes())
            deadline=time.monotonic()+2;result=b''
            while time.monotonic()<deadline and len(result)<3000:
                result+=v.process(b'');time.sleep(.01)
            self.assertEqual(stream.sizes,[640,640]);self.assertGreater(len(result),3000)
        finally:v.close()
    def test_failure_no_passthrough(self):
        class Broken:
            def push(self,x):raise ValueError('test failure')
        v=VoiceIsolation(factory=Broken)
        try:
            v.process(bytes(2400));deadline=time.monotonic()+2
            while not v.error and time.monotonic()<deadline:time.sleep(.01)
            with self.assertRaisesRegex(RuntimeError,'test failure'):v.process(b'')
        finally:v.close()
