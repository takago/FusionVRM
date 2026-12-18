import asyncio
import json
from types import SimpleNamespace
from unittest.mock import Mock
import numpy as np
from fusionvrm.mcp.external import ExternalTools,server_settings,test_connection as probe,function_name
from fusionvrm.mcp.realtime_tools import LocalTools
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS
from fusionvrm.media.music_analysis import analyze_pcm
from fusionvrm.media.music_display import display_options,DISPLAY_PROPERTIES

SERVER={'id':'example','url':'http://localhost:8000/mcp','tools':['echo']}
class Registry:
    async def list_tools(self):return []
async def discovery(server):
    await asyncio.sleep(.05)
    return [SimpleNamespace(name='echo',description='Echo',inputSchema={'type':'object','properties':{}})]

def test_probe_is_read_only_and_checks_missing_tools():
    names,missing=asyncio.run(probe(server_settings([{**SERVER,'music':True}])[0],discovery))
    assert names==['echo'] and 'generate_music' in missing and 'get_music_result' in missing

def test_hot_reload_live_websocket():
    from websockets.asyncio.server import serve
    async def run():
        m=SimpleNamespace(cfg={'external_mcp_servers':[]},config_revision=0)
        seen=[]
        ext=ExternalTools(m,list_fn=discovery)
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}))
            seen.append(json.loads(await ws.recv())['session'])
            await ws.send(json.dumps({'type':'session.updated'}))
            m.cfg={'external_mcp_servers':[SERVER]};m.config_revision+=1
            seen.append(json.loads(await ws.recv())['session'])
            await ws.send(json.dumps({'type':'session.updated'}))
            m.cfg={'external_mcp_servers':[]};m.config_revision+=1
            seen.append(json.loads(await ws.recv())['session'])
            await ws.close()
        async with serve(handler,'127.0.0.1',0) as s:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{s.sockets[0].getsockname()[1]}/v1/realtime','model':'test'},'key',lambda *a:None,lambda *a:None,LocalTools(Registry(),camera_enabled=False,external_tools=ext))
            await asyncio.wait_for(t.connect(),5)
        assert seen[0]['tools']==[] and seen[2]['tools']==[]
        assert [x['name'] for x in seen[1]['tools']]==[function_name('example','echo')]
        assert set(seen[1])=={'instructions','tools','tool_choice'}
    asyncio.run(run())

def test_pcm_analysis_real_frequency():
    rate=48000;freq=1000
    pcm=(np.sin(np.arange(4096)*2*np.pi*freq/rate)*16000).astype('<i2')
    a=analyze_pcm(pcm.tobytes(),'Int16',1,rate)
    assert len(a['spectrum'])==32 and len(a['waveform'])==64 and .3<a['rms']<.4
    edges=np.geomspace(30,18000,33);i=np.argmax(a['spectrum'])
    assert edges[i]<freq<edges[i+1] and a['analysis_available']
    silence=analyze_pcm(bytes(8192),'Int16',1,rate)
    assert silence['rms']==0 and max(silence['spectrum'])==0

def test_visual_contract():
    assert 'visual_html' in DISPLAY_PROPERTIES
    h='<canvas></canvas><script>/* visual */</script>'
    assert display_options({'visual_html':h})['visual_html']==h
