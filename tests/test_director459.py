import json
import time
import uuid
from types import SimpleNamespace as S
from unittest.mock import Mock, patch
import pytest
from fusionvrm.studio.director import parse_proposals, request_director, DirectorError
from fusionvrm.studio.scene import validate_scene, motion_at
from fusionvrm.realtime.conversation_log import ConversationLog
from test_redundancy458 import extracted

IDEAS=[{'title':f'案{i}','description':f'演出{i}'} for i in range(3)]
CFG={'base_url':'http://localhost:8000/v1','model':'director'}
def response(value):
    return json.dumps({'choices':[{'message':{'content':json.dumps(value,ensure_ascii=False)}}]}).encode()

def test_proposals_and_selected_request_are_separate():
    with patch('fusionvrm.studio.director.stream_backend',return_value=response({'proposals':IDEAS})) as call:
        assert request_director(CFG,'場面',None,propose=True)=={'proposals':IDEAS}
        assert 'exactly three' in json.loads(call.call_args.args[0].data)['messages'][0]['content']
    with patch('fusionvrm.studio.director.stream_backend',return_value=response({'reply':'ok','scene':None,'parts':{},'beats':[]})) as call:
        prompt='あ'*8000
        assert request_director(CFG,prompt,None,selected=IDEAS[1])=={'reply':'ok','scene':None}
        context=json.loads(json.loads(call.call_args.args[0].data)['messages'][-1]['content'])
        assert context['request']==prompt and context['selected_proposal']==IDEAS[1]

@pytest.mark.parametrize('ideas',[IDEAS[:2],[IDEAS[0]]*3,[{**IDEAS[0],'title':'x'*81},*IDEAS[1:]],[{'title':'','description':'x'},*IDEAS[1:]]])
def test_invalid_proposals(ideas):
    with pytest.raises(DirectorError):parse_proposals(response({'proposals':ideas}))

def test_proposal_completion_does_not_apply_and_selection_preserves_prompt():
    cls=extracted('ui/ai_director.py','AIDirector',{'completed','choose_proposal'},uuid=uuid)
    d=cls();d.pending='job';d.pending_proposal=True;d.history=[];d.log=ConversationLog();d.changed=Mock();d.apply=Mock();d.submit=Mock();d.proposal_prompt='元の指示'
    d.completed({'result':{'proposals':IDEAS}},{'id':'job','state':'completed'})
    d.apply.assert_not_called();assert d.proposals==IDEAS and '案1' in d.log.toPlainText()
    d.choose_proposal(1);d.submit.assert_called_once_with('元の指示',selected=IDEAS[1])

def controller():
    cfg={'behavior_mode':'autonomous','behavior_policy':'walk'}
    adapter=S(cfg=cfg,update_settings=Mock(side_effect=cfg.update))
    ctl=S(idle_return=adapter,direct_control=False,invalidate_idle_return=Mock(),dispatch=S(emit=Mock()),snapshot=Mock(return_value={'motion':None}))
    cls=extracted('ui/ai_director.py','AIDirector',{'stand_if_owned','restore_motion','update_motion','check_motion_fault'},time=time,motion_at=motion_at,motion_blocker=lambda *a:'',motion_progress=lambda *a:'生成中')
    d=cls();d.window=S(ctl=ctl);d.last_motion=('autonomous','walk');d.original_motion={'behavior_mode':'off','behavior_policy':''};d.motion_ended=False;d.motion_fault_since=None
    d.current=validate_scene({'duration':10,'base':{'motion':{'mode':'autonomous','prompt':'walk'}}});d.elapsed=10
    return d,ctl

def test_non_loop_scene_returns_once_and_undo_restores_original():
    d,c=controller();d.update_motion();d.update_motion()
    c.dispatch.emit.assert_called_once_with({'op':'director_stand'});assert c.idle_return.cfg['behavior_mode']=='off'
    d.restore_motion(stand=True);assert c.dispatch.emit.call_count==1 and d.last_motion is None

def test_loop_and_user_control_are_not_stopped():
    d,c=controller();d.current['loop']=True;d.update_motion();c.dispatch.emit.assert_not_called()
    c.direct_control=True;d.stand_if_owned();c.dispatch.emit.assert_not_called()
    c.direct_control=False;c.idle_return.cfg['behavior_policy']='other';d.stand_if_owned();c.dispatch.emit.assert_not_called()

def test_sustained_fault_is_one_shot_and_wait_is_not_failure():
    d,c=controller();d.check_motion_fault(False);c.dispatch.emit.assert_not_called()
    d.motion_fault_since=time.monotonic()-4;d.check_motion_fault(True);d.check_motion_fault(True)
    c.dispatch.emit.assert_called_once_with({'op':'director_stand'})
