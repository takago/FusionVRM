"""Read-only WebEngine probe, independent of QWebChannel and animation frames."""
import json
import time
import weakref

# Only read state. No focus, lifecycle, animation or timer changes in the page.
PROBE_SCRIPT = """JSON.stringify({now_ms:performance.now(),visibility:document.visibilityState,
focused:document.hasFocus(),ready:document.readyState,
pose:typeof window.__fusionvrmPoseProbe==='function'?window.__fusionvrmPoseProbe():null})"""


def _enum(value):
    return getattr(value, 'name', str(value))


def window_state(view, page, app):
    active = app.activeWindow()
    handle = view.windowHandle()
    return dict(active=view.isActiveWindow(), visible=view.isVisible(),
                minimized=view.isMinimized(), exposed=handle.isExposed() if handle else None,
                active_window='avatar' if active is view else 'other' if active else 'none',
                application_state=_enum(app.applicationState()),
                page_visible=page.isVisible(), lifecycle=_enum(page.lifecycleState()),
                recommended=_enum(page.recommendedState()), renderer_pid=page.renderProcessPid())


class WebEngineDiagnostics:
    """One asynchronous outstanding query per page; never block the Qt thread."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.page = None
        self.generation = 0
        self.pending = None
        self.last_request = None
        self.last_reply = None
        self.reply_ms = None
        self.status = 'not_ready'
        self.result = None
        self.qt = {}

    def poll(self, view, app):
        now = self.clock()
        try:
            page = view.page() if view else None
            self.qt = window_state(view, page, app) if page is not None else {}
        except (RuntimeError, AttributeError) as exc:
            self.qt = {'error': type(exc).__name__}
            page = None
        if page is not self.page:
            self.page = page
            self.generation += 1
            self.pending = self.last_request = self.last_reply = self.reply_ms = None
            self.status, self.result = 'not_ready', None
        if page is not None and self.pending is None and (self.last_request is None or now - self.last_request >= 1):
            self.last_request = self.pending = now
            self.status = 'pending'
            generation = self.generation
            ref = weakref.ref(self)
            def reply(raw):
                probe = ref()
                if probe is not None:
                    probe.receive(generation, raw)
            try:
                page.runJavaScript(PROBE_SCRIPT, reply)
            except (RuntimeError, TypeError) as exc:
                self.pending = None
                self.status = type(exc).__name__
        return self.snapshot()

    def receive(self, generation, raw):
        if generation != self.generation or self.pending is None:
            return
        now = self.clock()
        self.reply_ms = round((now - self.pending) * 1000, 1)
        self.last_reply, self.pending = now, None
        try:
            result = json.loads(raw) if isinstance(raw, str) else None
            if not isinstance(result, dict):
                self.status, self.result = 'no_result', None
                return
            self.result = {k: result[k] for k in ('now_ms', 'visibility', 'focused', 'ready') if k in result}
            pose = result.get('pose')
            if isinstance(pose, dict):
                self.result['pose'] = {k: pose[k] for k in ('tick_count', 'draw_count', 'sample_count', 'wire_count', 'last_tick_age_ms', 'last_sample_age_ms', 'phase', 'configured_fps', 'model', 'bridge') if k in pose}
            self.status = 'ok' if isinstance(pose, dict) else 'hook_not_ready'
        except (ValueError, TypeError):
            self.status, self.result = 'invalid_result', None

    def snapshot(self):
        now = self.clock()
        age = lambda stamp: None if stamp is None else round(now - stamp, 3)
        pending_age = age(self.pending)
        return dict(qt=dict(self.qt), js_probe=dict(
            status='timeout' if pending_age is not None and pending_age >= 2 else self.status,
            pending_age=pending_age, reply_age=age(self.last_reply), reply_ms=self.reply_ms,
            result=self.result))
