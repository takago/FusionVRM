"""Opt-in remote MCP tools, exposed as ordinary local Function Calling tools.

Each request uses the configured MCP origin and its own SDK session. No Gateway
extensions, bearer tokens in tool schemas, or remote file uploads are involved.
"""
import asyncio
import copy
import hashlib
import json
import logging
import re
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from asyncjob import JobError
from fusionvrm.media.music_display import DISPLAY_PROPERTIES, display_options

TOOL = re.compile(r'[A-Za-z0-9_.-]{1,128}')
SERVER = re.compile(r'[A-Za-z0-9_-]{1,32}')
MUSIC_DEFAULTS = dict(start='generate_music', status='get_music_status', result='get_music_result', cancel='cancel_music', guide='get_music_guide')
LOCAL = 'fusionvrm_playback'
LOG = logging.getLogger(__name__)


def server_settings(rows):
    if not isinstance(rows, list) or len(rows) > 16:
        raise JobError('外部MCP設定は16件以下のリストにしてください')
    output = []; ids = set()
    for row in rows:
        if not isinstance(row, dict): raise JobError('外部MCP設定が不正です')
        sid = row.get('id', ''); url = row.get('url', ''); key = row.get('api_key', '')
        if not isinstance(sid, str) or not SERVER.fullmatch(sid) or sid in ids:
            raise JobError('MCP IDは重複しない英数字・ハイフン・アンダースコアで指定してください')
        ids.add(sid)
        try:
            u = urlsplit(url); port = u.port
            if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or port == 0 or any(ord(c)<=32 for c in url): raise ValueError()
        except (ValueError, TypeError, AttributeError): raise JobError('MCP URLはHTTP(S)のエンドポイントを指定してください') from None
        if not isinstance(key, str) or len(key)>4096 or any(ord(c)<32 or ord(c)>126 for c in key): raise JobError('MCP APIキーが不正です')
        enabled = row.get('enabled', True); music = row.get('music', False)
        if type(enabled) is not bool or type(music) is not bool: raise JobError('MCP設定が不正です')
        allowed = row.get('tools', [])
        if not isinstance(allowed,list) or len(allowed)>128 or any(not isinstance(n,str) or not TOOL.fullmatch(n) for n in allowed): raise JobError('許可ツール名が不正です')
        mapping = row.get('music_tools', {})
        if not isinstance(mapping,dict) or set(mapping)-set(MUSIC_DEFAULTS): raise JobError('音楽ツール対応が不正です')
        mapping = {**MUSIC_DEFAULTS, **mapping}
        if any(not isinstance(n,str) or not TOOL.fullmatch(n) for n in mapping.values()) or len(set(mapping.values()))!=len(mapping): raise JobError('音楽ツール名が不正です')
        output.append(dict(id=sid,url=url,api_key=key,enabled=enabled,music=music,tools=list(dict.fromkeys(allowed)),music_tools=mapping))
    return output


async def _request(server, method, name=None, arguments=None):
    # SDK imports are lazy, so existing REST-only configurations work as before.
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    from datetime import timedelta
    headers = {'Authorization':'Bearer '+server['api_key']} if server['api_key'] else {}
    async with streamablehttp_client(server['url'], headers=headers, timeout=timedelta(seconds=15), sse_read_timeout=timedelta(seconds=25)) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            if method=='list':
                tools=[]; cursor=None; seen=set()
                for _ in range(10):
                    page=await session.list_tools(cursor=cursor) if cursor else await session.list_tools()
                    tools.extend(page.tools)
                    cursor=getattr(page,'nextCursor',None)
                    if not cursor: return tools[:256]
                    if cursor in seen or len(tools)>256: break
                    seen.add(cursor)
                raise JobError('MCPツール一覧が大きすぎます')
            return await session.call_tool(name, arguments=arguments or {})


async def list_remote(server):
    return await asyncio.wait_for(_request(server,'list'), 25)


async def call_remote(server, name, arguments):
    result = await asyncio.wait_for(_request(server,'call',name,arguments), 30)
    if getattr(result,'isError',False): raise JobError('外部MCPツールの実行に失敗しました')
    data = getattr(result,'structuredContent',None)
    if data is None:
        texts=[c.text for c in result.content if getattr(c,'type',None)=='text']
        if len(texts)==1:
            try: data=json.loads(texts[0])
            except ValueError: data={'text':texts[0]}
        else: data={'text':'\n'.join(texts)}
    if len(json.dumps(data,ensure_ascii=False).encode())>512*1024: raise JobError('外部MCP応答が大きすぎます')
    return data


async def test_connection(server, list_fn=list_remote):
    """Initialize and list tools only; do not call any generation tool."""
    tools = await list_fn(server)
    names = sorted({t.name for t in tools if isinstance(t.name,str) and TOOL.fullmatch(t.name)})
    expected = set(server['tools'])
    if server['music']:
        expected.update(server['music_tools'][k] for k in ('start','status','result','cancel'))
    return names, sorted(expected-set(names))


