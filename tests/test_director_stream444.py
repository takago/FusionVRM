import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
from asyncjob.protocol import Cancelled
from fusionvrm.studio.director import DirectorProgress, request_director, DirectorError
from fusionvrm.studio.director_stream import SSE
from fusionvrm.studio.scene import validate_scene


def frame(delta, finish=None):
    return ('data: '+json.dumps({'choices':[{'index':0,'delta':delta,'finish_reason':finish}]},ensure_ascii=False)+'\r\n\r\n').encode()


def test_fragmented_sse():
    progress=DirectorProgress();s=SSE(progress.update)
    data=frame({'reasoning_content':'検討'})+frame({'content':'{"reply":"'})+frame({'content':'完了","scene":null}'})+frame({},'stop')+b'data: [DONE]\n\n'
    for byte in data:s.feed(bytes([byte]))
    assert json.loads(s.result())['choices'][0]['message']['content']=='{"reply":"完了","scene":null}'
    assert progress.snapshot()==('検討',2,len('{"reply":"完了","scene":null}'))


def test_incomplete_and_bounded():
    s=SSE();s.feed(frame({'content':'{}'}))
    with pytest.raises(RuntimeError,match='interrupted'):s.result()
    s=SSE(limit=3)
    with pytest.raises(RuntimeError,match='too large'):s.feed(frame({'content':'abcd'}))


def test_background_default_and_explicit():
    assert validate_scene({})['base']['background']['mode']=='gradient'
    assert validate_scene({'base':{'background':{'mode':'desktop'}}})['base']['background']['mode']=='desktop'


@pytest.mark.parametrize('mode',['success','cancel','length','json'])
def test_real_http_stream(mode):
    received=[];first=threading.Event();release=threading.Event();progress=DirectorProgress()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(200)
            self.send_header('Content-Type','application/json' if mode=='json' else 'text/event-stream');self.end_headers()
            try:
                if mode=='json':
                    self.wfile.write(json.dumps({'choices':[{'message':{'content':'{"reply":"ok","scene":null,"parts":{},"beats":[]}'}}]}).encode());return
                self.wfile.write(frame({'reasoning_content':'考え中'}));self.wfile.flush();first.set()
                if mode=='cancel':release.wait(3)
                self.wfile.write(frame({'content':'{"reply":"ok","scene":null,"parts":{},"beats":[]}'}));self.wfile.write(frame({},'length' if mode=='length' else 'stop'));self.wfile.write(b'data: [DONE]\n\n');self.wfile.flush()
            except (BrokenPipeError,ConnectionResetError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    config={'base_url':f'http://127.0.0.1:{server.server_port}/v1','model':'test','reasoning_effort':'high'}
    def check():
        if mode=='cancel' and progress.snapshot()[1]:raise Cancelled()
    try:
        with patch('fusionvrm.studio.director_stream.backend_proxy',return_value=({},'direct')):
            if mode=='cancel':
                started=time.monotonic()
                with pytest.raises(Cancelled):request_director(config,'test',None,timeout=5,check=check,preview=progress)
                assert time.monotonic()-started<2
            elif mode=='length':
                with pytest.raises(DirectorError,match='トークン上限'):request_director(config,'test',None,timeout=5,preview=progress)
            else:
                assert request_director(config,'test',None,timeout=5,preview=progress)=={'reply':'ok','scene':None}
                if mode=='success':assert progress.snapshot()[0]=='考え中'
        assert received[0]['stream'] is True and received[0]['reasoning_effort']=='high'
    finally:
        release.set();server.shutdown();server.server_close()
