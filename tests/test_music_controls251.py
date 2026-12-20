"""Exercise the real playback state machine and board IPC without native Qt."""
import ast
import builtins
import json
from collections import deque
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

ROOT = Path(__file__).resolve().parents[1] / 'src/fusionvrm'


def load_class(file, name, namespace):
    source = ROOT / file
    node = next(n for n in ast.parse(source.read_text()).body if isinstance(n, ast.ClassDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), namespace)
    return namespace[name]


@pytest.fixture
def music(tmp_path):
    import html
    import threading
    from fusionvrm.media.music_display import display_options
    source = ROOT / 'ui/music_player.py'
    nodes = [n for n in ast.parse(source.read_text()).body if isinstance(n, (ast.ClassDef, ast.FunctionDef))]
    class QObject:
        def __init__(self, owner): pass
    player = Mock()
    media = SimpleNamespace(MediaStatus=SimpleNamespace(EndOfMedia='end', InvalidMedia='invalid'))
    class PlayerFactory:
        MediaStatus = media.MediaStatus
        def __new__(cls, owner): return player
    # This extracted class uses a Python QObject substitute. Its local imports
    # must not construct native Qt children with that substitute as a parent.
    timer, buffer_output = Mock(), Mock()
    qt_core = SimpleNamespace(QTimer=Mock(return_value=timer))
    qt_multimedia = SimpleNamespace(QAudioBufferOutput=Mock(return_value=buffer_output))
    def fixture_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name == 'PySide6.QtCore' and tuple(fromlist) == ('QTimer',):
            return qt_core
        if level == 0 and name == 'PySide6.QtMultimedia' and tuple(fromlist) == ('QAudioBufferOutput',):
            return qt_multimedia
        return builtins.__import__(name, globals, locals, fromlist, level)
    # Restrict the replacement to this namespace; real Qt tests remain intact.
    ns = dict(__builtins__={**vars(builtins), '__import__': fixture_import},
              QObject=QObject, QMediaPlayer=PlayerFactory, QAudioOutput=lambda _: Mock(),
              QUrl=type('Url', (), {'fromLocalFile': staticmethod(str)}), html=html, json=json,
              Path=Path, threading=threading, deque=deque, display_options=display_options)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), ns)
    board, session = Mock(), Mock()
    owner = SimpleNamespace(board=board, ensure_board=lambda: board, ctl=Mock(), quitting=False, active_realtime=lambda:session)
    m = ns['MusicPlayer'](owner)
    qt_core.QTimer.assert_called_once_with(m)
    timer.setInterval.assert_called_once_with(50)
    timer.timeout.connect.assert_called_once_with(m.publish_frame)
    timer.start.assert_called_once_with()
    qt_multimedia.QAudioBufferOutput.assert_called_once_with(m)
    buffer_output.audioBufferReceived.connect.assert_called_once_with(m.audio_buffer)
    player.setAudioBufferOutput.assert_called_once_with(buffer_output)
    path = tmp_path / 'music' / 'track1' / 'song.flac'; path.parent.mkdir(parents=True); path.touch()
    path.with_name('song.json').write_text(json.dumps({'title':'Test <song>', 'lyrics':'<script>hi</script>'}))
    m.enqueue({'id':'track1', 'result':str(path)})
    m.tick()
    return m, player, board, session, path


def test_pause_resume_waits_for_chat(music):
    m,p,b,s,path = music
    assert m.playing.is_set() and m.current == path
    assert '&lt;script&gt;' in b.music_html.call_args.args[0]
    assert 'main{background:transparent;' in b.music_html.call_args.args[0]
    assert 'color:#fff' in b.music_html.call_args.args[0]
    assert m.current_display=={'board_id':1,'display_css':''}
    m.board_control('track1','pause')
    p.pause.assert_called_once(); assert not s.mock_calls
    assert m.paused and not m.playing.is_set() and m.current == path
    b.music_state.assert_called_with('track1','paused',board_id=1)
    m.board_control('track1','play');m.tick(busy=True)
    assert p.play.call_count == 1 and not m.playing.is_set()
    b.music_state.assert_called_with('track1','waiting',board_id=1)
    m.tick(busy=False)
    assert p.play.call_count == 2 and p.setSource.call_count == 1 and m.playing.is_set()
    assert not s.mock_calls


def test_stop_and_replay(music):
    m,p,b,s,path = music
    m.board_control('other','stop');assert m.playing.is_set()
    m.board_control('track1','stop')
    assert not m.playing.is_set() and m.current is None and not m.queue
    p.stop.assert_called_once();assert not s.mock_calls
    b.music_state.assert_called_with('track1','stopped',board_id=1)
    m.board_control('track1','play');m.tick(busy=True)
    b.music_state.assert_called_with('track1','waiting',board_id=1)
    m.board_control('track1','stop');m.tick()
    assert p.play.call_count==1
    m.board_control('track1','play');m.tick()
    assert m.current==path and p.play.call_count==2
    m.status('end');assert not m.playing.is_set()
    b.music_state.assert_called_with('track1','stopped',board_id=1)


