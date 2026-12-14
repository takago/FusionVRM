"""Stage input and sequence HTTP contract without GUI/GPU or remote API."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from fusionvrm.character.stage_gamepad import standard_pad, LinuxGamepad
from fusionvrm.motion.text_motion import TextMotion, normalize_segments
from fusionvrm.job_adapters.motion import validate_args
from fusionvrm.motion.user_motion import classify
from fusionvrm.core.config_store import DEFAULTS
from asyncjob import JobError
from test_text_motion import glb

SEGMENTS=[{'text':'Walk forward','duration':3},{'text':'Wave right hand','duration':2},{'text':'Bow','duration':2}]

@pytest.mark.parametrize('continuous',[True,False])
def test_sequence_http(tmp_path,continuous):
    client=TextMotion(tmp_path/'config.json',tmp_path/'motions',connection={'engine':'ardy'},api_key='test')
    client.pose_provider=lambda:{'pose':{'hipsOffset':[0,0,0]}}
    with patch('fusionvrm.motion.motion_api.read_backend',return_value=glb()) as send:
        result=client.generate(segments=SEGMENTS,continuous=continuous,save=False,preview_dir=tmp_path/'preview')
    req=send.call_args.args[0]; payload=json.loads(req.data)
    assert req.get_header('Authorization')=='Bearer test'
    expected={'model':'ardy','response_format':'vrma','steps':4,'input':'Walk forward → Wave right hand → Bow','segments':SEGMENTS,'continuous':continuous}
    # The server rejects initialPose on independent segments.
    if continuous:expected['initialPose']={'hipsOffset':[0,0,0]}
    assert payload==expected
    assert result['duration']==7 and result['continuous']==continuous
    assert Path(result['path']).is_file()
    saved=client.save_preview(result,'sequence','test')
    assert json.loads(saved.with_suffix('.json').read_text())['segments']==SEGMENTS

@pytest.mark.parametrize('invalid',[[],[{'text':'','duration':2}],[{'text':'walk','duration':True}],[{'text':'walk','duration':11}], [{'text':'walk','duration':10}]*7, [{'text':'walk','duration':2,'extra':True}]])
def test_invalid_sequence(invalid):
    with pytest.raises(ValueError):normalize_segments(invalid)
    with pytest.raises(JobError):validate_args({'segments':invalid})


def test_sequence_arguments(tmp_path):
    validate_args({'segments':SEGMENTS,'continuous':True})
    validate_args({'prompt':'wave','duration':2})
    with pytest.raises(JobError):validate_args({'segments':SEGMENTS,'duration':2})
    with pytest.raises(JobError):validate_args({'segments':SEGMENTS,'continuous':'true'})
    c=TextMotion(tmp_path/'config.json',tmp_path/'motions',connection={})
    with pytest.raises(ValueError):c.generate(segments=[SEGMENTS[0]]*13)


def test_spoken_sequence_contract():
    payload={'choices':[{'message':{'content':json.dumps({'action':'motion','segments':SEGMENTS})}}]}
    with patch('fusionvrm.motion.user_motion.request_json',return_value=payload):
        assert classify('歩いてから手を振ってお辞儀して',DEFAULTS['llm'])==('motion',SEGMENTS,None)


def test_linux_gamepad_mapping():
    pad=standard_pad({0:.4,1:-1,3:.25,4:-.5,2:-1,5:.8,16:-1,17:1},{0x130:True,0x133:True,0x13b:True})
    assert pad['axes']==[.4,-1,.25,-.5]
    assert [i for i,p in enumerate(pad['buttons']) if p]==[0,2,7,9,13,14]
    assert not any(standard_pad({}, {})['buttons'])


def test_gamepad_absence_no_root_required():
    pad=LinuxGamepad()
    with patch('fusionvrm.character.stage_gamepad.glob.glob',return_value=[]):
        assert pad.poll() is None
    pad.close()
