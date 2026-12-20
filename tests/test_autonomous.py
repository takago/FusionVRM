import json, os, tempfile, threading, unittest, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from fusionvrm.motion.autonomous import Segmenter, transcribe, interpret, validate_decision
from fusionvrm.core.config_store import DEFAULTS, read_config

class TestAutonomous(unittest.TestCase):
    def test_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=read_config(Path(d)/'missing.toml')
            self.assertFalse(cfg['autonomous']['enabled']);self.assertFalse(cfg['mcp']['enabled']);self.assertFalse(cfg['websocket']['enabled'])
    def test_config_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.toml'
            p.write_text('[stt]\napi_key="a"\n[llm]\napi_key="b"\n[motion_api]\napi_key="c"\n')
            cfg=read_config(p)
            self.assertEqual([cfg[k]['api_key'] for k in ('stt','llm','motion_api')],['a','b','c'])
            p.write_text('[stt]\napi_key=42\n')
            with self.assertRaises(ValueError):read_config(p)
    def test_reasoning_effort_config(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.toml'
            self.assertEqual(read_config(p)['llm']['reasoning_effort'],'auto')
            for effort in ('none','low','medium','high','auto'):
                p.write_text(f'[llm]\nreasoning_effort="{effort}"\n')
                self.assertEqual(read_config(p)['llm']['reasoning_effort'],effort)
            for invalid in ('"minimal"','""','42','true','[]'):
                p.write_text(f'[llm]\nreasoning_effort={invalid}\n')
                with self.assertRaises(ValueError):read_config(p)
    def test_reasoning_effort_payload(self):
        result={'choices':[{'message':{'content':'{"expression":"neutral"}'}}]}
        for effort in ('none','low','medium','high','auto',None):
            with self.subTest(effort=effort), patch('fusionvrm.motion.autonomous.request_json',return_value=result) as request:
                cfg={**DEFAULTS['llm'],'model':'test'}
                if effort is None:cfg.pop('reasoning_effort')
                else:cfg['reasoning_effort']=effort
                interpret('test',cfg,[],'control')
                payload=json.loads(request.call_args.args[1])
                if effort in ('auto',None):self.assertNotIn('reasoning_effort',payload)
                else:self.assertEqual(payload['reasoning_effort'],effort)
    def test_segment(self):
        jobs=[];s=Segmenter({**DEFAULTS['autonomous'],'analysis_interval':.5},jobs.append)
        frame=b'\0'*1024
        for i in range(40):s.feed(frame,True,i*.032)
        for i in range(40,60):s.feed(frame,False,i*.032)
        self.assertTrue(jobs[-1][3]);self.assertGreaterEqual(len(jobs),2);self.assertFalse(s.active)
        self.assertEqual(jobs[-1][0],1)
        s.feed(frame,True,2);self.assertEqual(s.epoch,2)
    def test_output_validation(self):
        d=validate_decision({'expression':'unknown','gesture':'run','intensity':2},['happy','neutral'])
        self.assertEqual(d['expression'],'neutral');self.assertNotIn('gesture',d);self.assertEqual(d['intensity'],1)
        with self.assertRaises(ValueError):validate_decision({'intensity':float('nan')},['neutral'])
    def test_http(self):
        calls=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                b=self.rfile.read(int(self.headers['Content-Length']));calls.append((self.path,self.headers.get('Authorization'),b))
                result={'text':'嬉しいです'} if self.path.endswith('/transcriptions') else {'choices':[{'message':{'content':json.dumps({'expression':'happy','intensity':.6,'motion_description':'A person nods.'})}}]}
                self.send_response(200);self.end_headers();self.wfile.write(json.dumps(result).encode())
            def log_message(self,*args):pass
        with HTTPServer(('127.0.0.1',0),Handler) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                base=f'http://127.0.0.1:{server.server_port}/v1'
                with patch.dict(os.environ,{'STT_API_KEY':'wrong','LLM_API_KEY':'wrong'}):
                    text=transcribe(b'\0'*1024,{**DEFAULTS['stt'],'base_url':base,'model':'asr','api_key':'stt-test'})
                    d=interpret(text,{**DEFAULTS['llm'],'base_url':base,'model':'llm','api_key':'llm-test'},['happy'],'control')
                self.assertEqual(d['motion_description'],'A person nods.');self.assertIn(b'RIFF',calls[0][2]);self.assertEqual(calls[0][:2],('/v1/audio/transcriptions','Bearer stt-test'));self.assertEqual(calls[1][:2],('/v1/chat/completions','Bearer llm-test'))
            finally:server.shutdown();t.join()

    def test_ardy_selection_and_duration(self):
        from fusionvrm.motion.autonomous import select_motion
        cfg={**DEFAULTS,'motion_api':{**DEFAULTS['motion_api'],'enabled':True,'engine':'ardy'}}
        d=validate_decision({'motion_description':'A person nods.','expression':'happy','duration':99},['happy','neutral'])
        kind,prompt,duration=select_motion(d,cfg)
        self.assertEqual(kind,'generate');self.assertIn('nods',prompt);self.assertIn('happy',prompt);self.assertEqual(duration,10)
        d=validate_decision({'motion_description':'A person smiles.','duration':2.5},['neutral'])
        self.assertEqual(select_motion(d,cfg),('generate','A person smiles.',2.5))
        d=validate_decision({'duration':'nan'},['neutral']);self.assertIsNone(select_motion(d,cfg))
        d=validate_decision({'motion_description':'A person waves.','duration':False},['neutral']);self.assertEqual(select_motion(d,cfg)[2],3.)
        cfg['motion_api']['enabled']=False
        self.assertIsNone(select_motion(d,cfg))

    def test_disposable_motion_lifecycle(self):
        import queue
        from concurrent.futures import Future
        from types import SimpleNamespace
        from fusionvrm.motion.autonomous import Autonomous
        for stale in (False,True):
            with self.subTest(stale=stale):
                a=Autonomous.__new__(Autonomous);a.closed=False;a.lock=threading.RLock();a.motion_busy=False
                a.cfg={**DEFAULTS,'motion_api':{**DEFAULTS['motion_api'],'enabled':True,'engine':'ardy'}}
                a.motions=queue.Queue();a.motions.put((1,0.,'wave',2.,''));a.log=lambda _:None
                files=[];submitted=[]
                a.valid=lambda *_:not (stale and files)
                def generate(prompt,duration,**kw):
                    self.assertFalse(kw['save']);self.assertEqual(duration,2.)
                    p=Path(kw['preview_dir'])/'test.vrma';p.write_bytes(b'test');files.append(p);a.closed=True
                    return {'name':'preview/test','path':str(p)}
                def submit(*args,**kw):
                    self.assertTrue(files[0].exists());submitted.append(kw);f=Future();f.set_result({'ok':True});return f
                a.ctl=SimpleNamespace(snapshot=lambda:{'motion':None},text_motion=SimpleNamespace(generate=generate),submit=submit)
                a.motion_work()
                if not stale:self.assertEqual(submitted[0]['motion_prompt'],'wave')
                self.assertEqual(bool(submitted),not stale);self.assertFalse(files[0].exists())
                self.assertFalse(a.motion_busy)

    def test_generation_failure_does_not_use_catalog(self):
        import queue
        from types import SimpleNamespace
        from unittest.mock import Mock
        from fusionvrm.motion.autonomous import Autonomous
        a=Autonomous.__new__(Autonomous);a.closed=False;a.lock=threading.RLock();a.motion_busy=False
        a.cfg={**DEFAULTS,'autonomous':{**DEFAULTS['autonomous'],'generate_motion':False},'motion_api':{**DEFAULTS['motion_api'],'enabled':True}}
        a.motions=queue.Queue();a.motions.put((1,0.,'wave',None,''));a.log=Mock();a.valid=lambda *_:True
        def fail(*args,**kwargs):
            a.closed=True
            raise RuntimeError('server unavailable')
        generate=Mock(side_effect=fail);submit=Mock()
        a.ctl=SimpleNamespace(snapshot=lambda:{'motion':None},text_motion=SimpleNamespace(generate=generate),submit=submit)
        a.motion_work()
        generate.assert_called_once();submit.assert_not_called();self.assertFalse(a.motion_busy)
        self.assertIn('生成失敗',a.log.call_args[0][0])

    def test_motion_frequency(self):
        from fusionvrm.motion.autonomous import motion_frequency_prompt
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.toml'
            self.assertEqual(read_config(p)['autonomous']['motion_frequency'],'normal')
            for level in ('low','normal','high'):
                p.write_text(f'[autonomous]\nmotion_frequency="{level}"\nmotion_interval=2.0\n')
                cfg=read_config(p)['autonomous']
                self.assertEqual(cfg['motion_frequency'],level)
                self.assertEqual(cfg['motion_interval'],2.)
                self.assertTrue(motion_frequency_prompt(level))
            p.write_text('[autonomous]\nmotion_frequency="invalid"\n')
            with self.assertRaises(ValueError):read_config(p)
        self.assertEqual(len({motion_frequency_prompt(k) for k in ('low','normal','high')}),3)


def test_motion_in_progress_uses_one_snapshot():
    from unittest.mock import Mock
    from types import SimpleNamespace
    from fusionvrm.motion.autonomous import Autonomous
    a=Autonomous.__new__(Autonomous)
    a.ctl=SimpleNamespace(snapshot=Mock(return_value={'motion':None,'motion_loading':'clip'}))
    assert a.motion_in_progress()
    a.ctl.snapshot.assert_called_once()
