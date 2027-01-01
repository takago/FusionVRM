import json
import threading
import unittest
from unittest.mock import patch
import numpy as np
from fusionvrm.audio.calibration import levels,fixed_gain,errors,candidates,gateway_trial,evaluate,recommended
from fusionvrm.audio.realtime_audio import apply_gain,RATE
from fusionvrm.realtime.protocol import DEFAULTS

class FakeSocket:
    def __init__(self,wrong=False):self.events=[];self.sent=[];self.wrong=wrong
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def send(self,payload):
        e=json.loads(payload);self.sent.append(e)
        if e['type']=='session.update':
            if self.wrong:e['session']['audio']['input']['turn_detection']['create_response']=True
            self.events.append(dict(type='session.updated',session=e['session']))
        if e['type']=='input_audio_buffer.append' and len(self.sent)==2:
            self.events.extend([dict(type='input_audio_buffer.speech_started',item_id='a',audio_start_ms=0),dict(type='input_audio_buffer.speech_stopped',item_id='a',audio_end_ms=50),dict(type='conversation.item.input_audio_transcription.completed',item_id='a',transcript='こんにちは')])
    def recv(self,timeout):
        if self.events:return json.dumps(self.events.pop(0))
        # Simulate a timeout without a real two-second silence wait.
        raise TimeoutError()

class CalibrationTests(unittest.TestCase):
    def test_gain(self):
        q=np.full(RATE,10,dtype='<i2').tobytes();s=np.full(RATE,2000,dtype='<i2').tobytes();g,info=fixed_gain(q,s)
        self.assertGreater(g,1.);self.assertGreater(info['snr_db'],20);self.assertAlmostEqual(levels(apply_gain(s,g))['rms_db'],-18,places=1)
    def test_clipping(self):
        with self.assertRaises(ValueError):fixed_gain(bytes(RATE*2),np.full(RATE,32767,dtype='<i2').tobytes())
        self.assertEqual(np.frombuffer(apply_gain(np.array([30000,-30000],dtype='<i2').tobytes(),2),dtype='<i2').tolist(),[32767,-32768])
    def test_errors(self):
        self.assertEqual(errors('こんにちは．','こんにちは'),(0.,0,False))
        self.assertEqual(errors('こんにちは','にちは'),(.4,2,False))
        self.assertTrue(errors('','はい')[2])
    def test_candidates(self):
        c=candidates(DEFAULTS);self.assertGreater(len(c),5);self.assertEqual(len(c),len({tuple(x.items()) for x in c}));self.assertEqual(c[0]['threshold'],DEFAULTS['threshold'])
    def test_gateway(self):
        s=FakeSocket();cfg={**DEFAULTS,'model':'test','api_key':'test'}
        clock=iter(np.arange(0,1000,.02))
        with patch('fusionvrm.audio.calibration.time.monotonic',side_effect=lambda:next(clock)):
            result=gateway_trial(cfg,bytes(1536),threading.Event(),connect=lambda *a,**k:s)
        self.assertEqual(result['text'],'こんにちは');self.assertEqual(result['starts'],[0]);self.assertIsNotNone(result['stt_ms']);self.assertEqual(result['sent_bytes'],1536+RATE*4)
        self.assertTrue(all(e['type'] in ('session.update','input_audio_buffer.append') for e in s.sent));self.assertEqual(s.sent[0]['session']['tools'],[])
        td=s.sent[0]['session']['audio']['input']['turn_detection']
        self.assertNotIn('speech_start_ms',td)
        self.assertEqual(td['threshold'],cfg['threshold'])
    def test_gateway_refuses_unsafe(self):
        s=FakeSocket(wrong=True)
        with self.assertRaises(RuntimeError):gateway_trial({**DEFAULTS,'model':'test','api_key':'test'},bytes(1536),threading.Event(),connect=lambda *a,**k:s)
        self.assertEqual(len(s.sent),1)
    def test_recommendation(self):
        cfg={**DEFAULTS,'aec':True,'voxlock':True};base=dict(id=0,error='',config=cfg,cer=.2,missing=.2,false=.1,stt_ms=10);better={**base,'id':1,'cer':0,'missing':0};off={**better,'id':2,'config':{**cfg,'voxlock':False},'false':0}
        self.assertEqual(recommended([base,better,off],cfg)['id'],1)
        self.assertIsNone(recommended([better],cfg))
    def test_evaluate(self):
        cfg={**DEFAULTS,'aec':False,'voxlock':False};raw=bytes(1536);samples=[dict(text='はい',capture=dict(aec=False,audio=dict(mic=raw,aec=raw)))]
        def trial(c,r,stop,proxy):self.assertEqual(r,raw);return dict(text='はい',starts=[0],ends=[32],stt_ms=10)
        with patch('fusionvrm.audio.calibration.candidates',return_value=[{k:cfg[k] for k in ('threshold','speech_start_ms','prefix_padding_ms','silence_duration_ms','aec','voxlock')} ]):
            rows=evaluate(cfg,samples,threading.Event(),lambda x:None,None,trial)
        self.assertEqual(rows[0]['cer'],0);self.assertEqual(rows[0]['stt_ms'],10);self.assertEqual(rows[0]['error'],'')
