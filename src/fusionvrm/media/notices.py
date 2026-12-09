"""GUI-thread outbox: requeue unconsumed completion notices after reconnect.

The existing realtime queue owns the actual dispatch. Once taken, a notice
is not replayed automatically (the response may already have been spoken).
"""
import time

class CompletionOutbox:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.pending=[]
    def add(self,event):
        self.pending.append(dict(data=dict(event),deadline=self.clock()+event.get('expires_in',3600),queue=None,ident=None))
        self.pending=self.pending[-100:]
    def flush(self,queue):
        for entry in self.pending[:]:
            remaining=entry['deadline']-self.clock()
            if remaining<1:
                self.pending.remove(entry);continue
            old=entry['queue']
            if old is not None:
                if not any(e.id==entry['ident'] for e in old.snapshot()):
                    self.pending.remove(entry);continue
                if old is queue:continue
                # Old transport stopped; remove its still-pending copy before handing over.
                old_event=next((e for e in old.snapshot() if e.id==entry['ident']),None)
                if old_event is None or not old.take(old_event):
                    self.pending.remove(entry);continue
                entry.update(queue=None,ident=None)
            if queue is None:continue
            try:event=queue.submit(dict(entry['data'],expires_in=min(3600,remaining)))
            except OverflowError:break
            if event is None:self.pending.remove(entry)
            else:entry.update(queue=queue,ident=event.id)
