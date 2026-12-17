"""Bounded FFmpeg camera reader; no application-side frame queue."""
import os
import select
import shutil
import subprocess
import time
from datetime import datetime
from fusionvrm.vision.v4l2 import RawFrame, MJPG

# FFmpeg's encoder produces fresh JPEGs with no embedded thumbnail.
class JpegStream:
    def __init__(self):self.buffer=bytearray()
    def feed(self, data):
        self.buffer.extend(data);last=None
        while True:
            start=self.buffer.find(b'\xff\xd8')
            if start<0:
                self.buffer[:]=self.buffer[-1:];break
            if start:del self.buffer[:start]
            end=self.buffer.find(b'\xff\xd9',2)
            if end<0:break
            last=bytes(self.buffer[:end+2]);del self.buffer[:end+2]
        if len(self.buffer)>8*1024*1024:self.buffer.clear();raise ValueError('Oversized camera JPEG')
        return last


def command(path,mode):
    args=['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-f','v4l2']
    if mode:
        aliases={'MJPG':'mjpeg','YUYV':'yuyv422','NV12':'nv12','H264':'h264','HEVC':'hevc','RGB3':'rgb24','BGR3':'bgr24','YU12':'yuv420p','GREY':'gray','UYVY':'uyvy422'}
        fmt=aliases.get(mode['format'])
        if not fmt:raise ValueError('Unsupported FFmpeg input fourcc: '+mode['format'])
        args+=['-input_format',fmt,'-video_size',f"{mode['width']}x{mode['height']}",'-framerate',str(mode['fps'])]
    return args+['-i',path,'-an','-sn','-dn','-vf',"scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease",'-c:v','mjpeg','-q:v','3','-threads','1','-f','image2pipe','pipe:1']


class FFmpegCamera:
    def __init__(self,path,mode=None):
        if not shutil.which('ffmpeg'):raise RuntimeError('ffmpeg not installed')
        self.parser=JpegStream();self.process=subprocess.Popen(command(path,mode),stdout=subprocess.PIPE,stdin=subprocess.DEVNULL)
        self.fd=self.process.stdout.fileno()
    def read(self,timeout=.2):
        if not select.select([self.fd],[],[],timeout)[0]:
            if self.process.poll() is not None:raise RuntimeError('FFmpeg camera exited')
            return None
        data=os.read(self.fd,65536)
        if not data:raise RuntimeError('FFmpeg camera EOF')
        jpeg=self.parser.feed(data)
        if jpeg:
            return RawFrame(jpeg,0,0,0,MJPG),datetime.now().strftime('%Y-%m-%d %H:%M:%S'),time.monotonic_ns()
    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:self.process.wait(timeout=.5)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
        self.process.stdout.close()
