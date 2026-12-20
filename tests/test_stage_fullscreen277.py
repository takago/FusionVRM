"""Fullscreen mode policy, without importing Qt or starting WebEngine."""
from types import SimpleNamespace
from unittest.mock import Mock

from test_stage_panels271 import compile_method
from fusionvrm.character.view_geometry import desktop_bounds


def load(name, **ns):
    return compile_method('ui/main.py', name, **ns)


def test_fullscreen_geometry_and_mode_switch_preserve_window_and_panels():
    screen = Mock(); screen.name.return_value = 'DP-2'
    screen.geometry.return_value = (-1920, 0, 1920, 1080)
    calls = []
    handle = Mock(); handle.screen.return_value = object()
    w = SimpleNamespace(desktop_stage=True, walk_mode=False, studio_user=False, stage_screen=lambda:screen,
        shape=Mock(), winId=lambda:42, windowHandle=lambda:handle,_tray_hidden=False,setWindowFlags=Mock(),
        setGeometry=lambda r:calls.append(('geometry',r)),
        showFullScreen=lambda:calls.append(('fullscreen',)),
        showNormal=lambda:calls.append(('normal',)),
        screen_rects=lambda:[(-1920,0,1920,1080),(0,0,2560,1440)],
        stage_escape=Mock(), stage_pad_timer=Mock(), sync_stage_pad_timer=Mock(), ctl=Mock(), footstep_sound=Mock(),
        activateWindow=Mock(), setFocus=Mock(), send_view=Mock(),
        schedule_view_geometry=Mock(), sync_mode_panels=Mock(), board=Mock(), text_input=Mock())
    w.text_input.isActiveWindow.return_value=True
    method=load('set_walk_mode',time=SimpleNamespace(monotonic=lambda:1.),QRect=lambda *r:r,
        desktop_bounds=desktop_bounds,Qt=SimpleNamespace(FocusReason=SimpleNamespace(OtherFocusReason=1),WindowType=SimpleNamespace(FramelessWindowHint=16,WindowStaysOnTopHint=32,Window=1,Tool=11)))
    method(w,True);method(w,True)
    assert w.walk_mode and w._stage_screen_name=='DP-2'
    handle.setScreen.assert_called_once_with(screen)
    assert calls==[('geometry',(-1920,0,1920,1080)),('fullscreen',)]
    w.activateWindow.assert_not_called()
    method(w,False);method(w,False)
    assert not w.walk_mode and w._stage_screen_name is None
    assert calls[-2:]==[('normal',),('geometry',(-1920,0,4480,1440))]
    assert [c.args for c in w.setWindowFlags.call_args_list]==[(49,),(59,)]
    assert w.shape.apply.call_count==2
    assert w.send_view.call_count==2
    assert w.schedule_view_geometry.call_count==2
    assert w.sync_mode_panels.call_count==2
    w.footstep_sound.stop.assert_called_once_with()
    assert not w.board.mock_calls


def test_fullscreen_viewport_includes_panel_area_and_desktop_does_not():
    screen=Mock();screen.geometry.return_value=(0,0,1920,1200);screen.availableGeometry.return_value=(0,0,1920,1160)
    w=SimpleNamespace(stage_screen=lambda:screen,walk_mode=False)
    area=load('stage_area')
    assert area(w)==(0,0,1920,1160)
    w.walk_mode=True
    assert area(w)==(0,0,1920,1200)


def test_fullscreen_screen_selection_stays_on_original_monitor():
    a,b=Mock(),Mock();a.name.return_value='DP-1';b.name.return_value='DP-2'
    app=SimpleNamespace(screens=lambda:[a,b],screenAt=lambda p:a,primaryScreen=lambda:a)
    select=load('stage_screen',QApplication=app)
    w=SimpleNamespace(walk_mode=True,_stage_screen_name='DP-2',avatar_anchor=object())
    assert select(w) is b
    w.walk_mode=False
    assert select(w) is a


def test_move_resize_notifications_are_coalesced_not_periodic():
    timer=Mock();w=SimpleNamespace(desktop_stage=True,quitting=False,_view_geometry_pending=False,send_view=Mock())
    sync=load('sync_view_geometry');w.sync_view_geometry=lambda:sync(w)
    schedule=load('schedule_view_geometry',QTimer=timer)
    schedule(w);schedule(w)
    timer.singleShot.assert_called_once_with(0,w.sync_view_geometry)
    w.sync_view_geometry();w.send_view.assert_called_once_with()
    assert not w._view_geometry_pending
    w.quitting=True;schedule(w);assert timer.singleShot.call_count==1


def test_layout_changes_do_not_resize_fullscreen_to_virtual_desktop():
    screen=Mock();screen.name.return_value='DP-2'
    w=SimpleNamespace(desktop_stage=True,quitting=False,screen_rects=lambda:[(0,0,1920,1200)],
        _stage_layout=None,walk_mode=True,_stage_screen_name='DP-2',send_view=Mock(),setGeometry=Mock())
    refresh=load('refresh_stage_geometry',QApplication=SimpleNamespace(screens=lambda:[screen]))
    refresh(w);refresh(w)
    w.send_view.assert_called_once_with();w.setGeometry.assert_not_called()


