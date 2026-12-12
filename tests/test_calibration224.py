import threading
import unittest
from unittest.mock import patch
from fusionvrm.audio.calibration import (quick_candidates,evaluate,screening_samples,recommended,ranked_results,generate_phrases,PARAMS)
from fusionvrm.realtime.realtime_client import DEFAULTS
from fusionvrm.realtime.realtime_preferences import preferences

class Calibration224Tests(unittest.TestCase):
    def test_defaults_preserve_saved(self):
        self.assertEqual([DEFAULTS[k] for k in PARAMS[:4]],[.45,64,1000,250])
        saved=dict(threshold=.5,speech_start_ms=160,prefix_padding_ms=300,silence_duration_ms=400)
        self.assertEqual({k:preferences(DEFAULTS,saved)[k] for k in saved},saved)
    def test_quick_candidates(self):
        c=quick_candidates(DEFAULTS)
        self.assertEqual(c[0],{k:DEFAULTS[k] for k in PARAMS})
        for key,values in [('threshold',[.35,.45,.55]),('speech_start_ms',[32,64,96]),('prefix_padding_ms',[600,800,1000,1200]),('silence_duration_ms',[200,250,350])]:
            self.assertEqual(set(r[key] for r in c),set(values))
    def test_screening_priority(self):
        samples=[dict(text='はい',scenario='positive'),dict(text='',scenario='negative'),dict(text='はい',scenario='after'),dict(text='',scenario='echo')]
        self.assertEqual(screening_samples(samples),[2,3])
    def test_quick_finalists_full_and_cache(self):
        cfg={**DEFAULTS,'aec':False,'voxlock':False}
        samples=[dict(text='はい' if i<4 else '',scenario='positive' if i<4 else 'negative',capture=dict(aec=False,audio=dict(mic=bytes([i,0])*768,aec=bytes([i,0])*768))) for i in range(6)]
        calls=[];published=[];progress=[]
        def trial(c,raw,stop,proxy):
            i=raw[0];calls.append((tuple(c[k] for k in PARAMS),i))
            return dict(text='はい' if i<4 else '',starts=[0] if i<4 else [],ends=[32] if i<4 else [],stt_ms=10)
        rows=evaluate(cfg,samples,threading.Event(),lambda _:None,None,trial,progress=lambda *a:progress.append(a),mode='quick',on_row=lambda r:published.append(r))
        full=[r for r in rows if r['stage']=='full' and not r['error']]
        self.assertEqual(len(full),3);self.assertTrue(all(len(r['details'])==6 for r in full));self.assertEqual(len(calls),len(set(calls)))
        self.assertLess(len(calls),len(quick_candidates(cfg))*6)
        self.assertEqual(recommended(rows,cfg)['stage'],'full');self.assertIs(ranked_results(rows,cfg)[0],recommended(rows,cfg))
        self.assertEqual(progress[-1][0],progress[-1][1]);self.assertGreater(len(published),3)
    def test_screen_not_recommended(self):
        cfg=DEFAULTS;base=dict(id=0,config=cfg,error='',stage='full',cer=.5,missing=.5,false=0,stt_ms=10)
        screen={**base,'id':1,'stage':'screen','cer':0,'missing':0}
        self.assertIs(recommended([base,screen],cfg),base);self.assertIsNone(recommended([screen],cfg))
    def test_llm_report(self):
        cfg=dict(base_url='http://llm/v1',api_key='key',model='m',timeout=30,reasoning_effort='auto')
        with patch('fusionvrm.motion.autonomous.request_json',return_value={'choices':[{'message':{'content':'["こんにちは", "そうですね", "今日は何曜日ですか"]'}}],'usage':{'total_tokens':42}}) as req:
            report=generate_phrases(cfg,report=True)
        self.assertEqual(report['usage']['total_tokens'],42);self.assertEqual(report['effort'],'auto');self.assertEqual(len(report['phrases']),3);self.assertNotIn(b'reasoning_effort',req.call_args.args[1])

    def test_evaluation_clears_recording_phase(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from test_calibration223 import Calibration223Tests
        ui=SimpleNamespace(steps=[('evaluation',0,'自動評価しています．操作は不要です．','')],step_index=0,wizard_phase=Mock(),capture_view=Mock(),countdown_box=Mock(),instruction=Mock(),wizard_hint=Mock(),run_evaluation=Mock())
        Calibration223Tests.method('begin_step')(ui)
        ui.wizard_phase.clear.assert_called_once();ui.capture_view.assert_called_once_with(False);ui.countdown_box.hide.assert_called_once();ui.run_evaluation.assert_called_once_with(wizard=True)
