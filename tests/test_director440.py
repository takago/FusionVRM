"""Director schema, safety, and independent asynchronous job contract."""
import json
import time
from unittest.mock import patch
import pytest
from asyncjob import AsyncJobManager
from fusionvrm.studio.scene import PRESETS, validate_scene, motion_at, svg_texture
from fusionvrm.studio.director import request_director, register_director, director_config

@pytest.mark.parametrize('name',list(PRESETS))
def test_preset_roundtrip(name):
    s=validate_scene(PRESETS[name]);assert validate_scene(s)==s

@pytest.mark.parametrize('svg',['<svg><script/></svg>','<svg><image href="https://example.com"/></svg>','<svg><path fill="url(#x)"/></svg>','<svg><g onclick="alert(1)"/></svg>','<!DOCTYPE svg><svg/>','<svg>'])
def test_reject_active_or_invalid_svg(svg):
    with pytest.raises(ValueError):svg_texture(svg)

def test_partial_and_timeline():
    s=validate_scene({'duration':40,'base':{'floor':{'opacity':.1},'motion':{'mode':'autonomous','prompt':'dance'}},'timeline':[{'at':20,'set':{'motion':{'mode':'off'},'floor':{'opacity':.6}}}]})
    edited=validate_scene({'base':{'floor':{'color':'#FFFFFF'}}},s)
    assert edited['base']['floor']['opacity']==.1 and edited['base']['floor']['color']=='#ffffff'
    assert edited['timeline']==s['timeline'];assert motion_at(edited,19.9)['mode']=='autonomous';assert motion_at(edited,20)['mode']=='off'
    assert motion_at({**edited,'loop':True},41)['mode']=='autonomous'
    with pytest.raises(ValueError):validate_scene({'base':{'floor':{'opacity':-1}}},s)
    with pytest.raises(ValueError):validate_scene({'timeline':[{'at':3,'set':{}},{'at':2,'set':{}}]},s)

@pytest.mark.parametrize('url',['file:///tmp/a','https://u:p@localhost/v1','https://localhost/v1?token=x'])
def test_invalid_endpoint(url):
    with pytest.raises(ValueError):director_config({'base_url':url,'model':'test'})

def test_openai_job():
    cfg={'base_url':'http://localhost:8000/v1','model':'director-test','api_key':'fake-key'}
    plan={'reply':'Created','scene':{},'parts':{'floor':'glow'},'beats':[]}
    part={'base':{'floor':{'glow':1.2}}}
    def backend(req,**kwargs):
        system=json.loads(req.data)['messages'][0]['content']
        result=plan if 'overall artistic plan' in system else part
        return json.dumps({'choices':[{'message':{'content':json.dumps(result)}}]}).encode()
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend) as call:
        s=request_director(cfg,'glowing floor',None)
        req=call.call_args.args[0];assert req.full_url.endswith('/v1/chat/completions');assert req.get_header('Authorization')=='Bearer fake-key';assert json.loads(req.data)['model']=='director-test';assert json.loads(req.data)['stream'] is True
        assert s['scene']['base']['floor']['glow']==1.2
        jobs=AsyncJobManager();register_director(jobs)
        try:
            events=[];jobs.subscribe(events.append)
            row=jobs.submit_job({'executor':'director'},private={'config':cfg,'prompt':'glowing floor','current':None,'history':[],'music':None})
            end=time.monotonic()+3
            while jobs.count() and time.monotonic()<end:time.sleep(.01)
            assert jobs.get_status(row['id'])['state']=='completed'
            assert jobs.get_result(row['id'])==s
            assert events[-1]['result']==s and 'fake-key' not in json.dumps(events)
        finally:jobs.close()

@pytest.mark.parametrize('wrap',[lambda s:s,lambda s:'<think>planning</think>\n```json\n'+s+'\n```',lambda s:'Here is the scene:\n'+s+'\nDone'])
def test_director_parse_wrapped(wrap):
    from fusionvrm.studio.director import parse_response
    content=wrap(json.dumps({'reply':'ok','scene':None}))
    assert parse_response(json.dumps({'choices':[{'message':{'content':content}}]}),None)=={'reply':'ok','scene':None}

@pytest.mark.parametrize('code',[400,401,403,404,429,502])
def test_director_http_diagnostics(code):
    from fusionvrm.studio.director import DirectorError
    with patch('fusionvrm.studio.director.stream_backend',side_effect=RuntimeError(f'AI Director HTTP {code} [secret-route]')):
        with pytest.raises(DirectorError,match=f'HTTP {code}') as e:
            request_director({'base_url':'http://localhost/v1','model':'test'},'test',None)
        assert 'secret-route' not in str(e.value)

@pytest.mark.parametrize('effort',['auto','none','low','medium','high'])
def test_director_reasoning_effort(effort):
    data=json.dumps({'choices':[{'message':{'content':'{"reply":"ok","scene":null,"parts":{},"beats":[]}'}}]}).encode()
    with patch('fusionvrm.studio.director.stream_backend',return_value=data) as call:
        request_director({'base_url':'http://localhost/v1','model':'test','reasoning_effort':effort},'test',None)
        payload=json.loads(call.call_args.args[0].data)
        assert payload.get('reasoning_effort')==(None if effort=='auto' else effort)

