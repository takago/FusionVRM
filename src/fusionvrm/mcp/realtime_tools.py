"""Provider adapter for the existing local FastMCP tool registry.

No network listener or reverse connection is needed for this adapter.
"""
import asyncio
import json
import time

# Deliberate allowlist: no profile switching, persistent settings or arbitrary tools.
ALLOWED = frozenset(('get_state','board_show_url','board_show_html','board_show','board_hide',
                     'board_get_state','board_get_text','board_get_html',
                     'generate_motion','list_motions','search_motions','play_motion','stop_motion',
                     'set_expression','reset_expression','look_at','show_message'))

class LocalTools:
    def __init__(self, registry):
        self.registry = registry
        self.names = set()

    async def definitions(self):
        result = []
        for tool in await self.registry.list_tools():
            if tool.name not in ALLOWED:
                continue
            schema = dict(tool.inputSchema)
            # Realtime may generate temporary motions, but not persist files.
            if tool.name == 'generate_motion':
                schema = dict(schema, properties={k:v for k,v in schema.get('properties',{}).items() if k not in ('save','play')})
                schema['additionalProperties'] = False
            description = ('Generate and play a temporary VRMA using the configured Text-to-VRMA API. Duration is ARDY-only.' if tool.name=='generate_motion' else tool.description or tool.name)
            result.append(dict(type='function', name=tool.name, description=description, parameters=schema))
        self.names = {t['name'] for t in result}
        return result

    async def execute(self, item):
        name = item.get('name')
        try:
            if name not in self.names: raise ValueError('unregistered tool')
            raw = item.get('arguments', '')
            if not isinstance(raw,str) or len(raw.encode('utf-8')) > 2*1024*1024: raise ValueError('invalid arguments')
            args = json.loads(raw)
            if not isinstance(args,dict): raise ValueError('arguments must be an object')
            if name == 'generate_motion':
                if 'save' in args or 'play' in args: raise ValueError('persistent motion generation is not allowed')
                args.update(save=False, play=True)
            if name == 'board_show_html' and len(args.get('html','').encode('utf-8')) > 512*1024: raise ValueError('HTML too large')
            result = await asyncio.wait_for(self.registry.call_tool(name,args),130 if name=='generate_motion' else 65)
            # FastMCP returns content blocks, or (content, structured content).
            if isinstance(result,tuple) and len(result)==2:
                result = result[1] if result[1] is not None else result[0]
            if isinstance(result,list):
                result = [b.model_dump(mode='json',exclude_none=True) if hasattr(b,'model_dump') else b for b in result]
            if hasattr(result,'model_dump'): result = result.model_dump(mode='json',exclude_none=True)
            # Controller acknowledgement is not a guarantee of visual correctness.
            output = json.dumps(result,ensure_ascii=False,allow_nan=False)
            if len(output.encode('utf-8')) > 128*1024: raise ValueError('result too large')
            return output
        except asyncio.CancelledError: raise
        except Exception as exc:
            # Never leak endpoint credentials, local paths or exception payloads.
            return json.dumps({'ok':False,'error':type(exc).__name__,'message':'Local tool rejected or failed.'})

class ToolTurns:
    """Execute complete response batches once; return all results before continuing."""
    def __init__(self, tools):
        self.tools=tools; self.seen={}; self.rounds=0

    def reset(self): self.rounds=0

    def collect(self, event):
        r=event.get('response',{})
        if r.get('status')!='completed': return []
        calls=[]
        for item in r.get('output',[]):
            if not isinstance(item,dict) or item.get('type')!='function_call' or item.get('status','completed')!='completed': continue
            cid=item.get('call_id')
            if not isinstance(cid,str) or not cid or cid in self.seen: continue
            self.seen[cid]=None; calls.append(item)
            if len(self.seen)>4096:self.seen.pop(next(iter(self.seen)))
        return calls

    async def outputs(self,calls):
        self.rounds+=1
        deadline=time.monotonic()+150
        for i,item in enumerate(calls):
            if self.rounds>8 or i>=16:
                output=json.dumps({'ok':False,'error':'tool limit reached'})
            else:
                try:output=await asyncio.wait_for(self.tools.execute(item),max(.001,deadline-time.monotonic()))
                except asyncio.TimeoutError:output=json.dumps({'ok':False,'error':'tool batch timeout'})
            yield {'type':'conversation.item.create','item':{'type':'function_call_output','call_id':item['call_id'],'output':output}}
