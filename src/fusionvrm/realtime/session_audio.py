"""Shared audio event handling for normal and diagnostic Realtime sessions."""
import base64
import queue

MAX_PCM_BYTES = 48000 * 120


def decode_audio(event):
    raw = base64.b64decode(event['delta'], validate=True)
    if len(raw) % 2 or len(raw) > MAX_PCM_BYTES:
        raise ValueError('invalid or excessive audio')
    return raw


def write_audio(audio, event, response_id, raw):
    audio.write(raw, response_id=response_id, item_id=event.get('item_id'),
                content_index=event.get('content_index', 0))


def complete_response(audio, response):
    if audio is not None and response.get('status') == 'completed':
        audio.complete_response(response.get('id'))


def interrupt_audio(audio, transport, response_id, log, *, send_event=None):
    ok = True
    if audio:
        for event in audio.interrupt(response_id):
            try:
                (send_event or transport.send)(event)
                if event.get('type') == 'conversation.item.truncate':
                    log(f"会話履歴の切り詰め要求：割り込み（未再生部分または生成途中） / "
                        f"item={event['item_id']} / content={event['content_index']} / "
                        f"連続再生済み {event['audio_end_ms']}ms")
            except queue.Full:
                ok = False
                log('制御送信キュー満杯')
    return ok


def drain_notes(audio, log):
    while True:
        try:
            note = audio.notes.get_nowait()
        except queue.Empty:
            return
        log(note)


def queue_log(diagnostics, outgoing=None):
    d = diagnostics
    q = outgoing
    if not (d['queued_seconds'] >= 1 or d['dropped_seconds'] or
            (q is not None and (q['dropped'] or q['audio'] >= 32))):
        return None
    message = (f"音声キュー: 未再生 {d['queued_seconds']:.1f}秒 / "
               f"最大蓄積 {d['peak_seconds']:.1f}秒 / 自動破棄 {d['dropped_seconds']:.1f}秒")
    if q is not None:
        message += f" / 送信 {q['audio']}件 / 送信破棄 {q['dropped']}件"
    return message


def make_local_tools(owner, config):
    if not config.get('function_calling'):
        return None
    from fusionvrm.mcp.control_server import create_mcp
    from fusionvrm.mcp.realtime_tools import LocalTools
    from fusionvrm.mcp.external import ExternalTools
    return LocalTools(create_mcp(owner.ctl, realtime=True),
                      camera_request=owner.request_vision_capture,
                      media_tools=owner.media_tools,
                      camera_enabled=owner.camera_tool_enabled(),
                      external_tools=ExternalTools(owner.media) if getattr(owner, "media", None) else None)
