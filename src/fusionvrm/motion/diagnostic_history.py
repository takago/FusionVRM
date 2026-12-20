"""Bounded, Python-clocked monitor history; independent of pose replies."""
from collections import deque
import time


class DiagnosticHistory:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.samples = deque(maxlen=300)
        self.receives = deque(maxlen=16)
        self.probe = None
        self.tick_fps = None
        self.latest_gate = {}

    def record(self, web, rx_count, generation, ui_busy=None, gate=None):
        now = self.clock()
        qt = web.get('qt', {})
        js = web.get('js_probe', {})
        result = js.get('result') or {}
        pose = result.get('pose') or {}
        stamp, ticks = result.get('now_ms'), pose.get('tick_count')
        fresh = (js.get('reply_age') is not None and js['reply_age'] <= 2.5
                 and js.get('status') != 'timeout'
                 and (js.get('reply_ms') is None or js['reply_ms'] <= 2500) and type(stamp) in (int, float)
                 and type(ticks) in (int, float))
        if not fresh:
            self.probe = self.tick_fps = None
        else:
            previous = self.probe
            if previous is None or previous[0] != generation or stamp < previous[1] or ticks < previous[2]:
                self.tick_fps = None
            elif stamp > previous[1]:
                self.tick_fps = (ticks-previous[2])*1000/(stamp-previous[1])
            self.probe = (generation, stamp, ticks)
        # Rolling Python receive rate, independent of the JS probe and WS ACKs.
        self.receives.append((now, rx_count))
        while len(self.receives)>1 and self.receives[1][0] <= now-1:
            self.receives.popleft()
        before, count = self.receives[0]
        rx_fps = (rx_count-count)/(now-before) if now-before >= .5 and rx_count >= count else None
        def flag(key):
            value = qt.get(key)
            return int(value) if type(value) is bool else None
        gate = gate or {}
        self.latest_gate = dict(gate)
        def gate_flag(key):
            value = gate.get(key)
            return int(value) if type(value) is bool else None
        values = ((flag('minimized'),), (flag('page_visible'),), (flag('active'),), (int(ui_busy) if type(ui_busy) is bool else None,), (gate_flag('start_blocked'),), (gate_flag('pose_stale'),), (rx_fps, self.tick_fps))
        self.samples.append((now, values))
        while self.samples and self.samples[0][0] < now-60:
            self.samples.popleft()

    def recent(self):
        now = self.clock()
        return [(t, values) for t, values in self.samples if t >= now-60]
