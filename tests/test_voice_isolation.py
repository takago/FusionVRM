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

class Broken:
    def push(self,x):raise ValueError("test failure")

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
        v=VoiceIsolation(factory=Passthrough)
        try:
            self.assertEqual(v.process(b''),b'')
            v.process(np.full(2400,1000,dtype='<i2').tobytes())
            deadline=time.monotonic()+2;result=b''
            while time.monotonic()<deadline and len(result)<3000:
                result+=v.process(b'');time.sleep(.01)
            self.assertEqual(v.calls,2);self.assertGreater(len(result),3000)
        finally:v.close()
    def test_failure_no_passthrough(self):
        v=VoiceIsolation(factory=Broken)
        try:
            v.process(bytes(2400));deadline=time.monotonic()+2
            while not v.error and time.monotonic()<deadline:time.sleep(.01)
            with self.assertRaisesRegex(RuntimeError,'test failure'):v.process(b'')
        finally:v.close()

    def test_process_lifecycle(self):
        import os
        v=VoiceIsolation(factory=Passthrough)
        try:
            self.assertNotEqual(v.worker.pid,os.getpid())
            self.assertTrue(v.worker.is_alive())
            self.assertEqual(v.diagnostics()['pid'],v.worker.pid)
        finally:v.close()
        self.assertFalse(v.worker.is_alive())
        v.close()
        with self.assertRaises(RuntimeError):v.process(bytes(1920))

    def test_worker_crash_is_fail_closed(self):
        v=VoiceIsolation(factory=Passthrough)
        try:
            v.worker.kill();v.worker.join(2)
            with self.assertRaisesRegex(RuntimeError,'VoxLock'):v.process(bytes(1920))
        finally:v.close()

class Slow:
    def push(self,x):
        time.sleep(10)
        return x

class BadInit:
    def __init__(self):raise ValueError('init failed')

class WorkerFailureTests(unittest.TestCase):
    def test_startup_failure(self):
        with self.assertRaisesRegex(RuntimeError,'init failed'):VoiceIsolation(factory=BadInit)

    def test_bounded_backlog_and_shutdown(self):
        v=VoiceIsolation(factory=Slow,stall_timeout=.25)
        try:
            for _ in range(40):self.assertEqual(v.process(bytes(1920)),b'')
            self.assertGreater(v.diagnostics()['input_drop_seconds'],0)
            self.assertTrue(v.worker.is_alive())
            deadline=time.monotonic()+2
            while not v.error and time.monotonic()<deadline:time.sleep(.01)
            with self.assertRaisesRegex(RuntimeError,'タイムアウト'):v.process(b'')
        finally:v.close()
        self.assertFalse(v.worker.is_alive())


class VariableDelay:
    def __init__(self):self.n=0
    def push(self,x):
        self.n+=1
        time.sleep(.18 if self.n%5==1 else .005)
        return x*.5


class ShortSlow:
    def push(self,x):
        time.sleep(.07)
        return x*.5


class RecoveryTests(unittest.TestCase):
    def test_batches_small_capture_chunks(self):
        v=VoiceIsolation(factory=Passthrough)
        try:
            for _ in range(3):self.assertEqual(v.process(bytes(480)),b'')
            self.assertEqual(v.pending_work,0)
            v.process(bytes(480))
            deadline=time.monotonic()+2
            while not v.calls and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(v.calls,1)
        finally:v.close()

    def test_temporary_stalls_recover_without_bypass(self):
        v=VoiceIsolation(factory=VariableDelay)
        try:
            result=bytearray();start=time.monotonic()
            for i in range(160):
                result.extend(v.process(np.full(240,12000,dtype='<i2').tobytes()))
                time.sleep(max(0,start+(i+1)*.01-time.monotonic()))
            deadline=time.monotonic()+1
            while v.pending_work and time.monotonic()<deadline:
                result.extend(v.process(b''));time.sleep(.01)
            time.sleep(.03);result.extend(v.process(b''))
            self.assertTrue(v.worker.is_alive());self.assertIsNone(v.error)
            self.assertGreater(len(result),0)
            self.assertLessEqual(np.max(np.abs(np.frombuffer(result,dtype='<i2'))),6001)
        finally:v.close()

    def test_overload_drops_audio_and_recovers(self):
        v=VoiceIsolation(factory=ShortSlow,max_age=.20)
        try:
            start=time.monotonic();out=bytearray()
            for i in range(40):
                out.extend(v.process(np.full(960,16000,dtype='<i2').tobytes()))
                time.sleep(max(0,start+(i+1)*.025-time.monotonic()))
            deadline=time.monotonic()+2
            while v.pending_work and time.monotonic()<deadline:
                out.extend(v.process(b''));time.sleep(.01)
            time.sleep(.03);out.extend(v.process(b''))
            d=v.diagnostics();self.assertGreater(d['input_drop_seconds']+d['output_drop_seconds'],0)
            self.assertIsNone(v.error);self.assertEqual(v.pending_work,0)
            self.assertLessEqual(np.max(np.abs(np.frombuffer(out,dtype='<i2'))),8001)
            v.process(np.full(960,2000,dtype='<i2').tobytes());out=b''
            deadline=time.monotonic()+1
            while not out and time.monotonic()<deadline:out=v.process(b'');time.sleep(.005)
            self.assertTrue(out);self.assertLessEqual(np.max(np.abs(np.frombuffer(out,dtype='<i2'))),8001)
        finally:v.close()

    def test_expired_output_not_replayed(self):
        v=VoiceIsolation(factory=Passthrough,max_age=.15)
        try:
            v.process(np.full(960,14000,dtype='<i2').tobytes());time.sleep(.3)
            self.assertEqual(v.process(b''),b'')
            self.assertGreater(v.diagnostics()['output_drop_seconds'],0)
        finally:v.close()

    def test_mute_boundary_drops_old_audio_and_resampler_state(self):
        v=VoiceIsolation(factory=ShortSlow)
        try:
            v.process(np.full(960,16000,dtype='<i2').tobytes())
            v.discard_pending()
            result=v.process(bytes(1920));deadline=time.monotonic()+1
            while not result and time.monotonic()<deadline:result=v.process(b'');time.sleep(.005)
            self.assertTrue(result);self.assertFalse(any(result))
        finally:v.close()

    def test_output_queue_full_does_not_kill_worker(self):
        v=VoiceIsolation(factory=Passthrough,max_age=None)
        try:
            for i in range(30):
                v.inq.put((0,time.monotonic(),bytes(1920)),timeout=1)
            deadline=time.monotonic()+2
            while v.calls<30 and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(v.calls,30);self.assertIsNone(v.error)
            self.assertGreater(v.diagnostics()['output_drop_seconds'],0)
        finally:v.close()
