import asyncio
from pathlib import Path
from unittest.mock import patch
import httpx
import pytest
from fusionvrm.media import client
from fusionvrm.media.tasks import TaskManager
from test_media160 import cfg, png

@pytest.mark.parametrize('kind',['image','edit','video'])
def test_cross_origin_redirect(kind,tmp_path):
    calls=[]
    async def handle(req):
        calls.append((req.url.host,req.url.path,req.headers.get('authorization')))
        if req.method=='POST':
            if kind=='video':return httpx.Response(200,json={'id':'job','status':'completed'})
            return httpx.Response(200,json={'data':[{'url':'/result'}]})
        if req.url.host=='gateway.test' and req.url.path!='/final':
            return httpx.Response(302,headers={'location':'http://192.168.1.32:8000/output?signature=secret'})
        if req.url.host=='192.168.1.32':return httpx.Response(307,headers={'location':'http://gateway.test/final'})
        return httpx.Response(200,content=png())
    p=tmp_path/'ref.png';p.write_bytes(png())
    with patch.object(client,'client_for',lambda *a:httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        result=asyncio.run(client.generate(cfg(),kind,'test',[p] if kind=='edit' else [],tmp_path,lambda *a,**k:None))
    assert result.read_bytes()==png()
    assert calls[0][2]=='Bearer test-key' and calls[1][2]=='Bearer test-key'
    assert calls[-2][2] is None and calls[-1][2] is None

@pytest.mark.parametrize('url',['file:///etc/passwd','http://user:pass@host/a','http://127.0.0.1/x','http://169.254.169.254/x','http://[::1]/x','http://localhost/x','http://host:99999/a','http://gateway.test:0/a','http://host/a#frag','http://host\\@other/x'])
def test_reject_unsafe_result_urls(url):
    with pytest.raises(client.MediaError):client.result_url(url,'http://gateway.test/v1/',cfg())

def test_lan_allowed_and_special_explicit():
    assert client.result_url('http://192.168.1.5:8000/img','http://gateway.test/v1/',cfg())=='http://192.168.1.5:8000/img'
    assert client.result_url('http://127.0.0.1:8080/img','http://gateway.test/v1/',cfg(result_origins='http://127.0.0.1:8080'))=='http://127.0.0.1:8080/img'

def test_http_error_redacts_url(tmp_path):
    async def handle(req):return httpx.Response(403)
    with patch.object(client,'client_for',lambda *a:httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        with pytest.raises(client.MediaError,match='HTTP 403: https://result.test:443') as err:
            asyncio.run(client.download_result(cfg(),'https://result.test/secret-path?sig=secret','http://gateway.test/v1/',{'Authorization':'Bearer test-key'},tmp_path/'out',100))
    assert 'secret' not in str(err.value) and 'test-key' not in str(err.value)

def test_redirect_limit_and_stream_limit(tmp_path):
    async def handle(req):return httpx.Response(302,headers={'location':'/again'})
    with patch.object(client,'client_for',lambda *a:httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        with pytest.raises(client.MediaError,match='リダイレクト上限'):
            asyncio.run(client.download_result(cfg(),'https://result.test/img','http://gateway.test/v1/',{},tmp_path/'out',100))
    async def big(req):return httpx.Response(200,content=b'12345')
    with patch.object(client,'client_for',lambda *a:httpx.AsyncClient(transport=httpx.MockTransport(big))):
        with pytest.raises(client.MediaError,match='サイズ上限'):
            asyncio.run(client.download_result(cfg(),'https://result.test/img','http://gateway.test/v1/',{},tmp_path/'out',4))

def test_output_created_on_startup_and_configure(tmp_path):
    m=TaskManager(tmp_path/'data',cfg(enabled=False))
    try:
        assert (m.output_dir()/'images').is_dir() and (m.output_dir()/'videos').is_dir()
        output=tmp_path/'custom';m.configure(cfg(output_dir=str(output)))
        assert (output/'images').is_dir() and (output/'videos').is_dir()
        invalid=tmp_path/'file';invalid.write_text('x')
        with pytest.raises(OSError):m.configure(cfg(output_dir=str(invalid)))
        assert m.output_dir()==output
    finally:assert m.close()


def test_completed_video_url(tmp_path):
    seen=[]
    async def handle(req):
        seen.append((req.url.host,req.url.path,req.headers.get('authorization')))
        if req.method=='POST':return httpx.Response(200,json={'id':'video-job','status':'completed','url':'https://media.test/video.mp4'})
        return httpx.Response(200,content=b'video-data')
    with patch.object(client,'client_for',lambda *a:httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        result=asyncio.run(client.generate(cfg(),'video','test',[],tmp_path,lambda *a,**k:None))
    assert result.read_bytes()==b'video-data'
    assert seen==[('gateway.test','/v1/videos','Bearer test-key'),('media.test','/video.mp4',None)]


def test_camera_permission_on_start_and_stop_without_qt():
    # Execute the existing methods with test doubles, without a GUI or hardware.
    import ast
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    source=Path(__file__).resolve().parents[1]/'src/fusionvrm/vision/window.py'
    cls=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='VisionWindow')
    methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in ('toggle_camera','stop_camera')]
    camera=MagicMock()
    ns={'CameraProcess':lambda _:camera,'QImage':lambda:None}
    exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),'exec'),ns)
    w=SimpleNamespace(camera=None,settings=MagicMock(),devices=MagicMock(),auto_camera=MagicMock(),camera_btn=MagicMock(),view=MagicMock(),status=MagicMock(),fail_capture=MagicMock(),refresh=MagicMock())
    w.devices.currentData.return_value=SimpleNamespace(id=lambda:b'device')
    w.stop_camera=lambda:ns['stop_camera'](w)
    ns['toggle_camera'](w)
    assert w.camera is camera
    w.auto_camera.setChecked.assert_called_with(True)
    ns['toggle_camera'](w)
    assert w.camera is None
    w.auto_camera.setChecked.assert_called_with(False)
    w.auto_camera.setEnabled.assert_called_with(False)
    camera.close.assert_called_once()
    ns['CameraProcess']=MagicMock(side_effect=RuntimeError('failed'))
    ns['toggle_camera'](w)
    assert w.camera is None
    w.auto_camera.setChecked.assert_called_with(False)
