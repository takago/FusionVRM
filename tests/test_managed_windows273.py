"""Managed transient panels; no production stacking timer or native focus hack."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import os
import pytest

SRC=Path(__file__).resolve().parents[1]/'src/fusionvrm'

def method(path,name,**ns):
    n=next(n for n in ast.walk(ast.parse((SRC/path).read_text())) if isinstance(n,ast.FunctionDef) and n.name==name)
    n.decorator_list=[]
    exec(compile(ast.Module(body=[n],type_ignores=[]),str(path),'exec'),ns)
    return ns[name]


def test_no_polling_or_direct_stacking():
    child=(SRC/'board/browser_process.py').read_text()
    shape=(SRC/'character/input_shape.py').read_text()
    for term in ('stack_timer','keep_board_above_overlay','ensure_above','--bypass-wm'):
        assert term not in child
    for term in ('xcb_configure_window','xcb_set_input_focus','ensure_above','xcb_query_tree'):
        assert term not in shape
    assert "kw['overlay_window']=int(self.owner.winId())" in (SRC/'board/browser_proxy.py').read_text()
    assert 'b.set_overlay_parent(self.overlay_window)' in child
    assert child.index('b.set_overlay_parent(self.overlay_window)')<child.index("elif op=='show': b.show_board(")


def test_board_parent_updates_only_on_change_and_visible():
    app=SimpleNamespace(platformName=lambda:'xcb')
    set_parent=method('board/board.py','set_overlay_parent',QApplication=app)
    b=SimpleNamespace(_overlay_parent_id=0,isVisible=Mock(return_value=False),schedule_parent_sync=Mock())
    set_parent(b,11);assert b._overlay_parent_id==11
    b.schedule_parent_sync.assert_not_called()
    b.isVisible.return_value=True
    set_parent(b,11);b.schedule_parent_sync.assert_not_called()
    set_parent(b,12);b.schedule_parent_sync.assert_called_once_with()
    assert b._overlay_parent_id==12


def test_both_panels_publish_real_parent_xid():
    app=SimpleNamespace(platformName=lambda:'xcb');publish=Mock()
    board=method('board/board.py','sync_overlay_parent',QApplication=app,publish_parent=publish)
    chat=method('ui/text_input.py','sync_overlay_parent',QApplication=app,publish_parent=publish)
    b=SimpleNamespace(_overlay_parent_id=10,winId=lambda:20,isVisible=lambda:True,_parent_events=object())
    c=SimpleNamespace(window=SimpleNamespace(winId=lambda:10),winId=lambda:30,isVisible=lambda:True)
    board(b);chat(c)
    assert [call.args for call in publish.call_args_list]==[(20,10,'Board'),(30,10,'Chat')]
    c.isVisible=lambda:False;chat(c);assert publish.call_count==2
    app.platformName=lambda:'wayland';board(b);assert publish.call_count==2


def test_visible_board_content_update_does_not_raise_again():
    show=method('board/board.py','show_board')
    b=SimpleNamespace(desired_visible=False,suppressed=False,_positioned=True,active=False,isVisible=Mock(return_value=True),show=Mock(),schedule_parent_sync=Mock(),page=lambda:Mock(),raise_=Mock(),activateWindow=Mock(),source_kind='html',owner=SimpleNamespace(board_layout=Mock()))
    show(b);b.raise_.assert_not_called();b.schedule_parent_sync.assert_not_called();assert b.active and b.desired_visible
    b.isVisible.return_value=False;show(b);b.raise_.assert_called_once_with();b.schedule_parent_sync.assert_called_once_with()
    b.activateWindow.assert_not_called()
    b.isVisible.return_value=True;show(b,activate=True);assert b.raise_.call_count==2
    b.activateWindow.assert_called_once_with()
    b.suppressed=True;show(b,activate=True);assert b.raise_.call_count==2
    assert b.activateWindow.call_count==1


def test_tray_restore_maps_parent_before_unsuppressing_board():
    toggle=method('ui/main.py','toggle_tray_visibility')
    calls=[];b=SimpleNamespace(set_suppressed=lambda on:calls.append(('board',on)))
    w=SimpleNamespace(_tray_hidden=False,board=b,hide=lambda:calls.append(('hide',)),restore=lambda:calls.append(('restore',)),refresh_feedback=Mock())
    toggle(w);toggle(w)
    assert calls==[('board',True),('hide',),('restore',),('board',False)]


@pytest.mark.skipif(os.getenv('FUSIONVRM_TEST_MANAGED_X11')!='1',reason='opt-in: run under Xvfb with Openbox or another EWMH WM')
def test_native_managed_transient_and_input_shape():
    """Exercise X11/WM semantics, using independent client connections (no Qt)."""
    import ctypes as C
    import time
    import subprocess
    from fusionvrm.character.input_shape import InputShape
    from fusionvrm.ui.x11_transient import set_transient_for, ensure_transient_for
    x=C.CDLL('libX11.so.6');P=C.c_void_p;W=C.c_ulong;I=C.c_int;U=C.c_uint;L=C.c_long
    def f(n,a,r):
        v=getattr(x,n);v.argtypes=a;v.restype=r;return v
    open_display=f('XOpenDisplay',[C.c_char_p],P);close=f('XCloseDisplay',[P],I)
    d1,d2=open_display(None),open_display(None);assert d1 and d2
    root=f('XDefaultRootWindow',[P],W)(d1)
    create=f('XCreateSimpleWindow',[P,W,I,I,U,U,U,W,W],W)
    atom=f('XInternAtom',[P,C.c_char_p,I],W);prop=f('XChangeProperty',[P,W,W,W,I,I,P,I],I)
    mapw=f('XMapWindow',[P,W],I);unmap=f('XUnmapWindow',[P,W],I);sync=f('XSync',[P,I],I)
    transient=f('XSetTransientForHint',[P,W,W],I);raise_w=f('XRaiseWindow',[P,W],I)
    warp=f('XWarpPointer',[P,W,W,I,I,U,U,I,I],I)
    query=f('XQueryPointer',[P,W,C.POINTER(W),C.POINTER(W),C.POINTER(I),C.POINTER(I),C.POINTER(I),C.POINTER(I),C.POINTER(U)],I)
    def setp(d,w,key,typ,vals):
        a=(L*len(vals))(*vals);prop(d,w,atom(d,key.encode(),0),atom(d,typ.encode(),0),32,0,a,len(vals))
    def setup(d,w,above=False):
        setp(d,w,'_MOTIF_WM_HINTS','_MOTIF_WM_HINTS',[2,0,0,0,0])
        if above:
            setp(d,w,'_NET_WM_STATE','ATOM',[atom(d,b'_NET_WM_STATE_ABOVE',0)])
            setp(d,w,'_NET_WM_WINDOW_TYPE','ATOM',[atom(d,b'_NET_WM_WINDOW_TYPE_UTILITY',0)])
    def stacking():
        import re
        out=subprocess.check_output(['xprop','-root','_NET_CLIENT_LIST_STACKING'],text=True)
        return [int(s,16) for s in re.findall(r'0x[0-9a-fA-F]+',out)]
    def wait_for(pred):
        for _ in range(100):
            if pred():return True
            time.sleep(.025)
        return False
    def pointer_child(w):
        a,b=W(),W();i,j,k,l=I(),I(),I(),I();m=U();query(d1,w,C.byref(a),C.byref(b),C.byref(i),C.byref(j),C.byref(k),C.byref(l),C.byref(m));return b.value
    def pointer_hits(w,pos):
        warp(d1,0,root,0,0,0,0,*pos);sync(d1,0)
        c=pointer_child(root)
        for _ in range(10):
            if c==w:return True
            if not c:return False
            c=pointer_child(c)
        return False
    shape=None
    try:
        behind=create(d1,root,0,0,700,500,0,0,0);avatar=create(d1,root,0,0,700,500,0,0,0)
        board=create(d2,root,450,300,200,140,0,0,0)
        chat=create(d1,root,100,300,200,140,0,0,0)
        setup(d1,behind);setup(d1,avatar,True);setup(d2,board,True);setup(d1,chat,True)
        # Reproduce Qt's separate hidden client leaders and wrong transient hints.
        leader1=create(d1,root,0,0,1,1,0,0,0);leader2=create(d2,root,0,0,1,1,0,0,0)
        for d,w,leader in ((d1,avatar,leader1),(d1,chat,leader1),(d2,board,leader2)):
            setp(d,w,'WM_CLIENT_LEADER','WINDOW',[leader])
            transient(d,w,leader)
        for d,w in ((d1,chat),(d2,board)):
            setp(d,w,'_NET_WM_WINDOW_TYPE','ATOM',[atom(d,b'_NET_WM_WINDOW_TYPE_DIALOG',0)])
        for d,w in ((d1,behind),(d1,avatar),(d2,board),(d1,chat)):
            mapw(d,w);sync(d,0);assert wait_for(lambda:w in stacking())
        # Update already mapped clients: exercise the actual production helper.
        for w in (board,chat):
            assert set_transient_for(w,avatar)
            hint=subprocess.check_output(['xprop','-id',hex(w),'WM_TRANSIENT_FOR'],text=True)
            assert 'WM_TRANSIENT_FOR(WINDOW)' in hint and hex(avatar) in hint
        # Simulate a toolkit replacing a previously correct parent and
        # ensure the idempotent helper repairs it exactly once.
        transient(d2,board,leader2);sync(d2,0)
        assert ensure_transient_for(board,avatar) is True
        assert ensure_transient_for(board,avatar) is False
        assert not set_transient_for(avatar,avatar)
        assert not set_transient_for(0,avatar)
        raise_w(d1,avatar);sync(d1,0);time.sleep(.3)
        assert wait_for(lambda:all(stacking().index(w)>stacking().index(avatar) for w in (board,chat)))
        # Switch to an ordinary independent Board, as the Qt flags do.
        unmap(d2,board);sync(d2,0);assert wait_for(lambda:board not in stacking())
        assert ensure_transient_for(board,0) is True
        assert ensure_transient_for(board,0) is False
        setp(d2,board,'_NET_WM_STATE','ATOM',[])
        setp(d2,board,'_NET_WM_WINDOW_TYPE','ATOM',[atom(d2,b'_NET_WM_WINDOW_TYPE_NORMAL',0)])
        mapw(d2,board);sync(d2,0);assert wait_for(lambda:board in stacking())
        assert wait_for(lambda:stacking().index(board)<stacking().index(avatar))
        # Restore the original transient Board and check the opposite ordering.
        unmap(d2,board);sync(d2,0);assert wait_for(lambda:board not in stacking())
        setp(d2,board,'_NET_WM_STATE','ATOM',[atom(d2,b'_NET_WM_STATE_ABOVE',0)])
        setp(d2,board,'_NET_WM_WINDOW_TYPE','ATOM',[atom(d2,b'_NET_WM_WINDOW_TYPE_DIALOG',0)])
        assert ensure_transient_for(board,avatar) is True
        mapw(d2,board);sync(d2,0);assert wait_for(lambda:board in stacking())
        assert wait_for(lambda:stacking().index(board)>stacking().index(avatar))
        # Isolate input-shape testing: WM placement of the Board is independent.
        unmap(d2,board);unmap(d1,chat);sync(d2,0);sync(d1,0);assert wait_for(lambda:board not in stacking() and chat not in stacking())
        shape=InputShape();assert shape.apply(avatar,[(100,100,20,20)])
        assert wait_for(lambda:pointer_hits(behind,(200,200)))
        assert wait_for(lambda:pointer_hits(avatar,(110,110)))
    finally:
        if shape:shape.close()
        close(d2);close(d1)
