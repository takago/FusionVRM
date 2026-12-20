"""Regression: waiting is never a request to reset an Engine-owned pose."""
from test_engine_behavior import fixture


def test_waiting_and_recognition_do_not_issue_pose_correction():
    a,c,s,state,clock=fixture()
    for stage in ('waiting','recognition','playback','prefetched','generation','busy'):
        s.latest_behavior.return_value={'revision':a.seq,'stage':stage,'detail':'2'}
        for t in (10.,20.,100.):
            clock[0]=t;c.engine_renderer_state=(t,True,3);a.tick()
    c.submit.assert_not_called()
    assert a.seq==0 and not a.active
