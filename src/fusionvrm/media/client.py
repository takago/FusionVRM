"""Bounded OpenAI-compatible media transport and conversion. No automatic POST retry."""
import asyncio
import base64
import json
import ipaddress
import logging
import os
import re
import shutil
import ssl
import subprocess
import time
from pathlib import Path
from contextlib import ExitStack
from urllib.parse import urlsplit, quote, urljoin
from urllib.request import getproxies

import httpx
from PIL import Image, ImageOps
from fusionvrm.network.system_proxy import resolve_proxy

IMAGE_EXT = {'.png', '.jpg', '.jpeg', '.webp'}
VIDEO_EXT = {'.mp4', '.webm', '.mov', '.mkv'}
MAX_IMAGE = 64 * 1024**2
MAX_VIDEO = 512 * 1024**2
MAX_PIXELS = 40_000_000
LOG = logging.getLogger(__name__)
MAX_REDIRECTS = 5

from asyncjob import Cancelled, JobError
class MediaError(JobError): pass

DEFAULTS = dict(enabled=False, base_url='', api_key='', image_model='', edit_model='', video_model='', image_size='1024x1024', video_size='', video_seconds='', timeout=900, parallel=1, output_dir='', notify=True, auto_show=True, gpu=True, multiple_edits=False, result_origins='', prompt_presets={}, image_guide='', edit_guide='', video_guide='', i2v_guide='', music_external_enabled=False, music_timeout=1200, music_auto_play=True, external_mcp_servers=[])

def settings(raw, llm=None):
    if raw is not None and not isinstance(raw,dict):raise MediaError('画像・動画設定はJSONオブジェクトで指定してください')
    if llm is not None and not isinstance(llm,dict):raise MediaError('LLM設定が不正です')
    cfg = {**DEFAULTS, **(raw or {})}
    for k in ('music_enabled', 'music_base_url', 'music_api_key', 'music_cot', 'music_mcp_url', 'music_demucs_python'):
        cfg.pop(k, None)
    cfg['notify'] = True
    llm = llm or {}
    for k in DEFAULTS:
        if not isinstance(cfg[k],type(DEFAULTS[k])):raise MediaError(k+' の設定値が不正です')
    llm_url=str(llm.get('base_url','')).strip().rstrip('/')
    cfg['base_url'] = (cfg['base_url'] or llm_url).strip().rstrip('/')
    # A different explicit endpoint must never silently inherit another server's key.
    if not cfg['api_key'] and cfg['base_url']==llm_url:cfg['api_key']=llm.get('api_key','')
    from fusionvrm.mcp.external import server_settings
    cfg['external_mcp_servers'] = server_settings(cfg['external_mcp_servers'])
    from .guides import validate_guides
    validate_guides(cfg)
    return cfg

def validate(cfg):
    if not isinstance(cfg['base_url'],str) or not isinstance(cfg['api_key'],str):raise MediaError('API設定が不正です')
    for k in ('enabled','notify','auto_show','gpu','multiple_edits'):
        if type(cfg[k]) is not bool:raise MediaError(k+' は真偽値で指定してください')
    try:
        u = urlsplit(cfg['base_url']);port=u.port
    except ValueError:raise MediaError('画像・動画APIのURLが不正です') from None
    if (cfg['enabled'] or cfg['base_url']) and (port==0 or u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment):
        raise MediaError('画像・動画APIのURLが不正です')
    if any(ord(c)<32 or ord(c)>126 for c in cfg['api_key']): raise MediaError('APIキーが不正です')
    if type(cfg['parallel']) is not int or type(cfg['timeout']) is not int or not 1 <= cfg['parallel'] <= 4 or not 10 <= cfg['timeout'] <= 7200: raise MediaError('同時実行数またはタイムアウトが不正です')
    for k in ('image_size','video_size'):
        if cfg[k] and cfg[k]!='auto' and not re.fullmatch(r'[1-9]\d{0,4}x[1-9]\d{0,4}',cfg[k]): raise MediaError('サイズは WIDTHxHEIGHT で指定してください')
    if cfg['video_seconds'] and not re.fullmatch(r'[1-9]\d{0,2}',str(cfg['video_seconds'])): raise MediaError('動画秒数が不正です')
    if cfg['output_dir'] and not Path(cfg['output_dir']).expanduser().is_absolute(): raise MediaError('保存先は絶対パスで指定してください')
    for url in cfg.get('result_origins','').split(','):
        if not url.strip():continue
        try:p=urlsplit(url.strip());port=p.port
        except ValueError:raise MediaError('結果URLの許可先が不正です') from None
        if port==0 or p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ('','/'):
            raise MediaError('結果URLの許可先は http(s)://host:port の形式で指定してください')
    if type(cfg['music_timeout']) is not int or not 30 <= cfg['music_timeout'] <= 7200:
        raise MediaError('音楽生成・取得タイムアウトが不正です')
    return cfg

