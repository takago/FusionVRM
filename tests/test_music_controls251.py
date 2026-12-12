"""Exercise the real playback state machine and board IPC without native Qt."""
import ast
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
    source = ROOT / 'ui/music_player.py'
    nodes = [n for n in ast.parse(source.read_text()).body if isinstance(n, (ast.ClassDef, ast.FunctionDef))]
    class QObject:
        def __init__(self, owner): pass
    player = Mock()
    media = SimpleNamespace(MediaStatus=SimpleNamespace(EndOfMedia='end', InvalidMedia='invalid'))
    class PlayerFactory:
        MediaStatus = media.MediaStatus
        def __new__(cls, owner): return player
    ns = dict(QObject=QObject, QMediaPlayer=PlayerFactory, QAudioOutput=lambda _: Mock(),
              QUrl=type('Url', (), {'fromLocalFile': staticmethod(str)}), html=html, json=json,
              Path=Path, threading=threading, deque=deque)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), ns)
    board, session = Mock(), Mock()
    owner = SimpleNamespace(board=board, ensure_board=lambda: board, ctl=Mock(), quitting=False, active_realtime=lambda:session)
    m = ns['MusicPlayer'](owner)
    path = tmp_path / 'music' / 'track1' / 'song.flac'; path.parent.mkdir(parents=True); path.touch()
    path.with_name('song.json').write_text(json.dumps({'title':'Test <song>', 'lyrics':'<script>hi</script>'}))
    m.enqueue({'id':'track1', 'result':str(path)})
    m.tick()
    return m, player, board, session, path


def test_pause_resume_waits_for_chat(music):
    m,p,b,s,path = music
    assert m.playing.is_set() and m.current == path
    assert '&lt;script&gt;' in b.music_html.call_args.args[0]
    m.board_control('track1','pause')
    p.pause.assert_called_once(); assert not s.mock_calls
    assert m.paused and not m.playing.is_set() and m.current == path
    b.music_state.assert_called_with('track1','paused')
    m.board_control('track1','play');m.tick(busy=True)
    assert p.play.call_count == 1 and not m.playing.is_set()
    b.music_state.assert_called_with('track1','waiting')
    m.tick(busy=False)
    assert p.play.call_count == 2 and p.setSource.call_count == 1 and m.playing.is_set()
    assert not s.mock_calls


def test_stop_and_replay(music):
    m,p,b,s,path = music
    m.board_control('other','stop');assert m.playing.is_set()
    m.board_control('track1','stop')
    assert not m.playing.is_set() and m.current is None and not m.queue
    p.stop.assert_called_once();assert not s.mock_calls
    b.music_state.assert_called_with('track1','stopped')
    m.board_control('track1','play');m.tick(busy=True)
    b.music_state.assert_called_with('track1','waiting')
    m.board_control('track1','stop');m.tick()
    assert p.play.call_count==1
    m.board_control('track1','play');m.tick()
    assert m.current==path and p.play.call_count==2
    m.status('end');assert not m.playing.is_set()
    b.music_state.assert_called_with('track1','stopped')


def test_paused_stop_and_resume_cancel(music):
    m,p,b,s,path = music
    m.board_control('track1','pause');m.board_control('track1','play')
    m.board_control('track1','pause');m.tick()
    assert m.paused and not m.resume_requested and p.play.call_count==1
    m.board_control('track1','stop');assert m.current is None and not m.playing.is_set()
    b.music_state.assert_called_with('track1','stopped')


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
    ns['read'](proxy);owner.music_player.board_control.assert_called_once_with('track1','pause')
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
    manager=SimpleNamespace(cfg={'enabled':False,'music_enabled':True})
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
