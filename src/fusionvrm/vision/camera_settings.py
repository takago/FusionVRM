"""Shared camera capabilities and per-device profiles (no Qt dependency)."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from fusionvrm.core.paths import CONFIG_DIR

BACKENDS = ('auto', 'v4l2', 'ffmpeg', 'qt')


def device_path(device_id):
    try:
        path = os.fsdecode(bytes.fromhex(device_id))
    except (TypeError, ValueError):
        return None
    return path if re.fullmatch(r'/dev/video\d+', path) else None


def profile_key(device_id):
    path = device_path(device_id)
    if path:
        for link in sorted(Path('/dev/v4l/by-id').glob('*')) + sorted(Path('/dev/v4l/by-path').glob('*')):
            if os.path.realpath(link) == os.path.realpath(path):
                return str(link)
    return device_id


def load_profile(device_id):
    try:
        data = json.loads((CONFIG_DIR/'cameras.json').read_text())
        return normalize(data.get(profile_key(device_id), {}))
    except (OSError, ValueError, TypeError, AttributeError):
        return normalize({})


def normalize(data):
    backend = data.get('backend', 'auto')
    mode = data.get('mode')
    if not isinstance(mode, dict) or not re.fullmatch(r'[A-Za-z0-9 ]{4}', str(mode.get('format', ''))):
        mode = None
    else:
        try:
            w,h,fps = int(mode['width']),int(mode['height']),float(mode['fps'])
            mode = dict(format=mode['format'],width=w,height=h,fps=fps) if 0<w<=8192 and 0<h<=8192 and 0<fps<=240 else None
        except (KeyError, ValueError, TypeError, OverflowError):
            mode = None
    controls = data.get('controls', {})
    return dict(backend=backend if backend in BACKENDS else 'auto', mode=mode,
                controls={k:v for k,v in controls.items() if re.fullmatch(r'[a-zA-Z0-9_]+', k) and type(v) is int} if isinstance(controls,dict) else {})


def save_profile(device_id, profile):
    from fusionvrm.core.config_store import write_config
    path = CONFIG_DIR/'cameras.json'
    try:
        data = json.loads(path.read_text())
        if not isinstance(data,dict):data={}
    except (OSError,ValueError):data={}
    data[profile_key(device_id)] = normalize(profile)
    write_config(path,data)


def parse_formats(text):
    """Discrete tuples only: never invent a resolution/fps combination."""
    result=[];fmt=None;size=None
    for line in text.splitlines():
        m=re.search(r"\[\d+\]:\s*'(.{4})'",line)
        if m:fmt=m[1];size=None;continue
        if 'Size:' in line:
            m=re.search(r'Size:\s+Discrete\s+(\d+)x(\d+)',line)
            size=tuple(map(int,m.groups())) if m else None
        m=re.search(r'Interval:\s+Discrete.*\(([\d.]+) fps\)',line)
        if m and fmt and size:
            mode=normalize({'mode':dict(format=fmt,width=size[0],height=size[1],fps=float(m[1]))})['mode']
            if mode and mode not in result:result.append(mode)
    return result


def parse_controls(text):
    result=[];current=None
    for line in text.splitlines():
        m=re.match(r'\s*(\w+)\s+0x[0-9a-fA-F]+\s+\(([^)]+)\)\s*:\s*(.*)',line)
        if m:
            name,kind,rest=m.groups();current=None
            if kind not in ('int','bool','menu','intmenu'):continue
            values={k:int(v) for k,v in re.findall(r'(min|max|step|default|value)=(-?\d+)',rest)}
            if 'value' not in values or 'default' not in values:continue
            flags=rest.partition('flags=')[2]
            if any(x in flags for x in ('read-only','write-only','disabled','volatile','execute-on-write')):continue
            current=dict(name=name,kind=kind,minimum=values.get('min',0),maximum=values.get('max',1),step=max(1,values.get('step',1)),default=values['default'],value=values['value'],inactive='inactive' in flags,items={})
            result.append(current);continue
        m=re.match(r'\s+(-?\d+):\s*(.+)',line)
        if m and current and current['kind'] in ('menu','intmenu'):current['items'][int(m[1])]=m[2].strip()
    return [c for c in result if c['kind'] not in ('menu','intmenu') or c['items']]


def ctl(path,*args):
    if not shutil.which('v4l2-ctl'):raise RuntimeError('sudo apt install v4l-utils')
    if not path or not re.fullmatch(r'/dev/video\d+',path):raise ValueError('Not a V4L2 device')
    p=subprocess.run(['v4l2-ctl','-d',path,*args],capture_output=True,text=True,timeout=3,env={**os.environ,'LC_ALL':'C'})
    if p.returncode:raise RuntimeError((p.stderr or p.stdout).strip()[:300])
    return p.stdout


def discover(device_id):
    path=device_path(device_id)
    modes=parse_formats(ctl(path,'--list-formats-ext'))
    try:controls=parse_controls(ctl(path,'--list-ctrls-menus'))
    except (OSError,RuntimeError,subprocess.SubprocessError):controls=[]
    return modes,controls


def apply_controls(path, values):
    """Set auto switches before dependent manual settings; report failures individually."""
    errors=[]
    for name,value in sorted(values.items(),key=lambda x:('auto' not in x[0],x[0])):
        try:ctl(path,'--set-ctrl',f'{name}={value}')
        except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as e:errors.append(f'{name}: {e}')
    return errors


def auto_mode(modes):
    if not modes:return None
    return min(modes,key=lambda m:(m['format']!='MJPG',abs(m['width']-1280)+abs(m['height']-720),abs(m['fps']-30)))


def backend_order(backend, path, mode):
    available=['v4l2','ffmpeg','qt'] if path else ['qt']
    if mode and mode['format'] not in ('MJPG','YUYV'):available=[x for x in available if x!='v4l2']
    return available if backend=='auto' else [backend] if backend in available else []


def linux_devices():
    """Expose real capture nodes that Qt may omit, not metadata-only nodes."""
    from fusionvrm.vision.v4l2 import ioctl,Capability
    found=[]
    for node in sorted(Path('/dev').glob('video*')):
        if not re.fullmatch(r'video\d+',node.name):continue
        try:
            fd=os.open(node,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
            try:c=ioctl(fd,0,Capability(),2)
            finally:os.close(fd)
            caps=c.device_caps if c.capabilities&0x80000000 else c.capabilities
            if caps&0x1001: # VIDEO_CAPTURE or VIDEO_CAPTURE_MPLANE
                found.append((os.fsencode(str(node)).hex(),os.fsdecode(c.card)+' ('+str(node)+')'))
        except OSError:continue
    return found