def origin(url):
    u=urlsplit(url)
    port=u.port
    if port==0:raise ValueError('Invalid port')
    return (u.scheme,u.hostname,port if port is not None else (443 if u.scheme=='https' else 80))

def client_for(url, timeout):
    proxy,_=resolve_proxy(url)
    if proxy is True: proxy=getproxies().get(urlsplit(url).scheme)
    if proxy and '://' not in proxy: proxy='http://'+proxy
    return httpx.AsyncClient(proxy=proxy,trust_env=False,verify=ssl.create_default_context(),follow_redirects=False,timeout=httpx.Timeout(float(timeout),connect=min(15,float(timeout))))

async def read_response(r, limit, dest=None):
    size=0; chunks=[]
    if dest is not None:
        with dest.open('wb') as f:
            async for c in r.aiter_bytes():
                size+=len(c)
                if size>limit: raise MediaError('応答ファイルサイズ上限超過')
                f.write(c)
        return r.headers.get('content-type','')
    async for c in r.aiter_bytes():
        size+=len(c)
        if size>limit: raise MediaError('応答サイズ上限超過')
        chunks.append(c)
    return b''.join(chunks),r.headers.get('content-type','')

async def request(client, method, url, headers, *, limit, dest=None, **kw):
    async with client.stream(method,url,headers=headers,**kw) as r:
        if not 200<=r.status_code<300:
            # Avoid sending raw provider details or credentials back to the LLM.
            raise MediaError(f'API HTTP {r.status_code}')
        return await read_response(r,limit,dest)


