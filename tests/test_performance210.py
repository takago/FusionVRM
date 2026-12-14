import ast
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fusionvrm.character.performance import renderer_performance
from fusionvrm.character.input_shape import scaled_rects

ROOT=Path(__file__).resolve().parents[1]


def method(path, cls, name, namespace):
    tree=ast.parse((ROOT/path).read_text())
    klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls)
    fn=next(n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name==name)
    fn.decorator_list=[]
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),namespace)
    return namespace[name]


def test_performance_options_defaults_and_uncapped():
    assert renderer_performance({})==dict(idle_fps=30,active_fps=60,render_scale=1,log=False)
    assert renderer_performance({'FUSIONVRM_IDLE_FPS':'0','FUSIONVRM_ACTIVE_FPS':'0','FUSIONVRM_RENDER_SCALE':'.75','FUSIONVRM_PERF_LOG':'1'})==dict(idle_fps=0,active_fps=0,render_scale=.75,log=True)
    assert renderer_performance({'FUSIONVRM_IDLE_FPS':'nan','FUSIONVRM_ACTIVE_FPS':'500','FUSIONVRM_RENDER_SCALE':'0'})==dict(idle_fps=30,active_fps=240,render_scale=.5,log=False)


def test_mask_cache_retries_after_shape_reset_resize_and_native_failure():
    scale=Mock(side_effect=scaled_rects)
    apply=method('src/fusionvrm/ui/main.py','Window','apply_mask',{'json':json,'time':SimpleNamespace(monotonic=lambda:10),'scaled_rects':scale})
    shape=Mock();shape.apply.return_value=True
    w=SimpleNamespace(shape=shape,view_cfg={'input_shape':True},quitting=False,isVisible=lambda:True,_width_adjusting=False,_mask_resume_at=0,desktop_stage=True,walk_mode=False,shape_key=None,winId=lambda:1,devicePixelRatioF=lambda:1,width=lambda:100,height=lambda:200)
    raw=json.dumps({'width':10,'height':10,'rects':[[1,1,2,3]],'body_rects':[[1,1,2,3]]})
    apply(w,raw);apply(w,raw);assert scale.call_count==1;assert shape.apply.call_count==1
    assert w.body_mask==(10,10,[[1,1,2,3]])
    w.shape_key=None;apply(w,raw);assert shape.apply.call_count==2
    w.width=lambda:120;apply(w,raw);assert shape.apply.call_count==3
    w.winId=lambda:2;shape.apply.return_value=False;apply(w,raw);apply(w,raw);assert shape.apply.call_count==5
    shape.apply.return_value=True;apply(w,raw);apply(w,raw);assert shape.apply.call_count==6
    apply(w,'[]');assert w.body_mask is None


def test_mouth_silence_only_is_deduplicated():
    send=method('src/fusionvrm/character/character_controller.py','Controller','send',{'json':json})
    c=SimpleNamespace(autonomous=None,snapshot=lambda:{'ready':True},bridge=SimpleNamespace(command=SimpleNamespace(emit=Mock())))
    for value in [0,0,.4,.4,0,0,.2,0]:send(c,{'op':'mouth','value':value})
    assert [json.loads(a.args[0])['value'] for a in c.bridge.command.emit.call_args_list]==[0,.4,.4,0,.2,0]


def test_late_stage_mask_cannot_replace_desktop_body():
    apply=method('src/fusionvrm/ui/main.py','Window','apply_mask',{'json':json})
    w=SimpleNamespace(walk_mode=False,shape=None)
    mask=dict(width=100,height=100,body_rects=[[10,10,20,20]],walk_mode=False)
    apply(w,json.dumps(mask))
    apply(w,json.dumps(dict(mask,walk_mode=True,body_rects=[])))
    assert w.body_mask==(100,100,mask['body_rects'])


@pytest.mark.parametrize('dx,dy',[(500,300),(-500,-300)])
def test_drag_after_stage_pan_clamps_visible_body_not_projection(dx,dy):
    QPoint=pytest.importorskip('PySide6.QtCore').QPoint
    from fusionvrm.character.view_geometry import visible_anchor
    qt=SimpleNamespace(platformName=lambda:'xcb')
    def load(name):
        return method('src/fusionvrm/ui/main.py','Window',name,dict(QPoint=QPoint,QApplication=qt,visible_anchor=visible_anchor))
    w=SimpleNamespace(walk_mode=False,desktop_stage=True,avatar_anchor=QPoint(900 if dx>0 else 100,700 if dy>0 else 100),
        _projection_offset=QPoint(),body_mask=(100,80,[[40,30,20,20]]),x=lambda:0,y=lambda:0,
        width=lambda:1000,height=lambda:800,screen_rects=lambda:[(0,0,1000,800)],
        save_timer=Mock(),board=Mock(),send_view=Mock())
    w._finish_drag=lambda:load('_finish_drag')(w)
    w.move_avatar=lambda p:load('move_avatar')(w,p)
    drag=load('handle_drag')
    initial=w.avatar_anchor
    drag(w,'start',485,385)
    drag(w,'move',485+dx//2,385+dy//2)
    assert w.avatar_anchor+w._projection_offset==initial+QPoint(dx//2,dy//2)
    drag(w,'move',485+dx,385+dy)
    assert w.avatar_anchor==QPoint(999 if dx>0 else 0,400+dy)
    drag(w,'move',485,385)
    assert w.avatar_anchor+w._projection_offset==initial
    drag(w,'end',485,385)
    assert w._drag_offset is None