def function_name(sid,name):
    base='mcp_'+sid.replace('-','_')+'__'+re.sub(r'[^A-Za-z0-9_-]','_',name)
    # Avoid collisions caused by punctuation, truncation, or equivalent server IDs.
    return base[:51]+'_'+hashlib.sha256((sid+'\0'+name).encode()).hexdigest()[:10]


class ExternalTools:
    def __init__(self,manager,*,list_fn=list_remote,call_fn=call_remote):
        self.manager=manager;self.list_fn=list_fn;self.call_fn=call_fn;self.routes={};self.cached=None;self.errors=[]

    def configuration_key(self):
        cfg=self.manager.cfg
        return (getattr(self.manager,"config_revision",0), bool(cfg.get("music_external_enabled")), server_settings(cfg.get("external_mcp_servers",[])))

    def fresh(self):
        return ExternalTools(self.manager,list_fn=self.list_fn,call_fn=self.call_fn)

    async def definitions(self):
        if self.cached is not None: return copy.deepcopy(self.cached)
        rows=server_settings(self.manager.cfg.get('external_mcp_servers',[]))
        active=[r for r in rows if r['enabled']]
        responses=await asyncio.gather(*(self.list_fn(r) for r in active),return_exceptions=True)
        definitions=[]
        for server,tools in zip(active,responses):
            if isinstance(tools,BaseException):
                self.errors.append(server['id']); LOG.warning('External MCP discovery failed: %s (%s)',server['id'],type(tools).__name__); continue
            available={t.name:t for t in tools if isinstance(t.name,str) and TOOL.fullmatch(t.name)}
            m=server['music_tools']; music=server['music'] and self.manager.cfg.get('music_external_enabled')
            ready=music and all(m[k] in available for k in ('start','status','result','cancel'))
            if music and not ready:
                self.errors.append(server['id']); LOG.warning('External MCP music contract incomplete: %s',server['id']); continue
            allowed=set(server['tools'])
            if ready: allowed.update((m['start'],m['guide']))
            # Only the worker may poll or cancel mapped jobs. Never expose a raw
            # generation tool for a music profile whose worker is not enabled.
            if server['music']:
                allowed.difference_update(m[k] for k in ('status','result','cancel'))
                if not ready: allowed.discard(m['start'])
            for name in sorted(allowed & available.keys()):
                tool=available[name]; schema=copy.deepcopy(tool.inputSchema)
                try:
                    if schema.get('type')!='object' or not isinstance(schema.get('properties',{}),dict): continue
                    Draft202012Validator.check_schema(schema)
                except Exception: continue
                is_music=bool(ready and name==m['start'])
                desc=str(tool.description or name)[:10000]
                if is_music:
                    if LOCAL in schema.get('properties',{}): continue
                    schema.setdefault('properties',{})[LOCAL]={'type':'object','properties':{'title':{'type':'string','maxLength':200},'autoplay':{'type':'boolean','description':'True when requested to sing/play; false for creation only.'},**DISPLAY_PROPERTIES},'additionalProperties':False,'description':'Local display and playback settings, not sent to the generator. For new songs normally include visual_html even if visuals were not explicitly requested; omit visuals if the user requests none.'}
                    desc+='\nFusionVRM manages this asynchronous generation automatically. Only call on an explicit music request. Returns a LOCAL task ID immediately. Do not call remote status/result tools, poll, download, or play the result yourself; FusionVRM saves it locally and notifies on completion. Set fusionvrm_playback.autoplay according to the user request. Use the guide tool before unfamiliar prompts. For every new song, normally include fusionvrm_playback.visual_html with non-empty original visuals matching the lyrics, musical style, mood and user request, even if the user has not explicitly requested visuals. This also applies when autoplay=false so the design is saved for later playback. Omit visuals if the user requests none. Freely decide the visual content, type, size, placement and animation. Use live playback and audio analysis data when useful. No particular illustration, layout or visual style is required. Use display_css for layout and typography if desired. Keep the background transparent. Lyrics, seek bar, time display and playback controls are handled exclusively by FusionVRM; do not draw duplicates. No audio element or external resources.'
                fn=function_name(server['id'],name)
                definitions.append(dict(type='function',name=fn,description=desc,parameters=schema))
                self.routes[fn]=(server,name,is_music)
        self.cached=definitions
        return copy.deepcopy(definitions)

    async def execute(self,name,args):
        server,remote,is_music=self.routes[name]
        # Configuration changes take effect on reconnect. Revocation also blocks
        # further calls from an already connected session.
        if server not in server_settings(self.manager.cfg.get('external_mcp_servers',[])) or (is_music and not self.manager.cfg.get('music_external_enabled')):
            raise JobError('外部MCP設定が変更されました．ツール一覧の更新を待ってください')
        if is_music:
            args=dict(args); local=args.pop(LOCAL,{})
            display=display_options(local)
            row=self.manager.submit_mcp_music(server,args,title=local.get('title','オリジナル曲'),autoplay=local.get('autoplay',self.manager.cfg['music_auto_play']),display=display)
            return {'ok':True,'task_id':row['id'],'status':'queued','message':'楽曲生成を受け付けました．完成後は自動保存し通知します．'}
        return await self.call_fn(server,remote,args)
