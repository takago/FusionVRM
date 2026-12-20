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


def test_outgoing_behavior_only_copies_due_state_and_keeps_acks():
    s=PoseSession({'endpoint':'http://localhost:28003/v1/motions/generations','pose_stream':False},'key')
    s.sid='id'
    s.set_behavior({'mode':'autonomous','revision':1})
    state,acks=s.outgoing_behavior(None,0,10)
    seq=state['state_seq'];assert state['revision']==1 and not acks
    assert s.outgoing_behavior(seq,10,10.1)==(None,())
    s.ack_behavior({'id':'clip','revision':1,'session_id':'id'},'finished')
    state,acks=s.outgoing_behavior(seq,10,10.2)
    assert state is None and acks[0]['status']=='finished'
    assert s.outgoing_behavior(seq,10,10.5)[0]['state_seq']==seq
    s.set_behavior({'mode':'off','revision':2})
    assert s.outgoing_behavior(seq,10,10.1)[0]['revision']==2
    assert s.outgoing_behavior(None,10,10.1)[0]['revision']==2
    s.close()