def test_paused_stop_and_resume_cancel(music):
    m,p,b,s,path = music
    m.board_control('track1','pause');m.board_control('track1','play')
    m.board_control('track1','pause');m.tick()
    assert m.paused and not m.resume_requested and p.play.call_count==1
    m.board_control('track1','stop');assert m.current is None and not m.playing.is_set()
    b.music_state.assert_called_with('track1','stopped',board_id=1)


def test_proxy_rejects_stale_or_non_music_actions():
    source = ROOT / 'board/browser_proxy.py'
    cls = next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='BrowserProxy')
    method = next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='read')
    ns={'json':json};exec(compile(ast.Module(body=[method],type_ignores=[]),str(source),'exec'),ns)
    owner=SimpleNamespace(quitting=False,music_player=Mock())
    proxy=SimpleNamespace(buffer=b'',process=Mock(),music_id='track1',display_seq=4,source_kind='html',desired_visible=True,owner=owner)
    def event(**kw):return dict(music_action='pause',music_id='track1',music_seq=4)|kw
    events=[event(music_seq=3),event(music_id='other'),event(music_action='unknown'),event()]
    proxy.process.readAllStandardOutput.return_value=('\n'.join(map(json.dumps,events))+'\n').encode()
    ns['read'](proxy);owner.music_player.board_control.assert_called_once_with('track1','pause',board_id=1)
    proxy.source_kind='url';ns['read'](proxy);assert owner.music_player.board_control.call_count==1


def test_voice_pause_resume_and_stop_do_not_gate_session(music):
    m,p,b,s,path = music
    m.tick(busy=True)
    assert m.playing.is_set() and not s.mock_calls
    m.pause(); assert m.paused and not m.playing.is_set()
    m.resume();m.tick(busy=True)
    assert m.paused and m.resume_requested
    m.tick(busy=False);assert m.playing.is_set() and not m.paused
    m.stop();assert not m.playing.is_set() and not s.mock_calls


def test_music_function_tools_dispatch():
    from fusionvrm.media.tools import MediaTools
    manager=SimpleNamespace(cfg={'enabled':False,'music_external_enabled':True})
    control=Mock();tools=MediaTools(manager,Mock(),control)
    names={t['name'] for t in tools.definitions()}
    for action in ('stop','pause','resume'):
        name=action+'_music';assert name in names
        assert tools.execute(name,{})=={'ok':True,'status':action+'_requested'}
        control.assert_called_with({'action':action,'id':None})


def test_normal_tts_lipsync_is_not_music_lipsync():
    import threading
    source=ROOT/'character/character_controller.py'
    methods={'local_mouth','monitor_mouth','set_music_playback','set_local_lipsync'}
    nodes=[n for c in ast.parse(source.read_text()).body if isinstance(c,ast.ClassDef) for n in c.body if isinstance(n,ast.FunctionDef) and n.name in methods]
    ns={};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),ns)
    ctl=SimpleNamespace(lock=threading.RLock(),local_lipsync=True,music_playback=False,dispatch=Mock(),audio_mode='monitor',state={'ready':True})
    ns['set_music_playback'](ctl,True);ns['local_mouth'](ctl,.5)
    ctl.dispatch.emit.assert_called_once_with({'op':'mouth','value':.5})
    ctl.dispatch.reset_mock();ns['set_local_lipsync'](ctl,False);ctl.dispatch.reset_mock()
    ns['monitor_mouth'](ctl,.8);ctl.dispatch.emit.assert_not_called()


def test_music_relocates_and_restylizes_without_restarting(music):
    m,p,b,s,path=music
    m.enqueue({'id':'track1','result':str(path)},board_id=3,display_css='main{background:linear-gradient(red,blue)}')
    assert m.current==path and p.play.call_count==1 and p.setSource.call_count==1
    assert b.music_html.call_args.kwargs=={'board_id':3}
    assert 'linear-gradient' in b.music_html.call_args.args[0]
    m.board_control('track1','pause',board_id=1)
    assert not m.paused
    m.board_control('track1','pause',board_id=3)
    assert m.paused
    m.board_control('track1','play',board_id=3);m.tick()
    assert not m.paused
    m.finish();m.board_control('track1','play',board_id=3);m.tick()
    assert m.current_display=={'board_id':3,'display_css':'main{background:linear-gradient(red,blue)}'}


def test_queue_preserves_display_per_song(music):
    m,p,b,s,path=music
    other=path.parent.parent/'track2'/'song.flac';other.parent.mkdir();other.touch()
    m.enqueue({'id':'track2','result':str(other)},board_id=5,display_css='pre{text-align:center}')
    m.finish();m.tick()
    assert m.current==other and b.music_html.call_args.kwargs=={'board_id':5}
    assert 'text-align:center' in b.music_html.call_args.args[0]
    m.board_control('track1','stop',board_id=1)
    assert m.current==other


