import base64
import json
from fusionvrm.character.capture_storage import import_motion, save_photo_pair
from fusionvrm.character.stage_gamepad import standard_pad
from test_text_motion import glb
import pytest


def test_motion_import(tmp_path):
    source = tmp_path/'external'/'dance.vrma'
    source.parent.mkdir()
    source.write_bytes(glb())
    root = tmp_path/'generated'
    saved = import_motion(root, source)
    assert saved == root/'motions'/'dance.vrma'
    assert saved.read_bytes() == source.read_bytes()
    assert import_motion(root, source) == saved
    saved.write_bytes(b'other')
    new = import_motion(root, source)
    assert new.name == 'dance-1.vrma' and new.read_bytes() == source.read_bytes()
    assert saved.read_bytes() == b'other'
    source.write_bytes(b'invalid')
    with pytest.raises(ValueError):import_motion(root, source)


def test_photo_pair(tmp_path):
    def url(data):return 'data:image/png;base64,'+base64.b64encode(data).decode()
    a,b=b'\x89PNG\r\n\x1a\nbackground',b'\x89PNG\r\n\x1a\ntransparent'
    value=json.dumps({'background':url(a),'transparent':url(b)})
    first,second=save_photo_pair(tmp_path,value)
    assert first.parent==second.parent==tmp_path/'photos'
    assert first.name.removesuffix('-background.png')==second.name.removesuffix('-transparent.png')
    assert first.read_bytes()==a and second.read_bytes()==b
    assert set(save_photo_pair(tmp_path,value)).isdisjoint({first,second})
    with pytest.raises(ValueError):save_photo_pair(tmp_path,json.dumps({'background':url(a),'transparent':url(b'bad')}))
    assert len(list(first.parent.iterdir()))==4


def test_native_analog_triggers():
    assert standard_pad({2:-1,5:1},{})['triggers']==[0.,1.]
    assert standard_pad({2:0,5:-.5},{})['triggers']==[.5,.25]
    assert standard_pad({}, {})['triggers']==[0.,0.]
