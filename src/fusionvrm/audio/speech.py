"""Standalone HTTP speech synthesis and cancellable PCM playback.
Realtime streaming audio retains its existing transport and playback lifecycle.
"""
import io
import json
import time
import wave
from urllib.request import Request

import numpy as np
from fusionvrm.audio.realtime_audio import RATE, Resampler, pcm


def synthesize(base,key,model,voice,text):
    from fusionvrm.core.config_store import check_url
    from fusionvrm.network.backend_http import read_backend
    url=base.rstrip('/')+'/audio/speech';check_url(url)
    payload=dict(model=model,voice=voice,input=text,response_format='wav')
    headers={'Content-Type':'application/json','Accept':'audio/wav'}
    if key:headers['Authorization']='Bearer '+key
    raw=read_backend(Request(url,data=json.dumps(payload).encode(),headers=headers,method='POST'),timeout=60,limit=8*1024*1024,label='TTS')
    if len(raw)>8*1024*1024:raise ValueError('TTS音声が大きすぎます')
    with wave.open(io.BytesIO(raw),'rb') as w:
        if w.getsampwidth()!=2 or not 1<=w.getnchannels()<=2 or not 8000<=w.getframerate()<=96000 or w.getnframes()>w.getframerate()*20:raise ValueError('TTSは20秒以内のPCM16 WAVが必要です')
        frames=w.readframes(w.getnframes())
        if not frames or len(frames)!=w.getnframes()*w.getnchannels()*2:
            raise ValueError('TTS PCM16 WAVの音声データが空または不完全です')
        x=np.frombuffer(frames,dtype='<i2').reshape(-1,w.getnchannels()).astype(np.float32).mean(axis=1)
        return pcm(Resampler(w.getframerate(),RATE).process(x))


def play_pcm(raw, speaker, gain, stop, audio_factory=None):
    """Return only after the output queue and PortAudio device buffer drain.
    Cancellation aborts rather than draining. Never use TTS generation completion as playback completion.
    """
    if stop.is_set():raise InterruptedError('中止')
    if not raw:raise ValueError('再生音声がありません')
    if audio_factory is None:
        from fusionvrm.audio.realtime_audio import AudioIO
        audio_factory=AudioIO
    audio=audio_factory(speaker=speaker,capture=False,speaker_gain=gain)
    try:
        audio.write(raw);audio.start()
        deadline=time.monotonic()+len(raw)/(RATE*2)+30
        while audio.state()[0]:
            audio.check()
            if stop.wait(.02):raise InterruptedError('中止')
            if time.monotonic()>deadline:raise TimeoutError('音声再生タイムアウト')
        if stop.is_set():raise InterruptedError('中止')
        audio.check()
        # PortAudio stop waits for pending output buffers to play.
        audio.sink.stop()
        if stop.is_set():raise InterruptedError('中止')
    finally:audio.close()
