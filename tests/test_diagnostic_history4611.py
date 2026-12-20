from fusionvrm.motion.diagnostic_history import DiagnosticHistory


def web(t, ticks, *, minimized=False, active=True, age=.01, status='ok'):
    return {'qt': {'minimized': minimized, 'page_visible': not minimized, 'active': active},
            'js_probe': {'status': status, 'reply_age': age,
                         'result': {'now_ms': t*1000, 'pose': {'tick_count': ticks}}}}


def test_hidden_page_zero_distinct_from_missing_and_recovery():
    clock = [0.0]
    d = DiagnosticHistory(lambda: clock[0])
    for i in range(5):
        clock[0] = i*.25
        d.record(web(i*.25, i*15), i*5, 1)
    assert d.recent()[-1][1] == ((0,), (1,), (1,), (None,), (None,), (None,), (20., 60.))
    for i in range(5, 13):
        clock[0] = i*.25
        d.record(web(i*.25, 60, minimized=True, active=False), 20, 1)
    assert d.recent()[-1][1] == ((1,), (0,), (0,), (None,), (None,), (None,), (0., 0.))
    clock[0] = 3.25
    d.record(web(3, 60, minimized=True, active=False, status='timeout', age=3), 20, 1)
    assert d.recent()[-1][1][-1] == (0., None)
    clock[0] = 4
    d.record(web(4, 0), 20, 2)
    assert d.recent()[-1][1][-1][1] is None
    clock[0] = 5
    d.record(web(5, 60), 40, 2)
    assert d.recent()[-1][1][-1] == (20., 60.)


def test_retains_history_without_monitor_and_expires_by_python_clock():
    clock = [0.0]
    d = DiagnosticHistory(lambda: clock[0])
    for i in range(400):
        clock[0] = i*.25
        d.record({}, 0, 0)
    assert len(d.samples) <= 241
    assert d.recent()[-1][1] == ((None,), (None,), (None,), (None,), (None,), (None,), (0., None))
    clock[0] += 61
    assert not d.recent()


def test_repeated_probe_does_not_invent_zero_and_stale_is_unknown():
    clock = [0.0]; d = DiagnosticHistory(lambda: clock[0])
    d.record(web(0, 0), 0, 1)
    clock[0] = 1; d.record(web(1, 60), 20, 1)
    clock[0] = 1.25; d.record(web(1, 60, age=.25, status='pending'), 25, 1)
    assert d.recent()[-1][1][-1][1] == 60
    clock[0] = 4; d.record(web(1, 60, age=3), 25, 1)
    assert d.recent()[-1][1][-1][1] is None


def test_ui_busy_waveform_records_actual_gate():
    d=DiagnosticHistory(lambda: 10.)
    d.record(web(10,600),20,1,ui_busy=True)
    assert d.recent()[-1][1][3]==(1,)
    d.record(web(10,600),20,1,ui_busy=False)
    assert d.recent()[-1][1][3]==(0,)


def test_motion_gate_waves_preserve_off_and_unknown():
    d=DiagnosticHistory(lambda: 10.)
    d.record(web(10,600),20,1,gate={'start_blocked':True,'pose_stale':False,'reason':'engine_playback'})
    assert d.recent()[-1][1][4:6]==((1,),(0,))
    assert d.latest_gate['reason']=='engine_playback'
    d.record(web(10,600),20,1,gate={'start_blocked':None,'pose_stale':True})
    assert d.recent()[-1][1][4:6]==((None,),(1,))
