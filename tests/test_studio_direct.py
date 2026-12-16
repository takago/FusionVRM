import json
import threading
from unittest.mock import Mock, MagicMock
import pytest
from fusionvrm.motion.direct_control import DirectAPI, capture, read_audio, MAX_AUDIO, Cancelled


def test_voice_plan_multipart_and_auth(monkeypatch):
    sent=[]
    def backend(req, **kwargs):
        sent.append(req)
        return json.dumps({'configured':True} if req.full_url.endswith('/status') else {'is_motion':True,'prompt':'wave','duration':3}).encode()
    monkeypatch.setattr('fusionvrm.motion.direct_control.read_backend',backend)
    api=DirectAPI({'endpoint':'https://example.test/v1/motions/generations','timeout':20},'secret')
    assert api.voice_plan(b'WAV','voice.wav')['prompt']=='wave'
    assert sent[1].full_url=='https://example.test/v1/motions/voice/prepare'
    assert sent[1].get_header('Authorization')=='Bearer secret'
    assert b'name="file"; filename="voice.wav"' in sent[1].data
    assert b'WAV' in sent[1].data


def test_capture_does_not_take_over_another_session():
    api=Mock();api.json.side_effect=[{'ready':True},{'state':'running'}]
    with pytest.raises(RuntimeError,match='別のキャプチャ'):
        capture(api,'browser-camera',10,None,threading.Event(),lambda:None,Mock(),Mock())
    assert api.json.call_count==2


def test_capture_camera_ack_pose_stop_and_download():
    api=MagicMock();ident='a'*32;prefix='/captures/'+ident
    api.json.side_effect=[{'ready':True},None,{'id':ident},{'state':'running','frames':1,'rotations':{'hips':[0,0,0,1]}},{'state':'finished'},{'recorded':True}]
    ws=api.camera_socket.return_value.__enter__.return_value
    ws.recv.side_effect=['{"type":"ready"}','{"type":"ack"}']
    api.key='token';api.request.return_value=b'vrma';pose=Mock();status=Mock()
    frames=(x for x in [b'jpeg'])
    data=capture(api,'browser-camera',30,frames,threading.Event(),lambda:None,pose,status)
    assert data==b'vrma';pose.assert_called_once();ws.send.assert_any_call(b'jpeg')
    ws.send.assert_called_once_with(b'jpeg')
    api.json.assert_any_call(prefix+'/stop',method='POST',timeout=10)
    api.request.assert_called_once()


def test_capture_cancel_stops_only_own_session():
    api=Mock();ident='b'*32;api.json.side_effect=[{'ready':True},None,{'id':ident},{}]
    calls=0
    def check():
        nonlocal calls
        calls+=1
        if calls>1:raise Cancelled()
    with pytest.raises(Cancelled):capture(api,'browser-camera',10,None,threading.Event(),check,Mock(),Mock())
    api.json.assert_any_call('/captures/'+ident+'/stop',method='POST',timeout=10)


def test_audio_file_limit(tmp_path):
    p=tmp_path/'too-big.wav'
    with p.open('wb') as f:f.truncate(MAX_AUDIO+1)
    with pytest.raises(ValueError,match='16 MiB'):read_audio(p)


def test_camera_frame_does_not_add_timestamp():
    from fusionvrm.vision.camera_worker import camera_reply
    image=Mock();image.isNull.return_value=False;image.width.return_value=640;image.height.return_value=480
    frame=Mock();frame.toImage.return_value=image;encode=Mock(return_value=(image,b'jpeg'))
    _,payload=camera_reply('FRAME',(1,2,'stamp',frame),'mock',encode)
    encode.assert_called_once_with(image,None);assert payload==b'jpeg'


def test_control_token_rejects_old_direct_result():
    import ast
    from pathlib import Path
    from types import SimpleNamespace
    root=Path(__file__).resolve().parents[1]
    tree=ast.parse((root/'src/fusionvrm/character/character_controller.py').read_text())
    controller=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Controller')
    methods=[n for n in controller.body if isinstance(n,ast.FunctionDef) and n.name in ('set_direct_control','new_direct_token','invalidate_direct_token','direct_valid')]
    ns={};exec(compile(ast.Module(body=methods,type_ignores=[]),'<token-methods>','exec'),ns)
    ctl=SimpleNamespace(lock=threading.RLock(),direct_control=False,direct_seq=0)
    ns['set_direct_control'](ctl,True)
    old=ns['new_direct_token'](ctl)
    assert ns['direct_valid'](ctl,old)
    ns['invalidate_direct_token'](ctl)
    assert not ns['direct_valid'](ctl,old)
    new=ns['new_direct_token'](ctl)
    assert ns['direct_valid'](ctl,new)
    ns['set_direct_control'](ctl,False)
    ns['set_direct_control'](ctl,True)
    assert not ns['direct_valid'](ctl,new)


@pytest.mark.parametrize('scheme,ws_scheme', [('https','wss'), ('http','ws')])
def test_camera_socket_bearer_header(monkeypatch, scheme, ws_scheme):
    connect=Mock()
    monkeypatch.setattr('websockets.sync.client.connect', connect)
    monkeypatch.setattr('fusionvrm.motion.direct_control.resolve_proxy',lambda url: (None,''))
    api=DirectAPI({'endpoint':scheme+'://example.test/v1/motions/generations','timeout':20},' secret ')
    assert api.camera_socket('a'*32) is connect.return_value
    connect.assert_called_once_with(ws_scheme+'://example.test/v1/motions/captures/'+'a'*32+'/camera',
        additional_headers={'Authorization':'Bearer secret'},proxy=None,open_timeout=8,close_timeout=2,max_size=2*1024**2)

def test_camera_real_websocket_bearer_and_binary(monkeypatch):
    from websockets.sync.server import serve
    from queue import Queue
    received=Queue()
    def handler(ws):
        received.put(ws.request.headers.get('Authorization'))
        ws.send('{"type":"ready"}')
        received.put(ws.recv(timeout=3))
        ws.send('{"type":"ack"}')
    monkeypatch.setattr('fusionvrm.motion.direct_control.resolve_proxy', lambda url: (None,''))
    with serve(handler,'127.0.0.1',0) as server:
        port=server.socket.getsockname()[1]
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            api=DirectAPI({'endpoint':f'http://127.0.0.1:{port}/v1/motions/generations','timeout':20},'test-key')
            with api.camera_socket('a'*32) as ws:
                assert json.loads(ws.recv(timeout=3))=={'type':'ready'}
                ws.send(b'jpeg')
                assert json.loads(ws.recv(timeout=3))=={'type':'ack'}
            assert received.get(timeout=3)=='Bearer test-key'
            assert received.get(timeout=3)==b'jpeg'
        finally:
            server.shutdown()
            worker.join(timeout=3)

@pytest.mark.parametrize('source', ['browser-camera','camera'])
@pytest.mark.parametrize('root_motion', [False,True])
def test_capture_root_motion_option(source, root_motion):
    api=Mock();ident='c'*32;prefix='/captures/'+ident
    api.json.side_effect=[{'ready':True},None,{'id':ident},{'state':'finished'}, {}, {'recorded':True}]
    api.request.return_value=b'vrma'
    assert capture(api,source,30,None,threading.Event(),lambda:None,Mock(),Mock(),root_motion=root_motion)==b'vrma'
    body=api.json.call_args_list[2].kwargs['body']
    assert body['root_motion'] is root_motion
    assert body['source']==source
    assert body['record'] is True
    api.json.assert_any_call(prefix+'/stop',method='POST',timeout=10)
