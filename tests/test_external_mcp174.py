import json
from pathlib import Path
from fusionvrm.core.config_store import initialize_config, read_gui_config
from fusionvrm.realtime.realtime_client import DEFAULTS, session_update, Transport


def test_retired_config_removed_without_touching_other_settings(tmp_path):
    path=tmp_path/'config.json'
    expected={'unified_config_version':1,'realtime':{'api_key':'keep'},'media':{'enabled':True},'unknown':42}
    path.write_text(json.dumps(dict(expected,chrono={'enabled':True,'api_key':'retired'})))
    assert initialize_config(path)
    assert read_gui_config(path)==expected
    assert not initialize_config(path)
    assert path.stat().st_mode & 0o777 == 0o600


def test_retired_notification_flag_does_not_activate_transport():
    cfg=dict(DEFAULTS,model='test',proactive=False,media_notifications=False,chrono_notifications=True)
    assert session_update(cfg)['session']['audio']['input']['turn_detection']['create_response']
    t=Transport(cfg,'key',lambda *_:None,lambda *_:None)
    assert t.notifications is None


def test_generic_notifications_retained():
    for flag in ('proactive','media_notifications'):
        cfg=dict(DEFAULTS,model='test',**{flag:True})
        assert not session_update(cfg)['session']['audio']['input']['turn_detection']['create_response']
        assert Transport(cfg,'key',lambda *_:None,lambda *_:None).notifications is not None