def result_url(value, parent, cfg):
    """Only use API-returned URLs or HTTP redirects, not arbitrary model/tool input.

    Empty result_origins trusts media URLs returned by the configured API, including
    LAN servers. A nonempty list restricts cross-origin destinations. This is not
    a sandbox for a hostile API; hostname resolution follows the system network.
    """
    if not isinstance(value,str) or not value or len(value)>65536 or any(ord(c)<=32 or ord(c)==127 or c=='\\' for c in value):
        raise MediaError('生成結果URLが不正です')
    try:
        url=urljoin(parent,value); u=urlsplit(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or u.fragment:
            raise ValueError()
        # Parse with the same URL implementation used by the HTTP transport.
        parsed=httpx.URL(url)
        url=str(parsed); target=origin(url); base_origin=origin(cfg['base_url'])
        allowed={origin(v.strip()) for v in cfg.get('result_origins','').split(',') if v.strip()}
        host=target[1]; label=origin_label(url)
    except (ValueError,TypeError,httpx.InvalidURL):
        raise MediaError('生成結果URLが不正です') from None
    if target==base_origin:return url
    if allowed and target not in allowed:
        raise MediaError(f'生成結果URLの許可先外: {label}')
    # Prevent obvious localhost/link-local/metadata access by default, while
    # allowing private LAN backends. Explicit trusted origins may override.
    if target not in allowed:
        normalized=host.rstrip('.').lower()
        special=normalized=='localhost' or normalized.endswith('.localhost') or normalized=='metadata.google.internal'
        try:
            addr=ipaddress.ip_address(normalized)
            if isinstance(addr,ipaddress.IPv6Address) and addr.ipv4_mapped:addr=addr.ipv4_mapped
            special=special or addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast or addr.is_reserved
        except ValueError:
            pass
        if special:raise MediaError(f'生成結果URLは明示的な許可が必要です: {label}')
    return url


def origin_label(url):
    scheme,host,port=origin(url)
    if ':' in host:host=f'[{host}]'
    return f'{scheme}://{host}:{port}'


async def download_result(cfg, value, parent, headers, dest, limit):
    # New client per hop: no cookies or Authorization passed across origins.
    # Once a redirect leaves the API origin, do not reattach its credentials.
    credentials=True
    for hop in range(MAX_REDIRECTS+1):
        url=result_url(value,parent,cfg)
        label=origin_label(url)
        credentials=credentials and origin(url)==origin(cfg['base_url'])
        LOG.info('Media result GET %s',label)
        try:
            async with client_for(url,cfg['timeout']) as downloader:
                async with downloader.stream('GET',url,headers=headers if credentials else {},follow_redirects=False) as r:
                    if r.status_code in (301,302,303,307,308):
                        if hop==MAX_REDIRECTS:raise MediaError(f'生成結果URLのリダイレクト上限超過: {label}')
                        value=r.headers.get('location');parent=url
                        if not value:raise MediaError(f'生成結果URLのリダイレクト先がありません: {label}')
                        continue
                    if not 200<=r.status_code<300:
                        raise MediaError(f'生成結果取得 HTTP {r.status_code}: {label}')
                    return await read_response(r,limit,dest)
        except httpx.HTTPError as e:
            # Do not expose signed URL path/query, raw exceptions or API keys.
            raise MediaError(f'生成結果取得失敗 ({type(e).__name__}): {label}') from None
    raise MediaError('生成結果URLのリダイレクト上限超過')

async def generate(cfg, kind, prompt, refs, work, update):
    base=cfg['base_url']; h={'Authorization':'Bearer '+cfg['api_key']} if cfg['api_key'] else {}
    model=cfg['video_model'] if kind=='video' else (cfg['edit_model'] or cfg['image_model'] if kind=='edit' else cfg['image_model'])
    if not model: raise MediaError('生成モデルが未設定です')
    payload={'model':model,'prompt':prompt}
    size=cfg['video_size'] if kind=='video' else cfg['image_size']
    if size: payload['size']=size
    if kind=='video' and cfg['video_seconds']:payload['seconds']=str(cfg['video_seconds'])
    if kind!='video':payload.update(n=1,response_format='url')
    async with client_for(base,cfg['timeout']) as client:
        if kind=='video':
            # Gateway's test client uses multipart, including for text-only requests.
            files=[(k,(None,str(v))) for k,v in payload.items()]
            raw=work/'download.bin'
            with ExitStack() as stack:
                if refs:files.append(('input_reference',('reference.png',stack.enter_context(refs[0].open('rb')),'image/png')))
                ct=await request(client,'POST',base+'/videos',h,limit=MAX_VIDEO,dest=raw,files=files)
            with raw.open('rb') as f:prefix=f.read(64).lstrip()
            if ct.lower().startswith('video/') or (prefix and 'json' not in ct.lower() and not prefix.startswith(b'{')):
                return raw
            if raw.stat().st_size>1024**2:raise MediaError('動画ジョブ応答が大きすぎます')
            obj=json.loads(raw.read_bytes()); ident=obj.get('id')
            if not isinstance(ident,str) or not ident or len(ident)>512:raise MediaError('動画ジョブIDがありません')
            update('running','動画生成中',remote_id=ident)
            endpoint=base+'/videos/'+quote(ident,safe='')
            while True:
                st=str(obj.get('status','')).lower()
                if st in ('completed','succeeded','success'):break
                if st in ('failed','cancelled','canceled','error','expired'):raise MediaError('動画生成終了: '+st)
                progress=obj.get('progress'); update('running','動画生成中',progress=progress if type(progress) in (int,float) and 0<=progress<=100 else None)
                await asyncio.sleep(2)
                body,_=await request(client,'GET',endpoint,h,limit=1024**2);obj=json.loads(body)
            update('running','動画取得中',progress=None)
            await download_result(cfg,obj.get('url') or endpoint+'/content',endpoint+'/',h,raw,MAX_VIDEO)
            return raw
        if kind=='edit':
            field='image[]' if len(refs)>1 else 'image'
            with ExitStack() as stack:
                files=[(field,(f'reference-{i+1}.png',stack.enter_context(p.open('rb')),'image/png')) for i,p in enumerate(refs)]
                body,_=await request(client,'POST',base+'/images/edits',h,limit=MAX_IMAGE*2,data={k:str(v) for k,v in payload.items()},files=files)
        else:
            body,_=await request(client,'POST',base+'/images/generations',h,limit=MAX_IMAGE*2,json=payload)
        obj=json.loads(body); data=obj.get('data')
        if not isinstance(data,list) or not data or not isinstance(data[0],dict):raise MediaError('画像生成結果がありません')
        item=data[0]; raw=work/'download.bin'
        if item.get('url'):
            update('running','画像取得中',progress=None)
            await download_result(cfg,item['url'],base+'/',h,raw,MAX_IMAGE)
        elif item.get('b64_json'):
            # Compatibility with providers that ignore response_format.
            b=base64.b64decode(item['b64_json'],validate=True)
            if len(b)>MAX_IMAGE:raise MediaError('画像サイズ上限超過')
            raw.write_bytes(b)
        else:raise MediaError('画像データがありません')
        return raw

def open_image(path):
    with Image.open(path) as im:
        if im.width*im.height>MAX_PIXELS or im.format not in ('PNG','JPEG','WEBP'):raise MediaError('画像形式または解像度が未対応です')
        if getattr(im,'n_frames',1)!=1:raise MediaError('アニメーション画像は未対応です')
        im.load();return ImageOps.exif_transpose(im).convert('RGBA' if 'A' in im.getbands() or 'transparency' in im.info else 'RGB')

def image_convert(source,target):
    im=open_image(source)
    im.save(target,format='WEBP',lossless=True,method=3)
    if target.stat().st_size>MAX_IMAGE:raise MediaError('変換後画像サイズ上限超過')

def reference_png(source,target):
    open_image(source).save(target,format='PNG')
    if target.stat().st_size>MAX_IMAGE:raise MediaError('参照画像のPNG変換後サイズが上限を超えました')

def run_process(args,cancel,deadline,output=False,target=None,lease_fd=None):
    with open(os.devnull,'wb') as devnull:
        # ffprobe output is limited to stream metadata, not frame data.
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE if output else devnull,stderr=devnull,pass_fds=(lease_fd,) if lease_fd is not None else ())
        try:
            while True:
                if cancel.is_set():raise Cancelled()
                if time.monotonic()>=deadline:raise MediaError('変換タイムアウト')
                if target and target.exists() and target.stat().st_size>MAX_VIDEO:raise MediaError('変換後動画サイズ上限超過')
                try:
                    stdout,_=p.communicate(timeout=.2);return p.returncode,stdout
                except subprocess.TimeoutExpired:pass
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.wait()

