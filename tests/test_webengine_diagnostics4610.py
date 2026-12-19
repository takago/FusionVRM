import json
from types import SimpleNamespace
from fusionvrm.motion.webengine_diagnostics import WebEngineDiagnostics


class Page:
    def __init__(self):
        self.callbacks = []
        self.state = 'Active'
    def runJavaScript(self, script, callback):
        assert 'performance.now()' in script and '__fusionvrmPoseProbe' in script
        assert 'requestAnimationFrame' not in script
        self.callbacks.append(callback)
    def isVisible(self): return True
    def lifecycleState(self): return SimpleNamespace(name=self.state)
    def recommendedState(self): return SimpleNamespace(name='Active')
    def renderProcessPid(self): return 123


class View:
    def __init__(self, page): self.p = page
    def page(self): return self.p
    def isActiveWindow(self): return False
    def isVisible(self): return True
    def isMinimized(self): return False
    def windowHandle(self): return SimpleNamespace(isExposed=lambda: True)


class App:
    def activeWindow(self): return None
    def applicationState(self): return SimpleNamespace(name='ApplicationInactive')


def test_stopped_page_has_bounded_pending_probe_and_live_qt_state():
    clock = [0.0]; page = Page(); view = View(page); app = App()
    d = WebEngineDiagnostics(lambda: clock[0])
    s = d.poll(view, app)
    assert s['qt']['active_window'] == 'none' and s['qt']['lifecycle'] == 'Active'
    assert s['js_probe']['status'] == 'pending'
    page.state = 'Frozen'
    for t in range(1, 101):
        clock[0] = t; s = d.poll(view, app)
    assert len(page.callbacks) == 1
    assert s['qt']['lifecycle'] == 'Frozen'
    assert s['js_probe']['status'] == 'timeout' and s['js_probe']['pending_age'] == 100
    page.callbacks[0](json.dumps({'now_ms': 4, 'pose': {'tick_count': 10, 'wire_count': 5, 'secret': 'x'}, 'secret': 'y'}))
    s = d.snapshot()['js_probe']
    assert s['status'] == 'ok' and s['reply_ms'] == 100000
    assert s['result'] == {'now_ms': 4, 'pose': {'tick_count': 10, 'wire_count': 5}}
    d.poll(view, app); assert len(page.callbacks) == 2


def test_page_replacement_ignores_old_callback_and_not_ready_result():
    clock = [0.0]; old = Page(); view = View(old); app = App()
    d = WebEngineDiagnostics(lambda: clock[0]); d.poll(view, app)
    view.p = Page(); clock[0] = 1; d.poll(view, app)
    old.callbacks[0]('{"pose":{}}')
    assert d.snapshot()['js_probe']['status'] == 'pending'
    view.p.callbacks[0]('{"now_ms":1,"pose":null}')
    assert d.snapshot()['js_probe']['status'] == 'hook_not_ready'
    clock[0] = 2; d.poll(view, app); view.p.callbacks[1](None)
    assert d.snapshot()['js_probe']['status'] == 'no_result'
