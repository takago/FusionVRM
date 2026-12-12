from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch
import pytest
from fusionvrm.core.config_store import validate_config
from test_idle_return225 import fake_controller
from test_text_motion import glb

@pytest.mark.parametrize('standing,kind',[(True,'standing'),(False,'other')])
def test_recovery_selects_prompt_and_free_end(standing,kind):
    c,_,_,idle=fake_controller()
    c.get_body_pose.return_value['posture']={'standing':standing}
    idle.cfg['idle_return_'+kind+'_prompt']='custom '+kind
    idle.cfg['idle_return_'+kind+'_duration']=2.5
    def generate(*args,**kw):
        p=Path(kw['preview_dir'])/'test.vrma';p.write_bytes(glb());return {'path':str(p),'name':'preview/test'}
    c.text_motion.generate.side_effect=generate
    f=Future();f.set_result({'ok':True});c.submit.return_value=f
    idle.arm();idle.run(idle.seq)
    args,kw=c.text_motion.generate.call_args
    assert args==('custom '+kind,2.5)
    assert 'target_pose' not in kw and kw['initial_pose']=={'test':True}
    c.submit.assert_called_once()

def test_unknown_posture_does_not_generate():
    c,_,_,idle=fake_controller();c.get_body_pose.return_value['posture']=None
    idle.arm();idle.run(idle.seq);c.text_motion.generate.assert_not_called()

def test_settings_and_manual():
    c,_,clock,idle=fake_controller();idle.arm();old=idle.seq
    idle.update_settings({'idle_return_delay':12.});assert idle.due==12 and idle.seq!=old
    with patch('fusionvrm.motion.idle_return.threading.Thread') as thread:
        assert idle.request_now();thread.assert_called_once();assert idle.due is None
        assert not idle.request_now()
    idle.running=False;idle.update_settings({'idle_return':False});assert not idle.request_now()

@pytest.mark.parametrize('key,value',[('idle_return_standing_prompt',' '),('idle_return_other_duration',11),('idle_return_standing_duration',float('nan'))])
def test_invalid_settings(key,value):
    with pytest.raises(ValueError):validate_config({'text_to_vrma':{key:value}})
