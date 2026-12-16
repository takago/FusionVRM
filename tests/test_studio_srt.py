import io
import shutil
import socket
import subprocess
import threading
import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
from fusionvrm.motion.srt_sender import SRTSender, command, srt_url, pick_encoder
from fusionvrm.motion.direct_control import capture, Cancelled


def test_srt_url_and_command():
    url=srt_url('srt://[::1]:9001?mode=listener&streamid=test',120)
    opts=parse_qs(urlsplit(url).query)
    assert opts['mode']==['caller'] and opts['latency']==['120000']
    assert opts['streamid']==['test']
    args=command('ffmpeg',url,'cpu',(1280,720),30)
    assert args[args.index('-i')+1]=='pipe:0'
    assert args[args.index('-c:v')+1]=='libx264'
    assert args[-3:]==['-f','mpegts',url]
    for bad in ('http://host:9001','srt://host','srt://host:99999','srt://u:p@host:9001','srt://host:9001/foo'):
        with pytest.raises(ValueError):srt_url(bad,120)


def test_auto_encoder_falls_back(monkeypatch):
    run=Mock(side_effect=[Mock(returncode=1),Mock(returncode=0)])
    monkeypatch.setattr('fusionvrm.motion.srt_sender.subprocess.run',run)
    assert pick_encoder('ffmpeg','auto',(640,480),30)=='cpu'
    assert 'h264_nvenc' in run.call_args_list[0].args[0]
    assert 'libx264' in run.call_args_list[1].args[0]


def test_srt_capture_uses_named_source_and_no_jpeg_socket():
    api=Mock(); ident='a'*32
    api.json.side_effect=[{'ready':True,'sources':['camera']},None,{'id':ident},
        {'state':'running','rotations':{'hips':[0,0,0,1]},'frames':1,'fps':20},
        {'state':'running','rotations':{'hips':[0,0,0,1]},'frames':1,'fps':20},
        {'state':'finished','frames':1},{'state':'finished'},{'recorded':True}]
    api.request.return_value=b'vrma'
    sender=Mock(sent_fps=29.9);sender.done=threading.Event();pose=Mock();status=Mock()
    assert capture(api,'camera',30,None,threading.Event(),lambda:None,pose,status,sender=sender)==b'vrma'
    sender.start.assert_called_once();sender.close.assert_called_once();pose.assert_called_once()
    api.camera_socket.assert_not_called()
    assert api.json.call_args_list[2].kwargs['body']['source']=='camera'
    api.json.assert_any_call('/captures/'+ident+'/stop',method='POST',timeout=10)
    assert '29.9 FPS' in status.call_args.args[0]


def test_srt_failure_stops_owned_capture():
    api=Mock();ident='b'*32
    api.json.side_effect=[{'ready':True},None,{'id':ident},{}]
    sender=Mock();sender.raise_if_failed.side_effect=RuntimeError('sender failed')
    with pytest.raises(RuntimeError,match='sender failed'):
        capture(api,'camera',30,None,threading.Event(),lambda:None,Mock(),Mock(),sender=sender)
    sender.close.assert_called_once()
    api.json.assert_any_call('/captures/'+ident+'/stop',method='POST',timeout=10)


def test_srt_invalid_source_does_not_start():
    api=Mock();api.json.return_value={'ready':True,'sources':['other']};sender=Mock()
    with pytest.raises(ValueError,match='SRTソース'):
        capture(api,'camera',30,None,threading.Event(),lambda:None,Mock(),Mock(),sender=sender)
    sender.start.assert_not_called();assert api.json.call_count==1


def require_ffmpeg():
    exe=shutil.which('ffmpeg')
    if not exe:pytest.skip('FFmpeg unavailable')
    protocols=subprocess.check_output([exe,'-hide_banner','-protocols'],stderr=subprocess.DEVNULL).decode()
    encoders=subprocess.check_output([exe,'-hide_banner','-encoders'],stderr=subprocess.DEVNULL).decode()
    if '  srt\n' not in protocols or 'libx264' not in encoders:pytest.skip('SRT/libx264 unavailable')
    return exe


def port():
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1',0));return sock.getsockname()[1]


@pytest.mark.parametrize('kind',['camera','file'])
def test_real_srt_loopback(kind,tmp_path):
    exe=require_ffmpeg()
    from PIL import Image
    out=tmp_path/'received.yuv';pnum=port()
    listener=subprocess.Popen([exe,'-nostdin','-v','error','-y','-probesize','32768',
        '-analyzeduration','1000000','-i',f'srt://127.0.0.1:{pnum}?mode=listener&latency=120000',
        '-an','-vf','scale=64:48','-pix_fmt','yuv420p','-threads','1','-f','rawvideo',str(out)],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    closed=threading.Event();sender=None
    try:
        if kind=='camera':
            buff=io.BytesIO();Image.new('RGB',(640,480),'red').save(buff,'JPEG');jpeg=buff.getvalue()
            def frames(check):
                try:
                    while True:check();yield jpeg
                finally:closed.set()
            inputs={'frames_factory':frames}
        else:
            video=tmp_path/'input.mp4'
            subprocess.run([exe,'-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=640x480:rate=15',
                '-t','3','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(video)],check=True,timeout=15)
            inputs={'path':video}
        sender=SRTSender(url=f'srt://127.0.0.1:{pnum}',latency_ms=120,encoder='cpu',resolution=(640,480),fps=15,**inputs)
        sender.prepare();sender.start()
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            sender.raise_if_failed()
            if out.exists() and out.stat().st_size>=64*48*3//2*10:break
            if sender.done.is_set() and kind=='file':time.sleep(.2)
            else:time.sleep(.1)
        assert out.exists() and out.stat().st_size>=64*48*3//2*10
        assert sender.sent_frames>0
        if kind=='file':assert sender.done.wait(6);sender.raise_if_failed()
    finally:
        if sender:sender.close()
        if listener.poll() is None:
            listener.terminate()
            try:listener.wait(timeout=3)
            except subprocess.TimeoutExpired:listener.kill();listener.wait()
    assert sender.done.is_set()
    if kind=='camera':assert closed.is_set()
