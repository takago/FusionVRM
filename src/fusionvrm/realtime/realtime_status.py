"""GUI-independent Realtime status state; never infer unreported progress."""
import time
from fusionvrm.realtime.receive_progress import ReceiveProgress


def tool_phase(name):
    if name in ('board_show_html', 'board_show_url'):
        return 'board'
    if name in ('board_get_state', 'board_get_text', 'board_get_html'):
        return 'board_read'
    if name == 'generate_motion':
        return 'motion'
    return 'tool'


class RealtimeStatus:
    def __init__(self, publish, clock=time.monotonic):
        self.publish = publish
        self.clock = clock
        self.phase = ''
        self.started = None
        self.response = None
        self.followup = False
        self.retrying = False
        self.tool_failed = False
        self.audio = True
        self.received = ReceiveProgress(clock)

    def set(self, phase, *, new=False):
        if new or self.started is None:
            self.started = self.clock()
        if phase == self.phase and not new:
            return
        self.phase = phase
        self.publish(phase, max(0, self.clock()-self.started))

    def clear(self):
        self.set('')
        self.started = None
        self.followup = False
        self.retrying = False
        self.tool_failed = False
        self.response = None
        self.received.reset()

    def begin(self, audio=True):
        self.clear()
        self.audio = audio
        self.set('think', new=True)

    def event(self, e):
        kind = e.get('type')
        if kind == 'local.tool_retry':
            self.retrying = True
            self.set('retry')
        elif kind == 'local.tool_recovered':
            self.retrying = False
            self.set('answer')
        elif kind == 'local.tool_failed':
            self.retrying = False
            self.tool_failed = True
            self.set('tool_failed')
        elif kind == 'input_audio_buffer.speech_started':
            self.clear()
            self.set('listen', new=True)
        elif kind == 'input_audio_buffer.speech_stopped':
            self.received.reset()
            self.set('recognize', new=True)
        elif kind == 'conversation.item.input_audio_transcription.completed':
            if not self.response:
                self.set('think') if (e.get('transcript') or '').strip() else self.clear()
        elif kind == 'conversation.item.deleted':
            if self.phase in ('listen', 'recognize') and not self.response:
                self.clear()
        elif kind == 'response.created':
            self.response = (e.get('response') or {}).get('id')
            self.set('tool_failed' if self.tool_failed else ('retry' if self.retrying else ('answer' if self.followup else 'think')))
            self.followup = False
        elif kind in ('error', 'conversation.item.input_audio_transcription.failed'):
            self.clear()
            self.set('error', new=True)
        elif kind == 'response.done':
            r = e.get('response') or {}
            if not self.response or r.get('id') != self.response:
                return
            if e.get('local_tools_pending'):
                calls = [i for i in r.get('output', []) if i.get('type') == 'function_call']
                self.set('retry' if self.retrying else (tool_phase(calls[0].get('name')) if len(calls) == 1 else 'tool'))
                self.followup = True
            elif r.get('status') == 'failed':
                self.clear(); self.set('error', new=True)
            else:
                self.clear()
        elif self.response and e.get('response_id') in (None, self.response):
            self.received.event(e)
            if self.retrying or self.tool_failed:
                return
            if kind == 'response.output_item.added':
                item = e.get('item') or {}
                if item.get('type') == 'function_call':
                    self.set(tool_phase(item.get('name')))
            elif kind == 'response.function_call_arguments.delta':
                if e.get('name'):
                    self.set(tool_phase(e['name']))
                elif self.phase not in ('board', 'board_read', 'motion', 'tool'):
                    self.set('tool')
            elif kind == 'response.function_call_arguments.done':
                self.set(tool_phase(e.get('name')))

    def expire_recognition(self, timeout=30):
        # Some servers discard empty audio without emitting transcription.completed.
        if self.phase == 'recognize' and not self.response and self.started is not None and self.clock()-self.started >= timeout:
            self.clear()
            return True
        return False

    def receive_label(self):
        elapsed = 0 if self.started is None else self.clock()-self.started
        return self.received.label(self.phase, elapsed, self.followup)

    def playing(self):
        # Playback can precede a function call or belong to a previous response.
        # Only response.done (or cancellation/error) ends the current turn.
        pass
