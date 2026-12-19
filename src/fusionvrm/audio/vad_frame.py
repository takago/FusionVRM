"""Fixed 24 kHz PCM16 to 16 kHz PCM16 conversion for Silero VAD."""
import numpy as np
from fusionvrm.audio.realtime_audio import pcm

# Fixed 32 ms conversion shared by Studio and the local input diagnostic.
_POS = np.arange(512) * 1.5
_INDEX = _POS.astype(int)
_FRAC = _POS - _INDEX


def vad_frame(raw):
    if len(raw) != 1536:
        raise ValueError('Expected 32 ms of 24 kHz PCM16')
    x = np.frombuffer(raw, dtype='<i2').astype(np.float32)
    return pcm(x[_INDEX]*(1-_FRAC) + x[_INDEX+1]*_FRAC)
