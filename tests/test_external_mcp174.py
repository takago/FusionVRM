import json
from pathlib import Path
from fusionvrm.core.config_store import initialize_config, read_gui_config
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS, session_update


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
    for flag in ('media_notifications',):
        cfg=dict(DEFAULTS,model='test',**{flag:True})
        assert not session_update(cfg)['session']['audio']['input']['turn_detection']['create_response']
        assert Transport(cfg,'key',lambda *_:None,lambda *_:None).notifications is not None


def test_legacy_proactive_keys_are_removed(tmp_path):
    path=tmp_path/'config.json'
    path.write_text(json.dumps({'unified_config_version':1,'realtime':{'proactive':True,'proactive_token':'old','api_key':'keep'},'media':{'music_mcp_url':'http://old/mcp','music_enabled':True,'music_api_key':'old','notify':False}}))
    assert initialize_config(path)
    data=read_gui_config(path)
    assert data['realtime']=={'api_key':'keep'}
    assert data['media']=={}
    assert not initialize_config(path)


def test_retired_music_settings_preserve_external_servers(tmp_path):
    path=tmp_path/'config.json'
    external=[{'id':'music','url':'https://music.test/mcp','api_key':'keep'}]
    path.write_text(json.dumps({'unified_config_version':1,'media':{'music_enabled':True,'music_base_url':'http://old.test/v1','music_api_key':'discard','music_cot':'full','music_external_enabled':False,'external_mcp_servers':external,'music_timeout':60,'image_model':'keep'}}))
    assert initialize_config(path)
    assert read_gui_config(path)['media']=={'music_external_enabled':False,'external_mcp_servers':external,'music_timeout':60,'image_model':'keep'}
    assert not initialize_config(path)
