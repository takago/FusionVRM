from fusionvrm.motion.pose_diagnostics import PoseDiagnostics, enabled
from fusionvrm.motion.pose_session import PoseSession


def test_opt_in(monkeypatch):
    monkeypatch.delenv('FUSIONVRM_POSE_LOG', raising=False)
    assert not enabled()
    s=PoseSession({'endpoint':'http://localhost/v1/motions/generations','pose_stream':False},'key')
    assert s.diagnostics is None
    monkeypatch.setenv('FUSIONVRM_POSE_LOG','1')
    assert enabled()
    s=PoseSession({'endpoint':'http://localhost/v1/motions/generations','pose_stream':False},'key')
    assert s.diagnostics is not None
    s.publish({'seq':1,'time':1.0})
    assert s.diagnostics.counts['rx']==1
    s.reset();assert s.diagnostics.source_time is None


def test_different_pipeline_rates_and_network_stall():
    clock=[0.0];d=PoseDiagnostics(lambda:clock[0]);d.connected('0123456789');d.network_phase('connected')
    for i in range(1,21):
        clock[0]=i*.05;d.receive({'seq':i,'time':clock[0]})
        if i in (1,11):d.sent(i,.01)
        if i==1:d.acknowledged()
    d.renderer_report({'sample_fps':20,'tick_fps':60,'prompt':'secret','frame':'secret'})
    d.network_phase('pose_send');s=d.snapshot({'busy_reason':'manual_hold'})
    assert s['rx_fps']==20 and s['tx_fps']==2 and s['ack_fps']==1
    assert s['skipped']==9 and s['session']=='01234567' and s['send_ms']==10
    assert s['renderer']=={'sample_fps':20,'tick_fps':60}
    clock[0]=2.5;s=d.snapshot({})
    assert s['network_phase']=='pose_send' and s['phase_age']==1.5
    assert s['rx_fps']==0 and s['tx_fps']==0 and s['qt_tick_gap_ms']==1500
    d.disconnected('renderer_frame_timeout');clock[0]=3.5
    s=d.snapshot({});assert s['disconnects']==1 and s['close_reason']=='renderer_frame_timeout'


def test_snapshot_interval_and_source_gap():
    clock=[0.0];d=PoseDiagnostics(lambda:clock[0]);d.receive({'seq':1,'time':10.0})
    clock[0]=.25;assert d.snapshot({}) is None
    clock[0]=1.1;d.receive({'seq':2,'time':11.1});s=d.snapshot({})
    assert s['source_gap_ms']==1100 and s['rx_gap_ms']==1100 and s['qt_tick_gap_ms']==850
    d.reset_model();clock[0]=2.1;d.receive({'seq':1,'time':.01});s=d.snapshot({})
    assert 'source_gap_ms' not in s
