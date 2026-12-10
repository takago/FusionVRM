import asyncio
import ast
import logging
import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest
from PIL import Image
from fusionvrm.board import remote_media as rm
from fusionvrm.media.tasks import TaskManager
from fusionvrm.media.client import MediaError, Cancelled
from fusionvrm.mcp.tool_diagnostics import ToolLog
from test_media160 import cfg, png, wait

SIGNED='/api/media/808?expires=1796901885&viewer=chronoiris365&signature=fake%2Bsignature%2Fvalue'

@pytest.mark.parametrize('video',[False,True])
def test_signed_extensionless_http_import(tmp_path,caplog,video):
    if video and not shutil.which('ffmpeg'):pytest.skip('ffmpeg missing')
    if video:
        source=tmp_path/'input.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=red:s=64x64:r=10:d=1','-f','lavfi','-i','sine=frequency=1000:duration=1','-c:v','libx264','-c:a','aac','-shortest',str(source)],check=True)
        body=source.read_bytes();typ='video/mp4'
    else:body=png('red');typ='image/png'
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            calls.append((self.path,self.headers.get('Authorization'),self.headers.get('Cookie')))
            if self.path!=SIGNED:self.send_error(403);return
            self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    manager=TaskManager(tmp_path/'data',cfg(enabled=False,gpu=False))
    temp=manager.temp
    try:
        with caplog.at_level(logging.INFO):
            with patch.object(rm,'client_for',lambda *args:httpx.AsyncClient(trust_env=False,timeout=5)):
                ident=rm.load_url(f'http://127.0.0.1:{server.server_port}'+SIGNED,manager,'testtoken',threading.Event())
        assert calls==[(SIGNED,None,None)]
        assert 'fake%2Bsignature' not in caplog.text
        row=wait(manager,ident,timeout=15);assert row['state']=='completed',row
        assert row['remote_token']=='testtoken'
        _,ref=manager.resolve(ident);assert ref['path'].suffix==('.webm' if video else '.webp')
        assert ref['imported'] and temp in ref['path'].parents
        if video:
            info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_name','-of','json',str(ref['path'])]))
            assert [s['codec_name'] for s in info['streams']]==['vp9','opus']
        else:
            assert Image.open(ref['path']).getpixel((0,0))==(255,0,0)
            manager.set_board(ident);assert manager.resolve('current_board','image')[0]==ident
        assert not list(temp.glob('remote-*'))
        assert 'signature=' not in manager.history.read_text()
        assert 'testtoken' not in manager.history.read_text()
    finally:
        server.shutdown();server.server_close();thread.join(3);assert manager.close()
    assert not temp.exists()


def mock_download(tmp_path,responses,url='http://example.test/item',cancel=None):
    requests=[]
    async def handle(req):
        requests.append(req);return responses.pop(0)
    with patch.object(rm,'client_for',lambda *args:httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        path=asyncio.run(rm._bounded(url,tmp_path,cancel or threading.Event()))
    return path,requests


def test_html_fallback_and_binary_sniff(tmp_path):
    path,_=mock_download(tmp_path,[httpx.Response(200,headers={'Content-Type':'text/html; charset=utf-8'},content=b'<html>page</html>')]);assert path is None
    path,_=mock_download(tmp_path,[httpx.Response(200,headers={'Content-Type':'application/octet-stream'},content=png())]);assert path.suffix=='.png'
    assert path.read_bytes()==png()


def test_redirect_preserves_signed_query_and_strips_credentials(tmp_path):
    path,requests=mock_download(tmp_path,[httpx.Response(302,headers={'Location':'https://cdn.test'+SIGNED}),httpx.Response(200,headers={'Content-Type':'image/png'},content=png())],url='https://origin.test/result')
    assert path.is_file();assert str(requests[1].url)=='https://cdn.test'+SIGNED
    assert all(not r.headers.get('Authorization') and not r.headers.get('Cookie') and not r.headers.get('Referer') for r in requests)


@pytest.mark.parametrize('status',[401,403,404])
def test_signed_failure_no_url_or_browser_fallback(tmp_path,status):
    with pytest.raises(MediaError,match=f'HTTP {status}') as err:
        mock_download(tmp_path,[httpx.Response(status,content=b'secret signature body')],url='http://example.test'+SIGNED)
    assert 'signature' not in str(err.value)


def test_limit_cancel_and_downgrade(tmp_path,monkeypatch):
    monkeypatch.setattr(rm,'MAX_IMAGE',4)
    with pytest.raises(MediaError,match='サイズ上限'):
        mock_download(tmp_path,[httpx.Response(200,headers={'Content-Type':'image/png'},content=png())])
    with pytest.raises(MediaError,match='リダイレクトを拒否'):
        mock_download(tmp_path,[httpx.Response(302,headers={'Location':'http://example.test/a'})],url='https://example.test/a')
    cancel=threading.Event();cancel.set()
    with pytest.raises(Cancelled):mock_download(tmp_path,[],cancel=cancel)


def test_slow_stream_cancel(tmp_path,monkeypatch):
    async def handle(req):
        await asyncio.sleep(30);return httpx.Response(200,content=png())
    monkeypatch.setattr(rm,'client_for',lambda *args:httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    async def run():
        c=threading.Event();task=asyncio.create_task(rm._bounded('https://example.test'+SIGNED,tmp_path,c))
        await asyncio.sleep(.02);c.set()
        with pytest.raises(Cancelled):await asyncio.wait_for(task,1)
    asyncio.run(run())


def test_stale_completion_never_replaces_new_board():
    source=Path(__file__).resolve().parents[1]/'src/fusionvrm/board/browser_proxy.py'
    cls=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef))
    methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='remote_completed']
    ns={};exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),'exec'),ns)
    proxy=SimpleNamespace(remote_token='new',remote_job='B',owner=Mock())
    method=ns['remote_completed'];row={'id':'A','state':'completed','media_id':'A'}
    assert not method(proxy,row,'old');proxy.owner.show_media.assert_not_called()
    assert not method(proxy,row,'new');proxy.owner.show_media.assert_not_called()
    assert method(proxy,{'id':'B','state':'completed','media_id':'B'},'new');proxy.owner.show_media.assert_called_once_with('B')


def test_diagnostic_redacts_query():
    log=ToolLog();log.add('test','request',arguments=json.dumps({'url':'http://example.test'+SIGNED}))
    out=log.snapshot()[1][-1][-1]['arguments'];assert 'signature' not in out and 'api/media/808?[redacted]' in out