def test_director_validation_detail():
    from fusionvrm.studio.director import parse_response, DirectorError
    data=json.dumps({'choices':[{'message':{'content':json.dumps({'reply':'ok','scene':{'base':{'floor':{'glow':3}}}})}}]})
    with pytest.raises(DirectorError,match='Invalid section floor: Invalid field glow: Expected number in 0..2'):
        parse_response(data,None)


def test_zero_keyframe_and_duration_extension():
    scene=validate_scene({'duration':60,'base':{'floor':{'opacity':.2}},'timeline':[{'at':0,'set':{'floor':{'glow':.4}}},{'at':90,'set':{'floor':{'glow':1.2}}}]})
    assert scene['base']['floor']['glow']==.4
    assert scene['base']['floor']['opacity']==.2
    assert scene['duration']==90 and [k['at'] for k in scene['timeline']]==[90]
    assert validate_scene(scene)==scene
    with pytest.raises(ValueError,match='exceeds duration'):validate_scene({'duration':30},scene)

@pytest.mark.parametrize('at',[-1,3601,'0',True])
def test_invalid_keyframe_time(at):
    with pytest.raises(ValueError,match='Invalid timeline index 0 at'):validate_scene({'timeline':[{'at':at,'set':{}}]})

def test_director_zero_keyframe_response():
    from fusionvrm.studio.director import parse_response
    data=json.dumps({'choices':[{'message':{'content':json.dumps({'reply':'ok','scene':{'duration':60,'timeline':[{'at':0,'set':{'floor':{'glow':.3}}},{'at':60,'set':{'floor':{'glow':1.2}}}]}})}}]})
    result=parse_response(data,None)['scene']
    assert result['base']['floor']['glow']==.3 and len(result['timeline'])==1

@pytest.mark.parametrize('glyph',['星','A','ありがとう','♪','雪','A &amp; B'])
def test_unicode_text_particle(glyph):
    svg=f'<svg viewBox="0 0 100 100"><text x="50" y="50" text-anchor="middle" dominant-baseline="central" font-size="65" fill="#ffffff">{glyph}</text></svg>'
    s=validate_scene({'base':{'particles':[{'id':'letters','svg':svg,'speed':.4,'size':.4}]}})
    assert 'font-family="sans-serif"' in s['base']['particles'][0]['svg']
    assert validate_scene(s)==s

@pytest.mark.parametrize('svg',['<svg><text onclick="alert(1)">A</text></svg>','<svg><text font-family="url(http://x)">A</text></svg>','<svg><text font-size="99999">A</text></svg>','<svg><text><script/></text></svg>','<svg><g>文字</g></svg>','<svg><text>'+('A'*257)+'</text></svg>'])
def test_text_particle_security(svg):
    with pytest.raises(ValueError):svg_texture(svg)


def test_effect_anchor_defaults_and_legacy_scene():
    s=validate_scene(PRESETS['天の川']);s['base']['floor'].pop('anchor');s['base']['particles'][0].pop('anchor')
    updated=validate_scene({},s)
    assert updated['base']['floor']['anchor']=='character'
    assert updated['base']['particles'][0]['anchor']=='character'
    assert validate_scene({'base':{'floor':{'anchor':'camera'}}},updated)['base']['floor']['anchor']=='camera'
    with pytest.raises(ValueError):validate_scene({'base':{'floor':{'anchor':'invalid'}}})


def test_motion_prompt_without_mode_is_action():
    s=validate_scene({'base':{'motion':{'prompt':'dance'}},'timeline':[{'at':10,'set':{'motion':{'prompt':'walk'}}}]})
    assert motion_at(s,0)=={'mode':'autonomous','prompt':'dance'}
    assert motion_at(s,10)=={'mode':'autonomous','prompt':'walk'}
    assert validate_scene(s)==s
    assert validate_scene({'base':{'motion':{'mode':'keep','prompt':'dance'}}})['base']['motion']['mode']=='keep'
    s=validate_scene({'timeline':[{'at':10,'set':{'motion':{'prompt':'wave'}}}]})
    assert motion_at(s,10)['mode']=='autonomous'
    assert validate_scene(s)==s


def test_director_motion_diagnostics():
    from types import SimpleNamespace as S
    from fusionvrm.studio.motion_status import motion_blocker,motion_progress
    cfg={'enabled':True,'pose_stream':True,'pose_recognition':False}
    a=S(cfg=cfg,active=None,unavailable_reason=lambda:'')
    p=S(recognize=True,session_id=lambda:'sid',behavior_supported=True,latest_behavior=lambda:{'stage':'generation'})
    ctl=S(idle_return=a,direct_control=False,pose_session=p,music_playback=False,local_lipsync=False,autonomous=None)
    assert '連続動作認識' in motion_blocker(ctl,'autonomous')
    cfg['pose_recognition']=True
    assert not motion_blocker(ctl,'autonomous')
    assert motion_progress(ctl,a)=='生成中'
    ctl.music_playback=True
    assert motion_progress(ctl,a)=='生成中'
    ctl.direct_control=True
    assert 'ユーザ制御' in motion_blocker(ctl,'autonomous')
