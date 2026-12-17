import pytest
from fusionvrm.core.config_store import validate_config

@pytest.mark.parametrize('key,value',[('idle_return_standing_prompt',' '),('idle_return_other_duration',11),('idle_return_standing_duration',float('nan'))])
def test_invalid_settings(key,value):
    with pytest.raises(ValueError):validate_config({'motion_api':{key:value}})
