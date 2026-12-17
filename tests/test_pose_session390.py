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
