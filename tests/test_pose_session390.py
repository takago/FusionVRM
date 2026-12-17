from fusionvrm.motion.pose_session import PoseSession,PoseConditioning

def test_precedence_and_fallback():
    settings={'endpoint':'http://localhost:28003/v1/motions/generations','pose_stream':False}
    s=PoseSession(settings,'key');p=PoseConditioning(s,lambda:{'pose':{'fallback':True}})
    assert p.fields(settings,'key')=={'initialPose':{'fallback':True}}
    assert p.fields(settings,'key',{'explicit':1})=={'initialPose':{'explicit':1}}
    assert p.fields(settings,'key',False)=={}
    assert p.fields(settings,'key',enabled=False)=={}
    import time
    s.sid='id';s.ack_at=s.frame_at=time.monotonic()
    assert p.fields(settings,'key')=={'session_id':'id'}
    assert p.fields(settings,'another')=={'initialPose':{'fallback':True}}
    s.close()


def test_behavior_status_is_revision_scoped():
    s=PoseSession({'endpoint':'http://localhost:28003/v1/motions/generations','pose_stream':False},'key')
    s.sid='id';s.set_behavior({'mode':'autonomous','revision':1});s.behavior_info={'revision':1,'stage':'prefetched'}
    assert s.latest_behavior()['stage']=='prefetched'
    s.set_behavior({'mode':'autonomous','revision':2});assert s.latest_behavior() is None
    s.behavior_info={'revision':1,'stage':'prefetched'};assert s.latest_behavior() is None
    s.reset();assert s.latest_behavior() is None
