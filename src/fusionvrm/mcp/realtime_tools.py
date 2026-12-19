"""Provider adapter for the existing local FastMCP tool registry.

No network listener or reverse connection is needed for this adapter.
"""
import asyncio
import json
import time
import threading
from datetime import datetime
from jsonschema import Draft202012Validator
from urllib.parse import urlsplit

MAX_RETRIES = 2

def failure(code, message, retryable=False):
    return {"ok": False, "error": code, "message": message, "retryable": retryable}

def encode_failure(code, message, retryable=False):
    return json.dumps(failure(code, message, retryable), ensure_ascii=False)

def normalize_result(result, name):
    # Do not forward arbitrary exception strings, paths or credentials.
    if isinstance(result, dict):
        failed = result.get("ok") is False or result.get("isError") is True
        playback = result.get("playback")
        if not failed and isinstance(playback, dict) and playback.get("ok") is False:
            return failure("playback_failed", "Motion playback failed; do not regenerate automatically.")
        if failed:
            if name == "board_show_url" and result.get("error") == "remote_media_failed":
                return failure("remote_media_failed", str(result.get("message", "Remote media fetch failed."))[:200])
            if result.get("accepted") is False and result.get("retryable") is True and result.get("error") == "board loading; retry later":
                return failure("board_busy", "Board is loading; request was not accepted. Retry after a short delay.", True)
            if result.get("accepted") is True and str(result.get("status", "")).startswith("読込失敗"):
                return failure("board_load_failed", "Main document failed to load. Correct the HTML or URL; do not repeat an identical request.", name in ("board_show_html", "board_show_url"))
            return failure("execution_failed", "Tool failed or completion is uncertain; do not repeat automatically.")
        if name == 'generate_motion' and result.get('ok') is True and result.get('status') == 'queued':
            # Keep task metadata, but avoid reciting the external MCP acknowledgement.
            return {k:v for k,v in result.items() if k != 'message'}
    return result


# Deliberate allowlist: no profile switching, persistent settings or arbitrary tools.
ALLOWED = frozenset(('get_state','get_current_pose','board_show_url','board_show_html','board_show','board_hide',
                     'board_get_state','board_get_text','board_get_html','board_list','board_set_opacity','board_show_media',
                     'generate_motion','stop_motion','set_motion_behavior','get_recent_motion_caption',
                     'set_expression','reset_expression','look_at','show_message','design_studio'))

