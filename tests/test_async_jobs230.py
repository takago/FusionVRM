import json
import threading
import time
from pathlib import Path
import httpx
import pytest
from fusionvrm.async_jobs import AsyncJobManager, JobError
from fusionvrm.async_jobs import music
from fusionvrm.media.tasks import TaskManager
from fusionvrm.media.tools import MediaTools


def wait(m, ident, timeout=6):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        row=m.get_status(ident)
        if row['state'] in ('completed','failed','cancelled'):return row
        time.sleep(.01)
    raise AssertionError(m.snapshot())


def test_generic_input_result_event():
    m=AsyncJobManager();m.add_lane('default');events=[];unsubscribe=m.subscribe(events.append)
    m.register_executor('echo',lambda j:{'value':j['arguments']['value']})
    try:
        req={'executor':'echo','arguments':{'value':3},'context':{'opaque':['x']}}
        row=m.submit_job(req);req['context']['opaque'].append('changed')
        assert wait(m,row['id'])['state']=='completed'
        assert m.get_result(row['id'])=={'value':3}
        assert [e['type'] for e in events]==['job.queued','job.started','job.completed']
        assert events[-1]['context']=={'opaque':['x']}
        with pytest.raises(JobError):m.submit_job({'executor':'echo','arguments':{'value':float('nan')}})
        unsubscribe();wait(m,m.submit_job({'executor':'echo','arguments':{'value':4}})['id']);assert len(events)==3
    finally:assert m.close()


def test_replace_and_ignore_late_result():
    m=AsyncJobManager();m.add_lane('default');started=threading.Event();release=threading.Event()
    def handler(j):
        if j['arguments']['value']==1:started.set();release.wait(4)
        return {'value':j['arguments']['value']}
    m.register_executor('test',handler)
    def submit(v):return m.submit_job({'executor':'test','arguments':{'value':v},'options':{'group':'body','policy':'replace'}})['id']
    try:
        a=submit(1);assert started.wait(2);b=submit(2);c=submit(3);release.set()
        assert wait(m,a)['state']=='cancelled';assert wait(m,b)['state']=='cancelled'
        assert wait(m,c)['state']=='completed';assert m.get_result(c)=={'value':3}
        assert not m.is_current(a,'body') and m.is_current(c,'body')
    finally:release.set();assert m.close()


@pytest.mark.parametrize('scenario',['success','wrong_origin','cancel'])
def test_yue2_mock(tmp_path, monkeypatch, scenario):
    calls=[];token='a'*64;job='b'*64;host='http://yue.test:8087';submitted=threading.Event()
    async def handler(req):
        if req.method=='GET':
            calls.append('download');assert req.headers.get('authorization') is None
            assert str(req.url)==f'{host}/artifacts/{job}/song.flac'
            return httpx.Response(200,content=b'fLaCmock')
        assert req.headers['authorization']=='Bearer local-key'
        assert 'text/event-stream' in req.headers['accept']
        msg=json.loads(await req.aread());method=msg['method'];calls.append(method)
        if method=='notifications/initialized':return httpx.Response(202)
        if method=='initialize':r={'protocolVersion':'2025-06-18'}
        else:
            assert req.headers['mcp-protocol-version']=='2025-06-18'
            name=msg['params']['name'];args=msg['params']['arguments'];calls.append(name)
            if name=='skill':data={'guide_token':token,'skill':'guide'}
            elif name=='generate_song':
                assert args=={'lyrics':'春の風','direction':'Japanese pop','duration_seconds':30,'guide_token':token,'format':'flac'}
                data={'job_id':job,'status':'queued','poll_after_seconds':1};submitted.set()
            elif name=='get_song':
                assert args=={'job_id':job};data={'status':'complete','job_id':job,'url':f'{host if scenario=="success" else "http://wrong.test"}/artifacts/{job}/song.flac'}
            elif name=='cancel_song':data={'status':'cancelled','job_id':job}
            else:raise AssertionError(name)
            r={'structuredContent':data}
        return httpx.Response(200,json={'jsonrpc':'2.0','id':msg['id'],'result':r})
    monkeypatch.setattr(music,'client_for',lambda url,timeout:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    m=TaskManager(tmp_path,{'enabled':False,'music_enabled':True,'music_mcp_url':host+'/mcp','music_api_key':'local-key','music_timeout':30})
    events=[];m.subscribe(events.append)
    try:
        tools=MediaTools(m,lambda x:None)
        assert 'generate_music' in {x['name'] for x in tools.definitions()}
        r=tools.execute('generate_music',{'lyrics':'春の風','direction':'Japanese pop','duration_seconds':30});assert r['ok'],r
        if scenario=='cancel':assert submitted.wait(2);m.cancel(r['task_id'])
        row=wait(m,r['task_id']);assert row['state']=={'success':'completed','wrong_origin':'failed','cancel':'cancelled'}[scenario],row
        if scenario=='success':
            assert Path(row['result']).read_bytes()==b'fLaCmock'
            assert events[-1]['result']['artifacts'][0]['role']=='music'
            assert 'download' in calls
            assert token not in m.history.read_text() and job not in m.history.read_text()
        else:assert 'download' not in calls
        if scenario=='cancel':assert 'cancel_song' in calls
    finally:m.close()


def test_motion_adapter(tmp_path):
    class TM:
        def begin_priority(self):pass
        def end_priority(self):pass
        def settings(self):return {'engine':'ardy','timeout':30}
        def generate(self,prompt,duration,**kw):
            p=kw['preview_dir']/'test.vrma';p.write_bytes(b'glTFmock')
            return {'path':str(p),'name':'test','saved':False}
    m=TaskManager(tmp_path);m.register_motion(TM())
    try:
        row=m.submit_job({'executor':'motion','arguments':{'prompt':'Raise hand'},'options':{'group':'body_motion','policy':'replace'},'context':{'action':'play_motion'}})
        done=wait(m,row['id']);assert done['state']=='completed',done
        assert Path(done['result']).read_bytes()==b'glTFmock'
        assert m.is_current(row['id'],'body_motion')
        m.cancel_group('body_motion');assert not m.is_current(row['id'],'body_motion')
    finally:m.close()
