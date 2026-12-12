"""Hangry Labs YuE2 adapter (legacy JSON-response Streamable HTTP)."""
import asyncio
import json
import os
import re
import signal
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from urllib.parse import urlsplit

from asyncjob import Prepared, JobError, Cancelled
from fusionvrm.media.client import client_for, request, origin


def validate_config(cfg):
    if not cfg.get('music_enabled'):return
    try:
        u=urlsplit(cfg['music_mcp_url']); port=u.port
        if u.scheme not in ('http','https') or not u.hostname or port==0 or u.username or u.password or u.query or u.fragment:raise ValueError()
    except ValueError:raise JobError('音楽MCP URLが不正です') from None
    if any(ord(c)<32 or ord(c)>126 for c in cfg['music_api_key']):raise JobError('音楽APIキーが不正です')
    if not 30<=cfg['music_timeout']<=7200:raise JobError('音楽生成タイムアウトが不正です')
    p=cfg['music_demucs_python']
    if p and not Path(p).expanduser().is_absolute():raise JobError('DemucsのPythonは絶対パスで指定してください')


def validate_args(args):
    if set(args)-{'lyrics','direction','duration_seconds','tempo_bpm'}:raise JobError('音楽生成引数が不正です')
    for k,limit in [('lyrics',12000),('direction',2000)]:
        if not isinstance(args.get(k),str) or len(args[k])>limit or '\x00' in args[k] or (k=='direction' and not args[k].strip()):raise JobError('歌詞・曲調が不正です')
    for k,lo,hi in [('duration_seconds',10,360),('tempo_bpm',30,300)]:
        if k in args and (type(args[k]) is not int or not lo<=args[k]<=hi):raise JobError(k+' が不正です')


class YuE2:
    def __init__(self,cfg,client):
        self.url=cfg['music_mcp_url'];self.client=client;self.n=0
        self.headers={'Accept':'application/json, text/event-stream','Content-Type':'application/json'}
        if cfg['music_api_key']:self.headers['Authorization']='Bearer '+cfg['music_api_key']
    async def rpc(self,method,params=None,notify=False):
        self.n+=1;msg={'jsonrpc':'2.0','method':method}
        if not notify:msg['id']=self.n
        if params is not None:msg['params']=params
        # No automatic retries: accepted submissions must not be duplicated.
        raw,_=await request(self.client,'POST',self.url,self.headers,limit=512*1024,json=msg)
        if notify:return None
        try:
            response=json.loads(raw)
            if response.get('id')!=self.n or 'error' in response:raise ValueError()
            return response['result']
        except (ValueError,KeyError,TypeError,AttributeError):raise JobError('YuE2 MCP応答が不正です') from None
    async def initialize(self):
        r=await self.rpc('initialize',{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'FusionVRM','version':'0.23.0'}})
        if r.get('protocolVersion') not in ('2025-06-18','2025-11-25'):raise JobError('YuE2 MCPプロトコルが未対応です')
        self.headers['MCP-Protocol-Version']=r['protocolVersion']
        await self.rpc('notifications/initialized',notify=True)
    async def call(self,name,args):
        r=await self.rpc('tools/call',{'name':name,'arguments':args})
        if r.get('isError'):raise JobError('YuE2 '+name+' が失敗しました')
        data=r.get('structuredContent')
        if not isinstance(data,dict):
            try:data=json.loads(next(x['text'] for x in r['content'] if x['type']=='text'))
            except (KeyError,TypeError,ValueError,StopIteration):raise JobError('YuE2 ツール応答が不正です') from None
        if not isinstance(data,dict):raise JobError('YuE2 ツール応答が不正です')
        return data


async def _watch(awaitable,j):
    task=asyncio.ensure_future(awaitable)
    try:
        while not task.done():
            j.check()
            await asyncio.wait({task},timeout=.15)
        return task.result()
    finally:
        if not task.done():task.cancel();await asyncio.gather(task,return_exceptions=True)


