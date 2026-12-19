import pytest
from fusionvrm.studio.scene import validate_scene, PRESETS, STAR


def test_arcade_preset():
    s=validate_scene(PRESETS['サイバー・アーケード'])
    assert validate_scene(s)==s
    assert len(s['base']['particles'])==4
    assert len({p['svg'] for p in s['base']['particles']})==4
    assert sum(p['count'] for p in s['base']['particles'])==76
    assert all(p['id'].startswith('arcade_') for p in s['base']['particles'])
    assert all(p['speed']>0 and p['glow'] and p['anchor']=='character' for p in s['base']['particles'])


def test_partial_timeline_and_zero():
    s=validate_scene({'base':{'particles':[{'id':'a','svg':STAR,'count':20,'size':.3}]},'timeline':[{'at':0,'set':{'particles':[{'id':'a','speed':.7}]}},{'at':10,'set':{'particles':[{'id':'a','count':40}]}},{'at':20,'set':{'particles':[{'spin':2}]}}]})
    p=s['base']['particles'][0]; assert p['speed']==.7 and p['count']==20
    q=s['timeline'][1]['set']['particles'][0]; assert q['svg']==p['svg'] and q['count']==40 and q['size']==.3 and q['spin']==2
    assert validate_scene(s)==s


def test_partial_current_base_and_clear():
    s=validate_scene({'base':{'particles':[{'id':'a','svg':STAR,'size':.4}]}})
    t=validate_scene({'base':{'particles':[{'id':'a','count':10}]}},s)
    assert t['base']['particles'][0]['size']==.4
    assert validate_scene({'base':{'particles':[]}},t)['base']['particles']==[]

@pytest.mark.parametrize('items,match',[
    ([{'id':'unknown','count':3}], 'requires SVG'),
    ([{'id':'a','svg':'<svg><script/></svg>'}], 'SVG tag not allowed'),
    ([{'id':'a','count':257}], 'Expected number'),
    ([{'id':'a'},{'id':'a'}], 'duplicate id'),
    ([{'id':'a','count':200},{'id':'b','count':200}], 'Particle count'),
    ([{'count':3}], 'cannot infer'),
])
def test_invalid_partial(items,match):
    with pytest.raises(ValueError,match=match):
        validate_scene({'base':{'particles':[{'id':'a','svg':STAR},{'id':'b','svg':STAR}]},'timeline':[{'at':0,'set':{'particles':items}}]})
