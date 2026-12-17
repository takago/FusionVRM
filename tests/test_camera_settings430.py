from types import SimpleNamespace
from unittest.mock import Mock
import subprocess
import time
import pytest
from fusionvrm.vision import camera_settings as c
from fusionvrm.vision.ffmpeg_camera import JpegStream,command
from fusionvrm.vision.camera_health import CameraHealth

FORMATS="""ioctl: VIDIOC_ENUM_FMT
 Type: Video Capture
 [0]: 'MJPG' (Motion-JPEG, compressed)
   Size: Discrete 3840x2160
     Interval: Discrete 0.033s (30.000 fps)
     Interval: Discrete 0.067s (15.000 fps)
   Size: Discrete 1280x720
     Interval: Discrete 0.017s (60.000 fps)
     Interval: Discrete 0.033s (30.000 fps)
 [1]: 'YUYV' (YUYV 4:2:2)
   Size: Discrete 1280x720
     Interval: Discrete 0.100s (10.000 fps)
   Size: Stepwise 320x240 - 1920x1080 with step 2/2
     Interval: Discrete 0.033s (30.000 fps)
"""
CONTROLS=""" brightness 0x00980900 (int) : min=-64 max=64 step=2 default=0 value=-4
 exposure_auto 0x009a0901 (menu) : min=0 max=3 default=3 value=3
     1: Manual Mode
     3: Aperture Priority Mode
 exposure_absolute 0x009a0902 (int) : min=3 max=2047 step=1 default=250 value=250 flags=inactive
 focus_automatic_continuous 0x009a090c (bool) : default=1 value=0
 read_only 0x009a090d (int) : min=0 max=100 step=1 default=0 value=0 flags=read-only
 do_something 0x009a090e (button) : flags=write-only, execute-on-write
"""

def test_discrete_mode_combinations_and_auto_choice():
    modes=c.parse_formats(FORMATS)
    assert len(modes)==5
    assert c.auto_mode(modes)==dict(format='MJPG',width=1280,height=720,fps=30.)
    assert [m['fps'] for m in modes if m['format']=='YUYV']==[10.]
    assert not any(m['width']==1920 for m in modes)


def test_control_parser():
    by_name={x['name']:x for x in c.parse_controls(CONTROLS)}
    assert len(by_name)==4
    assert by_name['brightness']['step']==2 and by_name['brightness']['value']==-4
    assert by_name['exposure_auto']['items']=={1:'Manual Mode',3:'Aperture Priority Mode'}
    assert by_name['exposure_absolute']['inactive']
    assert by_name['focus_automatic_continuous']['kind']=='bool'


def test_profile_safe_defaults_and_bounds():
    assert c.normalize({'backend':'bad','mode':{'format':'MJPG','width':-1,'height':720,'fps':30}})==dict(backend='auto',mode=None,controls={})
    assert c.normalize({'controls':{'brightness':5,'--bad':2,'flag':True}})['controls']=={'brightness':5}
    assert c.device_path('/dev/video4'.encode().hex())=='/dev/video4'
    assert c.device_path('/etc/passwd'.encode().hex()) is None


def test_apply_controls_auto_before_manual_and_continue(monkeypatch):
    calls=[]
    def ctl(path,*args):
        calls.append(args[-1])
        if args[-1]=='exposure_absolute=100':raise RuntimeError('inactive')
    monkeypatch.setattr(c,'ctl',ctl)
    errors=c.apply_controls('/dev/video4',{'exposure_absolute':100,'exposure_auto':1,'brightness':5})
    assert calls==['exposure_auto=1','brightness=5','exposure_absolute=100']
    assert errors==['exposure_absolute: inactive']


def test_backend_order_and_explicit_mode():
    mode=c.auto_mode(c.parse_formats(FORMATS))
    assert c.backend_order('auto','/dev/video4',mode)==['v4l2','ffmpeg','qt']
    assert c.backend_order('auto','/dev/video4',dict(mode,format='NV12'))==['ffmpeg','qt']
    assert c.backend_order('ffmpeg','/dev/video4',None)==['ffmpeg']
    assert c.backend_order('auto',None,None)==['qt']
    args=command('/dev/video4',mode)
    assert args[args.index('-input_format')+1]=='mjpeg'
    assert args[args.index('-video_size')+1]=='1280x720'
    assert args[args.index('-framerate')+1]=='30.0'
    assert '-input_format' not in command('/dev/video4',None)
    assert '-video_size' not in command('/dev/video4',None)


def test_jpeg_stream_latest_complete_split_and_noise():
    stream=JpegStream()
    a=b'\xff\xd8one\xff\xd9';b=b'\xff\xd8two\xff\xd9'
    assert stream.feed(b'junk'+a[:1]) is None
    assert stream.feed(a[1:]+b[:4])==a
    assert stream.feed(b[4:]+a+b)==b
    assert stream.feed(b'noise') is None


def test_health_startup_and_capture_loss_are_separate():
    health=CameraHealth(10,startup_timeout=20)
    assert not health.expired(15) and not health.ready(15)
    assert health.accept({'sequence':1,'acquired_ns':15_000_000_000},True,15.1)
    assert health.ready(15.1) and health.expired(18.1)
    assert health.accept({'sequence':2,'acquired_ns':19_000_000_000},True,19.1)
    assert health.ready(19.1)


def test_discovery_invokes_v4l2_without_shell(monkeypatch):
    run=Mock(side_effect=[SimpleNamespace(returncode=0,stdout=FORMATS,stderr=''),SimpleNamespace(returncode=0,stdout=CONTROLS,stderr='')])
    monkeypatch.setattr(c.shutil,'which',lambda _: '/usr/bin/v4l2-ctl');monkeypatch.setattr(c.subprocess,'run',run)
    modes,controls=c.discover('/dev/video4'.encode().hex())
    assert len(modes)==5 and len(controls)==4
    assert run.call_args_list[0].args[0]==['v4l2-ctl','-d','/dev/video4','--list-formats-ext']
    assert run.call_args_list[1].args[0][-1]=='--list-ctrls-menus'


def test_device_profile_uses_stable_link_and_persists(tmp_path,monkeypatch):
    monkeypatch.setattr(c,'CONFIG_DIR',tmp_path)
    monkeypatch.setattr(c,'profile_key',lambda _: '/dev/v4l/by-id/test-video-index0')
    profile=dict(backend='ffmpeg',mode=c.auto_mode(c.parse_formats(FORMATS)),controls={'brightness':3})
    c.save_profile('old',profile)
    assert c.load_profile('new')==profile
    assert (tmp_path/'cameras.json').stat().st_mode&0o777==0o600
