import json
from unittest.mock import patch
import pytest
from fusionvrm.motion.sequence_planner import plan_sequence
from fusionvrm.core.config_store import DEFAULTS
from fusionvrm.character.stage_gamepad import GamepadHub

SEGMENTS=[{'text':'Walk forward','duration':3},{'text':'Wave the right hand','duration':2}]
CFG={**DEFAULTS['llm'],'model':'local-test','reasoning_effort':'low'}

@pytest.mark.parametrize('text',['3秒歩いて右手を2秒振る','Walk for three seconds, then wave your right hand for two seconds'])
def test_natural_language_plan(text):
    response={'choices':[{'message':{'content':'```json\n'+json.dumps({'segments':SEGMENTS})+'\n```'}}]}
    with patch('fusionvrm.motion.sequence_planner.request_json',return_value=response) as request:
        assert plan_sequence(text,CFG,4)==SEGMENTS
    body=json.loads(request.call_args.args[1]); assert body['reasoning_effort']=='low'
    assert json.loads(body['messages'][1]['content'])=={'instruction':text,'default_duration':4}

@pytest.mark.parametrize('text',[json.dumps(SEGMENTS),json.dumps({'segments':SEGMENTS})])
def test_legacy_json(text):
    with patch('fusionvrm.motion.sequence_planner.request_json') as request:
        assert plan_sequence(text,{})==SEGMENTS
        request.assert_not_called()

def test_missing_llm_and_invalid_response():
    with pytest.raises(ValueError,match='LLM設定'):plan_sequence('歩いてお辞儀',{})
    with patch('fusionvrm.motion.sequence_planner.request_json',return_value={'choices':[{'message':{'content':'not JSON'}}]}):
        with pytest.raises(ValueError,match='解析結果'):plan_sequence('歩く',CFG)
    with patch('fusionvrm.motion.sequence_planner.request_json',return_value={'choices':[{'message':{'content':json.dumps({'segments':[{'text':'walk','duration':100}]})}}]}):
        with pytest.raises(ValueError,match='解析結果'):plan_sequence('歩く',CFG)

class FakeDevice:
    def __init__(self,path):
        self.status=path;self.events=0;self.state={'axes':[0,0,0,0],'buttons':[False]*16};self.closed=False
    def poll(self):return self.state
    def close(self):self.closed=True

def test_hub_uses_active_device():
    h=GamepadHub();h.next_scan=float('inf')
    a,b=FakeDevice('js0'),FakeDevice('event7');h.devices={'js0':a,'event7':b}
    assert h.poll()['device']=='js0'
    b.state={'axes':[0,-.9,0,0],'buttons':[False]*16};b.events=1
    assert h.poll()['device']=='event7';assert h.poll()['events']==1
    b.state={'axes':[0,0,0,0],'buttons':[False]*16}
    assert h.poll()['device']=='event7'
    a.state={'axes':[.9,0,0,0],'buttons':[False]*16}
    assert h.poll()['device']=='js0'
    h.close();assert a.closed and b.closed
