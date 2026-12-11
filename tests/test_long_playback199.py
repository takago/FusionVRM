"""Regression: preserve a long TTS burst byte-for-byte, including partial callbacks."""
import numpy as np
from unittest.mock import patch
from fusionvrm.audio.realtime_audio import AudioIO, pcm, Resampler
from fusionvrm.realtime.preamble import PlaybackGate
import threading


def test_ninety_second_burst_and_drain():
    with patch('fusionvrm.audio.realtime_audio.choose_format',return_value=(48000,2)):
        a=AudioIO(capture=False)
    ref=Resampler(24000,48000);expected=bytearray()
    for i in range(90):
        x=(np.arange(24000)+i*137)%20000-10000
        a.write(pcm(x),response_id='r',item_id='i')
        expected.extend(pcm(np.repeat(ref.process(x),2)))
    assert a.diagnostics()['queued_seconds']>89.9
    assert a.diagnostics()['dropped_seconds']==0
    gate=PlaybackGate();event=threading.Event();gate.arm(event);gate.tick(a,now=0)
    assert not event.is_set()
    actual=bytearray()
    while len(a.pending):
        n=min(997*4,len(a.pending));data=bytearray(n)
        a.play_callback(data,n//4,None,None);actual.extend(data)
    assert actual==expected
    assert a.state()[0]  # last nonempty callback still active
    data=bytearray(40);a.play_callback(data,10,None,None)
    assert data==bytes(40) and a.state()==(False,0.)
    gate.tick(a,now=100);assert event.is_set()
    assert a.item_diagnostics()[('r','i',0)]['queued_ms']==0
    assert a.diagnostics()['dropped_seconds']==0


def test_interrupt_discards_backlog_and_next_response_starts_cleanly():
    with patch('fusionvrm.audio.realtime_audio.choose_format',return_value=(24000,1)):
        a=AudioIO(capture=False)
    for _ in range(75):a.write(pcm(np.full(24000,100)),response_id='old',item_id='old-item')
    a.play_callback(bytearray(24000),12000,None,None)
    assert a.interrupt('old')==[dict(type='conversation.item.truncate',item_id='old-item',content_index=0,audio_end_ms=500)]
    assert len(a.pending)==0 and not a.state()[0]
    a.write(pcm([1,2,3]),response_id='new',item_id='new-item')
    data=bytearray(10);a.play_callback(data,5,None,None)
    assert data==pcm([1,2,3,0,0])


def test_realtime_test_completed_response_keeps_audio_and_allows_stop():
    # Exercise the actual GUI handlers without requiring PySide6 or a sound device.
    import ast, time, queue
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock
    path=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/realtime_chat_test.py'
    cls=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='BoardChat')
    names={'on_realtime_event','cancel_response','interrupt_audio'}
    from fusionvrm.realtime import session_audio
    ns={'time':time,'queue':queue,'session_audio':session_audio}
    exec(compile(ast.Module(body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),str(path),'exec'),ns)
    with patch('fusionvrm.audio.realtime_audio.choose_format',return_value=(24000,1)):
        audio=AudioIO(capture=False)
    audio.write(pcm(np.full(24000*65,123)),response_id='r',item_id='i')
    t=Mock();ui=SimpleNamespace(owner=Mock(vision=None),transport=t,audio=audio,busy=True,response='r',blocked=set(),progress=Mock(),preamble=PlaybackGate(),character=Mock(),status=Mock(),refresh=Mock(),system_log=Mock())
    ui.interrupt_audio=lambda transport:ns['interrupt_audio'](ui,transport)
    ns['on_realtime_event'](ui,t,{'type':'response.done','response':{'id':'r','status':'completed'}})
    assert not ui.busy and audio.diagnostics()['queued_seconds']==65
    ns['cancel_response'](ui)
    assert not audio.state()[0] and len(audio.pending)==0
    t.cancel_response.assert_not_called()
    t.send.assert_called_once_with(dict(type='conversation.item.truncate',item_id='i',content_index=0,audio_end_ms=0))
