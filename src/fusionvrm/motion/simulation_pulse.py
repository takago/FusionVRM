"""Asynchronous Qt assistance for a late WebEngine simulation timer."""
import time
import weakref

PULSE_SCRIPT = "typeof window.__fusionvrmSimulationPulse==='function' && window.__fusionvrmSimulationPulse()"


class SimulationPulse:
    """One outstanding request, no page reload, no change to lifecycle/focus."""
    def __init__(self, clock=time.monotonic):
        self.clock=clock
        self.page=None
        self.generation=0
        self.pending=False
        self.assist_until=0.
        self.requests=0;self.steps=0

    def poll(self, view, session, ready):
        now=self.clock()
        try:
            page=view.page() if view is not None else None
            if page is not self.page:
                self.page=page;self.generation+=1;self.pending=False;self.assist_until=0.
            if not ready or page is None or not session.thread or session.stop.is_set() or self.pending:
                return
            with session.lock:
                stale=now-session.frame_at > .20
            if stale:
                self.assist_until=now+.5
            if not stale and page.isVisible() and now>=self.assist_until:
                return
            if page.lifecycleState().name!='Active':
                return
            self.pending=True
            self.requests+=1
            generation=self.generation
            ref=weakref.ref(self)
            def done(_result):
                obj=ref()
                if obj is not None and obj.generation==generation:
                    obj.pending=False
                    if _result is True:obj.steps+=1
            try:
                page.runJavaScript(PULSE_SCRIPT,done)
            except (RuntimeError,TypeError):
                self.pending=False
        except (RuntimeError,AttributeError):
            # A page can disappear during shutdown. The next page gets a new generation.
            return

    def snapshot(self):
        return dict(requests=self.requests,steps=self.steps,pending=self.pending)