class LocalTools:
    def __init__(self, registry, camera_request=None, media_tools=None, camera_enabled=True, external_tools=None):
        self.registry = registry
        self.media_tools=media_tools;self.media_names=set()
        self.external_tools=external_tools;self.external_names=set()
        self.camera_request=camera_request
        self._camera_enabled=threading.Event()
        self.set_camera_enabled(camera_enabled)
        self.image_sender=None
        self.names = set()
        self.schemas = {}

    @property
    def camera_enabled(self):
        return bool(self.camera_request and self._camera_enabled.is_set())

    def set_camera_enabled(self, enabled):
        if enabled:self._camera_enabled.set()
        else:self._camera_enabled.clear()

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
            description = ('Queue a NEW temporary VRMA for every requested body movement using the configured VRM-Motion-API; playback may begin during generation. Call immediately without a spoken preamble. Respond naturally without narrating tool status or asking the user to wait. A queued result is not playback confirmation. Do not poll or resubmit automatically. Never search for or reuse an installed motion. Preserve direction and speed. For multiple consecutive actions with ARDY, send one segments array of {text,duration} in order with continuous=true; omit duration at the top level. Single action: prompt. For sustained dancing or exercise, use repeat=true with prompt and optional total_duration in seconds (omit until stopped); do not send duration or segments with repeat. stop_motion ends repetition. Songs automatically have singing gestures if enabled, so do not request an extra motion unless asked. Use at most 12 segments.' if tool.name=='generate_motion' else tool.description or tool.name)
            result.append(dict(type='function', name=tool.name, description=description, parameters=schema))
        if self.camera_enabled:
            result.append(dict(type='function',name='camera_capture',description='Your camera is your current visual sense. Capture a new image whenever the user asks what is visible now or refers to an object they are showing. Do not use old camera images to answer questions about the present. Do not capture for unrelated conversation. Requires user permission in FusionVRM Vision. Do not claim to see anything if capture fails. Call once per user turn. After success use the attached image without calling again. The timestamp is capture time, not current time. The image is temporary.',parameters={'type':'object','properties':{},'additionalProperties':False}))
        if self.camera_request:
            result.append(dict(type='function',name='get_current_time',description='Return current local system date and time. Use for time questions, never camera timestamps.',parameters={'type':'object','properties':{},'additionalProperties':False}))
        if self.media_tools:
            extra=self.media_tools.definitions();self.media_names={t['name'] for t in extra};result.extend(extra)
        if self.external_tools:
            extra=await self.external_tools.definitions()
            existing={t['name'] for t in result}
            extra=[t for t in extra if t['name'] not in existing]
            self.external_names={t['name'] for t in extra};result.extend(extra)
        self.names = {t['name'] for t in result}
        self.schemas = {t['name']: t['parameters'] for t in result}
        return result

    async def execute(self, item):
        name = item.get('name')
        try:
            if name=='camera_capture' and not self.camera_enabled:
                return encode_failure('camera_disabled','Local camera is disabled. Do not retry or claim to see it.')
            if name not in self.names:
                return encode_failure('unknown_tool', 'Choose an available tool from the registered definitions.', True)
            raw = item.get('arguments', '')
            if not isinstance(raw,str) or len(raw.encode('utf-8')) > 2*1024*1024:
                return encode_failure('invalid_arguments', 'Arguments must be a JSON string of at most 2 MiB.', True)
            try:
                args = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite number')))
            except json.JSONDecodeError as exc:
                return encode_failure('invalid_json', f'Invalid JSON at line {exc.lineno}, column {exc.colno}. Correct the JSON syntax.', True)
            except ValueError:
                return encode_failure('invalid_json', 'Use finite JSON numbers.', True)
            if not isinstance(args,dict):
                return encode_failure('invalid_arguments', 'Arguments must be a JSON object.', True)
            schema = self.schemas[name]
            props = schema.get('properties', {})
            if set(args) - set(props):
                return encode_failure('unknown_argument', 'Remove arguments not listed in the tool schema.', True)
            errors = list(Draft202012Validator(schema).iter_errors(args))
            if errors:
                err = errors[0]
                field = next(iter(err.path), '')
                field = field if isinstance(field, str) and field in props else 'arguments'
                if err.validator == 'required':
                    missing = [k for k in schema.get('required', []) if k not in args]
                    return encode_failure('missing_argument', 'Required fields: '+', '.join(missing), True)
                return encode_failure('invalid_argument', f'Field {field}: violates schema constraint {err.validator}. Correct according to the tool schema.', True)
            if name in self.external_names:
                try:
                    return json.dumps(await self.external_tools.execute(name,args),ensure_ascii=False,allow_nan=False)
                except Exception:
                    return encode_failure('external_mcp_failed','External MCP operation failed. Check the service or local task list; do not resubmit automatically.')
            if name in self.media_names:
                return json.dumps(self.media_tools.execute(name,args),ensure_ascii=False,allow_nan=False)
            if name=='get_current_time':
                return json.dumps({'ok':True,'datetime':datetime.now().astimezone().isoformat(timespec='seconds')})
            if name=='camera_capture':
                if not self.image_sender:return encode_failure('camera_unavailable','Camera image transport is unavailable.')
                try:
                    event=await asyncio.wait_for(asyncio.wrap_future(self.camera_request()),3)
                    if not self.camera_enabled:return encode_failure('camera_disabled','Local camera permission was revoked.')
                    if not await self.image_sender(event):return encode_failure('image_rejected','Server did not acknowledge the camera image. Do not claim to have seen it.')
                except Exception:
                    return encode_failure('camera_unavailable','Camera access is disabled, camera is not ready, or image input is unsupported.')
                return json.dumps({'ok':True,'message':'Camera image accepted by conversation server. Use image content if supported by the model.'})
            if name == 'generate_motion':
                args.update(save=False, play=True)
            if name == 'board_show_html':
                html = args.get('html','')
                if not isinstance(html,str) or not html.strip() or len(html.encode('utf-8')) > 512*1024:
                    return encode_failure('invalid_html', 'Provide nonempty HTML, at most 512 KiB.', True)
            if name == 'board_show_url':
                try:
                    url = urlsplit(args.get('url',''))
                    valid = url.scheme in ('http','https') and bool(url.hostname) and not url.username and not url.password
                except ValueError:
                    valid = False
                if not valid:
                    return encode_failure('invalid_url', 'Provide a valid HTTP(S) URL without embedded credentials.', True)
            result = await asyncio.wait_for(self.registry.call_tool(name,args),130 if name=='generate_motion' else 65)
            # FastMCP returns content blocks, or (content, structured content).
            if isinstance(result,tuple) and len(result)==2:
                result = result[1] if result[1] is not None else result[0]
            if isinstance(result,list):
                result = [b.model_dump(mode='json',exclude_none=True) if hasattr(b,'model_dump') else b for b in result]
            if hasattr(result,'model_dump'): result = result.model_dump(mode='json',exclude_none=True)
            # Controller acknowledgement is not a guarantee of visual correctness.
            output = json.dumps(normalize_result(result, name),ensure_ascii=False,allow_nan=False)
            if len(output.encode('utf-8')) > 128*1024: raise ValueError('result too large')
            return output
        except asyncio.CancelledError: raise
        except asyncio.TimeoutError:
            return encode_failure('timeout', 'Completion is uncertain after timeout; do not repeat automatically.')
        except Exception:
            return encode_failure('execution_failed', 'Tool failed or completion is uncertain; do not repeat automatically.')

