from types import SimpleNamespace as NS
from threading import Lock, Event
from fusionvrm.motion.simulation_pulse import SimulationPulse, PULSE_SCRIPT


class Page:
    def __init__(self):self.callbacks=[];self.visible=True;self.lifecycle='Active'
    def isVisible(self):return self.visible
    def lifecycleState(self):return NS(name=self.lifecycle)
    def runJavaScript(self, script, callback):
        assert script==PULSE_SCRIPT
        self.callbacks.append(callback)


def setup():
    clock=[10.];p=Page();v=NS(page=lambda:p)
    s=NS(thread=object(),stop=Event(),lock=Lock(),frame_at=10.)
    return SimulationPulse(lambda:clock[0]),clock,p,v,s


def test_normal_visible_page_untouched_then_stale_assisted():
    a,t,p,v,s=setup();a.poll(v,s,True);assert not p.callbacks
    t[0]=10.21;a.poll(v,s,True);assert len(p.callbacks)==1
    for i in range(10):a.poll(v,s,True)
    assert len(p.callbacks)==1
    p.callbacks[0](True);s.frame_at=t[0]
    assert a.snapshot()==dict(requests=1,steps=1,pending=False)
    t[0]=10.24;a.poll(v,s,True);assert len(p.callbacks)==2
    p.callbacks[1](False);t[0]=10.8;s.frame_at=t[0];a.poll(v,s,True)
    assert len(p.callbacks)==2


def test_hidden_page_only_active_lifecycle_and_no_forced_changes():
    a,t,p,v,s=setup();p.visible=False
    a.poll(v,s,False);assert not p.callbacks
    p.lifecycle='Frozen';a.poll(v,s,True);assert not p.callbacks
    p.lifecycle='Active';a.poll(v,s,True);assert len(p.callbacks)==1
    p.callbacks[0](False);s.stop.set();a.poll(v,s,True);assert len(p.callbacks)==1


def test_replaced_page_old_reply_does_not_clear_new_pending():
    a,t,p,v,s=setup();p.visible=False;a.poll(v,s,True)
    q=Page();q.visible=False;v.page=lambda:q;a.poll(v,s,True)
    assert a.pending and len(q.callbacks)==1
    p.callbacks[0](False);assert a.pending
    q.callbacks[0](True);assert not a.pending
