"""Bounded display transcript and session-wide approximate text token count."""
from collections import deque


def token_units(text):
    # Integer quarter-token units: rough heuristic, independent of chunk boundaries.
    # Actual tokenizers differ; Japanese/other non-ASCII text is ~1 token/character.
    return sum(1 if ord(c) < 128 else 4 for c in text)


class ConversationLog:
    def __init__(self, limit=300):
        self.entries = deque(maxlen=limit)
        self.revision = 0
        self.units = 0
        self.usage = None

    def clear(self):
        self.entries.clear()
        self.units = 0
        self.usage = None
        self.revision += 1

    @property
    def estimated_tokens(self):
        return (self.units + 3) // 4

    def record_usage(self, usage):
        """Latest API-reported response usage, never cumulative across requests."""
        self.usage = None
        if isinstance(usage, dict):
            input_tokens = usage.get('input_tokens')
            output_tokens = usage.get('output_tokens')
            if (type(input_tokens) is int and input_tokens > 0 and
                    type(output_tokens) is int and output_tokens >= 0):
                self.usage = (input_tokens, output_tokens)

    def token_label(self):
        if self.usage is not None:
            return f'直近応答（API）：{sum(self.usage):,} tokens'
        return f'会話トークン数（概算）：{self.estimated_tokens:,}'

    def append_user(self, text):
        text = text.strip()
        if text:
            self.entries.append([None, 'User', text])
            self.units += token_units(text)
            self.usage = None
            self.revision += 1

    def delta(self, response_id, text):
        if not response_id or not text:
            return
        for entry in reversed(self.entries):
            if entry[0] == response_id and entry[1] == 'AI':
                entry[2] += text
                break
        else:
            if not text.strip():
                return
            self.entries.append([response_id, 'AI', text])
        self.units += token_units(text)
        self.usage = None
        self.revision += 1

    def toPlainText(self):
        return '\n\n'.join(f'{role}：{text.strip()}' for _, role, text in self.entries if text.strip())
