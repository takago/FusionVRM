"""Bounded PCM analysis for local playback; never receives microphone audio."""
import numpy as np


def analyze_pcm(raw, sample_format, channels, rate):
    formats={'UInt8':('u1',128.,128.),'Int16':('<i2',0.,32768.),'Int32':('<i4',0.,2147483648.),'Float':('<f4',0.,1.)}
    if sample_format not in formats or not 1<=channels<=32 or not 8000<=rate<=384000:
        raise ValueError('unsupported audio format')
    dtype,offset,scale=formats[sample_format];size=np.dtype(dtype).itemsize*channels
    n=min(len(raw)//size,4096)
    if n<64:raise ValueError('short PCM buffer')
    data=np.frombuffer(raw,dtype=dtype,count=n*channels).astype(np.float32).reshape(n,channels)
    data=np.clip(np.nan_to_num((data-offset)/scale),-1,1)
    mono=data.mean(axis=1);rms=float(np.sqrt(np.mean(data**2)))
    mag=np.abs(np.fft.rfft(mono*np.hanning(n)))*4/n
    freq=np.fft.rfftfreq(n,1/rate);edges=np.geomspace(30,min(18000,rate/2),33)
    bands=[]
    for low,high in zip(edges[:-1],edges[1:]):
        selected=mag[(freq>=low)&(freq<high)]
        bands.append(float(np.clip(np.max(selected)*3 if selected.size else 0,0,1)))
    return {'rms':rms,'spectrum':bands,'waveform':mono[np.linspace(0,n-1,64,dtype=int)].tolist(),'analysis_available':True}
