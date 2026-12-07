import sys
import struct
import tempfile
import unittest
import wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fusionvrm.audio.lipsync import mouth_level, read_wav, frame_level

class LipSyncTests(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(mouth_level(b''), 0)
        self.assertEqual(mouth_level(b'\0'*960), 0)
        self.assertAlmostEqual(mouth_level(struct.pack('<h', 3277)*480), (.100006103515625-.008)*7)
        self.assertEqual(mouth_level(struct.pack('<h', -32768)*480), 1)
        self.assertGreater(mouth_level(struct.pack('<h', 1000)*480, 14), mouth_level(struct.pack('<h', 1000)*480, 7))
        with self.assertRaises(ValueError): mouth_level(b'x')
    def test_wav_and_time(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.wav'; pcm=b'\0'*1920+struct.pack('<h', 8192)*960
            with wave.open(str(p),'wb') as f:
                f.setnchannels(2);f.setsampwidth(2);f.setframerate(24000);f.writeframes(pcm)
            self.assertEqual(read_wav(p),(pcm,24000,2))
            self.assertEqual(frame_level(pcm,24000,2,0),0)
            self.assertEqual(frame_level(pcm,24000,2,20000),1)
            self.assertEqual(frame_level(pcm,24000,2,40000),0)
            with wave.open(str(p),'wb') as f:
                f.setnchannels(1);f.setsampwidth(1);f.setframerate(24000);f.writeframes(b'\0'*480)
            with self.assertRaises(ValueError):read_wav(p)
if __name__=='__main__': unittest.main()
