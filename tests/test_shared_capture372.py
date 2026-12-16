"""Regression tests for common Agent/Studio audio setup and ownership."""
from unittest.mock import Mock
import threading
import time
import pytest
from fusionvrm.audio import capture_session
from fusionvrm.audio.direct_voice import DirectVoiceInput
from fusionvrm.realtime.protocol import DEFAULTS


def setup_audio(monkeypatch):
    audio=Mock();audio.read.return_value=b'\x01\x00'*768;audio.state.return_value=(False,0)
    vox=Mock();vox.process.side_effect=lambda x:x
    a=Mock(return_value=audio);v=Mock(return_value=vox)
    monkeypatch.setattr(capture_session,'AudioIO',a);monkeypatch.setattr(capture_session,'VoiceIsolation',v)
    monkeypatch.setattr(capture_session,'SAMPLE',Mock(is_file=Mock(return_value=True)))
    return audio,vox,a,v


def test_capture_session_options_and_exclusion(monkeypatch):
    audio,vox,a,v=setup_audio(monkeypatch)
    cfg={**DEFAULTS,'voxlock':True,'voxlock_device':'cuda','voxlock_gpu_index':2,'mic_gain':2.5,'aec_delay':35,'aec_monitor_source':'test.monitor'}
    with capture_session.CaptureSession(4,5,cfg) as agent:
        assert agent.audio is audio and agent.isolation is vox
        with pytest.raises(RuntimeError,match='終了処理中'):capture_session.CaptureSession(4,5,cfg,playback=False)
    with capture_session.CaptureSession(4,5,cfg,playback=False):pass
    assert a.call_args_list[0]==a.call_args_list[1]
    assert a.call_args.kwargs==dict(playback=True,aec=True,aec_delay=35,aec_monitor=True,aec_monitor_source='test.monitor',mic_gain=2.5,speaker_gain=1.)
    assert v.call_args.kwargs==dict(device='cuda',gpu_index=2)
    assert audio.close.call_count==vox.close.call_count==2


def test_setup_failure_releases_lease(monkeypatch):
    audio,vox,a,v=setup_audio(monkeypatch)
    audio.start.side_effect=RuntimeError('device failed')
    cfg={**DEFAULTS,'voxlock':True}
    with pytest.raises(RuntimeError,match='device failed'):capture_session.CaptureSession(None,None,cfg)
    audio.close.assert_called_once();vox.close.assert_called_once()
    audio.start.side_effect=None
    with capture_session.CaptureSession(None,None,cfg):pass


def test_direct_uses_chat_capture_and_releases_while_inference_pending(monkeypatch):
    audio,vox,a,v=setup_audio(monkeypatch)
    cfg={**DEFAULTS,'voxlock':True,'aec':False,'speech_start_ms':32,'silence_duration_ms':32,'prefix_padding_ms':0}
    model=Mock(side_effect=[1,0]);stop=threading.Event()
    with DirectVoiceInput(1,2,cfg,model,stop) as direct:
        assert direct.listen(lambda:None,Mock())
        assert direct.paused and audio.capture_muted is True
        assert vox.process.called and a.call_args.kwargs['playback'] is False
        direct.request_stop()
        direct.worker.thread.join(2)
        assert not direct.worker.thread.is_alive()
        audio.close.assert_called_once();vox.close.assert_called_once()
        # The native lease is released, even before the network worker exits.
        with capture_session.CaptureSession(1,2,cfg):pass
    assert v.call_count==2  # one Studio session + one Agent, not per utterance


def test_no_silent_fallback_without_enrollment(monkeypatch):
    audio,vox,a,v=setup_audio(monkeypatch)
    capture_session.SAMPLE.is_file.return_value=False
    with pytest.raises(RuntimeError,match='登録音声'):
        capture_session.CaptureSession(None,None,{**DEFAULTS,'voxlock':True})
    a.assert_not_called();v.assert_not_called()
