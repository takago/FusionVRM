import ast
import html
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from fusionvrm.media.music_display import display_options, DISPLAY_PROPERTIES

ROOT = Path(__file__).resolve().parents[1] / 'src/fusionvrm'

def method(file, name, cls=None):
    tree=ast.parse((ROOT/file).read_text())
    body=tree.body if cls is None else next(n.body for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls)
    node=next(n for n in body if isinstance(n,ast.FunctionDef) and n.name==name)
    ns=dict(html=html,json=json,display_options=display_options)
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(file),'exec'),ns)
    return ns[name]

def test_no_fixed_scene_or_duplicate_progress():
    render=method('ui/music_player.py','lyrics_html')
    page=render('桜','星空の歌')
    assert '<iframe' not in page and '<svg' not in page and '<progress' not in page
    assert '<pre>星空の歌</pre>' in page
    assert 'visualtoggle' not in page and 'standard-scene' not in page
    assert not (ROOT/'media/music_scene.py').exists()
    page=render('title','lyric',visual_html='<svg></svg>')
    assert 'sandbox="allow-scripts"' in page and '&lt;svg&gt;' in page
    assert 'vf.hidden=true' in page and 'postMessage(d,' in page
    assert '<progress' not in page and 'id="clock"' not in page
    assert 'Never draw another progress/seek bar' in DISPLAY_PROPERTIES['visual_html']['description']

def test_native_seek_and_clock():
    frame=method('board/board.py','update_music_frame','MiniBrowser')
    state=method('board/board.py','update_music_controls','MiniBrowser')
    b=SimpleNamespace(music_id='track',music_seq=2,active=True,music_seek=Mock(),music_clock=Mock(),music_label=Mock(),music_buttons={k:Mock() for k in ('play','pause','stop')},page=Mock())
    b.music_seek.isSliderDown.return_value=False
    b.music_seek.minimum.return_value=0
    b.music_seek.maximum.return_value=0
    b.music_seek.isEnabled.return_value=False
    b.music_seek.value.return_value=0
    def set_value(value):b.music_seek.value.return_value=value
    b.music_seek.setValue.side_effect=set_value
    d={'duration':185,'position':62,'seekable':True}
    frame(b,'track',1,d)
    b.music_seek.setRange.assert_not_called()
    frame(b,'track',2,d)
    b.music_seek.setRange.assert_called_once_with(0,185000)
    b.music_seek.setValue.assert_called_once_with(62000)
    b.music_clock.setText.assert_called_once_with('1:02 / 3:05')
    b.page.return_value.runJavaScript.assert_called_once()
    b.music_seek.reset_mock();b.music_seek.maximum.return_value=185000;b.music_seek.isEnabled.return_value=True
    frame(b,'track',2,d)
    b.music_seek.setRange.assert_not_called()
    b.music_seek.setEnabled.assert_not_called()
    b.music_seek.setValue.assert_not_called()
    assert b.page.return_value.runJavaScript.call_count==2
    b.music_seek.isSliderDown.return_value=True;b.music_seek.value.return_value=80000
    frame(b,'track',2,d)
    b.music_seek.setValue.assert_not_called()
    b.music_clock.setText.assert_called_with('1:20 / 3:05')
    state(b,'track',2,'stopped')
    b.music_clock.setText.assert_called_with('0:00 / 0:00')
    b.music_seek.setEnabled.assert_called_with(False)


def test_free_layout_no_reserved_visual_region():
    render=method('ui/music_player.py','lyrics_html')
    page=render('title','lyric',visual_html='<svg></svg>')
    assert '38vh' not in page and 'clamp(135px' not in page
    assert '#visual{position:fixed;inset:0;width:100%;height:100%;z-index:0' in page
    assert 'main{background:transparent;padding:.5em;position:relative;z-index:1}' in page
    assert page.index('<iframe') < page.index('<main>')
    custom=render('title','lyric',display_css='#visual{position:relative;width:80px;height:40px}',visual_html='<svg></svg>')
    assert custom.index('#visual{position:relative;width:80px;height:40px}') > custom.index('#visual{position:fixed')
    assert '<pre>lyric</pre>' in custom
    assert '<iframe' not in render('title','lyric')
    assert 'No illustration or particular style is required' in DISPLAY_PROPERTIES['visual_html']['description']
    assert '#visual' in DISPLAY_PROPERTIES['display_css']['description']
    for file in ('realtime/protocol.py','mcp/external.py','media/tools.py'):
        source=(ROOT/file).read_text()
        assert 'recognizable illustration' not in source and '具体的なイラスト' not in source
        assert 'not merely bars' not in source and 'not just a spectrum' not in source
