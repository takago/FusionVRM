import io
import json
import wave
from unittest.mock import patch

import pytest
from fusionvrm.audio import calibration, speech
from fusionvrm.network import openai_settings
from fusionvrm.core.numbers import bounded_float, is_number_in_range


def wav(samples, channels=1, width=2, rate=24000):
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(samples)
    return out.getvalue()


def test_legacy_imports_are_shared_functions():
    assert calibration.synthesize is speech.synthesize
    assert calibration.play_guide is speech.play_pcm
    assert calibration.validate_api is openai_settings.validate_api
    assert calibration.list_models is openai_settings.list_models


def test_speech_request_and_pcm():
    raw = b'\x10\x00\xf0\xff' * 16
    with patch('fusionvrm.network.backend_http.read_backend', return_value=wav(raw)) as read:
        assert speech.synthesize('http://localhost/v1/', 'key', 'model', 'voice', 'こんにちは') == raw
    req = read.call_args.args[0]
    assert req.full_url == 'http://localhost/v1/audio/speech'
    assert req.get_header('Authorization') == 'Bearer key'
    assert req.get_method() == 'POST'
    assert json.loads(req.data) == dict(model='model', voice='voice', input='こんにちは', response_format='wav')
    assert read.call_args.kwargs['timeout'] == 60


def test_stereo_downmix():
    raw = b'\x02\x00\x04\x00' * 8
    with patch('fusionvrm.network.backend_http.read_backend', return_value=wav(raw, channels=2)):
        assert speech.synthesize('http://localhost/v1', '', 'm', 'v', 'x') == b'\x03\x00' * 8


@pytest.mark.parametrize('raw', [wav(b'\0'*20,width=1), wav(b'\0'*24,channels=3), wav(b'\0'*20,rate=4000), wav(b'\0'*(24000*2*21))])
def test_invalid_wav_rejected(raw):
    with patch('fusionvrm.network.backend_http.read_backend', return_value=raw):
        with pytest.raises(ValueError, match='PCM16 WAV'):
            speech.synthesize('http://localhost/v1', '', 'm', 'v', 'x')


@pytest.mark.parametrize('value', [None, '0.5', True, float('nan'), float('inf'), -1, 2, 10**1000])
def test_strict_numbers(value):
    assert not is_number_in_range(value, 0, 1)


def test_preference_numbers():
    assert bounded_float('0.5', .2, 0, 1) == .5
    assert bounded_float(2, .2, 0, 1) == 1
    assert bounded_float(float('nan'), .2, 0, 1) == .2
    assert bounded_float(10**1000, .2, 0, 1) == .2
    assert is_number_in_range(0, 0, 1)
    assert is_number_in_range(.5, 0, 1)
    assert is_number_in_range(1, 0, 1)


@pytest.mark.parametrize('raw', [wav(b''), wav(b'\0'*32)[:-2]])
def test_empty_or_truncated_wav_rejected(raw):
    with patch('fusionvrm.network.backend_http.read_backend', return_value=raw):
        with pytest.raises(ValueError, match='PCM16 WAV'):
            speech.synthesize('http://localhost/v1', '', 'm', 'v', 'x')