def test_display_tool_options_stay_local():
    from fusionvrm.media.tools import MediaTools
    m=Mock();m.cfg={'enabled':False,'music_external_enabled':True,'music_timeout':30,'music_auto_play':True,'notify':True}
    m.executor_names.return_value=[];m.submit_job.return_value={'id':'x'};m.status.return_value={'kind':'music','state':'completed'}
    control=Mock();tools=MediaTools(m,Mock(),control)
    args=dict(url='https://music.test/song.mp3',title='x',lyrics='x',board_id=4,display_css='')
    m.download_music.return_value={'id':'x'}
    assert tools.execute('play_music',args)['ok']
    m.download_music.assert_called_once_with(args['url'],title='x',lyrics='x',display={'board_id':4,'display_css':''})
    assert tools.execute('play_music',dict(task_id='x',board_id=5,display_css='pre{text-align:center}'))['ok']
    control.assert_called_once_with(dict(action='play',id='x',board_id=5,display_css='pre{text-align:center}'))
    for opts in (dict(board_id=6),dict(board_id=True),dict(display_css='arbitrary CSS')):
        assert not tools.execute('play_music',args|opts)['ok']
        assert not tools.execute('play_music',dict(task_id='x')|opts)['ok']
    assert m.download_music.call_count==1 and control.call_count==1


def test_proxy_routes_only_matching_layer_music_token():
    source=ROOT/'board/browser_proxy.py'
    cls=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='BrowserProxy')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='read')
    ns={'json':json};exec(compile(ast.Module(body=[method],type_ignores=[]),str(source),'exec'),ns)
    owner=SimpleNamespace(quitting=False,music_player=Mock())
    proxy=SimpleNamespace(buffer=b'',process=Mock(),layer_music={3:('song',10)},desired_board_ids={3,4},owner=owner)
    event=dict(music_action='pause',music_id='song',music_seq=10,board_id=3)
    events=[event|dict(board_id=4),event|dict(music_seq=9),event|dict(board_id=True),event]
    proxy.process.readAllStandardOutput.return_value=('\n'.join(map(json.dumps,events))+'\n').encode()
    ns['read'](proxy);owner.music_player.board_control.assert_called_once_with('song','pause',board_id=3)


@pytest.mark.parametrize('css', ['</style><script>alert(1)</script>', '@import "https://example.org/a.css";', 'main{background:url(https://example.org/a)}', 'x'*8193, None, 'classic'])
def test_invalid_lyric_css_rejected(css):
    from fusionvrm.media.music_display import display_options
    with pytest.raises(ValueError):display_options({'display_css':css})


def test_css_schema_is_freeform():
    from fusionvrm.media.music_display import DISPLAY_PROPERTIES,display_options
    schema=DISPLAY_PROPERTIES['display_css']
    assert 'enum' not in schema and schema['default']==''
    css='@keyframes glow{0%{color:white}100%{color:pink}} pre{animation:glow 3s alternate infinite}'
    assert display_options({'display_css':css})['display_css']==css


def test_default_lyrics_use_responsive_columns_and_custom_css_can_override(music):
    m, _, b, _, path = music
    source = b.music_html.call_args.args[0]
    assert 'column-width:18em;column-count:3;column-gap:2em;column-fill:balance' in source
    assert '<main><h1>' in source and '<pre>' in source and '<pre hidden>' not in source
    css = 'pre{column-count:1;column-width:auto}'
    m.enqueue({'id':'track1','result':str(path)},display_css=css)
    updated = b.music_html.call_args.args[0]
    assert updated.index('column-count:3') < updated.index(css)
    assert m.playing.is_set()


def test_obsolete_motion_button_is_ignored(music):
    m,p,b,s,path=music
    m.board_control('track1','motion_on')
    m.owner.ctl.set_music_motion.assert_not_called()
    assert m.playing.is_set() and m.current==path and p.play.call_count==1

@pytest.mark.parametrize('ext',['mp3','wav'])
def test_external_music_local_playback(music,ext):
    m,p,b,s,path=music
    other=path.parent.parent/'external'/('song.'+ext);other.parent.mkdir();other.touch()
    m.enqueue({'id':'external','result':str(other)});m.finish();m.tick()
    assert m.current==other
    p.setSource.assert_called_with(str(other))


def test_visual_design_is_saved_and_reloaded(music):
    m,p,b,s,path=music
    fragment='<canvas></canvas><script>window.test=1</script>'
    m.enqueue({'id':'track1','result':str(path)},visual_html=fragment)
    page=b.music_html.call_args.args[0]
    assert 'sandbox="allow-scripts"' in page and '&lt;script&gt;' in page
    assert '歌詞を表示' not in page and '歌詞を隠す' not in page
    assert '<pre>' in page and '<pre hidden>' not in page and '標準表示に切替' not in page
    assert 'standard-scene' not in page and '<progress' not in page and 'id="clock"' not in page
    assert json.loads(path.with_name('display.json').read_text())['visual_html']==fragment
    m.finish();m.enqueue({'id':'track1','result':str(path)});m.tick()
    assert m.current_display['visual_html']==fragment
    p.isSeekable.return_value=True;p.duration.return_value=10000
    m.board_control('track1','seek:20000');p.setPosition.assert_called_once_with(10000)
    m.board_control('other','seek:10');assert p.setPosition.call_count==1
