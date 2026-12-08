"""Load the bundled capture cue as 24 kHz mono PCM for the AEC playback path."""
import wave
import numpy as np
from fusionvrm.core.paths import RESOURCES

def capture_pcm():
    with wave.open(str(RESOURCES/'assets'/'vision_pipo.wav'),'rb') as f:
        if (f.getframerate(),f.getnchannels(),f.getsampwidth())!=(48000,1,2):
            raise ValueError('Unexpected capture sound format')
        x=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.int32)
    # Pairwise low-pass before decimation; source is a low-frequency synthesized cue.
    x=x[:len(x)//2*2].reshape(-1,2).mean(axis=1)
    return np.rint(x*.7).astype('<i2').tobytes()
