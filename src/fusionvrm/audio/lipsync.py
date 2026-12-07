"""PCM16 amplitude mapping shared by the local test and WebSocket receiver."""
import math
import struct
import wave


def mouth_level(pcm: bytes, gain: float = 7.0) -> float:
    if not pcm:
        return 0.0
    if len(pcm) % 2:
        raise ValueError('PCM16 requires complete samples')
    rms = math.sqrt(sum(x[0] ** 2 for x in struct.iter_unpack('<h', pcm)) / (len(pcm)//2)) / 32768
    return min(1.0, max(0.0, (rms - .008) * gain))


def read_wav(path):
    """Read a bounded, uncompressed 16-bit mono/stereo WAV."""
    with wave.open(str(path), 'rb') as f:
        channels, width, rate, frames = f.getnchannels(), f.getsampwidth(), f.getframerate(), f.getnframes()
        if width != 2 or channels not in (1, 2) or not 8000 <= rate <= 192000 or f.getcomptype() != 'NONE':
            raise ValueError('PCM16 WAV（モノラルまたはステレオ，8～192 kHz）が必要です')
        if frames <= 0 or frames * channels * width > 64 * 1024 * 1024:
            raise ValueError('空の音声または64 MiBを超えるPCMデータは使用できません')
        pcm = f.readframes(frames)
        if len(pcm) != frames * channels * width:
            raise ValueError('WAVデータが途中で切れています')
    return pcm, rate, channels


def frame_level(pcm, rate, channels, elapsed_us, gain=7.0):
    start = max(0, int(elapsed_us * rate / 1_000_000))
    stride = channels * 2
    return mouth_level(pcm[start*stride:(start+max(1,rate//50))*stride], gain)
