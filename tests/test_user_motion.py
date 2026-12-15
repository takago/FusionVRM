import queue, threading, unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import patch
from fusionvrm.motion.autonomous import Autonomous
from fusionvrm.core.config_store import DEFAULTS
from fusionvrm.motion.user_motion import UserMotion, classify

class UserMotionTest(unittest.TestCase):
    def lane(self):
        lane=UserMotion.__new__(UserMotion)
        cfg={**DEFAULTS,'autonomous':{**DEFAULTS['autonomous'],'motion_enabled':True},'llm':{**DEFAULTS['llm'],'model':'test'},'motion_api':{**DEFAULTS['motion_api'],'enabled':True}}
        lane.auto=SimpleNamespace(realtime=True,enabled=True,closed=False,cfg=cfg,replace=Autonomous.replace,realtime_boundary=lambda:None)
        lane.lock=threading.RLock();lane.seq=0;lane.phase='idle';lane.active=None;lane.input_seq=0;lane.classifying=False
        lane.jobs=queue.Queue(1);lane.commands=queue.Queue(1);lane.calls=[]
        def submit(op,**kw):
            lane.calls.append((op,kw));f=Future();f.set_result({'ok':True});return f
        lane.ctl=SimpleNamespace(submit=submit)
        return lane
    def test_priority_and_ordinary_conversation(self):
        lane=self.lane();lane.feed('右手を上げて');self.assertTrue(lane.blocked())
        lane.accept(1,('motion','Raise the right hand',3));self.assertFalse(lane.calls);self.assertTrue(lane.valid(1))
        lane.feed('ありがとう');lane.accept(2,('none','',None));self.assertTrue(lane.valid(1));self.assertEqual(len(lane.calls),0)
        lane.phase='playing';lane.active='test';lane.motion_done('other');self.assertTrue(lane.blocked());lane.motion_done('test');self.assertFalse(lane.blocked())
    def test_new_command_and_reset(self):
        lane=self.lane();lane.feed('右手を上げて');lane.accept(1,('motion','raise',3))
        lane.feed('元に戻って');lane.accept(2,('reset','',None));self.assertFalse(lane.valid(1));self.assertTrue(lane.valid(2));self.assertEqual(lane.commands.get_nowait()[1],'reset')
        lane.cancel();self.assertFalse(lane.valid(2));self.assertFalse(lane.blocked())
    def test_stale_classification(self):
        lane=self.lane();lane.feed('右手を上げて');lane.feed('左手を上げて');lane.accept(1,('motion','raise right',3));self.assertFalse(lane.calls)
        lane.accept(2,('motion','raise left',3));self.assertEqual(lane.commands.get_nowait()[2],'raise left')
    def test_empty_and_no_command(self):
        lane=self.lane();lane.feed('  ');self.assertFalse(lane.blocked());lane.feed('右手が痛い');lane.accept(1,('none','',None));self.assertFalse(lane.blocked());self.assertFalse(lane.calls)
    def test_explicit_request_with_ai_motion_off(self):
        lane=self.lane();lane.auto.enabled=False;lane.auto.cfg['autonomous']['motion_enabled']=False
        lane.feed('右手を上げて');self.assertTrue(lane.blocked())
        lane.accept(1,('motion','raise',3));self.assertTrue(lane.valid(1))
        lane.cancel();self.assertFalse(lane.valid(1))
    def test_failure_does_not_play_registered_motion(self):
        from unittest.mock import Mock
        from fusionvrm.motion.motion_policy import MotionPolicy
        lane=self.lane();lane.auto.policy=MotionPolicy();lane.auto.log=Mock()
        lane.auto.cfg['autonomous']['generate_motion']=False
        lane.feed('手を振って');lane.accept(1,('motion','wave',3))
        def fail(*args,**kwargs):
            lane.auto.closed=True
            raise RuntimeError('server unavailable')
        generate=Mock(side_effect=fail);lane.ctl.text_motion=SimpleNamespace(generate=generate)
        lane.work();generate.assert_called_once()
        self.assertEqual([op for op,_ in lane.calls],[]);self.assertEqual(lane.phase,'idle')

    def test_llm_contract(self):
        with patch('fusionvrm.motion.user_motion.request_json',return_value={'choices':[{'message':{'content':'{"action":"motion","motion_prompt":"Raise right hand","duration":3}'}}]}):
            self.assertEqual(classify('右手を上げて',DEFAULTS['llm']),('motion','Raise right hand',3.))
        with patch('fusionvrm.motion.user_motion.request_json',return_value={'choices':[{'message':{'content':'{"action":"motion","motion_prompt":""}'}}]}):
            with self.assertRaises(ValueError):classify('test',DEFAULTS['llm'])


def test_japanese_label_does_not_replace_generation_text():
    from fusionvrm.motion.user_motion import classify_with_label
    from fusionvrm.motion.autonomous import validate_decision, select_motion
    import json
    answer={'action':'motion','motion_prompt':'Wave right.','duration':3,'motion_ja':'右手を振る'}
    with patch('fusionvrm.motion.user_motion.request_json', return_value={
            'choices':[{'message':{'content':json.dumps(answer)}}]}) as backend:
        decision, label = classify_with_label('手を振って',DEFAULTS['llm'])
        assert decision == ('motion','Wave right.',3.)
        assert label == '右手を振る' and backend.call_count==1
    auto=validate_decision(dict(motion_description='Nod.',motion_ja='うなずく'),['neutral'])
    assert auto['motion_ja']=='うなずく'
    assert select_motion(auto,{'motion_api':{'enabled':True,'duration':3}})[1]=='Nod.'


def test_fallback_uses_prompt_only():
    import json
    from fusionvrm.motion.prompt_label import translate_prompt
    with patch('fusionvrm.motion.autonomous.request_json',return_value={
            'choices':[{'message':{'content':'右手を振る'}}]}) as backend:
        assert translate_prompt('Wave.',dict(DEFAULTS['llm'],model='test'))=='右手を振る'
        assert json.loads(backend.call_args.args[1])['messages'][1]['content']=='Wave.'
