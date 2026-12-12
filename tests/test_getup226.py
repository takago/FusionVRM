import json, math, hashlib
from unittest.mock import patch
from fusionvrm.core.paths import RESOURCES
from fusionvrm.motion.text_motion import TextMotion, validate_vrma
from fusionvrm.motion.idle_return import standing_target
from test_text_motion import glb
from test_idle_return225 import fake_controller


def test_fixtures():
    hashes=['23f2a01c7fe40e30d227d423352ce0081410ffebbf8f95a9bb38b5f4b0599b6c','13d4b06f371b0ea4ff2f541225d5b74949e0438f6945a590df50c3def5f27dd1','b1f652d2079efd595cc81c2067843097c49d286ad3b9a5adae780e0733f13bc6']
    for case,sha in zip('ABC',hashes):
        data=(RESOURCES/'getup_tests'/f'{case}.vrma').read_bytes()
        assert hashlib.sha256(data).hexdigest()==sha
        assert validate_vrma(data)['animations']


def test_target_http(tmp_path):
    tm=TextMotion(tmp_path/'config.json',tmp_path/'motions');tm.update(engine='ardy')
    target=standing_target()
    assert all(math.isclose(sum(v*v for v in q),1) for q in target['rotations'].values())
    with patch('fusionvrm.motion.text_motion.read_backend',return_value=glb()) as read:
        tm.generate('get up',6,initial_pose=target,target_pose=target)
        body=json.loads(read.call_args.args[0].data)
        assert body['initialPose']==target and body['targetPose']==target and body['duration']==6
        tm.generate('wave',initial_pose=target)
        assert 'targetPose' not in json.loads(read.call_args.args[0].data)


def test_ineligible_return_is_deferred():
    c,state,clock,idle=fake_controller();idle.arm();clock[0]=10
    c.get_body_pose.return_value['eligible']=False
    idle.run(idle.seq)
    assert idle.due==11 and not idle.running
    c.text_motion.generate.assert_not_called()
