import json
import threading
import unittest
from unittest.mock import patch
from fusionvrm.audio.calibration import (api_settings, validate_api, list_models, realtime_base, wizard_steps, cue_ready, evaluate, PARAMS, generate_phrases)
from fusionvrm.realtime.realtime_client import DEFAULTS


class Calibration221Tests(unittest.TestCase):
    def test_independent_settings(self):
        llm={'base_url':'http://llm:8000/v1','api_key':'llm-key','model':'llm'}
        rt={'url':'wss://gateway.example/v1/realtime','api_key':'rt-key','voice':'v'}
        cfg=api_settings({'tts':{'base_url':'http://tts:9000/v1','api_key':'tts-key','model':'speech'}},llm,rt)
        self.assertEqual(cfg['llm']['base_url'],llm['base_url']);self.assertEqual(cfg['llm']['api_key'],'llm-key')
        self.assertEqual(cfg['tts']['base_url'],'http://tts:9000/v1');self.assertEqual(cfg['tts']['api_key'],'tts-key')
        self.assertEqual(realtime_base(rt['url']),'https://gateway.example/v1')
        self.assertFalse(cfg['llm']['enabled']);self.assertFalse(cfg['tts']['enabled'])
        self.assertEqual(api_settings(cfg,{},rt),cfg)
    def test_model_list_uses_selected_endpoint_and_key(self):
        cfg={'base_url':'http://tts:9000/v1/','api_key':'tts-key','model':''}
        with patch('fusionvrm.network.backend_http.read_backend',return_value=json.dumps({'data':[{'id':'b'},{'id':'a'},{'id':'a'}]}).encode()) as read:
            self.assertEqual(list_models(cfg),['a','b'])
        req=read.call_args.args[0];self.assertEqual(req.full_url,'http://tts:9000/v1/models');self.assertEqual(req.get_header('Authorization'),'Bearer tts-key')
    def test_validation(self):
        for cfg in ({'base_url':'http://x/v2','api_key':'','model':'m'}, {'base_url':'http://user:pw@x/v1','api_key':'','model':'m'}, {'base_url':'http://x/v1','api_key':'x\n','model':'m'}):
            with self.assertRaises(ValueError):validate_api(cfg,'llm')
        with self.assertRaises(ValueError):validate_api({'base_url':'http://x/v1','api_key':'','model':'m','voice':''},'tts')
    def test_wizard_plan_and_tts_optional(self):
        self.assertEqual([s[0] for s in wizard_steps(False,False,False)],['quiet','speech','positive','positive','negative','evaluation'])
        plan=wizard_steps(True,True,True);kinds=[s[0] for s in plan]
        self.assertEqual(kinds,['quiet','speech','llm','tts','positive','positive','negative','echo','overlap','after','evaluation'])
        self.assertTrue(plan[1][3]);self.assertLess(kinds.index('tts'),kinds.index('echo'))
    def test_cue_uses_playback_state(self):
        self.assertFalse(cue_ready('overlap',{}));self.assertTrue(cue_ready('overlap',{'reference_started':True}))
        self.assertFalse(cue_ready('after',{'reference_started':True}));self.assertTrue(cue_ready('after',{'reference_done':True}));self.assertTrue(cue_ready('positive',{}))
    def test_duplicate_llm_phrases_rejected(self):
        with patch('fusionvrm.motion.autonomous.request_json',return_value={'choices':[{'message':{'content':'["こんにちは", "こんにちは．", "そうですね"]'}}]}):
            with self.assertRaises(ValueError):generate_phrases({'base_url':'http://llm/v1','api_key':'','model':'m','timeout':10})
    def test_trial_progress_and_scenario(self):
        cfg={**DEFAULTS,'aec':False,'voxlock':False};raw=bytes(1536);samples=[dict(text='はい',scenario='positive',capture=dict(aec=False,audio=dict(mic=raw,aec=raw)))]
        progress=[]
        def trial(c,r,stop,proxy):return dict(text='はい',starts=[0],ends=[32],stt_ms=10)
        with patch('fusionvrm.audio.calibration.candidates',return_value=[{k:cfg[k] for k in PARAMS}]):
            rows=evaluate(cfg,samples,threading.Event(),lambda x:None,None,trial,progress=lambda *args:progress.append(args))
        self.assertEqual(progress[0][:2],(0,1));self.assertIn('STT',progress[1][2]);self.assertEqual(progress[-1][:2],(1,1));self.assertEqual(rows[0]['details'][0]['scenario'],'positive')
