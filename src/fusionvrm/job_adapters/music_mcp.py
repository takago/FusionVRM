"""Conventional async music MCP contract; polling is owned by asyncjob, not LLM."""
import asyncio
import re
from asyncjob import JobError, Prepared
from fusionvrm.mcp.external import call_remote, server_settings
from fusionvrm.media.client import download_result, result_url
from .io import watch
from .music_common import publish_download


def prepare(bridge, request, private):
    if not bridge.cfg.get('music_external_enabled') or not isinstance(private,dict): raise JobError('外部音楽生成が無効です')
    server=private['server']; args=private['remote_args']; meta=request['arguments']
    if server not in server_settings(bridge.cfg.get('external_mcp_servers',[])) or not server['enabled'] or not server['music']:
        raise JobError('外部音楽MCP設定が不正です')
    if not isinstance(args,dict) or set(meta)!={'title','lyrics'}: raise JobError('楽曲引数が不正です')
    for k,limit in [('title',200),('lyrics',12000)]:
        if not isinstance(meta[k],str) or len(meta[k])>limit or '\0' in meta[k]: raise JobError('曲名・歌詞が不正です')
    cfg=dict(bridge.cfg,base_url=server['url'],timeout=bridge.cfg['music_timeout'])
    return Prepared({'cfg':cfg,'server':server,'remote_args':args,'display':request.get('context',{})},{'song_title':meta['title'],'prompt':meta['lyrics']})


async def fetch_song(cfg,server,args,j,dest,call=None):
    call=call or call_remote; mapping=server['music_tools']; handle=None; terminal=False
    async def invoke(which,params):
        data=await call(server,mapping[which],params)
        if not isinstance(data,dict) or data.get('ok') is False: raise JobError('MCP楽曲応答が不正です')
        return data
    try:
        j.progress('running','MCP楽曲生成を依頼中');j.check()
        # Do not retry a POST or abandon it before learning the remote ID.
        r=await asyncio.wait_for(invoke('start',args),35)
        handle=r.get('id') or r.get('job_id')
        if not isinstance(handle,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',handle):
            handle=None;raise JobError('MCP楽曲ジョブIDが不正です')
        p={'job_id':handle}
        while True:
            j.check(); state=r.get('status')
            if state in ('succeeded','truncated','failed','cancelled'):
                terminal=True
                if state in ('failed','cancelled'): raise JobError('MCP楽曲生成失敗または中止')
                break
            if state not in ('queued','running','cancelling'): raise JobError('MCP楽曲ジョブ状態が不正です')
            j.progress('running','MCP楽曲生成中' if state!='queued' else 'MCP楽曲生成待ち',remote_id=handle)
            await watch(asyncio.sleep(1),j.check)
            r=await watch(invoke('status',p),j.check)
            if (r.get('id') or r.get('job_id'))!=handle: raise JobError('MCP楽曲ジョブIDが一致しません')
        result=await watch(invoke('result',p),j.check)
        if (result.get('id') or result.get('job_id'))!=handle or result.get('status') not in ('succeeded','truncated'):
            raise JobError('MCP楽曲結果が不正です')
        url=result.get('audio_url')
        if not isinstance(url,str) or not url.startswith(('http://','https://')):raise JobError('MCP楽曲の絶対URLがありません')
        url=result_url(url,server['url'],cfg)
        j.progress('running','完成楽曲をダウンロード中')
        # Signed media URLs never receive the MCP bearer token.
        await watch(download_result(cfg,url,server['url'],{},dest,512*1024**2),j.check)
        return result['status']=='truncated'
    finally:
        if handle and not terminal:
            try: await asyncio.wait_for(invoke('cancel',{'job_id':handle}),5)
            except Exception: pass


def execute(manager,j):
    p=j.private
    return publish_download(manager,j,p['cfg'],lambda dest: fetch_song(p['cfg'],p['server'],p['remote_args'],j,dest))
