import wave
from pathlib import Path
from fusionvrm.ui.footstep_sound import FootstepSound


def test_bundled_footstep_is_short_local_pcm():
    path = Path(__file__).resolve().parents[1] / 'src/fusionvrm/resources/assets/footstep.wav'
    with wave.open(str(path), 'rb') as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, 48000)
        assert 0.1 < f.getnframes() / f.getframerate() < 0.2
        assert any(f.readframes(f.getnframes()))


def test_sound_lazy_and_bounds():
    sound = FootstepSound(None)
    for volume in (0, -1, 101, float('nan')):
        sound.play(volume)
        assert sound.effect is None
    sound.stop()


def test_stage_audio_does_not_interfere_with_voice_or_music():
    import math
    from types import SimpleNamespace
    from unittest.mock import Mock
    from test_stage_panels271 import compile_method
    action = compile_method('ui/main_stage.py', 'stage_action', math=math, BUSY_PHASES={'think', 'speak'})
    owner = SimpleNamespace(quitting=False, walk_mode=True, isVisible=lambda:True,
        active_realtime=lambda:None, music_player=SimpleNamespace(playing=Mock()), footstep_sound=Mock())
    owner.music_player.playing.is_set.return_value=False
    action(owner, 'footstep', '35');owner.footstep_sound.play.assert_called_once_with(35.)
    owner.walk_mode=False;action(owner,'footstep','35');owner.walk_mode=True
    owner.music_player.playing.is_set.return_value=True;action(owner,'footstep','35')
    owner.music_player.playing.is_set.return_value=False
    for listening, phase, playing in [(True,'',False),(False,'recognize',False),(False,'',True)]:
        owner.active_realtime=lambda:SimpleNamespace(listening=listening, progress=SimpleNamespace(phase=phase), audio=SimpleNamespace(state=lambda:(playing,0)))
        action(owner,'footstep','35')
    assert owner.footstep_sound.play.call_count==1
