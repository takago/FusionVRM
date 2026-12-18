"""New music gets a visual design by default without requiring the field."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from fusionvrm.media.music_display import DISPLAY_PROPERTIES, display_options
from fusionvrm.media.tools import MediaTools
from fusionvrm.mcp.external import ExternalTools, LOCAL, function_name
from fusionvrm.realtime.protocol import DEFAULTS, session_update
from test_external_mcp432 import SERVER, discovery


def test_new_song_visual_policy_all_paths():
    manager = SimpleNamespace(cfg={'enabled':False, 'music_external_enabled':True,
                                   'external_mcp_servers':[SERVER]}, executor_names=lambda: [])
    local = MediaTools(manager, Mock()).definitions()
    remote = asyncio.run(ExternalTools(manager, list_fn=discovery).definitions())
    play = next(t for t in local if t['name']=='play_music')
    start = next(t for t in remote if t['name']==function_name(SERVER['id'],'generate_music'))
    playback = start['parameters']['properties'][LOCAL]
    assert 'normally provide non-empty visual_html' in play['description']
    assert 'even without an explicit request for visuals' in play['description']
    assert 'normally include fusionvrm_playback.visual_html' in start['description']
    assert 'autoplay=false' in start['description']
    assert 'even if the user has not explicitly requested visuals' in start['description']
    assert 'normally supply a non-empty visual_html' in DISPLAY_PROPERTIES['visual_html']['description']
    assert 'if the user requests no visuals' in DISPLAY_PROPERTIES['visual_html']['description']
    assert 'omit visual_html to preserve its design' in play['description']
    assert LOCAL not in start['parameters']['required']
    assert 'visual_html' not in play['parameters']['required']
    assert 'visual_html' not in playback.get('required', [])
    assert 'visual_html' not in display_options({})
    assert display_options({'visual_html':''})['visual_html']==''
    for tools in (local, remote, local+remote):
        prompt=session_update(DEFAULTS,tools)['session']['instructions']
        assert '演出を明示的に依頼されていなくても' in prompt
        assert 'ユーザが演出不要と指定した場合は省略' in prompt
        assert '演出の内容・種類・大きさ・配置・アニメーションは自由' in prompt
        assert '必要に応じて再生位置や音声解析データを活用' in prompt
    assert '保存曲の通常の再生では既存デザインを再利用' in session_update(DEFAULTS,local)['session']['instructions']
