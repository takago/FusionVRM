import errno
import struct
from unittest.mock import patch
from fusionvrm.character.stage_gamepad import LinuxGamepad, EVENT, normalize_axis


def bits(*codes, size=96):
    b=bytearray(size)
    for code in codes: b[code//8] |= 1<<(code%8)
    return b


def test_event_fallback_and_state():
    p=LinuxGamepad()
    def ioctl(fd,nr,size):
        if nr==0x21:return bits(0x130,0x13b)
        if nr==0x23:return bits(0,1,2,3,4,5,16,17,size=8)
        if nr==0x18:return bits()
        return struct.pack('=6i',0 if nr in (0x42,0x45) else 128,0,255,0,0,0)
    def paths(pattern):return [] if 'js' in pattern else ['/dev/input/event7']
    with patch('fusionvrm.character.stage_gamepad.glob.glob',side_effect=paths),patch('fusionvrm.character.stage_gamepad.os.open',return_value=42),patch('fusionvrm.character.stage_gamepad.read_ioctl',side_effect=ioctl),patch('fusionvrm.character.stage_gamepad.os.close'):
        p.connect();assert p.backend=='evdev' and 'event7' in p.status
        packet=EVENT.pack(0,0,3,1,0)+EVENT.pack(0,0,1,0x130,1)
        with patch('fusionvrm.character.stage_gamepad.os.read',side_effect=[packet,BlockingIOError()]):
            pad=p.poll()
        assert pad['axes'][1]==-1 and pad['buttons'][0]
        p.close();assert p.fd is None


def test_permission_diagnostic():
    p=LinuxGamepad()
    with patch('fusionvrm.character.stage_gamepad.glob.glob',return_value=['/dev/input/js0']),patch('fusionvrm.character.stage_gamepad.os.open',side_effect=PermissionError(errno.EACCES,'denied')):
        assert p.poll() is None
        assert '権限' in p.status


def test_event_rejects_keyboard():
    p=LinuxGamepad()
    with patch('fusionvrm.character.stage_gamepad.read_ioctl',side_effect=[bits(30,31),bits(size=8)]):
        assert not p._event_init(42)


def test_calibration():
    assert normalize_axis(0,0,255)==-1
    assert normalize_axis(128,0,256)==0
    assert normalize_axis(255,0,255)==1