class ToolTurns:
    """Execute complete response batches once; return all results before continuing."""
    def __init__(self, tools):
        self.tools=tools; self.seen={}; self.reset()

    def reset(self):
        self.rounds=0; self.retries=0; self.recovering=False; self.terminal=False; self.final_requested=False
        self.retry_requested=False; self.batch_failed=False; self.wait_busy=False
        self.camera_result=None;self.camera_repeated=False

    def finish_batch(self):
        if self.batch_failed:
            if self.retry_requested and not self.terminal and self.retries < MAX_RETRIES and self.rounds < 8:
                self.retries += 1
                self.recovering = True
                return 'retry'
            self.terminal = True
            self.recovering = False
            return 'failed'
        self.recovering = False
        return 'success' 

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
        self.retry_requested=False; self.batch_failed=False; self.wait_busy=False
        deadline=time.monotonic()+150
        for i,item in enumerate(calls):
            if self.terminal or self.rounds>8 or i>=16:
                output=encode_failure('tool_limit', 'Tool execution limit reached; report failure without further calls.')
            elif item.get('name')=='camera_capture' and not getattr(self.tools,'camera_enabled',True):
                output=encode_failure('camera_disabled','Local camera is disabled. Do not retry or reuse old images.')
            elif item.get('name')=='camera_capture' and self.camera_result is not None:
                self.camera_repeated=True
                output=self.camera_result
            else:
                try:output=await asyncio.wait_for(self.tools.execute(item),max(.001,deadline-time.monotonic()))
                except asyncio.TimeoutError:output=encode_failure('batch_timeout', 'Completion uncertain; do not repeat automatically.')
            result=json.loads(output)
            if item.get('name')=='camera_capture' and self.camera_result is None and not (isinstance(result,dict) and result.get('retryable')):
                self.camera_result=output
                if isinstance(result,dict) and result.get('ok'):
                    self.camera_result=json.dumps({'ok':True,'message':'Already captured for this user turn. Use the attached image now; do not call camera_capture again.'})
            if isinstance(result,dict) and result.get('ok') is False:
                self.batch_failed=True
                if result.get('retryable') is True and not self.terminal and self.retries < MAX_RETRIES and self.rounds < 8:
                    self.retry_requested=True
                    self.wait_busy |= result.get('error') == 'board_busy'
                    result['retry_remaining']=MAX_RETRIES-self.retries
                else:
                    self.terminal=True
                    result['retryable']=False
                    result['retry_remaining']=0
                output=json.dumps(result,ensure_ascii=False)
            yield {'type':'conversation.item.create','item':{'type':'function_call_output','call_id':item['call_id'],'output':output}}
