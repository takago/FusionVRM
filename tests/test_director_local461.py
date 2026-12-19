"""Regression for flat specialist output and strict scene boundaries."""
import pytest
from unittest.mock import patch
from fusionvrm.studio.director_plan import validate_part, part_system
from fusionvrm.studio.director import request_director
from fusionvrm.studio.scene import validate_scene
from test_director_split460 import CFG, plan, simulated, SVG

@pytest.mark.parametrize('part,value', [('background',{'top':'#112233'}),('floor',{'glow':.5}),('lighting',{'key_intensity':2}),('camera',{'yaw':30}),('motion',{'prompt':'dance'}),('particles',[{'id':'star','svg':SVG}])])
def test_flat_and_wrapped_equivalent(part,value):
    beats=[{'at':30,'goal':'change'}]
    flat={'base':value,'timeline':[{'at':30,'set':value}]}
    wrapped={'base':{part:value},'timeline':[{'at':30,'set':{part:value}}]}
    assert validate_part(flat,part,{},60,beats)==validate_part(wrapped,part,{},60,beats)==wrapped

@pytest.mark.parametrize('value',[{'base':{'lighting':{'key_intensity':2},'camera':{'yaw':10}}},{'base':{'key_intensity':2,'yaw':10}},{'timeline':[{'at':30,'set':{'lighting':{'key_intensity':2},'motion':{'prompt':'walk'}}}]},{'base':{'key_intensity':99}},{'timeline':[{'at':17,'set':{'key_intensity':2}}]}])
def test_invalid_still_rejected(value):
    with pytest.raises(ValueError):validate_part(value,'lighting',{},60,[{'at':30,'goal':'change'}])

def test_particles_noop_and_explicit_clear():
    previous={'base':{'particles':[{'id':'star','svg':SVG}]}}
    assert validate_part({'base':{}},'particles',previous,60,[])=={'base':{}}
    assert validate_part({'base':[]},'particles',previous,60,[])=={'base':{'particles':[]}}

def test_takoyaki_dance_mock_pipeline():
    old=validate_scene({'duration':60,'base':{'lighting':{'ambient_intensity':1}}})
    music={'library':[{'id':'takoyaki','title':'たこ焼きの歌'}]}
    p=plan({'lighting':'light','motion':'dance'},[30],scene={'music':'takoyaki'})
    backend,counts,contexts=simulated({'plan':[p],'light':[{'base':{'key_color':'#ffaa66'},'timeline':[{'at':30,'set':{'key_intensity':3}}]}],'dance':[{'base':{'mode':'autonomous','prompt':'Dance cheerfully to the takoyaki song'}}]})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        s=request_director(CFG,'たこ焼きの歌で踊って．演出はシンプルでいいよ．',old,music=music)['scene']
    assert counts=={'plan':1,'light':1,'dance':1}
    assert s['music']=='takoyaki' and s['clock']=='music'
    assert s['base']['lighting']['ambient_intensity']==1
    assert s['base']['motion']['mode']=='autonomous'
    assert s['timeline'][0]['set']=={'lighting':{'key_intensity':3}}
    ctx=next(c for n,c in contexts if n=='light')
    assert ctx['previous_track']['base']['ambient_intensity']==1 and ctx['allowed_keyframe_times']==[30]

def test_retry_feedback_fields():
    backend,counts,contexts=simulated({'plan':[plan({'lighting':'light'})],'light':[{'base':{'brightness':2}},{'base':{'key_intensity':2}}]})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        request_director(CFG,'lighting',None)
    assert counts['light']==2
    feedback=contexts[-1][1]['validation_feedback']
    assert 'key_intensity' in feedback and 'ambient_intensity' in feedback

def test_example_uses_actual_shared_time():
    assert '"at": 17' in part_system('lighting',[17])
    assert '"at": 30' not in part_system('lighting',[])
