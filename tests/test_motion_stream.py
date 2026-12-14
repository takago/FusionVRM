import asyncio
import base64
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from unittest.mock import patch

import pytest
from fusionvrm.job_bridge import TaskManager
from fusionvrm.motion.stream import MotionStream
from fusionvrm.motion.text_motion import TextMotion
from test_text_motion import glb


@pytest.mark.parametrize('pose',[False,True])
def test_stream_adapter(tmp_path,pose):
    played=threading.Event()
    commands=[]
    requests=[]
    def submit(op,**kw):
        commands.append((op,kw))
        if op=='motion':played.set()
        f=Future()
        f.set_result({'ok':True})
        return f

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append(request)
            self.send_response(200)
            self.send_header('Content-Type','application/x-ndjson')
            self.end_headers()
            def write(**v):
                self.wfile.write(json.dumps(v).encode()+b'\n')
                self.wfile.flush()
            write(type='meta',fps=20,numFrames=2,poseConstraints={'initial':pose,'target':False})
            for i in range(2):
                write(type='chunk',index=i,startFrame=i,hips=[{'t':i/20,'p':[0,0,0]}],tracks={'hips':[{'r':[0,0,0]}]})
                if not played.wait(3):return
            write(type='final',vrma_base64=base64.b64encode(glb()).decode())
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        tm=TextMotion(root=tmp_path/'motions',connection=dict(engine='ardy',steps=4,stream=True,low_latency=True,
            endpoint=f'http://127.0.0.1:{server.server_port}/v1/motions'))
        if pose:tm.pose_provider=lambda:{'pose':{'current':True}}
        tm.stream_submit=submit
        m=TaskManager(tmp_path);m.register_motion(tm)
        try:
            job=m.submit_job({'executor':'motion','arguments':{'prompt':'wave','save':True},'options':{'group':'body_motion','policy':'replace'},'context':{'action':'play_motion'}})
            for _ in range(500):
                row=m.get_status(job['id'])
                if row['state'] in ('completed','failed'):break
                time.sleep(.02)
            assert row['state']=='completed',row
            result=m.get_result(job['id'])
            assert result['streamed'] and result['saved']
            assert 'tracks' not in json.dumps(row)
            assert Path(row['result']).read_bytes()==glb()
            assert [x[0] for x in commands]==['motion','stream_append','stream_end']
            assert len({x[1]['stream_id'] for x in commands})==1
            assert ('initialPose' in requests[0]) == pose
            assert requests[0]['steps']==4 and requests[0]['low_latency'] and requests[0]['stream']
        finally:
            server.shutdown();m.close()


def test_no_stream_for_idle_return_or_independent(tmp_path):
    tm=TextMotion(root=tmp_path,connection=dict(engine='ardy',stream=True))
    tm.pose_provider=lambda: {'pose':{'test':True}}
    with patch('fusionvrm.motion.text_motion.read_backend',return_value=glb()) as read:
        tm.generate('wave',initial_pose={'test':True},idle_return=True,playback=MotionStream(None))
        tm.generate(segments=[dict(text='wave',duration=2)],continuous=False,playback=MotionStream(None))
        assert 'initialPose' not in json.loads(read.call_args.args[0].data)
        assert all('stream' not in json.loads(c.args[0].data) for c in read.call_args_list)


def test_cancel_during_network_wait():
    cancelled=[]
    def check():
        if cancelled:raise RuntimeError('interrupted')
    async def blocked(*args):
        cancelled.append(True)
        try:await asyncio.sleep(60)
        finally:cancelled.append('closed')
    stream=MotionStream(None,check)
    stream.request=blocked
    with pytest.raises(RuntimeError,match='interrupted'):
        asyncio.run(stream.receive('',{}, {},5))
    assert cancelled[-1]=='closed'


def test_old_server_retries_once_with_same_pose(tmp_path):
    from fusionvrm.motion.stream import LegacyPoseStream
    tm=TextMotion(root=tmp_path,connection=dict(engine='ardy',stream=True))
    live=MotionStream(None)
    with patch.object(live,'receive',side_effect=LegacyPoseStream()), patch('fusionvrm.motion.text_motion.read_backend',return_value=glb()) as read:
        result=tm.generate('wave',initial_pose={'test':True},target_pose={'end':True},playback=live)
        assert not result.get('streamed') and read.call_count==1
        payload=json.loads(read.call_args.args[0].data)
        assert payload['initialPose']=={'test':True} and payload['targetPose']=={'end':True}
        assert 'stream' not in payload


def test_missing_pose_confirmation_never_starts():
    class Response:
        async def aiter_bytes(self):
            yield b'{"type":"meta","fps":20,"numFrames":40}\n'
    live=MotionStream(None)
    live.request_started=time.monotonic()
    with pytest.raises(ValueError,match='pose confirmation'):
        asyncio.run(live.consume(Response(),{'initial':True,'target':False}))
    assert not live.started
