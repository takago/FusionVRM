import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/fusionvrm/board/media_panel.py'

def methods(*names,**ns):
    tree=ast.parse(SOURCE.read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef))
    nodes=[n for n in [*tree.body,*cls.body] if isinstance(n,ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(SOURCE),'exec'),ns)
    return ns

def test_sink_frame_is_painted_not_native_surface():
    image=Mock();image.isNull.return_value=False
    pix=Mock();frame=Mock();frame.isValid.return_value=True;frame.toImage.return_value=image
    p=SimpleNamespace(kind='video',pending_source=None,frame_seen=False,rescale=Mock())
    f=methods('video_frame',QPixmap=SimpleNamespace(fromImage=Mock(return_value=pix)),print=Mock(),sys=SimpleNamespace(stderr=None))['video_frame']
    f(p,frame);assert p.pix is pix and p.frame_seen;p.rescale.assert_called_once()
    p.kind='image';f(p,frame);p.rescale.assert_called_once()
    p.kind='video';p.pending_source='new';f(p,frame);p.rescale.assert_called_once()

def test_stale_poster_ignored_and_current_frame_preserved():
    p=SimpleNamespace(poster=Mock(),kind='video',frame_seen=True,pix='playing',rescale=Mock())
    old=Mock();image=Mock();image.isNull.return_value=False
    f=methods('poster_finished',QImage=SimpleNamespace(fromData=Mock(return_value=image)),QPixmap=SimpleNamespace(fromImage=Mock(return_value='first')),print=Mock(),sys=SimpleNamespace(stderr=None))['poster_finished']
    f(p,old);old.readAllStandardOutput.assert_not_called()
    current=p.poster;current.readAllStandardOutput.return_value=b'png';f(p,current)
    assert p.first_pix=='first' and p.pix=='playing';p.rescale.assert_not_called()

def test_preview_before_playback():
    p=SimpleNamespace(poster=Mock(),kind='video',frame_seen=False,rescale=Mock())
    p.poster.readAllStandardOutput.return_value=b'png';image=Mock();image.isNull.return_value=False
    f=methods('poster_finished',QImage=SimpleNamespace(fromData=Mock(return_value=image)),QPixmap=SimpleNamespace(fromImage=Mock(return_value='first')),print=Mock(),sys=SimpleNamespace(stderr=None))['poster_finished']
    f(p,p.poster);assert p.pix=='first';p.rescale.assert_called_once()

def test_time_and_repeat():
    ns=methods('clock_text','repeat_changed');assert ns['clock_text'](3661000)=='1:01:01';assert ns['clock_text'](-1)=='00:00'
    p=SimpleNamespace(player=Mock(),settings=Mock());ns['repeat_changed'](p,True);p.player.setLoops.assert_called_once_with(-1);p.settings.setValue.assert_called_once_with('video/repeat',True)

def test_board_bridge_and_mask_wiring():
    js=(ROOT/'renderer/avatar.js').read_text();assert 'bridge?.openBoardMenu()' in js;assert 'earButton,chatButton,cameraButton,boardButton,cancelButton,folderButton,taskButton].filter' in js
    assert 'board_requested.connect(self.open_board_menu' in (ROOT/'src/fusionvrm/ui/main.py').read_text()
    assert 'self.hide_button.clicked.connect(self.close_layer)' in (ROOT/'src/fusionvrm/board/board.py').read_text()
