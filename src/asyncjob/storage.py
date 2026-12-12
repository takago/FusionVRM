"""Optional bounded JSON snapshot store. The caller decides what to retain."""
import json
import os
import tempfile
from pathlib import Path

class JsonHistory:
    def __init__(self, path, *, project=None, max_rows=300, max_bytes=7*1024**2, on_error=None):
        self.path=Path(path); self.project=project or (lambda row: row)
        self.max_rows=max_rows; self.max_bytes=max_bytes; self.on_error=on_error

    def save(self, rows):
        bounded=[]; size=2
        for row in reversed(rows):
            value=self.project(row)
            if value is None: continue
            if len(bounded)>=self.max_rows: break
            n=len(json.dumps(value,ensure_ascii=False,allow_nan=False).encode('utf-8'))+128
            if size+n>self.max_bytes:break
            bounded.append(value); size+=n
        tmp=None
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            fd,tmp=tempfile.mkstemp(prefix='.history-',dir=self.path.parent)
            with os.fdopen(fd,'w',encoding='utf-8') as f:
                json.dump(list(reversed(bounded)),f,ensure_ascii=False,allow_nan=False)
                f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path);tmp=None
        except OSError:
            if self.on_error:self.on_error()
            else:raise
        finally:
            if tmp is not None:Path(tmp).unlink(missing_ok=True)

    def load(self):
        if self.path.is_symlink() or self.path.stat().st_size>self.max_bytes: raise ValueError('invalid history file')
        rows=json.loads(self.path.read_text(encoding='utf-8'))
        if not isinstance(rows,list):raise ValueError('invalid history')
        return rows[-self.max_rows:]