def video_convert(source,target,cfg,cancel,deadline,lease_fd=None):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise MediaError('FFmpeg / ffprobe が必要です')
    with source.open('rb') as f:magic=f.read(12)
    if magic.startswith(b'\x1a\x45\xdf\xa3'):fmt='matroska'
    elif magic[4:8] in (b'ftyp',b'moov',b'mdat',b'wide',b'free'):fmt='mov'
    else:raise MediaError('MP4 / WebM / MOV / MKV 以外の動画形式は未対応です')
    inputs=['-protocol_whitelist','file','-f',fmt]
    if fmt=='mov':inputs+=['-enable_drefs','0','-use_absolute_path','0']
    code,out=run_process(['ffprobe','-v','error']+inputs+['-show_entries','format=format_name:stream=codec_type,codec_name,width,height','-of','json',str(source)],cancel,deadline,True,lease_fd=lease_fd)
    if code:raise MediaError('動画ファイルを認識できません')
    info=json.loads(out); streams=info.get('streams',[]);vs=[s for s in streams if s.get('codec_type')=='video'];audio=[s for s in streams if s.get('codec_type')=='audio']
    if not vs or vs[0].get('width',0)*vs[0].get('height',0)>MAX_PIXELS:raise MediaError('動画の解像度が未対応です')
    # ffprobe's matroska,webm demuxer label alone cannot prove a WebM container.
    # Remux compatible codecs to WebM; no lossy re-encoding in that case.
    common=['ffmpeg','-nostdin','-v','error','-y']+inputs+['-i',str(source),'-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-map_chapters','-1']
    attempts=[]
    if vs[0].get('codec_name') in ('vp8','vp9','av1') and all(s.get('codec_name') in ('opus','vorbis') for s in audio): attempts.append(['-c','copy'])
    if cfg.get('gpu'): attempts.append(['-c:v','av1_nvenc','-preset','p4','-cq','25','-b:v','0','-c:a','libopus','-b:a','128k'])
    attempts.append(['-c:v','libvpx-vp9','-crf','25','-b:v','0','-deadline','good','-cpu-used','4','-row-mt','1','-threads','4','-c:a','libopus','-b:a','128k'])
    for opt in attempts:
        code,_=run_process(common+opt+['-f','webm',str(target)],cancel,deadline,target=target,lease_fd=lease_fd)
        if code==0 and target.is_file() and 0<target.stat().st_size<=MAX_VIDEO:return
        target.unlink(missing_ok=True)
    raise MediaError('WebM変換失敗（AV1/VP9）')

async def model_ids(cfg):
    validate(cfg)
    async with client_for(cfg['base_url'],min(20,cfg['timeout'])) as c:
        h={'Authorization':'Bearer '+cfg['api_key']} if cfg['api_key'] else {}
        data,_=await request(c,'GET',cfg['base_url']+'/models',h,limit=2*1024**2)
        return sorted({m['id'] for m in json.loads(data).get('data',[]) if isinstance(m,dict) and isinstance(m.get('id'),str) and 0<len(m['id'])<=512})[:1000]
