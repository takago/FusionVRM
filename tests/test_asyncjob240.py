"""Boundary tests for the standalone engine and the v0.23 application bridge."""
import ast
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
import pytest
from asyncjob import AsyncJobManager, JobError, Prepared, JsonHistory
from fusionvrm.job_bridge import TaskManager
from test_media160 import cfg, png, wait
from fusionvrm.media.tools import MediaTools

ROOT=Path(__file__).resolve().parents[1]


def test_standalone_without_fusionvrm_or_site_packages(tmp_path):
    shutil.copytree(ROOT/'src/asyncjob',tmp_path/'asyncjob',ignore=shutil.ignore_patterns('__pycache__'))
    code=r'''
import sys, time, threading, json
sys.path.insert(0,sys.argv[1])
from asyncjob import AsyncJobManager, Prepared, JsonHistory
assert not any(n.startswith(('fusionvrm','PySide6','httpx','mcp')) for n in sys.modules)
store=JsonHistory(sys.argv[1]+'/history.json')
jobs=AsyncJobManager(store=store)
jobs.add_lane('default')
events=[];jobs.subscribe(events.append)
release=threading.Event();started=threading.Event();cleaned=[]
def run(job):
    if job.arguments['mode']=='wait':
        started.set()
        while not release.wait(.01):job.check()
    job.check()
    # The engine must not assume that 'artifacts' denotes a list of paths.
    return {'artifacts':{'unrelated':'data'},'answer':42}
jobs.register_executor('arbitrary',run,prepare=lambda req,private:Prepared(private,{'label':'independent'}),cleanup=lambda job:cleaned.append(job.id))
a=jobs.submit_job({'executor':'arbitrary','arguments':{'mode':'wait'},'options':{'group':'g','policy':'replace'}})
assert started.wait(2)
b=jobs.submit_job({'executor':'arbitrary','arguments':{'mode':'done'},'options':{'group':'g','policy':'replace'},'context':{'opaque':[1,2]}},private=object())
release.set()
end=time.monotonic()+5
while jobs.count() and time.monotonic()<end:time.sleep(.01)
assert jobs.get_status(a['id'])['state']=='cancelled'
assert jobs.get_result(b['id'])=={'artifacts':{'unrelated':'data'},'answer':42}
assert jobs.is_current(b['id'],'g')
assert jobs.close()
assert set(cleaned)=={a['id'],b['id']}
assert events[-1]['context']=={'opaque':[1,2]}
assert events[-1]['result']['answer']==42
assert store.load()[-1]['job_result']['answer']==42
assert not any(n.startswith(('fusionvrm','PySide6','httpx','mcp')) for n in sys.modules)
'''
    subprocess.run([sys.executable,'-I','-S','-c',code,str(tmp_path)],check=True,timeout=15,cwd=tmp_path)
    assert (tmp_path/'history.json').is_file()


def test_core_protects_lifecycle_fields_and_releases_private_data(tmp_path):
    store=JsonHistory(tmp_path/'history.json');jobs=AsyncJobManager(store=store);jobs.add_lane('default')
    cleanup=[]
    jobs.register_executor('bad',lambda job:{},prepare=lambda r,p:Prepared(p,{'state':'completed'}),cleanup=lambda job:cleanup.append(job.private))
    private=object()
    try:
        with pytest.raises(JobError):jobs.submit_job({'executor':'bad'},private=private)
        assert cleanup==[private];assert jobs.snapshot()==[]
        jobs.register_executor('ok',lambda job:{'answer':1},prepare=lambda r,p:Prepared(p,{'tag':'x'}))
        row=jobs.submit_job({'executor':'ok'},private={'secret':'do-not-persist'})
        assert wait(jobs,row['id'])['state']=='completed'
        assert 'do-not-persist' not in store.path.read_text()
    finally:assert jobs.close()


def test_fusionvrm_uses_composition_and_public_contract(tmp_path):
    assert not issubclass(TaskManager,AsyncJobManager)
    for path in (ROOT/'src/fusionvrm/job_adapters').glob('*.py'):
        tree=ast.parse(path.read_text())
        assert not any(isinstance(n,ast.Attribute) and n.attr in {'_jobs','_cv','_enqueue','_update','_executors'} for n in ast.walk(tree)),path
    async def generator(c,kind,prompt,refs,work,update):
        path=work/'data';path.write_bytes(png());return path
    bridge=TaskManager(tmp_path,cfg(),generator=generator);events=[];bridge.subscribe(events.append)
    try:
        assert type(bridge.engine) is AsyncJobManager
        assert {'image','edit','video','music_mcp','music_download'} <= set(bridge.executor_names())
        tools=MediaTools(bridge,lambda _:None)
        result=tools.execute('generate_image',{'prompt':'test image'})
        assert result['ok'],result
        row=wait(bridge,result['task_id']);assert row['state']=='completed',row
        assert bridge.resolve(row['media_id'])[1]['path'].is_file()
        assert events[-1]['context']['action']=='show_media'
        assert events[-1]['result']['artifacts'][0]['mime_type']=='image/webp'
    finally:assert bridge.close()


def test_timeout_and_queued_cancel_cleanup():
    jobs=AsyncJobManager();jobs.add_lane('default');started=threading.Event();cleaned=[]
    def execute(job):
        started.set()
        while True:job.check();time.sleep(.01)
    jobs.register_executor('block',execute,cleanup=lambda job:cleaned.append(job.id))
    try:
        first=jobs.submit_job({'executor':'block','options':{'timeout':1}});assert started.wait(2)
        second=jobs.submit_job({'executor':'block'});assert jobs.cancel(second['id'])
        assert wait(jobs,second['id'])['state']=='cancelled'
        assert wait(jobs,first['id'])['state']=='failed'
        assert 'タイムアウト' in jobs.get_status(first['id'])['stage']
    finally:assert jobs.close()
    assert set(cleaned)=={first['id'],second['id']}


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg unavailable')
def test_video_job_through_same_public_interface(tmp_path):
    source=tmp_path/'fixture.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=blue:s=64x64:r=10:d=0.5','-c:v','libx264',str(source)],check=True)
    async def generator(c,kind,prompt,refs,work,update):
        assert kind=='video';assert prompt=='test video'
        update('running','remote',remote_id='mock-job')
        path=work/'download.bin';shutil.copyfile(source,path);return path
    bridge=TaskManager(tmp_path/'data',cfg(gpu=False),generator=generator);events=[];bridge.subscribe(events.append)
    try:
        tools=MediaTools(bridge,lambda _:None)
        result=tools.execute('generate_video',{'prompt':'test video'});assert result['ok'],result
        row=wait(bridge,result['task_id'],timeout=15);assert row['state']=='completed',row
        assert row['remote_id']=='mock-job';assert Path(row['result']).suffix=='.webm'
        assert events[-1]['result']['artifacts'][0]['mime_type']=='video/webm'
        assert events[-1]['context']['action']=='show_media'
        assert bridge.resolve(row['id'])[1]['path'].is_file()
    finally:assert bridge.close()


def test_commit_never_runs_for_cancelled_job():
    jobs=AsyncJobManager();jobs.add_lane('default');started=threading.Event();release=threading.Event();published=[]
    def run(job):
        started.set();release.wait(3)
        job.complete({'value':1},commit=lambda:published.append(1))
    jobs.register_executor('publish',run)
    try:
        accepted=jobs.submit_job({'executor':'publish'});assert started.wait(2)
        assert jobs.cancel(accepted['id']);release.set()
        assert wait(jobs,accepted['id'])['state']=='cancelled';assert published==[]
    finally:release.set();assert jobs.close()
