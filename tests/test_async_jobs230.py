import json
import threading
import time
from pathlib import Path
import httpx
import pytest
from asyncjob import AsyncJobManager, JobError
from fusionvrm.job_adapters import music
from fusionvrm.job_bridge import TaskManager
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


@pytest.mark.parametrize('scenario',['success','truncated','wrong_id','bad_audio','cancel','failure'])
def test_yue2_turbo_mock(tmp_path, monkeypatch, scenario):
    calls=[];job='b'*32;host='http://gateway.test:18765';submitted=threading.Event()
    async def handler(req):
        assert req.headers['authorization']=='Bearer local-key'
        path=req.url.path;calls.append((req.method,path))
        if req.method=='POST' and path=='/v1/jobs':
            assert json.loads(await req.aread())=={'lyrics':'春の風','style':'Japanese pop','cot':'full','n':1}
            submitted.set();return httpx.Response(202,json={'id':job,'status':'queued'})
        if path==f'/v1/jobs/{job}/cancel':return httpx.Response(200,json={'id':job,'status':'cancelled'})
        if path==f'/v1/jobs/{job}':
            status={'truncated':'truncated','failure':'failed'}.get(scenario,'succeeded')
            return httpx.Response(200,json={'id':'wrong' if scenario=='wrong_id' else job,'status':status,'result':{'audio_url':'http://untrusted.test/song'}})
        if path==f'/v1/jobs/{job}/audio':
            return httpx.Response(200,content=b'bad!' if scenario=='bad_audio' else b'fLaCmock')
        raise AssertionError(path)
    monkeypatch.setattr(music,'client_for',lambda url,timeout:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    m=TaskManager(tmp_path,{'enabled':False,'music_enabled':True,'music_base_url':host+'/v1','music_api_key':'local-key','music_timeout':30})
    events=[];m.subscribe(events.append)
    try:
        tools=MediaTools(m,lambda x:None)
        assert 'generate_music' in {x['name'] for x in tools.definitions()}
        r=tools.execute('generate_music',{'title':'春','lyrics':'春の風','direction':'Japanese pop','autoplay':False});assert r['ok'],r
        if scenario=='cancel':assert submitted.wait(2);m.cancel(r['task_id'])
        row=wait(m,r['task_id']);assert row['state']=={'success':'completed','truncated':'completed','wrong_id':'failed','bad_audio':'failed','cancel':'cancelled','failure':'failed'}[scenario],row
        if scenario in ('success','truncated'):
            assert Path(row['result']).read_bytes()==b'fLaCmock'
            metadata=json.loads(Path(row['result']).with_name('song.json').read_text())
            assert metadata['title']=='春' and metadata['lyrics']=='春の風' and metadata['truncated']==(scenario=='truncated')
            assert events[-1]['result']['artifacts'][0]['role']=='music'
            assert events[-1]['context']['action']=='none'
            assert 'local-key' not in m.history.read_text()
        if scenario=='cancel':assert ('POST',f'/v1/jobs/{job}/cancel') in calls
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
