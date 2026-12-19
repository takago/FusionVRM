import threading
import time
import pytest
from fusionvrm.studio.scene import validate_scene
from fusionvrm.studio.cues import CueCursor
from fusionvrm.studio.cue_audio import CueAudio


def example(loop=False):
    return validate_scene({'duration':10,'loop':loop,'cues':[{'at':0,'message':{'text':'ドキドキ'}},{'at':2,'speech':'きゃー！','expression':{'name':'surprised'}},{'at':9,'message':{'text':'キラキラ'}}]})


def test_cues_roundtrip_partial_and_clear():
    scene=example();assert validate_scene(scene)==scene
    assert scene['cues'][0]['message']=={'text':'ドキドキ','duration':3.,'style':'comic'}
    assert validate_scene({'base':{'floor':{'glow':1.}}},scene)['cues']==scene['cues']
    assert validate_scene({'cues':[]},scene)['cues']==[]
    assert 'cues' not in validate_scene({})


@pytest.mark.parametrize('cue',[{'at':-1,'speech':'hi'},{'at':11,'speech':'hi'},{'at':1,'speech':''},{'at':1,'message':{'text':'x'*41}},{'at':1,'expression':{'name':'custom'}},{'at':1,'expression':{'name':'happy','intensity':2}},{'at':1,'speech':'hi','url':'https://example.org'}])
def test_invalid_cue(cue):
    with pytest.raises(ValueError,match='Invalid cue index'):validate_scene({'duration':10,'cues':[cue]})


def test_cursor_once_seek_loop():
    scene=example(True);cursor=CueCursor()
    assert cursor.advance(scene,0)==scene['cues'][:1]
    assert cursor.advance(scene,0)==[]
    assert cursor.advance(scene,1)==[]
    assert cursor.advance(scene,2.1)==scene['cues'][1:2]
    assert cursor.advance(scene,8.9)==[]
    assert cursor.advance(scene,10.1)==[scene['cues'][2],scene['cues'][0]]
    assert cursor.advance(scene,1)==[]
    assert cursor.advance(scene,2)==scene['cues'][1:2]


def test_audio_on_demand_reuse_interrupt():
    generated=[];started=threading.Event();finished=threading.Event()
    def synth(base,key,model,voice,text):generated.append(text);return b'pcm'
    def play(raw,speaker,gain,stop):
        assert raw==b'pcm';started.set();stop.wait(2);finished.set()
    audio=CueAudio({'base_url':'http://localhost/v1','api_key':'','model':'tts','voice':'v'},['きゃー','きゃー'],synth=synth,play=play)
    assert generated==[];assert not audio.playing
    for _ in range(2):
        started.clear();finished.clear()
        assert audio.trigger('きゃー');assert started.wait(2)
        assert not audio.trigger('きゃー');audio.interrupt();assert finished.wait(2)
        deadline=time.monotonic()+2
        while audio.playing and time.monotonic()<deadline:time.sleep(.01)
        assert not audio.playing
    assert generated==['きゃー']
    audio.close();assert not audio.trigger('きゃー')


def test_audio_cancel_while_generating():
    started=threading.Event();release=threading.Event();played=[]
    def synth(*args):started.set();release.wait(2);return b'pcm'
    audio=CueAudio({'base_url':'http://localhost/v1','api_key':'','model':'tts','voice':'v'},['きゃー'],synth=synth,play=lambda *args:played.append(args))
    assert audio.trigger('きゃー');assert started.wait(2);assert audio.generating
    audio.close();release.set()
    deadline=time.monotonic()+2
    while audio.playing and time.monotonic()<deadline:time.sleep(.01)
    assert not audio.playing;assert not played;assert not audio.cache


def test_audio_generation_failure():
    def synth(*args):raise ValueError('test failure')
    audio=CueAudio({'base_url':'http://localhost/v1','api_key':'','model':'tts','voice':'v'},['hi'],synth=synth)
    assert audio.trigger('hi')
    deadline=time.monotonic()+2
    while audio.playing and time.monotonic()<deadline:time.sleep(.01)
    assert audio.errors=={'hi'};assert not audio.generating
    audio.close()


def test_scene_accepts_48_distinct_speech_cues():
    cues=[{'at':i,'speech':f'セリフ{i}'} for i in range(48)]
    scene=validate_scene({'duration':90,'cues':cues})
    assert scene['cues']==cues
    assert validate_scene(scene)==scene
    with pytest.raises(ValueError,match='maximum 48'):
        validate_scene({'duration':90,'cues':cues+[{'at':48,'speech':'追加'}]})


def test_audio_all_phrases_and_bounded_cache():
    phrases=[f'セリフ{i}' for i in range(48)]
    generated=[];played=[]
    def synth(*args):
        generated.append(args[-1]);return args[-1].encode()
    audio=CueAudio({'base_url':'http://localhost/v1','api_key':'','model':'tts','voice':'v'},phrases,synth=synth,play=lambda raw,*args:played.append(raw.decode()))
    def trigger(phrase):
        assert audio.trigger(phrase)
        deadline=time.monotonic()+2
        while audio.playing and time.monotonic()<deadline:time.sleep(.001)
        assert not audio.playing
        assert played[-1]==phrase
        assert len(audio.cache)<=12
    try:
        for phrase in phrases:trigger(phrase)
        assert played==phrases and generated==phrases
        trigger(phrases[-1]);assert generated==phrases
        trigger(phrases[0]);assert generated==phrases+[phrases[0]]
        assert not audio.trigger('未登録')
    finally:audio.close()
