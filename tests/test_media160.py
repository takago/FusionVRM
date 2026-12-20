import asyncio
import base64
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from PIL import Image
from fusionvrm.media import client
from fusionvrm.job_bridge import TaskManager
from fusionvrm.media.tools import MediaTools
from fusionvrm.realtime.events import CompletionOutbox
from fusionvrm.realtime.events import EventQueue
from fusionvrm.mcp.realtime_tools import LocalTools
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS, session_update


def png(color='red'):
    f=io.BytesIO();Image.new('RGB',(8,8),color).save(f,format='PNG');return f.getvalue()

def cfg(**extra):
    return {**client.DEFAULTS,'enabled':True,'base_url':'http://gateway.test/v1','api_key':'test-key','image_model':'image','video_model':'video','timeout':15,**extra}

def wait(m,ident,states=('completed','failed','cancelled'),timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        r=next(r for r in m.snapshot() if r['id']==ident)
        if r['state'] in states:return r
        time.sleep(.02)
    raise AssertionError(m.snapshot())


def test_key_inheritance_and_validation():
    llm={'base_url':'https://gateway/v1','api_key':'secret'}
    assert client.settings({},llm)['api_key']=='secret'
    assert client.settings({'base_url':'https://different/v1'},llm)['api_key']==''
    with pytest.raises(client.MediaError):client.validate(cfg(base_url='file:///etc'))
    with pytest.raises(client.MediaError):client.validate(cfg(result_origins='https://host/path'))

@pytest.mark.parametrize('kind', ['image','edit','video','video_direct','video_text','multi_edit'])
def test_wire_formats(tmp_path,kind):
    calls=[];p=tmp_path/'ref.png';p.write_bytes(png());binary=b'\x00\x00\x00\x18ftypmp42fake'
    async def handler(req):
        body=await req.aread();calls.append((req.method,req.url.path,body,req.headers.get('authorization')))
        assert req.headers.get('authorization')=='Bearer test-key'
        if req.url.path.endswith('/images/generations'):
            assert json.loads(body)=={'model':'image','prompt':'test','size':'1024x1024','n':1,'response_format':'url'}
        elif req.url.path.endswith('/images/edits'):
            assert b'name="model"' in body and b'image' in body
            assert b'name="response_format"' in body and b'url' in body
            assert (b'name="image[]"' if kind=='multi_edit' else b'name="image"') in body
            assert png() in body
        elif req.url.path.endswith('/videos'):
            assert b'name="model"' in body and b'video' in body
            if kind!='video_text':assert b'name="input_reference"' in body and png() in body
            else:assert b'name="input_reference"' not in body
            if kind=='video_direct':return httpx.Response(200,content=binary,headers={'content-type':'video/mp4'})
            return httpx.Response(200,json={'id':'job-1','status':'queued'})
        elif req.url.path.endswith('/videos/job-1'):
            return httpx.Response(200,json={'id':'job-1','status':'completed'})
        elif req.url.path.endswith('/videos/job-1/content'):
            return httpx.Response(200,content=binary,headers={'content-type':'video/mp4'})
        else:raise AssertionError(req.url)
        return httpx.Response(200,json={'data':[{'b64_json':base64.b64encode(png()).decode()}]})
    transport=httpx.MockTransport(handler)
    actual_kind='video' if kind.startswith('video') else 'edit' if kind=='multi_edit' else kind
    refs=[] if kind in ('image','video_text') else [p,p] if kind=='multi_edit' else [p]
    with patch.object(client,'client_for',lambda *a:httpx.AsyncClient(transport=transport)):
        result=asyncio.run(client.generate(cfg(),actual_kind,'test',refs,tmp_path,lambda *a,**k:None))
    assert result.read_bytes()==(binary if actual_kind=='video' else png())
    assert len([c for c in calls if c[0]=='POST'])==1
    assert len(calls)==(3 if kind in ('video','video_text') else 1)


def test_result_url_allowlist_and_no_credential_leak(tmp_path):
    calls=[]
    async def handler(req):
        calls.append((str(req.url),req.headers.get('authorization')))
        if req.method=='POST':return httpx.Response(200,json={'data':[{'url':'https://result.test/out.png?sig=123'}]})
        return httpx.Response(200,content=png())
    with patch.object(client,'client_for',lambda *a:httpx.AsyncClient(transport=httpx.MockTransport(handler))):
        result=asyncio.run(client.generate(cfg(),'image','test',[],tmp_path,lambda *a,**k:None))
        assert result.read_bytes()==png();assert calls[-1][1] is None
        with pytest.raises(client.MediaError,match='許可先外: https://result.test:443'):
            asyncio.run(client.generate(cfg(result_origins='https://other.test'),'image','test',[],tmp_path,lambda *a,**k:None))
        result=asyncio.run(client.generate(cfg(result_origins='https://result.test'),'image','test',[],tmp_path,lambda *a,**k:None))
        assert result.read_bytes()==png();assert calls[-1][1] is None


def test_import_snapshot_generation_history(tmp_path):
    started=threading.Event();release=threading.Event();seen=[]
    async def generator(c,kind,prompt,refs,work,update):
        started.set()
        while not release.is_set():await asyncio.sleep(.01)
        seen.append((kind,prompt,Image.open(refs[0]).getpixel((0,0))))
        p=work/'response.png';p.write_bytes(png('green'));return p
    m=TaskManager(tmp_path/'data',cfg(),generator=generator);temp=m.temp
    try:
        a=tmp_path/'a.png';a.write_bytes(png('red'))
        first=m.import_files([a])[0];a.unlink()
        assert wait(m,first['id'])['state']=='completed'
        ref=m.resolve(first['id'])[1];assert ref['reference_path'].read_bytes()==png('red')
        assert temp in ref['path'].parents
        m.set_board(first['id']);j=m.submit('edit','長い指示'*1100,['current_board'])
        assert started.wait(3)
        b=tmp_path/'b.png';b.write_bytes(png('blue'));second=m.import_files([b])[0]
        m.set_board(None);release.set();r=wait(m,j['id']);assert r['state']=='completed',r
        assert wait(m,second['id'])['state']=='completed';assert b.read_bytes()==png('blue')
        assert seen==[('edit','長い指示'*1100,(255,0,0))]
        output=Path(r['result']);assert output.is_file() and output.suffix=='.webp';assert Image.open(output).getpixel((0,0))==(0,128,0)
    finally:assert m.close()
    assert not temp.exists();assert output.is_file()
    m2=TaskManager(tmp_path/'data',cfg())
    try:
        assert m2.resolve(j['id'])[1]['path']==output
        assert m2.status(j['id'])['state']=='completed'
        assert not any(x['id']==first['id'] for x in m2.list_media())
    finally:m2.close()


def test_parallel_limit_and_cancel(tmp_path):
    started=threading.Event();calls=[]
    async def generator(c,kind,prompt,refs,work,update):
        calls.append(prompt);started.set();await asyncio.sleep(60)
    m=TaskManager(tmp_path/'data',cfg(),generator=generator)
    try:
        a=m.submit('image','first');assert started.wait(2)
        b=m.submit('image','second');assert m.count()==2
        assert m.cancel(b['id']);assert wait(m,b['id'])['state']=='cancelled'
        assert m.cancel(a['id']);assert wait(m,a['id'])['state']=='cancelled';assert calls==['first']
        assert m.count()==0
    finally:assert m.close()


def test_failed_conversion_preserves_generated_bytes(tmp_path):
    async def generator(c,kind,prompt,refs,work,update):
        p=work/'download.bin';p.write_bytes(b'not an image');return p
    m=TaskManager(tmp_path/'data',cfg(),generator=generator)
    try:
        r=wait(m,m.submit('image','bad')['id']);assert r['state']=='failed';assert Path(r['recovery']).read_bytes()==b'not an image';assert not list((m.output_dir()/'images').glob('*.webp'))
    finally:m.close()


def test_notice_reconnect_and_internal_only():
    q1=EventQueue();q2=EventQueue();out=CompletionOutbox();out.add({'message':'done','dedup_key':'test','expires_in':300})
    out.flush(q1);assert len(q1.snapshot())==1;out.flush(q1);assert len(q1.snapshot())==1
    out.flush(None);assert not q1.snapshot();out.flush(q2);assert q2.peek().message=='done';q2.take(q2.peek());out.flush(None);assert not out.pending
    t=Transport(dict(DEFAULTS,model='test',media_notifications=True),'key',lambda *_:None,lambda *_:None)
    assert t.notifications is not None and not hasattr(t,'analysis_lane')
    assert not session_update(dict(DEFAULTS,media_notifications=True))['session']['audio']['input']['turn_detection']['create_response']


def test_media_tool_definitions_and_reference_gate(tmp_path):
    class Registry:
        async def list_tools(self):return []
    m=TaskManager(tmp_path/'data',cfg())
    try:
        tools=LocalTools(Registry(),media_tools=MediaTools(m,lambda i:None))
        async def run():
            names={t['name'] for t in await tools.definitions()};assert {'generate_image','generate_video','edit_image','list_media','show_media'}<=names
            result=json.loads(await tools.execute({'name':'edit_image','arguments':json.dumps({'prompt':'edit','reference_images':['/etc/passwd']})}));assert not result['ok'];assert m.count()==0
            result=json.loads(await tools.execute({'name':'generate_video','arguments':json.dumps({'prompt':'video','path':'/etc/passwd'})}));assert not result['ok'];assert m.count()==0
        asyncio.run(run())
    finally:m.close()

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg unavailable')
def test_ffmpeg_vp9_and_audio(tmp_path):
    p=tmp_path/'in.mp4';o=tmp_path/'out.webm'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=red:s=64x64:r=10:d=1','-f','lavfi','-i','sine=frequency=1000:duration=1','-c:v','libx264','-c:a','aac','-shortest',str(p)],check=True)
    client.video_convert(p,o,{'gpu':False},threading.Event(),time.monotonic()+15)
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_name,width,height','-of','json',str(o)]));assert [s['codec_name'] for s in info['streams']]==['vp9','opus'];assert info['streams'][0]['width']==64
    client.video_convert(o,tmp_path/'copy.webm',{'gpu':False},threading.Event(),time.monotonic()+15)


def test_notice_transfer_reads_old_queue_once():
    from unittest.mock import Mock
    old=EventQueue();new=EventQueue();out=CompletionOutbox()
    out.add({'message':'done','dedup_key':'transfer'})
    out.flush(old)
    old.snapshot=Mock(wraps=old.snapshot)
    out.flush(new)
    old.snapshot.assert_called_once()
    assert old.peek() is None and new.peek().message=='done'
