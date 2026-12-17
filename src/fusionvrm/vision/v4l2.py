"""Linux single-plane V4L2 mmap capture. Drain completed buffers before decoding.
Uses the generic Linux ioctl ABI on 64-bit x86/ARM. No extra packages.
"""
import ctypes as C
import fcntl
import mmap
import os
import platform
import select
import time
from datetime import datetime
from dataclasses import dataclass

U32=C.c_uint32
CAPTURE=1
MMAP=1
MJPG=int.from_bytes(b'MJPG','little')
YUYV=int.from_bytes(b'YUYV','little')

class Capability(C.Structure):
    _fields_=[('driver',C.c_char*16),('card',C.c_char*32),('bus',C.c_char*32),('version',U32),('capabilities',U32),('device_caps',U32),('reserved',U32*3)]
class FormatData(C.Union):
    _fields_=[('raw',C.c_ubyte*200),('align',C.c_void_p),('pix',U32*12)]
class Format(C.Structure):
    _fields_=[('type',U32),('fmt',FormatData)]
class Request(C.Structure):
    _fields_=[('count',U32),('type',U32),('memory',U32),('capabilities',U32),('flags',C.c_ubyte),('reserved',C.c_ubyte*3)]
class Timeval(C.Structure):
    _fields_=[('sec',C.c_long),('usec',C.c_long)]
class Timecode(C.Structure):
    _fields_=[('type',U32),('flags',U32),('frames',C.c_ubyte),('seconds',C.c_ubyte),('minutes',C.c_ubyte),('hours',C.c_ubyte),('userbits',C.c_ubyte*4)]
class Location(C.Union):
    _fields_=[('offset',U32),('userptr',C.c_ulong),('planes',C.c_void_p),('fd',C.c_int32)]
class Buffer(C.Structure):
    _fields_=[('index',U32),('type',U32),('bytesused',U32),('flags',U32),('field',U32),('timestamp',Timeval),('timecode',Timecode),('sequence',U32),('memory',U32),('m',Location),('length',U32),('reserved2',U32),('request_fd',C.c_int32)]
class StreamParm(C.Structure):
    _fields_=[('type',U32),('data',U32*50)]


def ioctl(fd,nr,obj,direction=3):
    code=(direction<<30)|(C.sizeof(obj)<<16)|(ord('V')<<8)|nr
    raw=bytearray(C.string_at(C.addressof(obj),C.sizeof(obj)))
    fcntl.ioctl(fd,code,raw,True)
    C.memmove(C.addressof(obj),bytes(raw),len(raw))
    return obj


def buffer(index=0):
    b=Buffer();b.index=index;b.type=CAPTURE;b.memory=MMAP;return b


def drain_ready(dequeue,release):
    """Return only the newest valid completed buffer. Return all older buffers immediately."""
    latest=None
    try:
        while True:
            try:b=dequeue()
            except BlockingIOError:return latest
            if b.flags&0x40 or not b.bytesused:
                release(b);continue
            if latest is not None:release(latest)
            latest=b
    except BaseException:
        if latest is not None:release(latest)
        raise

