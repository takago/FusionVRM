import unittest, tempfile, json, struct, threading, os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from fusionvrm.motion.text_motion import TextMotion, validate_vrma

def glb():
    j=json.dumps({'extensions':{'VRMC_vrm_animation':{}},'animations':[{}]}).encode();j+=b' '*(-len(j)%4)
    return struct.pack('<4sIII4s',b'glTF',2,20+len(j),len(j),b'JSON')+j

class TestTextMotion(unittest.TestCase):
    def test_generation(self):
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append((self.path,self.headers.get('Authorization'),json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                self.send_response(200);self.end_headers();self.wfile.write(glb())
            def log_message(self,*a):pass
        with tempfile.TemporaryDirectory() as d, HTTPServer(('127.0.0.1',0),Handler) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                root=Path(d);c=TextMotion(root/'config.json',root/'motions',api_key='test-key')
                c.update(mode='generate',endpoint=f'http://127.0.0.1:{server.server_port}/v1/motions/generations')
                with patch.dict(os.environ,{'VRM_BODY_MOTION_API_KEY':'wrong'}):r=c.generate('右手を振る')
                self.assertEqual(requests[0][0],'/v1/motions/generations');self.assertEqual(requests[0][1],'Bearer test-key');self.assertEqual(requests[0][2]['response_format'],'vrma');self.assertTrue(Path(r['path']).exists());self.assertNotIn('test-key',c.path.read_text());self.assertNotIn('mode',TextMotion(c.path,c.root).settings())
            finally:server.shutdown();t.join()
    def test_shared_connection(self):
        from fusionvrm.core.config_store import read_config, motion_config
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'config.toml'
            p.write_text('[motion_api]\nurl="https://example.com/v1/motions/generations"\napi_key="secret"\n')
            cfg=read_config(p);old=root/'text_motion.json'
            old.write_text(json.dumps({'mode':'generate','endpoint':'http://old.example/v1/motions/generations'}))
            c=TextMotion(old,root/'motions',connection=motion_config(cfg),api_key=cfg['motion_api']['api_key'])
            self.assertEqual(c.settings()['endpoint'],'https://example.com/v1/motions/generations')
            self.assertNotIn('api_key',c.settings())
            self.assertNotIn('mode',c.settings());c.update(mode='library');self.assertEqual(json.loads(old.read_text()),{})
            with self.assertRaises(ValueError):c.update(endpoint='http://other.example')
    def test_ardy_preview(self):
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                j=json.dumps({'extensions':{'VRMC_vrm_animation':{'expressions':{'preset':{'happy':{'node':0}}}}},'animations':[{}]}).encode();j+=b' '*(-len(j)%4)
                self.send_response(200);self.end_headers();self.wfile.write(struct.pack('<4sIII4s',b'glTF',2,20+len(j),len(j),b'JSON')+j)
            def log_message(self,*a):pass
        with tempfile.TemporaryDirectory() as d, HTTPServer(('127.0.0.1',0),Handler) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                root=Path(d);c=TextMotion(root/'config.json',root/'motions')
                c.update(mode='generate',endpoint=f'http://127.0.0.1:{server.server_port}/v1/motions/generations')
                r=c.generate('wave',2.5,save=False,preview_dir=root/'preview')
                self.assertEqual(requests[0],dict(input='wave',model='ardy',response_format='vrma',steps=4,duration=2.5))
                self.assertEqual(r['expressions'],['happy']);self.assertFalse(r['saved']);self.assertTrue(Path(r['path']).is_file());self.assertFalse(c.root.exists());self.assertGreaterEqual(r['elapsed'],0)
                saved=c.generate('wave');self.assertTrue(saved['saved']);self.assertEqual(requests[1]['duration'],3.0);self.assertTrue(Path(saved['path']).with_suffix('.json').exists())
            finally:server.shutdown();t.join()
    def test_invalid(self):
        with self.assertRaises(ValueError):validate_vrma(b'{"error":"bad"}')


def test_motion_api_round_trip(tmp_path):
    url = 'https://example.org/proxy/v1/motions/generations'
    client = TextMotion(root=tmp_path, connection=dict(endpoint=url, engine='ardy'), api_key='test')
    segments = [dict(text='Bow', duration=3)]
    with patch('fusionvrm.motion.motion_api.read_backend',
               side_effect=[glb(), b'{"text":"Bows."}']) as backend:
        result = client.generate(segments=segments, target_pose={'hips': {}})
        assert client.describe(result['path']) == 'Bows.'
    generate, describe = [call.args[0] for call in backend.call_args_list]
    assert generate.full_url == url
    assert json.loads(generate.data) == dict(input='Bow', model='ardy', steps=4,
        response_format='vrma', segments=segments, continuous=True, targetPose={'hips': {}})
    assert describe.full_url == 'https://example.org/proxy/v1/motions/descriptions'
    assert describe.get_header('Authorization') == 'Bearer test'
    assert b'mg-motionllm-m2t' in describe.data and glb() in describe.data
