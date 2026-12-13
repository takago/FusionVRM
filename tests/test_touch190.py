import asyncio,json,time
import pytest
from websockets.asyncio.server import serve
from fusionvrm.character.touch_reactions import reaction,phrases,touch_request
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS


def test_profiles():
    assert reaction({},'head',lambda x:x[0])==('なでてくれるの？','happy')
    assert reaction({'touch_reactions':{'head':[]}},'head') is None
    assert reaction({},'unknown') is None
    assert phrases({'touch_reactions':{'face':[' test ','',123]}},'face')==['test']
    r=touch_request('こんにちは')['response'];assert r['conversation']=='none' and r['input']==[] and r['tool_choice']=='none' and r['tools']==[]


@pytest.mark.parametrize("mode", ["fixed", "ai"])
def test_touch_wire_isolated(mode):
    async def exercise():
        events=[];t=None
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'session.updated'}));await asyncio.sleep(.85)
            t.send({'type':'local.touch_reaction','text':'こんにちは','emotion':'happy','mode':mode,'region':'head','expires':time.monotonic()+2})
            req=json.loads(await asyncio.wait_for(ws.recv(),3));assert req['type']=='response.create';assert req['response']['conversation']=='none';assert req['response']['input']==[]
            assert req['response']['tool_choice']=='none' and req['response']['tools']==[]
            if mode=='ai':assert 'body_part' in req['response']['instructions'] and '頭' in req['response']['instructions']
            await ws.send(json.dumps({'type':'response.created','response':{'id':'touch'}}))
            await ws.send(json.dumps({'type':'response.output_audio_transcript.delta','response_id':'touch','delta':'こんにちは'}))
            await ws.send(json.dumps({'type':'response.done','response':{'id':'touch','status':'completed','output':[]}}));await ws.close()
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test'},'key',lambda _,e:events.append(e),lambda *_:None)
            t.playback_state=lambda:(False,True)
            await asyncio.wait_for(t.connect(),6)
        marked=[e for e in events if e.get('local_touch')]
        assert [e['type'] for e in marked]==['response.created','response.output_audio_transcript.delta','response.done']
    asyncio.run(exercise())


def test_embedded_thumbnail(tmp_path):
    import struct
    from fusionvrm.core.asset_manager import model_thumbnail
    def build(g,blob):
        raw=json.dumps(g).encode();raw+=b' '*(-len(raw)%4);blob+=b'\0'*(-len(blob)%4)
        return struct.pack('<4sII',b'glTF',2,28+len(raw)+len(blob))+struct.pack('<I4s',len(raw),b'JSON')+raw+struct.pack('<I4s',len(blob),b'BIN\0')+blob
    g={'extensions':{'VRMC_vrm':{'meta':{'thumbnailImage':0}}},'images':[{'bufferView':0,'mimeType':'image/png'}],'bufferViews':[{'buffer':0,'byteLength':3}]}
    path=tmp_path/'sample.vrm';path.write_bytes(build(g,b'abc'));assert model_thumbnail(path)==b'abc'
    g['images']=[{'uri':'file:///etc/passwd','mimeType':'image/png'}];path.write_bytes(build(g,b'abc'));assert model_thumbnail(path) is None


def test_touch191_settings_and_ai_request():
    from fusionvrm.character.touch_reactions import touch_settings,reaction_event,reaction_request
    assert touch_settings({}) == {'mode':'fixed','dwell':.5,'interval':3.,'context':True}
    assert touch_settings({'touch_settings':{'dwell':99,'interval':-2,'mode':'bad'}})['dwell']==2.
    assert touch_settings({'touch_settings':{'dwell':float('nan')}})['dwell']==.5
    p={'touch_settings':{'mode':'ai'}}
    e=reaction_event(p,'hand',[(None,'User','こんにちは')],lambda xs:xs[0])
    r=reaction_request(e,'親しみやすいキャラクター')['response']
    assert r['conversation']=='none' and r['input']==[] and r['tools']==[] and r['tool_choice']=='none'
    assert '手' in r['instructions'] and 'こんにちは' in r['instructions'] and '親しみやすい' in r['instructions']
    p['touch_settings']['context']=False
    assert 'context' not in reaction_event(p,'hand',[(None,'User','秘密')])
    p['touch_reactions']={'hand':[]}
    assert reaction_event(p,'hand') is None
    p={'touch_settings':{'mode':'mixed'}}
    assert reaction_event(p,'head',choose=lambda xs:xs[0])['mode']=='fixed'
    assert reaction_event(p,'head',choose=lambda xs:xs[-1])['mode']=='ai'
