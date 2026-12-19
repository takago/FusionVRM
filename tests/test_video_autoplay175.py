"""Exercise the real panel methods without requiring Qt or a display server."""
import ast
from enum import Enum, auto
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/fusionvrm/board/media_panel.py'

class Status(Enum):
    LoadingMedia=auto(); LoadedMedia=auto(); BufferedMedia=auto(); BufferingMedia=auto(); StalledMedia=auto(); EndOfMedia=auto(); InvalidMedia=auto()
class State(Enum):
    PlayingState=auto(); PausedState=auto(); StoppedState=auto()

def panel(autoplay=True, visible=True):
    # Strip only the Qt import from the tested methods; substitute matching enums.
    cls=next(n for n in ast.parse(SOURCE.read_text()).body if isinstance(n,ast.ClassDef))
    names={'schedule_video','attach_video','maybe_play','media_status','toggle','pause','stop_video','clear'}
    nodes=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names]
    for n in nodes:
        n.body=[x for x in n.body if not isinstance(x,ast.ImportFrom)]
    ns={'QMediaPlayer':SimpleNamespace(MediaStatus=Status,PlaybackState=State),'QUrl':lambda:'empty','print':Mock(),'sys':SimpleNamespace(stderr=None)}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(SOURCE),'exec'),ns)
    P=type('Panel',(),{name:ns[name] for name in names});p=P()
    p.kind='video';p.want_play=autoplay;p.pending_source='new';p.isVisible=Mock(return_value=visible);p.attach_timer=Mock();p.player=Mock();p.player.mediaStatus.return_value=Status.LoadingMedia;p.player.playbackState.return_value=State.StoppedState
    p.player.play.side_effect=lambda:setattr(p.player.playbackState,'return_value',State.PlayingState)
    p.player.pause.side_effect=lambda:setattr(p.player.playbackState,'return_value',State.PausedState)
    p.player.stop.side_effect=lambda:setattr(p.player.playbackState,'return_value',State.StoppedState)
    p.first_pix=None;p.cancel_poster=Mock();p.image=Mock();p.controls=Mock();p.duration_changed=Mock();p.position_changed=Mock()
    return p

def loaded(p):
    p.player.mediaStatus.return_value=Status.LoadedMedia;p.media_status(Status.LoadedMedia);p.attach_video()

def test_autoplay_waits_for_visible_and_loaded():
    p=panel(visible=False);p.attach_video();p.player.setSource.assert_not_called()
    p.isVisible.return_value=True;p.schedule_video();p.attach_timer.start.assert_called_once_with(0)
    p.attach_video();p.player.setSource.assert_called_once_with('new');p.player.play.assert_not_called()
    loaded(p);p.player.play.assert_called_once()
    p.attach_video();p.player.play.assert_called_once()

def test_autoplay_disabled_manual_play_works():
    p=panel(autoplay=False);p.attach_video();loaded(p);p.player.play.assert_not_called()
    p.toggle();p.player.play.assert_called_once()

def test_hide_resume_and_manual_pause():
    p=panel();p.attach_video();loaded(p)
    p.isVisible.return_value=False;p.pause();assert p.want_play
    p.attach_video();assert p.player.play.call_count==1
    p.isVisible.return_value=True;p.attach_video();assert p.player.play.call_count==2
    p.toggle();assert not p.want_play
    p.pause();p.attach_video();assert p.player.play.call_count==2

def test_hide_while_loading_does_not_start_audio():
    p=panel();p.attach_video();p.isVisible.return_value=False;p.pause();loaded(p);p.player.play.assert_not_called()
    p.isVisible.return_value=True;p.attach_video();p.player.play.assert_called_once()

def test_stop_during_load_and_end_do_not_resume():
    p=panel();p.attach_video();p.stop_video();loaded(p);p.player.play.assert_not_called()
    p.toggle();p.player.play.assert_called_once()
    p.player.mediaStatus.return_value=Status.EndOfMedia;p.player.playbackState.return_value=State.StoppedState;p.media_status(Status.EndOfMedia)
    p.attach_video();p.player.play.assert_called_once()
    p.toggle();assert p.player.play.call_count==2

def test_clear_cancels_pending_and_late_status():
    p=panel();p.clear();loaded(p);p.player.play.assert_not_called();assert not p.want_play and p.pending_source is None

def test_setting_persisted_and_read_for_each_new_video():
    main=(ROOT/'src/fusionvrm/ui/main_menu.py').read_text();s=SOURCE.read_text()
    assert "settings.addAction('ボード動画の自動再生')" in main
    assert "video_settings.setValue('video/autoplay',on);video_settings.sync()" in main
    assert "self.settings.sync();self.want_play=self.settings.value('video/autoplay',True,type=bool)" in s
