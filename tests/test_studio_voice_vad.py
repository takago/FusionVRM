import io
import sys
import wave
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fusionvrm.motion.direct_control import VoiceSegmenter, Cancelled
from fusionvrm.audio.direct_voice import DirectVoiceInput, vad_frame
from fusionvrm.realtime.protocol import DEFAULTS
import threading
import numpy as np


def frame(i):
    return i.to_bytes(2,'little')*512


def test_silence_never_sends_and_preroll_is_bounded():
    vad=VoiceSegmenter()
    for i in range(1000):assert vad.feed(frame(i),.01) is None
    assert not vad.active and not vad.blocks and len(vad.prefix)==13


def test_start_end_preroll_and_next_utterance():
    vad=VoiceSegmenter()
    for i in range(20):assert vad.feed(frame(i),0) is None
    for i in range(20,24):assert vad.feed(frame(i),.9) is None
    assert vad.active
    for i in range(24,38):assert vad.feed(frame(i),0) is None
    assert vad.feed(frame(38),0)==b''.join(frame(i) for i in range(10,39))
    assert not vad.active
    for i in range(3):assert vad.feed(frame(1),1) is None
    for i in range(14):assert vad.feed(frame(2),0) is None
    assert vad.feed(frame(2),0)==frame(1)*3+frame(2)*15


def test_brief_noise_and_short_pause_do_not_end_utterance():
    vad=VoiceSegmenter()
    for p in [1,1,0,0,0]:assert vad.feed(frame(1),p) is None
    assert not vad.active
    for p in [1,1,1]+[0]*10+[1]+[0]*14:assert vad.feed(frame(1),p) is None
    assert vad.feed(frame(1),0)


def test_long_speech_is_bounded():
    vad=VoiceSegmenter(max_seconds=1)
    for _ in range(30):assert vad.feed(frame(1),1) is None
    assert len(vad.feed(frame(1),1))==31*1024



def test_shared_listener_uses_config_and_pauses_between_commands():
    model=Mock(side_effect=[0]*4+[1]*2+[0]*4+[1]*2+[0]*4)
    cfg={**DEFAULTS,'threshold':.8,'speech_start_ms':64,'silence_duration_ms':128,'prefix_padding_ms':32}
    voice=DirectVoiceInput(1,2,cfg,model,threading.Event());voice.worker=Mock()
    def feed_frames(n):
        for i in range(n):voice.sink.audio((b'\x01\x00'*768))
    feed_frames(10);status=Mock()
    data=voice.listen(lambda:None,status)
    with wave.open(io.BytesIO(data),'rb') as w:
        assert w.getframerate()==16000 and w.getnchannels()==1 and w.getsampwidth()==2
        assert w.getnframes()==7*512
    assert voice.paused;voice.worker.set_muted.assert_called_once_with(True)
    # A stale queued frame must not survive resume; fresh frames arrive after unmute.
    feed_frames(1)
    voice.worker.set_muted.side_effect=lambda muted: feed_frames(6) if not muted else None
    data=voice.listen(lambda:None,status)
    assert voice.paused and model.reset.call_count==2
    assert [c.args[0] for c in voice.worker.set_muted.call_args_list]==[True,False,True]
    assert all(len(c.args[0])==1024 for c in model.call_args_list)


def test_stop_discards_partial_audio():
    voice=DirectVoiceInput(None,None,DEFAULTS,Mock(return_value=.99),threading.Event());voice.worker=Mock()
    voice.sink.audio(b'\x01\x00'*768)
    voice.request_stop()
    with pytest.raises(Cancelled):voice.listen(lambda:None,Mock())
    voice.worker.stop_event.set.assert_called_once()


def test_fixed_24k_to_16k():
    x=np.arange(768,dtype='<i2')*2
    assert np.array_equal(np.frombuffer(vad_frame(x.tobytes()),dtype='<i2'),np.arange(512)*3)


def test_overflow_is_not_silently_spliced():
    from fusionvrm.audio.direct_voice import VoiceSink
    sink=VoiceSink()
    for _ in range(33):sink.audio(bytes(1536))
    assert sink.stopped.is_set() and sink.error