def test_restore_preserves_fullscreen_state():
    w=SimpleNamespace(walk_mode=True,desktop_stage=True,shape=Mock(),showFullScreen=Mock(),show=Mock(),send_view=Mock())
    restore=load('restore')
    restore(w);w.showFullScreen.assert_called_once_with();w.show.assert_not_called()
    w.walk_mode=False;restore(w);w.show.assert_called_once_with();w.shape.reset.assert_not_called()


import os
import pytest


@pytest.mark.skipif(os.getenv('FUSIONVRM_TEST_MANAGED_X11')!='1', reason='opt-in: Xvfb + EWMH WM + wmctrl')
def test_native_fullscreen_with_transient_panels():
    """Exercise WM fullscreen and transient ordering without Qt/WebEngine."""
    import ctypes as C
    import re
    import subprocess
    import time
    from fusionvrm.ui.x11_transient import set_transient_for, is_below_parent
    x=C.CDLL('libX11.so.6'); P=C.c_void_p; W=C.c_ulong; I=C.c_int; U=C.c_uint; L=C.c_long
    def f(n,a,r):
        v=getattr(x,n);v.argtypes=a;v.restype=r;return v
    open_display=f('XOpenDisplay',[C.c_char_p],P);close=f('XCloseDisplay',[P],I)
    d1,d2=open_display(None),open_display(None);assert d1 and d2
    root=f('XDefaultRootWindow',[P],W)(d1)
    create=f('XCreateSimpleWindow',[P,W,I,I,U,U,U,W,W],W)
    atom=f('XInternAtom',[P,C.c_char_p,I],W);prop=f('XChangeProperty',[P,W,W,W,I,I,P,I],I)
    mapw=f('XMapWindow',[P,W],I);sync=f('XSync',[P,I],I)
    def setp(d,w,key,typ,vals):
        a=(L*len(vals))(*vals);prop(d,w,atom(d,key.encode(),0),atom(d,typ.encode(),0),32,0,a,len(vals))
    def stacking():
        out=subprocess.check_output(['xprop','-root','_NET_CLIENT_LIST_STACKING'],text=True)
        return [int(s,16) for s in re.findall(r'0x[0-9a-fA-F]+',out)]
    def wait(pred):
        for _ in range(100):
            if pred():return True
            time.sleep(.025)
        return False
    def wm(*args):subprocess.run(['wmctrl',*args],check=True)
    def state(w):return subprocess.check_output(['xprop','-id',hex(w),'_NET_WM_STATE'],text=True)
    try:
        avatar=create(d1,root,0,0,700,500,0,0,0)
        board=create(d2,root,450,300,200,140,0,0,0)
        chat=create(d1,root,100,300,200,140,0,0,0)
        monitor=create(d1,root,150,80,280,180,0,0,0)
        for d,w,typ in ((d1,avatar,'NORMAL'),(d1,chat,'DIALOG'),(d2,board,'DIALOG'),(d1,monitor,'DIALOG')):
            setp(d,w,'_MOTIF_WM_HINTS','_MOTIF_WM_HINTS',[2,0,0,0,0])
            setp(d,w,'_NET_WM_STATE','ATOM',[atom(d,b'_NET_WM_STATE_ABOVE',0)])
            setp(d,w,'_NET_WM_WINDOW_TYPE','ATOM',[atom(d,('_NET_WM_WINDOW_TYPE_'+typ).encode(),0)])
            mapw(d,w);sync(d,0);assert wait(lambda:w in stacking())
        for w in (board,chat,monitor):assert set_transient_for(w,avatar)
        wm('-ia',hex(avatar));wm('-ir',hex(avatar),'-b','add,fullscreen')
        assert wait(lambda:'_NET_WM_STATE_FULLSCREEN' in state(avatar))
        def fullscreen_geometry():
            info=subprocess.check_output(['xwininfo','-id',hex(avatar)],text=True)
            return 'Width: 1024' in info and 'Height: 768' in info
        assert wait(fullscreen_geometry)
        def ordered():
            order=stacking();return all(order.index(w)>order.index(avatar) for w in (board,chat,monitor))
        assert wait(ordered)
        assert is_below_parent(monitor,avatar) is False
        assert is_below_parent(avatar,monitor) is True
        assert is_below_parent(0,avatar) is None
        # A sibling taking focus must not obscure the other with its parent.
        for w in (board,chat,monitor,avatar):
            wm('-ia',hex(w));time.sleep(.15);assert wait(ordered)
        wm('-ir',hex(avatar),'-b','remove,fullscreen')
        assert wait(lambda:'_NET_WM_STATE_FULLSCREEN' not in state(avatar))
        assert wait(ordered)
    finally:
        close(d2);close(d1)


def test_mode_rebind_only_once_and_restore_previously_visible_chat():
    timer=Mock();chat=Mock();chat.isVisible.return_value=False
    w=SimpleNamespace(quitting=False,_tray_hidden=False,text_input=chat,board=Mock())
    sync=load('sync_mode_panels',QTimer=timer)
    sync(w,True);timer.singleShot.assert_called_once()
    timer.singleShot.call_args.args[1]()
    chat.show.assert_called_once_with();chat.sync_overlay_parent.assert_called_once_with()
    w.board.sync_parent.assert_called_once_with(remap=True);chat.raise_.assert_not_called();chat.activateWindow.assert_not_called()
    chat.reset_mock();sync(w,False);timer.singleShot.call_args.args[1]();chat.show.assert_not_called()
