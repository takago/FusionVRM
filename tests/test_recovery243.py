import pytest
from fusionvrm.core.config_store import validate_config, initialize_config, write_config, read_gui_config

@pytest.mark.parametrize('key,value',[('idle_return', 'obsolete'), ('idle_return_delay', -1), ('idle_return_standing_prompt',' '), ('idle_return_other_prompt', None), ('idle_return_other_duration',11), ('idle_return_standing_duration',float('nan'))])
def test_retired_recovery_settings_are_ignored_and_removed(key,value,tmp_path):
    raw={'unified_config_version':1,'motion_api':{key:value,'behavior_mode':'recovery','pose_recognition':True,'custom_value':7}}
    cfg=validate_config(raw)
    assert key not in cfg['motion_api']
    assert cfg['motion_api']['behavior_mode']=='recovery'
    path=tmp_path/'config.json';write_config(path,raw)
    assert initialize_config(path)
    assert read_gui_config(path)['motion_api']=={'behavior_mode':'recovery','pose_recognition':True,'custom_value':7}
    assert not initialize_config(path)
