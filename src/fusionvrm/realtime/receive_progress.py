"""Count only received Unicode text/argument deltas, never estimate tokens."""
import time

BUSY_PHASES = frozenset(('think','tool','board','board_read','motion','answer','retry','tool_failed'))
DELTA_TYPES = frozenset(('response.output_text.delta','response.text.delta',
    'response.output_audio_transcript.delta','response.audio_transcript.delta',
    'response.function_call_arguments.delta'))

class ReceiveProgress:
    def __init__(self, clock=time.monotonic):
        self.clock=clock
        self.reset()
    def reset(self):
        self.count=0;self.last=None
    def event(self,e):
        if e.get('type') in DELTA_TYPES and isinstance(e.get('delta'),str):
            self.count+=len(e['delta']);self.last=self.clock()
    def label(self,phase,elapsed,waiting_tool=False):
        if phase not in BUSY_PHASES or elapsed<3:return ''
        if waiting_tool:return f'ツール実行待ち：{self.count:,} 文字受信'
        if self.last is None or self.clock()-self.last>=5:return f'サーバ応答待ち：{self.count:,} 文字受信'
        return f'受信中：{self.count:,} 文字'

def tray_state(phase, hidden, playing=False, connected=False, listening=False):
    if phase=='error':return 'error'
    if phase in BUSY_PHASES:return 'busy'
    if playing:return 'speaking'
    if listening or phase in ('listen','recognize'):return 'listening'
    if hidden:return 'hidden'
    return 'connected' if connected else 'idle'
