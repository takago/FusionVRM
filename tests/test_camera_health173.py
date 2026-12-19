import ast
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace, MethodType
from unittest.mock import MagicMock
import pytest
from fusionvrm.vision.camera_health import CameraHealth


def header(t,seq=1):
    return {'acquired_ns':int(t*1e9),'sequence':seq,'stamp':'now','backend':'mock'}


def test_health_requires_valid_fresh_increasing_frames():
    h=CameraHealth(10.)
    assert not h.ready(10.)
    assert not h.accept(header(10.),False,10.1)
    assert not h.accept(header(9.),True,10.1)
    assert h.accept(header(10.),True,10.1)
    assert h.ready(10.1)
    assert not h.accept(header(11.),True,11.1)
    assert h.accept(header(11.,2),True,11.1)
    assert h.expired(14.) and not h.ready(14.)


@pytest.fixture
def window():
    # Exercise the actual GUI controller methods with mock widgets and a monotonic clock.
    source=Path(__file__).resolve().parents[1]/'src/fusionvrm/vision/camera_controller.py'
    cls=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='CameraController')
    names={'toggle_camera','start_camera','stop_camera','camera_failed','camera_ready','tick','request_capture','finish_capture','fail_capture','on_event'}
    methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names]
    camera=MagicMock();camera.process.poll.return_value=None
    clock=[10.];ns={'CameraProcess':lambda _:camera,'CameraHealth':CameraHealth,'time':SimpleNamespace(monotonic=lambda:clock[0]),'decode_capture':None,'profile_key':lambda key:key,'camera_devices':lambda:[('device','A'),('device2','B')],'preferred_camera':lambda settings:'device'}
    exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),'exec'),ns)
    owner=MagicMock();owner.active_realtime.return_value=SimpleNamespace(ready=True,transport=object())
    w=SimpleNamespace(camera=None,camera_id=None,camera_health=None,next_probe=0.,settings=MagicMock(),owner=owner,capture_request=None,capture_future=None,probe_future=None,pending=None,play_capture_sound=MagicMock(),timer=MagicMock())
    states=[];owner.camera_permission_changed.side_effect=lambda:states.append(w.camera_ready())
    w.states=states
    for name in names:setattr(w,name,MethodType(ns[name],w))
    return w,camera,clock,ns


def test_hidden_camera_waits_for_frame_then_detects_loss(window):
    w,camera,clock,_=window
    w.toggle_camera()
    assert not w.camera_ready()
    assert w.states==[False]
    with pytest.raises(ValueError):w.request_capture(Future())
    f=Future();camera.request.return_value=f
    w.tick();camera.request.assert_called_once_with('PROBE',after_seq=0)
    f.set_result((dict(header(10.1),ok=True),b''))
    clock[0]=10.2;w.tick()
    assert w.camera_ready()
    assert w.states==[False,True]
    clock[0]=13.2;w.tick()
    assert not w.camera_ready() and w.camera is not None
    assert w.states[-1] is False
    clock[0]=30.2;w.tick();assert w.camera is None
    camera.close.assert_called_once()
    w.owner.ctl.dispatch.emit.assert_called_once()


@pytest.mark.parametrize('failure',['timeout','exit','invalid','cancel','spawn'])
def test_camera_failure_never_grants_permission(window,failure):
    w,camera,clock,ns=window
    if failure=='spawn':ns['CameraProcess']=MagicMock(side_effect=RuntimeError('failed'))
    w.toggle_camera()
    if failure=='exit':camera.process.poll.return_value=1;w.tick()
    elif failure=='timeout':clock[0]=30.1;w.tick()
    elif failure=='invalid':
        f=Future();f.set_result((dict(header(10.1),ok=True),b'unexpected payload'))
        w.probe_future=f;clock[0]=10.2;w.tick();assert not w.camera_ready()
        clock[0]=30.2;w.tick()
    elif failure=='cancel':w.toggle_camera()
    assert w.camera is None and not w.camera_ready()
    assert w.states and not any(w.states)


def ready_camera(w,camera,clock):
    w.start_camera('device');f=Future();camera.request.return_value=f;w.tick()
    f.set_result((dict(header(10.1),ok=True),b''))
    clock[0]=10.2;w.tick();assert w.camera_ready()


def test_device_menu_select_on_and_switch(window):
    w,camera,clock,ns=window
    ready_camera(w,camera,clock)
    w.start_camera('device');camera.close.assert_not_called();assert w.camera_ready()
    new=MagicMock();new.process.poll.return_value=None;ns['CameraProcess']=lambda key:new
    w.start_camera('device2');camera.close.assert_called_once();assert w.camera is new and not w.camera_ready()
    w.settings.setValue.assert_called_with('camera_id','device2')
    w.toggle_camera();new.close.assert_called_once();assert not w.camera_ready()


def test_headless_capture_sound_and_ack(window):
    w,camera,clock,ns=window;ready_camera(w,camera,clock)
    captured=Future();camera.request.return_value=captured;reply=Future();w.request_capture(reply)
    clock[0]=10.4;captured.set_result((header(10.3,2),{'event_id':'photo'}));w.tick()
    assert reply.result()['local_camera'] is True
    w.play_capture_sound.assert_called_once();assert w.pending
    transport=w.owner.active_realtime.return_value.transport
    w.on_event(transport,{'type':'local.camera_attachment','event_id':'other'});assert w.pending
    w.on_event(transport,{'type':'local.camera_attachment','event_id':'photo','accepted':True});assert w.pending is None


def test_stop_cancels_inflight_capture(window):
    w,camera,clock,ns=window;ready_camera(w,camera,clock)
    captured=Future();camera.request.return_value=captured;reply=Future();w.request_capture(reply);w.stop_camera()
    assert captured.cancelled() and not w.camera_ready()
    with pytest.raises(ValueError,match='Camera stopped'):reply.result()
    w.play_capture_sound.assert_not_called()


def test_no_vision_window():
    root=Path(__file__).resolve().parents[1]/'src/fusionvrm'
    assert not (root/'vision/window.py').exists()
    main=(root/'ui/main.py').read_text()
    assert 'toggle_vision' not in main and 'カメラ・画像入力を表示' not in main
    assert 'カメラデバイス' in (root/'ui/main_menu.py').read_text() and 'self.media.import_files(paths)' in main


def test_camera_timer_stops_when_idle_and_restarts_when_selected(window):
    w,camera,clock,_=window
    ready_camera(w,camera,clock)
    w.timer.start.assert_called_once_with()
    w.stop_camera();w.timer.stop.assert_called()
    w.start_camera('device');assert w.timer.start.call_count==2
    w.pending=(object(),{'event_id':'photo'},clock[0]);w.timer.stop.reset_mock()
    w.stop_camera();w.timer.stop.assert_not_called()
    clock[0]+=31;w.tick();assert w.pending is None;w.timer.stop.assert_called()
