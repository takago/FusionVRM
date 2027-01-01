"""Gateway Realtime protocol and bounded background WebSocket transport."""
import asyncio
import base64
import json
import queue
import threading
import time
import uuid
from fusionvrm.realtime.response_state import ResponseState, InputActivity, ToolBatch, UnsolicitedState, SessionInput, CameraTurn, ToolDiscovery

from fusionvrm.mcp.tool_diagnostics import LOG
from fusionvrm.network.system_proxy import resolve_proxy
from fusionvrm.realtime.protocol import endpoint, session_update, text_turn, connection_error, INTERRUPTION_INSTRUCTIONS
from fusionvrm.realtime.outbox import Outbox, RecentIds
from fusionvrm.realtime.wakeup import LoopWakeup
from fusionvrm.realtime.session_watchdog import watch_session

class Transport:
    def __init__(self,cfg,key,event,finished,tools=None):
        self.cfg=cfg
        self.key=key
        self.event=event
        self.finished=finished
        self.tools=tools
        self.url=endpoint(cfg['url'],cfg['model'])
        self.out=Outbox()
        self.send_wakeup=LoopWakeup()
        self.stop_event=threading.Event()
        self.notifications=None
        self.playback_state=None
        self.music_playing=None  # optional thread-safe callback for unsolicited responses only
        self.mic_muted=threading.Event()
        self.text_audio_gate=threading.Event()
        self.mic_lock=threading.Lock()
        self.notice_active=False
        if (cfg.get('media_notifications')) and not cfg.get('text_test'):
            from fusionvrm.realtime.events import EventQueue
            self.notifications=EventQueue(on_received=self.notice_received)
        self.proxy,self.proxy_diagnostic=resolve_proxy(self.url)
        self.thread=threading.Thread(target=self.run,daemon=True)
    def notice_received(self, event):
        self.send_wakeup.notify()
        self.event(self,{'type':'local.job_notice_received','event':event})
    def start(self):
        print("Realtime proxy: "+self.proxy_diagnostic,flush=True)
        self.thread.start()
    def stop(self):self.stop_event.set()
    def send(self,event):
        if self.stop_event.is_set():
            if event.get('type') == 'local.text_turn':
                raise RuntimeError('Realtime connection is closing')
            return
        self.out.put_nowait(event)
        self.send_wakeup.notify()
    def cancel_response(self):
        # Private queue command: never sent to the provider.
        self.send({"type":"local.cancel_response"})
    def set_mic_muted(self, muted):
        with self.mic_lock:
            if muted:
                self.mic_muted.set()
                self.out.discard_audio()
                self.send({'type':'local.mic_clear'})
            else:self.mic_muted.clear()
    def set_camera_enabled(self, enabled):
        if self.tools and hasattr(self.tools,'set_camera_enabled'):
            self.tools.set_camera_enabled(enabled)
            self.send_wakeup.notify()
    def audio(self,pcm):
        with self.mic_lock:
            if not self.mic_muted.is_set() and not self.text_audio_gate.is_set():self.send({'type':'input_audio_buffer.append','audio':base64.b64encode(pcm).decode('ascii')})
    def run(self):
        error='切断しました'
        try:asyncio.run(self.connect())
        except Exception as e:error=connection_error(e)+" ["+self.proxy_diagnostic+"]"
        finally:self.finished(self,error)
    async def connect(self):
        self.send_wakeup.bind()
        task=asyncio.create_task(self._exchange())
        try:
            while not task.done() and not self.stop_event.is_set():await asyncio.sleep(.05)
            if task.done():await task
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            self.send_wakeup.close()

    async def _exchange(self):
        from websockets.asyncio.client import connect
        # Apply the desktop proxy resolved on the GUI thread.
        async with connect(self.url,proxy=self.proxy,additional_headers={'Authorization':'Bearer '+self.key},open_timeout=10,close_timeout=1,max_size=4*1024*1024) as ws:
            await self._run_session(ws)

    async def _run_session(self, ws):
        """Run the existing protocol state machine on an open WebSocket."""
        from fusionvrm.mcp.realtime_tools import ToolTurns
        input_state=SessionInput()
        camera_state=CameraTurn()
        discovery_state=ToolDiscovery()
        turns=ToolTurns(self.tools) if self.tools else None
        external=getattr(self.tools,"external_tools",None)
        discovery_state.published_config=external.configuration_key() if external else None
        discovery_state.definitions=await self.tools.definitions() if self.tools else None
        tool_batch=ToolBatch()
        # Keep audio turn ownership stable across camera toggles.
        controlled_audio=not self.cfg.get('text_test') and (self.cfg.get('client_audio_turns') or self.notifications is not None or bool(getattr(self.tools,'camera_request',None)) or any(d.get('name')=='camera_capture' for d in (discovery_state.definitions or [])))
        tool_update_lock=asyncio.Lock()
        from fusionvrm.vision.protocol import CameraHistory,operation_status
        image_waiters={}
        camera_history=CameraHistory()
        camera_lock=asyncio.Lock()
        camera_tasks=set()
        async def exchange_item(event):
            future=asyncio.get_running_loop().create_future()
            key=event['event_id']
            image_waiters[key]=(event,future)
            try:
                await ws.send(json.dumps(event))
                return await asyncio.wait_for(future,12)
            finally:image_waiters.pop(key,None)
        done_ids=RecentIds()
        created_ids=RecentIds()
        transcription_ids=RecentIds()
        async def send_tool_image(event,manual=False):
            wire={k:v for k,v in event.items() if k!='local_camera'}
            accepted=False
            reason=None
            try:
                async with camera_lock:
                    if not manual and not getattr(self.tools,'camera_enabled',True):
                        reason='camera_disabled'
                        return False
                    camera_state.for_next=False
                    accepted=await camera_history.replace(wire,exchange_item)
                    reason=camera_history.error
                    if accepted:camera_state.for_next=manual
                    LOG.add(source,'カメラ画像受付',item_id=wire['item']['id'],accepted=accepted,manual=manual)
                return accepted
            except asyncio.TimeoutError:
                reason='timeout'
                return False
            except Exception:
                reason='transport_error'
                return False
            finally:
                if not accepted:schedule_cleanup()
                self.event(self,{'type':'local.camera_attachment','event_id':event['event_id'],'accepted':accepted,'reason':reason})
        if self.tools and getattr(self.tools,'camera_request',None):self.tools.image_sender=send_tool_image
        source=('text' if self.cfg.get('text_test') else 'audio')+':'+uuid.uuid4().hex[:8]
        interrupted=RecentIds()
        response_state = ResponseState()
        user_interrupted = False
        cancel_pending_create = False
        committed_voice=set()
        cancelled_voice=RecentIds()
        cancelled_terminal=RecentIds()
        discard_wait=set()
        clear_ack=asyncio.Event()
        activity=InputActivity(quiet_since=time.monotonic())
        unsolicited=UnsolicitedState()
        touch_ids=RecentIds()
        touch_items=RecentIds()
        start_timeout=float(self.cfg.get('response_start_timeout',45))
        idle_timeout=float(self.cfg.get('response_idle_timeout',120))
        async def refresh_camera_tools(initial=False,force=False):
            async with tool_update_lock:
                enabled=getattr(self.tools,'camera_enabled',None)
                if not initial and (not input_state.ready or (not force and (enabled is None or enabled==discovery_state.published_camera))):return
                if self.tools and (enabled is not None or force):
                    discovery_state.definitions=await self.tools.definitions()
                    enabled=any(d.get('name')=='camera_capture' for d in discovery_state.definitions)
                update=session_update(self.cfg,discovery_state.definitions,controlled_audio=controlled_audio)
                if not initial:
                    # Do not reset VAD, voice, conversation or other session settings.
                    session=update['session']
                    update['session']={k:session[k] for k in ('instructions','tools','tool_choice') if k in session}
                await ws.send(json.dumps(update))
                discovery_state.published_camera=enabled
                if not initial:LOG.add(source,'ツール定義更新',enabled=enabled)
        async def refresh_external_tools():
            ext=getattr(self.tools,'external_tools',None)
            if not ext or not input_state.ready:return
            key=ext.configuration_key()
            if discovery_state.task is None and key!=discovery_state.published_config:
                discovery_state.key=key
                async def discover():
                    candidate=ext.fresh()
                    await candidate.definitions()
                    return candidate
                discovery_state.task=asyncio.create_task(discover())
            if discovery_state.task is None or not discovery_state.task.done():return
            if activity.user_busy or input_state.text_sending or response_state.current_response or response_state.continuation_requested or (tool_batch.task and not tool_batch.task.done()) or (camera_state.turn_task and not camera_state.turn_task.done()):return
            task=discovery_state.task;discovery_state.task=None
            if discovery_state.key!=key:
                await asyncio.gather(task,return_exceptions=True);return
            try:candidate=task.result()
            except Exception:
                discovery_state.published_config=key
                LOG.add(source,'外部MCP更新失敗');return
            self.tools.external_tools=candidate
            await refresh_camera_tools(force=True)
            discovery_state.published_config=key
            LOG.add(source,'外部MCP設定更新',failed_servers=candidate.errors)

        async def request_response(event, *, user_turn=False):
            nonlocal user_interrupted, cancel_pending_create
            await refresh_camera_tools()
            cancel_pending_create=False
            event=dict(event)
            annotate = user_turn and user_interrupted
            if annotate:
                response=dict(event.get('response',{}))
                # response.instructions replaces session instructions, so retain the complete current prompt.
                instructions=response.get('instructions') or session_update(self.cfg,discovery_state.definitions,controlled_audio=controlled_audio)['session']['instructions']
                response['instructions']=instructions+'\n'+INTERRUPTION_INSTRUCTIONS
                event['response']=response
            event.setdefault('event_id','evt_'+uuid.uuid4().hex)
            response_state.request_id=event['event_id']
            response_state.continuation_requested=True
            response_state.response_deadline=time.monotonic()+start_timeout
            await ws.send(json.dumps(event))
            if annotate:user_interrupted=False
        input_state.modality=['text'] if self.cfg.get('text_test') else ['audio']
        async def cleanup_camera():
            async with camera_lock:
                if camera_state.for_next or not camera_history.item_id:return True
                item_id=camera_history.item_id
                try:ok=await camera_history.clear(exchange_item)
                except Exception:ok=False
                LOG.add(source,'カメラ画像削除',item_id=item_id,accepted=ok)
                if not ok:
                    self.event(self,{'type':'error','error':{'message':'旧カメラ画像を削除できません．古い画像の再利用を防ぐため再接続してください．'}})
                    await ws.close(code=1011,reason='camera history cleanup failed')
                return ok
        def schedule_cleanup():
            if camera_history.item_id and not camera_state.for_next and (camera_state.cleanup_task is None or camera_state.cleanup_task.done()):
                camera_state.cleanup_task=asyncio.create_task(cleanup_camera())
        async def wait_cleanup():
            if camera_state.cleanup_task is not None:return await asyncio.shield(camera_state.cleanup_task)
            return True
        async def start_audio_turn():
            # Wait for a previous turn to finish (non-interrupt mode), and for deletion ACK.
            while response_state.current_response or (tool_batch.task and not tool_batch.task.done()) or response_state.continuation_requested:
                await asyncio.sleep(.01)
            schedule_cleanup()
            if not await wait_cleanup():return
            if camera_tasks:await asyncio.gather(*list(camera_tasks),return_exceptions=True)
            schedule_cleanup()
            if not await wait_cleanup():return
            if turns:turns.reset()
            camera_state.for_next=False
            await request_response({'type':'response.create','response':{'output_modalities':input_state.modality}},user_turn=True)
            LOG.add(source,'音声応答生成要求')
        async def complete(calls, playback_gate=None):
            if playback_gate is not None:
                deadline=time.monotonic()+float(self.cfg.get('preamble_timeout',30))
                while not playback_gate.is_set() and time.monotonic()<deadline:
                    await asyncio.sleep(.02)
                if not playback_gate.is_set():
                    LOG.add(source,'作業前音声の再生確認タイムアウト')
                    for item in calls:
                        cid=item['call_id']
                        await ws.send(json.dumps({'type':'conversation.item.create','item':{'type':'function_call_output','call_id':cid,'output':json.dumps({'ok':False,'error':'preamble_playback_timeout','retryable':False})}}))
                        tool_batch.sent.add(cid)
                    turns.final_requested=True
                    self.event(self,{'type':'local.tool_failed'})
                    await request_response({'type':'response.create','response':{'output_modalities':input_state.modality,'tool_choice':'none'}})
                    return
                LOG.add(source,'作業前音声の再生待ち完了')
            start=time.monotonic()
            for item in calls:LOG.add(source,'実行要求',name=item.get('name'),call_id=item.get('call_id'),arguments=item.get('arguments'))
            async for output in turns.outputs(calls):
                LOG.add(source,'実行結果',call_id=output['item']['call_id'],output=output['item']['output'],elapsed_ms=round((time.monotonic()-start)*1000))
                start=time.monotonic()
                if self.stop_event.is_set():return
                await ws.send(json.dumps(output))
                tool_batch.sent.add(output['item']['call_id'])
                LOG.add(source,'結果送信',call_id=output['item']['call_id'])
            if not self.stop_event.is_set():
                if not await wait_cleanup():return
                response={'output_modalities':input_state.modality}
                if turns.final_requested:
                    return
                was_recovering=turns.recovering
                outcome=turns.finish_batch()
                if outcome=='retry':
                    self.event(self,{'type':'local.tool_retry','attempt':turns.retries})
                    if turns.wait_busy:await asyncio.sleep(.5)
                elif outcome=='failed':
                    self.event(self,{'type':'local.tool_failed'})
                elif was_recovering:
                    self.event(self,{'type':'local.tool_recovered'})
                if turns.rounds>=8 or turns.terminal or turns.camera_repeated:
                    response['tool_choice']='none'
                    turns.final_requested=True
                await request_response({'type':'response.create','response':response})
                LOG.add(source,'応答継続要求',round=turns.rounds,tool_choice=response.get('tool_choice','auto'))
        async def abort_pending():
            if tool_batch.task is None or tool_batch.task.done():return False
            task=tool_batch.task
            calls=tool_batch.calls
            sent=tool_batch.sent
            tool_batch.task=None
            tool_batch.calls=[]
            tool_batch.sent=set()
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            for item in calls:
                cid=item['call_id']
                if cid not in sent:
                    await ws.send(json.dumps({'type':'conversation.item.create','item':{'type':'function_call_output','call_id':cid,'output':json.dumps({'ok':False,'error':'cancelled by user','completion':'unknown','retryable':False,'message':'Execution may already have started. Check existing job or result before retrying.'})}}))
            return True
        async def receive():
            nonlocal user_interrupted, cancel_pending_create
            async for raw in ws:
                e=json.loads(raw)
                if e.get('type')=='session.created':
                    if e.get('session',{}).get('type')!='realtime':raise ValueError('ASR-only model')
                    await refresh_camera_tools(initial=True)
                kind=e.get('type')
                if kind in ('input_audio_buffer.speech_started','input_audio_buffer.speech_stopped','conversation.item.input_audio_transcription.completed','response.created','response.done'):
                    activity.idle_since=None
                    activity.idle_reported=False
                if kind=='session.updated':input_state.ready=True
                # Gateway emits item.deleted (not transcription.completed) for
                # empty STT. Only the matching audio item may end a voice turn.
                ident=e.get('item_id')
                speech=kind in ('input_audio_buffer.speech_started','input_audio_buffer.speech_stopped')
                terminal=kind in ('conversation.item.input_audio_transcription.completed','conversation.item.input_audio_transcription.failed')
                committed=kind=='input_audio_buffer.committed'
                if kind=='input_audio_buffer.cleared':
                    if input_state.clearing_voice:clear_ack.set()
                    elif not committed_voice:
                        activity.user_busy=False;activity.user_deadline=None;activity.user_phase=None;input_state.voice_id=None;activity.quiet_since=time.monotonic()
                if (speech or committed) and input_state.clearing_voice:
                    if ident and ident not in cancelled_terminal:
                        cancelled_voice.add(ident)
                        if committed:
                            committed_voice.add(ident);discard_wait.add(ident)
                    continue
                if committed and ident:
                    if ident in cancelled_terminal:continue
                    committed_voice.add(ident)
                    if ident in cancelled_voice:
                        discard_wait.add(ident)
                        continue
                if speech and ident and ident in cancelled_voice:continue
                if kind in ('conversation.item.added','conversation.item.done','conversation.item.created') and (e.get('item') or {}).get('id') in cancelled_voice:continue
                if terminal and not ident and input_state.clearing_voice:
                    if kind.endswith('.completed') and (e.get('transcript') or '').strip():
                        LOG.add(source,'音声入力取り消し失敗：item_id がありません')
                        discard_wait.add(None)
                    continue
                if terminal and ident and (ident in cancelled_voice or input_state.clearing_voice):
                    cancelled_voice.add(ident)
                    if ident in cancelled_terminal:continue
                    cancelled_terminal.add(ident)
                    committed_voice.discard(ident)
                    if kind.endswith('.completed') and (e.get('transcript') or '').strip():
                        # clear cannot cancel an already committed STT request.
                        # Remove its history entry before allowing the text turn.
                        discard_wait.add(ident)
                        await ws.send(json.dumps({'type':'conversation.item.delete','item_id':ident}))
                    else:discard_wait.discard(ident)
                    continue
                if kind=='conversation.item.deleted' and ident and ident in cancelled_voice:
                    cancelled_terminal.add(ident)
                    committed_voice.discard(ident);discard_wait.discard(ident)
                    continue
                if self.mic_muted.is_set() and (speech or terminal):
                    if terminal and ident:committed_voice.discard(ident)
                    continue
                if speech or (committed and ident):
                    activity.user_busy=True
                    activity.quiet_since=time.monotonic()
                    if kind.endswith('speech_started') or activity.user_phase!='listen':input_state.auto_response_seen=False
                    if ident:
                        input_state.voice_id=ident
                    activity.user_phase='listen' if kind.endswith('speech_started') else 'recognize'
                    activity.user_deadline=activity.quiet_since+float(self.cfg.get('speech_timeout',120) if activity.user_phase=='listen' else self.cfg.get('recognition_timeout',30))
                voice_deleted=kind=='conversation.item.deleted' and ident and (ident==input_state.voice_id or ident in committed_voice)
                stale_terminal=bool(self.cfg['interrupt'] and terminal and ident and input_state.voice_id and ident!=input_state.voice_id)
                if terminal or voice_deleted:
                    if ident:committed_voice.discard(ident)
                    if not ident or not input_state.voice_id or ident==input_state.voice_id:
                        activity.user_busy=False
                        activity.user_deadline=None
                        activity.user_phase=None
                        input_state.voice_id=None
                        activity.quiet_since=time.monotonic()
                    if voice_deleted:
                        LOG.add(source,'空の音声認識結果を破棄',item_id=ident)
                        if not activity.user_busy:self.event(self,{'type':'local.input_expired'})
                        continue
                if kind=='conversation.item.deleted':e=dict(e,local_unrelated_delete=True)
                if kind.startswith('response.') and kind not in ('response.created','response.done') and e.get('response_id') in interrupted:continue
                if image_waiters:
                    for request,future in list(image_waiters.values()):
                        status=operation_status(e,request)
                        if status and not future.done():future.set_result(status)
                    if any(operation_status(e,request) for request,_ in image_waiters.values()):continue
                if turns and kind=='session.created':LOG.add(source,'ツール定義送信',count=len(discovery_state.definitions),names=[d['name'] for d in discovery_state.definitions])
                if turns and kind=='session.updated':
                    remote=e.get('session',{}).get('tools')
                    LOG.add(source,'session.updated受信',tools_returned=len(remote) if isinstance(remote,list) else '未提示')
                if kind=='error':
                    err=e.get('error') or {}
                    # Match explicit request errors; some compatible servers omit event_id.
                    if response_state.continuation_requested and (err.get('event_id')==response_state.request_id or (not err.get('event_id') and not response_state.current_response)):
                        response_state.clear_request()
                        unsolicited.notice_requested=False
                        self.notice_active=False
                        unsolicited.touch_pending=None
                    if self.cfg.get('text_test') and response_state.current_response:
                        interrupted.add(response_state.current_response)
                        response_state.current_response=None
                        response_state.response_deadline=None
                if response_state.current_response and e.get('response_id')==response_state.current_response and kind.startswith('response.'):
                    response_state.response_deadline=time.monotonic()+idle_timeout
                if turns and kind=='error':
                    LOG.add(source,'サーバエラー',code=(e.get('error') or {}).get('code'),error_type=(e.get('error') or {}).get('type'))
                    if self.cfg.get('text_test'):
                        if response_state.current_response:interrupted.add(response_state.current_response)
                        if tool_batch.task and not tool_batch.task.done():tool_batch.task.cancel()
                if turns and kind=='response.done':LOG.add(source,'response.done',status=e.get('response',{}).get('status'),response_id=e.get('response',{}).get('id'))
                if kind=='response.created':
                    rid=e.get('response',{}).get('id')
                    if rid and rid in created_ids:continue
                    if rid:created_ids.add(rid)
                    if not response_state.continuation_requested and ((tool_batch.task and not tool_batch.task.done()) or camera_tasks or controlled_audio):
                        # An unsolicited response while a tool is awaiting image ACK
                        # must not cancel the tool or play duplicate output.
                        if rid:interrupted.add(rid)
                        cancel={'type':'response.cancel'}
                        if rid:cancel['response_id']=rid
                        await ws.send(json.dumps(cancel))
                        LOG.add(source,'予期しない応答を中断',response_id=rid)
                        continue
                    if not controlled_audio and activity.user_phase in ('recognize','auto_response'):
                        input_state.auto_response_seen=True
                        activity.user_busy=False
                        activity.user_deadline=None
                        activity.user_phase=None
                        input_state.voice_id=None
                    cancel_on_arrival=cancel_pending_create and response_state.continuation_requested
                    cancel_pending_create=False
                    response_state.current_response=rid
                    response_state.continuation_requested=False
                    camera_state.for_next=False
                    response_state.request_id=None
                    response_state.response_deadline=time.monotonic()+idle_timeout
                    if cancel_on_arrival and rid:
                        interrupted.add(rid)
                        await ws.send(json.dumps({'type':'response.cancel','response_id':rid}))
                        continue

                    if unsolicited.notice_requested:unsolicited.notice_response=rid;unsolicited.notice_requested=False
                    if unsolicited.touch_pending is not None:
                        if rid:touch_ids.add(rid)
                        e=dict(e,local_touch=True,local_touch_emotion=unsolicited.touch_pending)
                        unsolicited.touch_pending=None
                    LOG.add(source,'response.created',response_id=rid)
                if kind=='input_audio_buffer.speech_started' and self.cfg['interrupt']:
                    if (response_state.current_response or response_state.continuation_requested or
                            (tool_batch.task and not tool_batch.task.done()) or
                            (self.playback_state and self.playback_state()[0])):
                        user_interrupted=True
                    unsolicited.notice_requested=False
                    self.notice_active=False
                    unsolicited.touch_pending=None
                    if camera_state.turn_task and not camera_state.turn_task.done():camera_state.turn_task.cancel()
                    if response_state.current_response:interrupted.add(response_state.current_response)
                    await abort_pending()
                    if response_state.current_response or response_state.continuation_requested:
                        cancel={'type':'response.cancel'}
                        if response_state.current_response:cancel['response_id']=response_state.current_response
                        if controlled_audio and response_state.current_response:
                            await ws.send(json.dumps(cancel))
                    if controlled_audio and response_state.continuation_requested and not response_state.current_response:cancel_pending_create=True
                    if not controlled_audio:response_state.clear()
                    schedule_cleanup()
                    if turns and not controlled_audio:turns.reset()
                    if controlled_audio and getattr(self,'text_interrupt_ack',False):
                        gate=threading.Event();truncations=[]
                        self.event(self,dict(e,local_voice_ack=gate,local_voice_truncations=truncations))
                        deadline=time.monotonic()+float(self.cfg.get('text_takeover_timeout',8))
                        while not gate.is_set() and time.monotonic()<deadline:await asyncio.sleep(.01)
                        if not gate.is_set():
                            await ws.close(code=1011,reason='voice interruption playback boundary unavailable');return
                        for item in truncations:
                            if item.get('item_id') not in touch_items:await ws.send(json.dumps(item))
                        continue
                if kind=='conversation.item.input_audio_transcription.completed' and stale_terminal:
                    # A newer onset owns the current turn. Do not launch an obsolete
                    # camera/tool-assisted response or change the newer turn state.
                    continue
                if kind=='conversation.item.input_audio_transcription.completed':
                    if controlled_audio and (e.get('transcript') or '').strip():
                        ident=e.get('item_id')
                        if not ident or ident not in transcription_ids:
                            if ident:transcription_ids.add(ident)
                            if camera_state.turn_task and not camera_state.turn_task.done():camera_state.turn_task.cancel()
                            camera_state.turn_task=asyncio.create_task(start_audio_turn())
                    elif not controlled_audio:
                        if turns:turns.reset()
                        if not self.cfg.get('text_test') and (e.get('transcript') or '').strip() and not response_state.current_response and not input_state.auto_response_seen:
                            activity.user_busy=True
                            activity.user_phase='auto_response'
                            activity.user_deadline=time.monotonic()+start_timeout
                        input_state.auto_response_seen=False
                event_rid=e.get('response_id') or (e.get('response') or {}).get('id')
                if event_rid and event_rid in touch_ids:
                    e=dict(e,local_touch=True)
                    item_id=e.get('item_id') or (e.get('item') or {}).get('id')
                    if item_id:touch_items.add(item_id)
                if kind=='response.done':
                    activity.quiet_since=time.monotonic()
                    rid=e.get('response',{}).get('id')
                    if rid and rid in done_ids:continue
                    if rid:done_ids.add(rid)
                    if rid in interrupted:
                        # A completed response can race cancellation and contain unexecuted calls.
                        # Close those calls, without invoking tools or claiming execution.
                        for call in e.get('response',{}).get('output',[])[:16]:
                            if turns and isinstance(call,dict) and call.get('type')=='function_call' and call.get('status','completed')=='completed' and call.get('call_id') and call['call_id'] not in turns.seen:
                                turns.seen[call['call_id']]=None
                                if len(turns.seen)>4096:turns.seen.pop(next(iter(turns.seen)))
                                await ws.send(json.dumps({'type':'conversation.item.create','item':{'type':'function_call_output','call_id':call['call_id'],'output':json.dumps({'ok':False,'error':'interrupted_before_execution','retryable':False})}}))
                        if rid==response_state.current_response:response_state.clear()
                        if unsolicited.notice_response==rid:unsolicited.notice_response=None;self.notice_active=False
                        self.event(self,e)
                        continue
                    if response_state.current_response and rid!=response_state.current_response:continue
                    if rid==response_state.current_response:response_state.current_response=None;response_state.response_deadline=None
                if kind=='response.done' and e.get('local_touch'):
                    # An isolated reaction must never enter the normal tool loop.
                    response_state.clear_request()
                    self.event(self,e)
                    continue
                if kind=='response.done' and unsolicited.notice_response and e.get('response',{}).get('id')==unsolicited.notice_response:
                    unsolicited.notice_response=None
                    self.notice_active=False
                    self.event(self,{'type':'local.job_notice_status','message':'通知応答終了: '+str(e.get('response',{}).get('status'))})
                    # Never dispatch local tool calls from a notification.
                    if any(x.get('type')=='function_call' for x in e.get('response',{}).get('output',[])):
                        for x in e['response']['output']:
                            if x.get('type')=='function_call' and x.get('call_id'):
                                await ws.send(json.dumps({'type':'conversation.item.create','item':{'type':'function_call_output','call_id':x['call_id'],'output':'{"ok":false,"error":"notification tools disabled"}'}}))
                        self.event(self,{'type':'local.job_notice_status','message':'通知のツール呼び出しを拒否しました'})
                    response_state.clear_request()
                    self.event(self,e)
                    continue
                if turns and kind=='response.done' and e.get('response',{}).get('id') not in interrupted:
                    calls=turns.collect(e)
                    if calls and turns.final_requested:
                        self.event(self,{'type':'error','error':{'message':'最終回答要求後もツール呼び出しが続きました．反復を防ぐため接続を終了します．'}})
                        await ws.close(code=1011,reason='tool limit ignored')
                        return
                    if calls:
                        if tool_batch.task and not tool_batch.task.done():tool_batch.task.cancel()
                        e=dict(e,local_tools_pending=not turns.final_requested)
                        playback_gate=None
                        if self.cfg.get('local_preamble_gate') and 'audio' in input_state.modality and any(i.get('name')!='get_current_time' for i in calls):
                            playback_gate=threading.Event()
                            e['local_playback_gate']=playback_gate
                        self.event(self,e)
                        async def guarded_complete(batch,gate):
                            try:await complete(batch,gate)
                            except asyncio.CancelledError:
                                LOG.add(source,'ツール処理中断')
                                raise
                            except Exception as exc:
                                LOG.add(source,'結果送信失敗',error_type=type(exc).__name__)
                                await ws.close(code=1011,reason='local tool output failed')
                                raise
                        tool_batch.calls=calls
                        tool_batch.sent=set()
                        response_state.continuation_requested=False
                        tool_batch.task=asyncio.create_task(guarded_complete(calls,playback_gate))
                        continue
                if kind=='response.done':
                    response_state.clear_request()
                    schedule_cleanup()
                self.event(self,e)
        async def send():
            nonlocal user_interrupted, cancel_pending_create
            async def dispatch_notice():
                if self.stop_event.is_set() or not self.notifications or not input_state.ready or self.playback_state is None:return
                now=time.monotonic()
                event=self.notifications.peek()
                if not event or activity.user_busy or now-activity.quiet_since<.7 or response_state.continuation_requested or (camera_state.turn_task and not camera_state.turn_task.done()) or (tool_batch.task and not tool_batch.task.done()) or camera_tasks or (camera_state.cleanup_task and not camera_state.cleanup_task.done()) or camera_history.item_id:return
                playing,ui_ready=self.playback_state()
                if not ui_ready:return
                if response_state.current_response or playing or (self.music_playing and self.music_playing()) or now-unsolicited.last_notice<.7:return
                if not self.notifications.take(event):return
                from fusionvrm.realtime.events import notification_request
                if turns:turns.reset()
                unsolicited.notice_requested=True
                unsolicited.last_notice=now
                self.notice_active=True
                self.event(self,{'type':'local.job_notice_status','message':'通知開始: '+event.source+' / '+event.priority,'stage':'start','priority':event.priority})
                await request_response(notification_request(event,self.cfg['instructions']))
            def text_block_reason():
                if not input_state.ready:return 'session_not_ready'
                if response_state.current_response:return 'response_active'
                if response_state.continuation_requested:return 'response_requested'
                if tool_batch.task and not tool_batch.task.done():return 'tool_active'
                if camera_state.turn_task and not camera_state.turn_task.done():return 'audio_turn_pending'
                if camera_tasks:return 'camera_active'
                if self.playback_state and self.playback_state()[0]:return 'audio_playing'
                return ''
            while True:
                self.send_wakeup.clear()
                await refresh_camera_tools()
                await refresh_external_tools()
                try:e=self.out.get_nowait()
                except queue.Empty:
                    await dispatch_notice()
                    # Notifications have external playback/quiet-state dependencies.
                    # Preserve their original cadence while pending; otherwise wake on send.
                    pending_notice=bool(self.notifications and self.notifications.peek())
                    if not input_state.ready:
                        # Before session.updated, preserve the original handshake cadence.
                        # A queued UI command must not overtake the server acknowledgement.
                        await asyncio.sleep(.01)
                    else:
                        await self.send_wakeup.wait(.01 if pending_notice else .1)
                    continue
                if e.get('type')=='conversation.item.truncate' and e.get('item_id') in touch_items:continue
                if e.get('type')=='local.touch_reaction':
                    # Optional low-priority reaction. Drop, never queue until later.
                    if self.cfg.get('text_test') or not self.cfg.get('interrupt') or not input_state.ready or activity.user_busy or time.monotonic()-activity.quiet_since<.7 or response_state.current_response or response_state.continuation_requested or (tool_batch.task and not tool_batch.task.done()) or (camera_state.turn_task and not camera_state.turn_task.done()) or camera_tasks or (camera_state.cleanup_task and not camera_state.cleanup_task.done()) or (self.notifications and self.notifications.peek()) or (self.music_playing and self.music_playing()) or not self.playback_state:continue
                    playing,ui_ready=self.playback_state()
                    if playing or not ui_ready or self.out.diagnostics()['control'] or time.monotonic()>e.get('expires',0):continue
                    from fusionvrm.character.touch_reactions import reaction_request
                    request=reaction_request(e,self.cfg['instructions'])
                    if not request:continue
                    unsolicited.touch_pending=e.get('emotion','happy')
                    input_state.modality=['audio']
                    await request_response(request)
                    continue
                if e.get('type')=='local.text_turn':
                    text=e.get('text','').strip()
                    replace=bool(e.get('replace'))
                    request_id=e.get('request_id')
                    def result(kind, **data):
                        self.event(self,{'type':'local.text_'+kind,'request_id':request_id,**data})
                    reason=('session_not_ready' if not input_state.ready else '') or ('empty' if not text else '') or ('' if replace else text_block_reason())
                    if reason:
                        LOG.add(source,'テキスト送信保留',reason=reason)
                        result('rejected',reason=reason)
                        continue
                    input_state.text_sending=True
                    with self.mic_lock:
                        self.text_audio_gate.set()
                        self.out.discard_audio()
                    try:
                        if replace:
                            # Stop local continuation tasks before waiting for the old response.
                            if camera_state.turn_task and not camera_state.turn_task.done():
                                camera_state.turn_task.cancel()
                                await asyncio.gather(camera_state.turn_task,return_exceptions=True)
                            aborted=await abort_pending()
                            deadline=time.monotonic()+float(self.cfg.get('text_takeover_timeout',8))
                            cancelled=set()
                            # Wait for response.created if response.create is still in flight.
                            # Never send a new create while a previous response can still arrive.
                            while response_state.current_response or response_state.continuation_requested:
                                rid=response_state.current_response
                                if rid and rid not in cancelled:
                                    interrupted.add(rid);cancelled.add(rid)
                                    await ws.send(json.dumps({'type':'response.cancel','response_id':rid}))
                                if time.monotonic()>=deadline:break
                                await asyncio.sleep(.01)
                            if response_state.current_response or response_state.continuation_requested:
                                result('rejected',reason='interrupt_timeout');continue
                            # The response may have finished with tool calls during the wait.
                            aborted=await abort_pending() or aborted
                            if camera_tasks:
                                remaining=max(.01,deadline-time.monotonic())
                                _,pending=await asyncio.wait(list(camera_tasks),timeout=remaining)
                                if pending:result('rejected',reason='camera_active');continue
                            if cancelled or aborted or (self.playback_state and self.playback_state()[0]) or self.notice_active:
                                user_interrupted=True
                                unsolicited.notice_requested=False;self.notice_active=False;unsolicited.touch_pending=None
                                event={'type':'local.response_cancelled','response_id':next(iter(cancelled),None)}
                                if getattr(self,'text_interrupt_ack',False):
                                    gate=threading.Event();truncations=[]
                                    event.update(local_text_ack=gate,local_text_truncations=truncations)
                                    self.event(self,event)
                                    deadline=time.monotonic()+float(self.cfg.get('text_takeover_timeout',8))
                                    while not gate.is_set() and time.monotonic()<deadline:await asyncio.sleep(.01)
                                    if not gate.is_set():result('rejected',reason='interrupt_timeout');continue
                                    for item in truncations:
                                        if item.get('item_id') not in touch_items:await ws.send(json.dumps(item))
                                else:self.event(self,event)
                        schedule_cleanup()
                        if not await wait_cleanup():return
                        reason=text_block_reason()
                        if replace and reason=='audio_playing' and not getattr(self,'text_interrupt_ack',False):reason=''
                        if reason:result('rejected',reason=reason);continue
                        takeover=bool(self.cfg.get('client_audio_turns') or activity.user_busy or input_state.voice_id or committed_voice or discard_wait)
                        if takeover:
                            input_state.clearing_voice=True
                            clear_ack.clear()
                            discard_wait.discard(None)
                            if input_state.voice_id:cancelled_voice.add(input_state.voice_id)
                            for ident in committed_voice:
                                cancelled_voice.add(ident);discard_wait.add(ident)
                            activity.user_busy=False;activity.user_deadline=None;activity.user_phase=None;input_state.voice_id=None
                            input_state.auto_response_seen=False;activity.quiet_since=time.monotonic()
                            LOG.add(source,'テキスト入力を優先：音声入力を取り消し')
                            await ws.send(json.dumps({'type':'input_audio_buffer.clear'}))
                            deadline=time.monotonic()+float(self.cfg.get('text_takeover_timeout',8))
                            while (not clear_ack.is_set() or discard_wait) and time.monotonic()<deadline:
                                await asyncio.sleep(.01)
                            reason='voice_cleanup_pending' if not clear_ack.is_set() or discard_wait else text_block_reason()
                            if reason:
                                LOG.add(source,'テキスト送信保留',reason=reason)
                                self.event(self,{'type':'local.input_expired'})
                                result('rejected',reason=reason)
                                continue
                        else:
                            await ws.send(json.dumps({'type':'input_audio_buffer.clear'}))
                        if turns:turns.reset()
                        item,response=text_turn(text,True)
                        await ws.send(json.dumps(item))
                        input_state.modality=['audio']
                        camera_state.for_next=False
                        result('accepted',text=text)
                        await request_response(response,user_turn=True)
                    finally:
                        input_state.clearing_voice=False
                        input_state.text_sending=False
                        with self.mic_lock:
                            self.out.discard_audio()
                            self.text_audio_gate.clear()
                    continue
                if e.get('type')=='local.mic_clear':
                    activity.user_deadline=None
                    activity.user_phase=None
                    activity.user_busy=False
                    input_state.voice_id=None
                    activity.quiet_since=time.monotonic()
                    await ws.send(json.dumps({'type':'input_audio_buffer.clear'}))
                    continue
                if self.out.is_audio(e) and self.mic_muted.is_set():continue
                if e.get('type')=='local.interruption_context':
                    user_interrupted=True
                    continue
                if e.get('type')=='local.cancel_response':
                    if response_state.current_response or response_state.continuation_requested or (tool_batch.task and not tool_batch.task.done()) or (self.playback_state and self.playback_state()[0]):user_interrupted=True
                    unsolicited.notice_requested=False
                    self.notice_active=False
                    unsolicited.touch_pending=None
                    # Cancel a running local batch and close outstanding function
                    # calls with explicit error results, without requesting follow-up.
                    rid=response_state.current_response
                    if camera_state.turn_task and not camera_state.turn_task.done():camera_state.turn_task.cancel()
                    if rid:interrupted.add(rid)
                    aborted=await abort_pending()
                    # A completed server response awaiting local tools needs
                    # no server cancel unless a continuation was requested.
                    if rid:
                        await ws.send(json.dumps({'type':'response.cancel','response_id':rid}))
                    elif response_state.continuation_requested:
                        cancel_pending_create=True
                    elif not aborted:
                        await ws.send(json.dumps({'type':'response.cancel'}))
                    if activity.user_busy:
                        activity.user_busy=False
                        activity.user_deadline=None
                        activity.user_phase=None
                        input_state.voice_id=None
                        activity.quiet_since=time.monotonic()
                        self.out.discard_audio()
                        await ws.send(json.dumps({'type':'input_audio_buffer.clear'}))
                    schedule_cleanup()
                    self.event(self,{'type':'local.response_cancelled','response_id':rid})
                    continue
                if e.get('local_camera'):
                    task=asyncio.create_task(send_tool_image(e,manual=True))
                    camera_tasks.add(task)
                    task.add_done_callback(camera_tasks.discard)
                    continue
                if e.get('type')=='conversation.item.create' and e.get('item',{}).get('role')=='user' and not e.get('item',{}).get('id'):
                    if tool_batch.task and not tool_batch.task.done():await abort_pending()
                    schedule_cleanup()
                    if not await wait_cleanup():return
                    if camera_tasks:await asyncio.gather(*list(camera_tasks),return_exceptions=True)
                    schedule_cleanup()
                    if not await wait_cleanup():return
                    if turns:turns.reset()
                if e.get('type')=='response.create':
                    if not await wait_cleanup():return
                    if camera_tasks:await asyncio.gather(*list(camera_tasks),return_exceptions=True)
                    schedule_cleanup()
                    if not await wait_cleanup():return
                    input_state.modality=e.get('response',{}).get('output_modalities',input_state.modality)
                    camera_state.for_next=False
                    await request_response(e)
                    continue
                await ws.send(json.dumps(e))
        tasks=[asyncio.create_task(receive()),asyncio.create_task(send()),asyncio.create_task(watch_session(self, ws, activity=activity, input_state=input_state,
            response_state=response_state, tool_batch=tool_batch, camera_state=camera_state,
            camera_tasks=camera_tasks, interrupted=interrupted, unsolicited=unsolicited,
            source=source, schedule_cleanup=schedule_cleanup))]
        try:
            done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for t in done:t.result()
        finally:
            if discovery_state.task:tasks.append(discovery_state.task)
            if tool_batch.task:tasks.append(tool_batch.task)
            if camera_state.cleanup_task:tasks.append(camera_state.cleanup_task)
            if camera_state.turn_task:tasks.append(camera_state.turn_task)
            tasks.extend(camera_tasks)
            for t in tasks:t.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
