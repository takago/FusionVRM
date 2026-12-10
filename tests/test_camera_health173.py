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
    source=Path(__file__).resolve().parents[1]/'src/fusionvrm/vision/window.py'
    cls=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='VisionWindow')
    names={'toggle_camera','stop_camera','camera_failed','camera_ready','tick','request_capture'}
    methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names]
    camera=MagicMock();camera.process.poll.return_value=None
    clock=[10.];ns={'CameraProcess':lambda _:camera,'CameraHealth':CameraHealth,'QImage':lambda:None,'time':SimpleNamespace(monotonic=lambda:clock[0]),'decode_preview':None}
    exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),'exec'),ns)
    w=SimpleNamespace(camera=None,camera_health=None,next_probe=0.,settings=MagicMock(),devices=MagicMock(),auto_camera=MagicMock(),camera_btn=MagicMock(),view=MagicMock(),status=MagicMock(),camera_status=MagicMock(),owner=MagicMock(),fail_capture=MagicMock(),refresh=MagicMock(),capture_request=None,preview_future=None,pending=None,isVisible=lambda:False,begin_capture=MagicMock())
    w.devices.currentData.return_value=SimpleNamespace(id=lambda:b'device')
    w.view.currentIndex.return_value=1
    for name in names:setattr(w,name,MethodType(ns[name],w))
    return w,camera,clock,ns


def test_hidden_camera_waits_for_frame_then_detects_loss(window):
    w,camera,clock,_=window
    w.toggle_camera()
    assert not w.camera_ready()
    w.auto_camera.setChecked.assert_not_called()
    with pytest.raises(ValueError):w.request_capture(Future())
    f=Future();camera.request.return_value=f
    w.tick();camera.request.assert_called_once()
    f.set_result((header(10.1),SimpleNamespace(isNull=lambda:False)))
    clock[0]=10.2;w.tick()
    assert w.camera_ready()
    w.auto_camera.setChecked.assert_called_once_with(True)
    clock[0]=13.2;w.tick()
    assert not w.camera_ready() and w.camera is None
    w.auto_camera.setChecked.assert_called_with(False)
    camera.close.assert_called_once()
    w.owner.ctl.dispatch.emit.assert_called_once()


@pytest.mark.parametrize('failure',['timeout','exit','invalid','cancel','spawn'])
def test_camera_failure_never_grants_permission(window,failure):
    w,camera,clock,ns=window
    if failure=='spawn':ns['CameraProcess']=MagicMock(side_effect=RuntimeError('failed'))
    w.toggle_camera()
    if failure=='exit':camera.process.poll.return_value=1;w.tick()
    elif failure=='timeout':clock[0]=13.1;w.tick()
    elif failure=='invalid':
        f=Future();f.set_result((header(10.1),SimpleNamespace(isNull=lambda:True)))
        w.preview_future=f;clock[0]=10.2;w.tick();assert not w.camera_ready()
        clock[0]=13.2;w.tick()
    elif failure=='cancel':w.toggle_camera()
    assert w.camera is None and not w.camera_ready()
    assert all(call.args==(False,) for call in w.auto_camera.setChecked.call_args_list)
    w.auto_camera.setEnabled.assert_called_with(False)
