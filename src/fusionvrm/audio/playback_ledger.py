"""Track device-format PCM spans without confusing adjacent audio items."""
from collections import deque, OrderedDict
from dataclasses import dataclass

@dataclass
class Record:
    received: int = 0
    played: int = 0
    dropped: int = 0
    prefix: int = 0
    response_completed: bool = False

class PlaybackLedger:
    def __init__(self):
        self.records = OrderedDict()
        self.spans = deque()

    def append(self, key, frames):
        if not frames:return
        r = self.records.setdefault(key, Record())
        start = r.received
        r.received += frames
        if self.spans and self.spans[-1][0] == key and self.spans[-1][1]+self.spans[-1][2] == start:
            k,s,n = self.spans.pop();self.spans.append((k,s,n+frames))
        else:self.spans.append((key,start,frames))
        self.prune()

    def consume(self, frames, played):
        while frames and self.spans:
            key,start,n = self.spans.popleft()
            take = min(n,frames);r = self.records[key]
            if played:
                r.played += take
                if start == r.prefix:r.prefix += take
            else:r.dropped += take
            if take < n:self.spans.appendleft((key,start+take,n-take))
            frames -= take
        self.prune()

    def prune(self):
        # Keep active/incomplete items, bound the history of completed items.
        if len(self.records)<=4096:return
        for key,r in list(self.records.items()):
            if r.received == r.played and len(self.records)>4096:del self.records[key]

    def complete_response(self, response_id):
        """A successful response.done seals received audio, not its playback."""
        if response_id is None:
            return
        for key, record in self.records.items():
            if key is not None and key[0] == response_id:
                record.response_completed = True

    def truncations(self, rate, active_key=None):
        # A stale UI response ID must not turn a completely heard answer into
        # a truncation. An unfinished response can still have future audio.
        return [dict(type='conversation.item.truncate', item_id=key[1],
                     content_index=key[2], audio_end_ms=r.prefix*1000//rate)
                for key, r in self.records.items()
                if key is not None and (r.prefix < r.received or
                                        (key == active_key and not r.response_completed))]

    def snapshot(self, rate):
        return {key:dict(received_ms=r.received*1000//rate,played_ms=r.played*1000//rate,
                         dropped_ms=r.dropped*1000//rate,queued_ms=(r.received-r.played-r.dropped)*1000//rate,
                         continuous_ms=r.prefix*1000//rate) for key,r in self.records.items()}