@dataclass(frozen=True)
class RawFrame:
    data:bytes
    width:int
    height:int
    stride:int
    format:int
    def toImage(self):
        from PySide6.QtGui import QImage
        if self.format==MJPG:return QImage.fromData(self.data)
        import numpy as np
        # Decode only the selected YUYV frame, not discarded frames.
        raw=np.frombuffer(self.data,dtype=np.uint8)
        if len(raw)<self.stride*self.height:raise ValueError('Short YUYV frame')
        yuv=raw[:self.stride*self.height].reshape(self.height,self.stride)[:,:self.width*2].reshape(self.height,self.width//2,4).astype(np.int32)
        y=np.empty((self.height,self.width),dtype=np.int32);y[:,::2]=yuv[:,:,0];y[:,1::2]=yuv[:,:,2]
        u=np.repeat(yuv[:,:,1]-128,2,axis=1);v=np.repeat(yuv[:,:,3]-128,2,axis=1);y=np.maximum(0,y-16)
        rgb=np.stack(((298*y+409*v+128)>>8,(298*y-100*u-208*v+128)>>8,(298*y+516*u+128)>>8),axis=-1).clip(0,255).astype(np.uint8)
        return QImage(rgb.data,self.width,self.height,self.width*3,QImage.Format.Format_RGB888).copy()

class V4L2Camera:
    def __init__(self,path,mode=None):
        if platform.machine() not in ('x86_64','aarch64') or C.sizeof(Buffer)!=88 or C.sizeof(Format)!=208:
            raise RuntimeError('Unsupported V4L2 ioctl ABI')
        self.fd=None;self.maps=[];self.streaming=False
        try:
            self.fd=os.open(path,os.O_RDWR|os.O_NONBLOCK|os.O_CLOEXEC)
            c=ioctl(self.fd,0,Capability(),2);caps=c.device_caps if c.capabilities&0x80000000 else c.capabilities
            if not (caps&1 and caps&0x04000000):raise RuntimeError('Not a single-plane streaming camera')
            candidates=((mode['width'],mode['height'],int.from_bytes(mode['format'].encode(),'little')),) if mode else ((1280,720,MJPG),(1280,720,YUYV),(640,480,MJPG),(640,480,YUYV))
            for width,height,fmt in candidates:
                f=Format();f.type=CAPTURE;f.fmt.pix[0]=width;f.fmt.pix[1]=height;f.fmt.pix[2]=fmt
                try:ioctl(self.fd,5,f)
                except OSError:continue
                w,h,pixel,_,stride,size=f.fmt.pix[:6]
                if mode and (w,h,pixel)!=(width,height,fmt):continue
                if pixel in (MJPG,YUYV) and 0<w<=4096 and 0<h<=4096 and 0<size<=64*1024*1024 and (pixel==MJPG or (w%2==0 and stride>=w*2)):
                    self.width,self.height,self.format,self.stride=w,h,pixel,stride;break
            else:raise RuntimeError('Camera does not support MJPEG or YUYV')
            sp=StreamParm();sp.type=CAPTURE;from fractions import Fraction
            rate=Fraction(str(mode['fps'] if mode else 30)).limit_denominator(1001)
            sp.data[2]=rate.denominator;sp.data[3]=rate.numerator
            try:ioctl(self.fd,22,sp)
            except OSError:
                if mode:raise
                sp.data[2]=0
            else:
                if mode and (not sp.data[2] or abs(sp.data[3]/sp.data[2]-float(rate))>.1):
                    raise RuntimeError('Camera rejected selected frame rate')
            self.fps=sp.data[3]/sp.data[2] if sp.data[2] else None
            req=Request();req.count=4;req.type=CAPTURE;req.memory=MMAP;ioctl(self.fd,8,req)
            if not 2<=req.count<=32:raise RuntimeError('Unexpected V4L2 buffer count')
            for i in range(req.count):
                b=ioctl(self.fd,9,buffer(i))
                if not 0<b.length<=64*1024*1024:raise RuntimeError('Invalid buffer size')
                self.maps.append(mmap.mmap(self.fd,b.length,flags=mmap.MAP_SHARED,prot=mmap.PROT_READ|mmap.PROT_WRITE,offset=b.m.offset))
                ioctl(self.fd,15,buffer(i))
            ioctl(self.fd,18,C.c_int(CAPTURE),1);self.streaming=True;self.empty_ns=time.monotonic_ns()
        except BaseException:self.close();raise
    def read(self,timeout=.2):
        if not select.select([self.fd],[],[],timeout)[0]:return None
        before=self.empty_ns
        b=drain_ready(lambda:ioctl(self.fd,17,buffer()),lambda x:ioctl(self.fd,15,buffer(x.index)))
        now=time.monotonic_ns();self.empty_ns=now
        if b is None:return None
        try:
            if b.index>=len(self.maps) or b.bytesused>len(self.maps[b.index]):raise RuntimeError('Invalid V4L2 buffer')
            data=self.maps[b.index][:b.bytesused]
        finally:ioctl(self.fd,15,buffer(b.index))
        timestamp=b.timestamp.sec*1_000_000_000+b.timestamp.usec*1000
        # The kernel monotonic timestamp is preferred. If unavailable, the previous
        # empty-queue boundary is a conservative freshness test, not the exposure time.
        valid=(b.flags&0xe000)==0x2000 and 0<timestamp<=now
        freshness=timestamp if valid else before
        wall=time.time_ns()-(now-(timestamp if valid else now))
        stamp=datetime.fromtimestamp(wall/1e9).strftime('%Y-%m-%d %H:%M:%S')
        return RawFrame(data,self.width,self.height,self.stride,self.format),stamp,freshness
    def close(self):
        if self.fd is not None:
            if self.streaming:
                try:ioctl(self.fd,19,C.c_int(CAPTURE),1)
                except OSError:pass
            for m in self.maps:m.close()
            self.maps=[];os.close(self.fd);self.fd=None;self.streaming=False