async def fetch_song(cfg,args,j,stage,update):
    async with client_for(cfg['music_mcp_url'],60) as client:
        m=YuE2(cfg,client);handle=None;complete=False
        try:
            await _watch(m.initialize(),j)
            skill=await _watch(m.call('skill',{}),j)
            token=skill.get('guide_token')
            if not isinstance(token,str) or not re.fullmatch(r"[0-9a-f]{64}",token):raise JobError('YuE2 guide_tokenがありません')
            update('running','楽曲生成を依頼中')
            # Keep the submission bounded but don't cancel it mid-response on local cancel:
            # receiving the handle lets us send cancel_song. No automatic retry.
            j.check()
            r=await asyncio.wait_for(m.call('generate_song',{**args,'guide_token':token,'format':'flac'}),max(1,min(60,j.deadline-time.monotonic())))
            handle=r.get('job_id')
            if not isinstance(handle,str) or not re.fullmatch(r"[0-9a-f]{64}",handle):raise JobError('YuE2 job_idがありません')
            update('running','楽曲生成中',remote_id=handle)
            while r.get('status')!='complete':
                if r.get('status') in ('failed','cancelled'):raise JobError('YuE2 楽曲生成が終了しました（失敗または中止）')
                if r.get('status') not in ('queued','generating'):raise JobError('YuE2 ジョブ状態が不正です')
                try:delay=max(1,min(120,float(r.get('poll_after_seconds',30))))
                except (TypeError,ValueError):delay=30
                end=time.monotonic()+delay
                while time.monotonic()<end:
                    j.check();await asyncio.sleep(min(.2,max(0,end-time.monotonic())))
                r=await _watch(m.call('get_song',{'job_id':handle}),j)
                update('running','楽曲生成中' if r.get('status')=='generating' else '楽曲の状態確認中')
            complete=True;j.check()
            url=r.get('url');u=urlsplit(url or '')
            if (not isinstance(url,str) or u.username or u.password or u.fragment or origin(url)!=origin(m.url) or u.path!=f'/artifacts/{handle}/song.flac' or u.query):raise JobError('YuE2 ダウンロード先が許可範囲外です（MCP URLと同じoriginが必要）')
            update('running','楽曲を受信中')
            # Signed capability; never forward API key to download requests.
            dest=stage/'song.flac'
            await _watch(request(client,'GET',url,{},limit=512*1024**2,dest=dest),j)
            with dest.open('rb') as f:
                if f.read(4)!=b'fLaC':raise JobError('YuE2 FLAC応答が不正です')
        finally:
            if handle and not complete:
                try:await asyncio.wait_for(m.call('cancel_song',{'job_id':handle}),5)
                except Exception:pass


def separate(cfg,stage,j,update):
    python=cfg['music_demucs_python']
    if not python:return None
    python=str(Path(python).expanduser())
    update('converting','歌声分離中')
    # Dedicated environment recommended. Only operator-controlled executable.
    cmd=[python,'-m','demucs','--two-stems=vocals','-n','htdemucs','-o',str(stage/'stems'),str(stage/'song.flac')]
    with subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True) as p:
        try:
            while p.poll() is None:j.check();time.sleep(.15)
            if p.returncode:raise JobError('Demucs 歌声分離に失敗しました')
        finally:
            if p.poll() is None:
                os.killpg(p.pid,signal.SIGTERM)
                try:p.wait(3)
                except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
    src=stage/'stems'/'htdemucs'/'song'/'vocals.wav'
    # Store a small 50 Hz mouth envelope rather than keeping decoded audio in the GUI.
    import numpy as np
    levels=[]
    with wave.open(str(src),'rb') as f:
        rate=f.getframerate();channels=f.getnchannels()
        if f.getsampwidth()!=2 or channels not in (1,2) or not 8000<=rate<=192000 or f.getnframes()>rate*370:raise JobError('歌声WAV形式が不正です')
        # exact frame boundaries, no accumulating timing error
        for n in range((f.getnframes()*50+rate-1)//rate):
            j.check()
            pcm=f.readframes((n+1)*rate//50-n*rate//50)
            x=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
            levels.append(round(float(np.clip((np.sqrt(np.mean(x*x))-.008)*7,0,1)),4) if x.size else 0.)
    (stage/'mouth.json').write_text(json.dumps(levels,allow_nan=False),encoding='utf-8')
    shutil.move(src,stage/'vocals.wav');shutil.rmtree(stage/'stems')
    return True


def execute_music(manager,j):
    cfg=j.private;args=j.arguments;validate_args(args)
    root=manager.output_root(cfg)/'music';root.mkdir(parents=True,exist_ok=True,mode=0o700)
    stage=Path(tempfile.mkdtemp(prefix='.music-',dir=root));final=root/j.id;published=False
    update=lambda state,label,**extra:j.progress(state,label,**extra)
    try:
        asyncio.run(fetch_song(cfg,args,j,stage,update));separated=separate(cfg,stage,j,update)
        artifacts=[{'role':'music','path':str(final/'song.flac'),'mime_type':'audio/flac'}]
        if separated:artifacts.extend([{'role':'vocals','path':str(final/'vocals.wav'),'mime_type':'audio/wav'},{'role':'mouth','path':str(final/'mouth.json'),'mime_type':'application/json'}])
        result={'artifacts':artifacts}
        def commit():
            nonlocal published
            stage.rename(final);published=True
        j.complete(result,summary=artifacts[0]['path'],commit=commit)
        return result
    finally:
        if not published:shutil.rmtree(stage,ignore_errors=True)


def register_music(bridge,jobs):
    def prepare(request,private):
        if private is not None or not bridge.cfg['music_enabled']:raise JobError('音楽生成が無効です')
        args=request['arguments'];validate_args(args)
        return Prepared(dict(bridge.cfg),{'prompt':args['lyrics']})
    jobs.add_lane('music')
    jobs.register_executor('music',lambda job:execute_music(bridge,job),lane='music',title='音楽生成',prepare=prepare)
