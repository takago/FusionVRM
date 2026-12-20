"""Bounded, thread-safe Realtime queue and recent-ID tracking."""
import queue
import threading
from collections import deque

class Outbox:
    def __init__(self, audio_limit=128, control_limit=256):
        self.items=deque()
        self.lock=threading.Lock()
        self.audio_limit=audio_limit
        self.control_limit=control_limit
        self.audio_count=0
        self.control_count=0
        self.dropped=0
    @staticmethod
    def is_audio(e):return e.get("type")=="input_audio_buffer.append"
    def put_nowait(self,e):
        with self.lock:
            if self.is_audio(e):
                if self.audio_count>=self.audio_limit:
                    for i,old in enumerate(self.items):
                        if self.is_audio(old):del self.items[i];self.audio_count-=1;self.dropped+=1;break
                self.audio_count+=1
            else:
                if self.control_count>=self.control_limit:raise queue.Full("Realtime control queue full")
                self.control_count+=1
            self.items.append(e)
    def get_nowait(self):
        with self.lock:
            if not self.items:raise queue.Empty
            # A local cancellation or text turn may overtake queued PCM, but never a preceding
            # protocol control (e.g. user item, commit, response.create).
            index=0
            if self.control_count:
                for i,item in enumerate(self.items):
                    if not self.is_audio(item):
                        if item.get('type') in ('local.cancel_response','local.text_turn'):index=i
                        break
            e=self.items[index]
            del self.items[index]
            if self.is_audio(e):self.audio_count-=1
            else:self.control_count-=1
            return e
    def discard_audio(self):
        with self.lock:
            if not self.audio_count:return
            self.items=deque(e for e in self.items if not self.is_audio(e))
            self.audio_count=0
    def diagnostics(self):
        with self.lock:return dict(audio=self.audio_count,control=self.control_count,dropped=self.dropped)

class RecentIds:
    def __init__(self,limit=4096):self.limit=limit;self.ids={}
    def add(self,x):
        self.ids[x]=None
        if len(self.ids)>self.limit:self.ids.pop(next(iter(self.ids)))
    def __contains__(self,x):return x in self.ids
    def clear(self):self.ids.clear()
