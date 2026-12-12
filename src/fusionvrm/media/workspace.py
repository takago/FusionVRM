"""Private session workspace; advisory lock protects other FusionVRM instances."""
import fcntl
import os
import shutil
import stat
import tempfile
import time
from pathlib import Path
from .client import MediaError

def session_temp():
    # A private parent plus an advisory lock protects other running instances.
    parent=Path(tempfile.gettempdir())/f'fusionvrm-media-{os.getuid()}'
    parent.mkdir(mode=0o700,exist_ok=True)
    info=parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)&0o077:
        raise MediaError('メディア一時ディレクトリの所有者・権限が不正です')
    for old in parent.glob('session-*'):
        try:
            st=old.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or time.time()-st.st_mtime<60:continue
            fd=os.open(old/'session.lock',os.O_RDWR|os.O_NOFOLLOW)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                shutil.rmtree(old)
            finally:os.close(fd)
        except (OSError,ValueError):continue
    path=Path(tempfile.mkdtemp(prefix='session-',dir=parent))
    fd=os.open(path/'session.lock',os.O_RDWR|os.O_CREAT|os.O_EXCL,0o600)
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    return path,fd

