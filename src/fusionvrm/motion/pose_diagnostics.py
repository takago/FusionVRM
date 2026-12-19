"""Opt-in, bounded pose pipeline telemetry; never log payloads or credentials."""
import json
import os
import threading
import time
from datetime import datetime, timezone


def enabled():
    return os.environ.get('FUSIONVRM_POSE_LOG', '').strip().lower() in ('1', 'true', 'yes', 'on')


class PoseDiagnostics:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.start = self.last_report = self.last_tick = clock()
        self.counts = dict(rx=0, tx=0, ack=0, skipped=0, connects=0, disconnects=0)
        self.previous = dict(self.counts)
        self.maxima = {}
        self.last_rx = self.last_tx = self.last_ack = self.last_renderer = None
        self.rx_seq = self.tx_seq = self.ack_seq = self.source_time = None
        self.renderer = {}
        self.phase = 'waiting_frame'
        self.phase_at = self.start
        self.session = None
        self.close_reason = None

    def _max(self, key, seconds):
        self.maxima[key] = max(self.maxima.get(key, 0), round(seconds * 1000, 1))

    def receive(self, frame):
        with self.lock:
            now = self.clock()
            if self.last_rx is not None:
                self._max('rx_gap_ms', now - self.last_rx)
            source = frame.get('time')
            if isinstance(source, (int, float)) and self.source_time is not None and source >= self.source_time:
                self._max('source_gap_ms', source - self.source_time)
            self.source_time = source
            self.rx_seq = frame.get('seq')
            self.last_rx = now
            self.counts['rx'] += 1

    def received_count(self):
        with self.lock:
            return self.counts['rx']

    def renderer_report(self, report):
        # Explicit allowlist; no pose data, prompts, or arbitrary exception strings.
        fields = ('seconds', 'tick_fps', 'draw_fps', 'sample_fps', 'sample_attempts',
                  'sample_errors', 'report_errors', 'tick_gap_ms', 'sample_gap_ms',
                  'last_error', 'visibility', 'focused', 'model', 'configured_fps')
        with self.lock:
            self.renderer = {k: report[k] for k in fields if k in report}
            self.last_renderer = self.clock()

    def network_phase(self, phase):
        with self.lock:
            if phase != self.phase:
                self.phase, self.phase_at = phase, self.clock()

    def connected(self, sid):
        with self.lock:
            self.session = sid[:8]
            self.counts['connects'] += 1
            self.tx_seq = None
            self.last_ack = self.ack_seq = None

    def disconnected(self, reason):
        with self.lock:
            self.close_reason = reason
            self.counts['disconnects'] += 1
            self.session = None

    def sent(self, seq, elapsed):
        with self.lock:
            now = self.clock()
            if self.tx_seq is not None and seq > self.tx_seq:
                self.counts['skipped'] += max(0, seq - self.tx_seq - 1)
                if self.last_tx is not None:
                    self._max('tx_gap_ms', now - self.last_tx)
            self.tx_seq = seq
            self.last_tx = now
            self.counts['tx'] += 1
            self._max('send_ms', elapsed)

    def acknowledged(self, seq=None):
        with self.lock:
            self.ack_seq = seq
            self.last_ack = self.clock()
            self.counts['ack'] += 1

    def reset_model(self):
        with self.lock:
            self.source_time = self.rx_seq = None

    def snapshot(self, state):
        with self.lock:
            now = self.clock()
            self._max('qt_tick_gap_ms', now - self.last_tick)
            self.last_tick = now
            elapsed = now - self.last_report
            if elapsed < 1:
                return None
            def age(stamp):
                return None if stamp is None else round(now - stamp, 3)
            delta = {k: v - self.previous[k] for k, v in self.counts.items()}
            result = dict(utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
                          seconds=round(elapsed, 3),
                          **{k + '_fps': round(delta[k] / elapsed, 1) for k in ('rx', 'tx', 'ack')},
                          skipped=delta['skipped'], connects=delta['connects'], disconnects=delta['disconnects'],
                          session=self.session, network_phase=self.phase, phase_age=age(self.phase_at),
                          close_reason=self.close_reason, rx_seq=self.rx_seq, tx_seq=self.tx_seq, ack_seq=self.ack_seq,
                          rx_age=age(self.last_rx), tx_age=age(self.last_tx), ack_age=age(self.last_ack),
                          renderer_age=age(self.last_renderer), renderer=dict(self.renderer), **self.maxima, **state)
            self.previous = dict(self.counts)
            self.maxima.clear()
            self.last_report = now
            return result

    def log(self, state):
        sample = self.snapshot(state)
        if sample is not None:
            print('[POSE-DIAG] ' + json.dumps(sample, ensure_ascii=False, separators=(',', ':')), flush=True)
