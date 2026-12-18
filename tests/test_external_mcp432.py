import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from asyncjob import JobError
from fusionvrm.job_bridge import TaskManager
from fusionvrm.job_adapters import music_mcp
from fusionvrm.mcp.external import ExternalTools, MUSIC_DEFAULTS, LOCAL, function_name, server_settings
from fusionvrm.mcp.realtime_tools import LocalTools
from fusionvrm.media import client
from fusionvrm.media.tools import MediaTools
from test_async_jobs230 import wait
from test_job_refactor241 import window

SERVER={'id':'ace-music','url':'http://music.test:48002/mcp','api_key':'private-key','music':True,'tools':['echo']}

async def discovery(server):
    assert server['api_key']=='private-key'
    schema={'type':'object','properties':{'style':{'type':'string'},'lyrics':{'type':'string'}},'required':['style'],'additionalProperties':False}
    return [SimpleNamespace(name=n,description='remote '+n,inputSchema=schema if n=='generate_music' else {'type':'object','properties':{},'additionalProperties':False}) for n in [*MUSIC_DEFAULTS.values(),'echo','not_allowed']]

class Registry:
    async def list_tools(self):return []

@pytest.mark.parametrize('scenario',['success','truncated','failure','wrong_id','cancel','bad_audio'])
def test_direct_music_lifecycle(tmp_path,monkeypatch,scenario):
    calls=[];downloaded=[];started=threading.Event();events=[]
    async def remote(server,name,args):
        assert server['api_key']=='private-key'
        calls.append((name,args))
        if name=='generate_music':
            assert args=={'style':'Japanese pop','lyrics':'春の風'}
            started.set();return {'id':'remote-1','status':'queued'}
        if name=='get_music_status':
            return {'id':'wrong' if scenario=='wrong_id' else 'remote-1','status':{'failure':'failed','truncated':'truncated'}.get(scenario,'succeeded')}
        if name=='get_music_result':return {'id':'remote-1','status':'truncated' if scenario=='truncated' else 'succeeded','audio_url':'http://music.test:48002/song.mp3?signature=secret'}
        if name=='cancel_music':return {'id':'remote-1','status':'cancelled'}
        raise AssertionError(name)
    async def handler(req):
        assert 'authorization' not in req.headers and req.url.query==b'signature=secret'
        downloaded.append(req);return httpx.Response(200,content=b'<html>' if scenario=='bad_audio' else b'ID3\x04\x00\x00\x00\x00\x00\x00mock')
    monkeypatch.setattr(music_mcp,'call_remote',remote)
    monkeypatch.setattr(client,'client_for',lambda url,timeout:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    cfg={'music_external_enabled':True,'external_mcp_servers':[SERVER]}
    m=TaskManager(tmp_path,cfg);m.subscribe(events.append)
    async def run():
        ext=ExternalTools(m,list_fn=discovery,call_fn=remote)
        tools=LocalTools(Registry(),media_tools=MediaTools(m,Mock(),Mock()),external_tools=ext)
        definitions=await tools.definitions();names={d['name'] for d in definitions}
        start=function_name('ace-music','generate_music')
        assert start in names and 'generate_music' not in names
        assert function_name('ace-music','get_music_status') not in names
        assert function_name('ace-music','get_music_guide') in names
        assert function_name('ace-music','not_allowed') not in names
        assert 'private-key' not in json.dumps(definitions)
        result=json.loads(await tools.execute({'name':start,'arguments':json.dumps({'style':'Japanese pop','lyrics':'春の風',LOCAL:{'title':'春','autoplay':True,'board_id':2}})}))
        assert result['status']=='queued',result
        return result['task_id']
    try:
        job=asyncio.run(run())
        if scenario=='cancel':assert started.wait(2);m.cancel(job)
        row=wait(m,job);assert row['state']=={'success':'completed','truncated':'completed','cancel':'cancelled'}.get(scenario,'failed'),row
        assert len([x for x in calls if x[0]=='generate_music'])==1
        if scenario in ('success','truncated'):
            p=Path(row['result']);assert p.name=='song.mp3'
            meta=json.loads(p.with_name('song.json').read_text());assert meta=={'title':'春','lyrics':'春の風','truncated':scenario=='truncated'}
            assert events[-1]['context']['action']=='play_music' and events[-1]['context']['board_id']==2
            assert len(downloaded)==1
            assert MediaTools(m,Mock(),Mock()).execute('play_music',{'task_id':job})['ok']
        else:assert not list((m.output_dir()/'music').iterdir())
        if scenario in ('cancel','wrong_id'):assert ('cancel_music',{'job_id':'remote-1'}) in calls
        assert 'private-key' not in m.history.read_text() and 'signature=secret' not in m.history.read_text()
    finally:m.close()
    if scenario=='success':
        m=TaskManager(tmp_path,cfg)
        try:assert m.status(job)['kind']=='music_mcp'
        finally:m.close()


def test_generic_tool_and_discovery_failure():
    server={**SERVER,'music':False}
    m=SimpleNamespace(cfg={'external_mcp_servers':[server]})
    called=[]
    async def remote(s,n,args):called.append(n);return {'answer':42}
    async def run():
        ext=ExternalTools(m,list_fn=discovery,call_fn=remote)
        defs=await ext.definitions();assert len(defs)==1
        assert await ext.execute(defs[0]['name'],{})=={'answer':42}
        m.cfg['external_mcp_servers']=[]
        with pytest.raises(JobError):await ext.execute(defs[0]['name'],{})
    asyncio.run(run());assert called==['echo']
    async def failed(s):raise ConnectionError('secret')
    m.cfg['external_mcp_servers']=[server]
    ext=ExternalTools(m,list_fn=failed)
    assert asyncio.run(ext.definitions())==[] and ext.errors==['ace-music']


def test_music_completion(tmp_path):
    w,row,event,router,outbox=window(tmp_path,'music_mcp',context={'action':'play_music','board_id':2})
    router.dispatch(event);w.on_music_request.assert_called_once_with({'action':'play','id':'test','board_id':2});outbox.add.assert_called_once()


def test_settings_validation():
    for url in ['file:///tmp/s','http://user:pass@host/mcp','http://host/mcp?key=secret']:
        with pytest.raises(JobError):server_settings([{**SERVER,'url':url}])
    assert len(function_name('a-b','foo'))<=64 and function_name('a-b','foo')!=function_name('a_b','foo')
