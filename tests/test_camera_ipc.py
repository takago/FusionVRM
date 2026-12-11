import socket
import threading
import time
from types import SimpleNamespace
import pytest
from fusionvrm.vision.camera_ipc import LatestFrame,send_packet,receive_packet,MAX_FRAME
from fusionvrm.vision.v4l2 import drain_ready


def test_socket_binary_roundtrip():
    a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_STREAM)
    with a,b:
        data=b'\xff\xd8'+b'\x00\x80'*60000+b'\xff\xd9'
        t=threading.Thread(target=send_packet,args=(a,{'sequence':42},data));t.start()
        header,result=receive_packet(b);t.join(1)
        assert header=={'size':len(data),'sequence':42} and result==data
        with pytest.raises(ValueError):send_packet(a,{},b'x'*(MAX_FRAME+1))


def test_latest_frame_discards_old_data_and_requires_fresh_capture():
    latest=LatestFrame();now=time.monotonic_ns()
    for n in range(20):latest.publish(n,'stamp',now+n)
    assert latest.get()[3]==19
    requested=time.monotonic_ns()+1000
    with pytest.raises(TimeoutError):latest.get(after_ns=requested,timeout=.01)
    latest.publish('fresh','stamp',time.monotonic_ns())
    assert latest.get(after_ns=requested)[3]=='fresh'
    latest.close()
    with pytest.raises(RuntimeError):latest.get()


def test_v4l2_drains_old_and_corrupt_buffers_until_eagain():
    frames=iter([SimpleNamespace(index=i,flags=0x40 if i==2 else 0,bytesused=100) for i in range(5)])
    released=[]
    def dequeue():
        try:return next(frames)
        except StopIteration:raise BlockingIOError()
    last=drain_ready(dequeue,lambda b:released.append(b.index))
    assert last.index==4 and sorted(released)==[0,1,2,3]
    assert drain_ready(dequeue,lambda b:None) is None


def test_probe_validates_without_encoding_or_payload():
    from fusionvrm.vision.camera_worker import camera_reply
    from unittest.mock import Mock
    image=Mock();image.isNull.return_value=False;image.width.return_value=640;image.height.return_value=480
    frame=Mock();frame.toImage.return_value=image;encode=Mock()
    sample=(1,123,'stamp',frame)
    header,payload=camera_reply('PROBE',sample,'mock',encode)
    assert header==dict(ok=True,sequence=1,acquired_ns=123,stamp='stamp',width=640,height=480,backend='mock')
    assert payload==b''
    encode.assert_not_called();frame.toImage.assert_called_once()
    image.isNull.return_value=True
    with pytest.raises(ValueError,match='Invalid camera frame'):
        camera_reply('PROBE',sample,'mock',encode)
    encode.assert_not_called()


def test_capture_still_encodes_and_returns_image():
    from fusionvrm.vision.camera_worker import camera_reply
    from unittest.mock import Mock
    image=Mock();image.isNull.return_value=False;image.width.return_value=1280;image.height.return_value=720
    frame=Mock();frame.toImage.return_value=image;encode=Mock(return_value=(image,b'jpeg'))
    header,payload=camera_reply('CAPTURE',(2,456,'stamp',frame),'mock',encode)
    encode.assert_called_once_with(image,'stamp');assert payload==b'jpeg' and header['sequence']==2
