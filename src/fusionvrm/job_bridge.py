"""FusionVRM integration: owns configuration, references and history policy."""
import fcntl
import os
import shutil
import stat
import tempfile
import threading
import time
import uuid
from pathlib import Path
from fusionvrm.media.client import (settings, validate, generate, MediaError, IMAGE_EXT, VIDEO_EXT, MAX_IMAGE, MAX_VIDEO)

from asyncjob import AsyncJobManager, JobError, ACTIVE, JsonHistory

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

class TaskManager:
    def __init__(self, data_dir, raw=None, llm=None, callback=None, generator=generate):
        self.cv=threading.RLock()
        self.data=Path(data_dir);self.data.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.session=uuid.uuid4().hex
        # Do not delete unrelated directories or another running instance's files.
        self.temp=None;self.temp_lock=None;self.temp_error=None
        try:self.temp,self.temp_lock=session_temp()
        except (OSError,MediaError) as e:self.temp_error='一時フォルダを確保できません（再起動・権限確認が必要）'
        self.refs={};self.order=[];self.current_board=None
        self.generator=generator
        self.import_bytes=0;self.cfg_error=None
        try:self.cfg=validate(settings(raw,llm))
        except (ValueError,TypeError,JobError):
            self.cfg=settings({},{});self.cfg['enabled']=False;self.cfg['music_enabled']=False;self.cfg_error='生成設定を確認してください'
        try:self.prepare_output(self.cfg)
        except OSError:
            self.cfg['enabled']=False;self.cfg['music_enabled']=False;self.cfg_error='生成物フォルダを作成できません．保存先・権限を確認してください'
        self.history=self.data/'tasks'/f'history-{self.session}.json';self.errors=[]
        self.old_rows=self._load_history()
        if self.temp_error:self.cfg['enabled']=False;self.cfg['music_enabled']=False;self.cfg_error=self.temp_error
        store=JsonHistory(self.history,project=self._history_projection,on_error=self._history_error)
        self.engine=AsyncJobManager(callback,lock=self.cv,store=store)
        if self.temp:
            from fusionvrm.job_adapters.image import ImageAdapter
            from fusionvrm.job_adapters.video import VideoAdapter
            from fusionvrm.job_adapters.music import register_music
            self.engine.add_lane('media',4,lambda:max(1,min(4,int(self.cfg['parallel']))))
            ImageAdapter(self).register(self.engine);VideoAdapter(self).register(self.engine)
            register_music(self,self.engine)

    def register_motion(self,tm):
        if self.temp:
            from fusionvrm.job_adapters.motion import register_motion
            register_motion(self,tm,self.engine)

    def submit_job(self,request):
        if self.temp_error:raise MediaError(self.temp_error)
        with self.cv:
            # Only provide application-specific default timeout; the engine validates the protocol.
            if isinstance(request,dict) and isinstance(request.get('options',{}),dict):
                request=dict(request);opts=dict(request.get('options',{}))
                kind=request.get('executor')
                if kind in ('image','edit','video'):opts.setdefault('timeout',self.cfg['timeout'])
                elif kind=='music':opts.setdefault('timeout',self.cfg['music_timeout'])
                request['options']=opts
            row=self.engine.submit_job(request)
            if row['kind'] in ('image','edit','video'):self.order.append(row['id'])
            return row

    def executor_names(self):return self.engine.executor_names()
    def get_status(self,ident):return self.engine.get_status(ident)
    def get_result(self,ident):return self.engine.get_result(ident)
    def subscribe(self,callback):return self.engine.subscribe(callback)
    def cancel(self,ident):return self.engine.cancel(ident)
    def cancel_group(self,group):return self.engine.cancel_group(group)
    def is_current(self,ident,group):return self.engine.is_current(ident,group)

    def configure(self,raw,llm=None):
        if self.temp_error and isinstance(raw,dict) and (raw.get('enabled') or raw.get('music_enabled')):raise MediaError(self.temp_error)
        cfg=settings(raw,llm);validate(cfg);self.prepare_output(cfg)
        with self.cv:self.cfg=cfg;self.cfg_error=None;self.engine.wake()

    def output_dir(self):
        with self.cv:return self.output_root(self.cfg)

    def output_root(self,cfg):
        return Path(cfg['output_dir']).expanduser() if cfg['output_dir'] else self.data/'generated'

    def prepare_output(self,cfg):
        root=self.output_root(cfg)
        for folder in ('images','videos','music'):
            (root/folder).mkdir(parents=True,exist_ok=True,mode=0o700)
        return root

    def snapshot(self):
        return self.engine.snapshot()

    def _load_history(self):
        rows=[]
        paths=list(self.history.parent.glob('history-*.json'))
        def modified(p):
            try:return p.stat().st_mtime
            except OSError:return 0
        budget=16*1024**2
        for path in sorted(paths,key=modified,reverse=True)[:30]:
            try:
                if path.is_symlink() or path.stat().st_size>8*1024**2:continue
                budget-=path.stat().st_size
                if budget<0:break
                records=JsonHistory(path,max_bytes=8*1024**2).load()
                if not isinstance(records,list):continue
                for r in records:
                    if not isinstance(r,dict) or r.get('kind') not in ('image','edit','video','music','motion') or not isinstance(r.get('id'),str):continue
                    if not all(isinstance(r.get(k),str) for k in ('title','state','stage')) or not isinstance(r.get('created'),(int,float)):continue
                    if any(r.get(k) is not None and not isinstance(r[k],(int,float)) for k in ('started','ended')):continue
                    r=dict(r)
                    if r['state'] in ACTIVE:r.update(state='unknown',stage='以前のセッション（実行状態不明）')
                    rows.append(r)
            except (OSError,ValueError,TypeError):continue
        rows.sort(key=lambda r:r['created'])
        rows=rows[-300:]
        for r in rows:
            try:
                if r['state']!='completed' or r['kind'] not in ('image','edit','video') or not r.get('result'):continue
                p=Path(r['result']);ident=r['id'];kind='video' if r['kind']=='video' else 'image'
                suffix='.webm' if kind=='video' else '.webp'
                # Only the program's own history naming scheme; no arbitrary model paths.
                if not p.is_absolute() or p.is_symlink() or p.suffix!=suffix or not p.stem.endswith('_'+ident[:12]) or p.parent.name not in ('images','videos') or not p.is_file():continue
                self.refs[ident]=dict(path=p,name=p.name,kind=kind,imported=False);self.order.append(ident)
            except (TypeError,OSError,ValueError):continue
        return list(reversed(rows))

    def history_rows(self):
        return (self.snapshot()+[dict(r) for r in self.old_rows])[:300]

    def count(self):return self.engine.count()

    @staticmethod
    def _history_projection(row):
        if row['kind'].startswith('import_'):return None
        return {k:v for k,v in row.items() if k not in ('job_result','job_context','remote_id') or (k=='job_result' and row['kind']=='music') or (k=='remote_id' and row['kind']=='video')}

    def _history_error(self):
        self.errors.append('タスク履歴の保存失敗');self.errors=self.errors[-10:]

    def import_files(self,paths,*,remote_token=None):
        results=[]
        for p in paths:
            p=Path(p);ext=p.suffix.lower()
            if ext not in IMAGE_EXT|VIDEO_EXT:continue
            # Open immediately so renames/deletion after drop do not change the source.
            fd=os.open(p,os.O_RDONLY|os.O_NONBLOCK)
            f=os.fdopen(fd,'rb')
            try:
                info=os.fstat(f.fileno());limit=MAX_IMAGE if ext in IMAGE_EXT else MAX_VIDEO
                if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=limit:raise MediaError('ファイル形式またはサイズが未対応です')
                with self.cv:
                    if self.temp_error:raise MediaError(self.temp_error)
                    kind='import_image' if ext in IMAGE_EXT else 'import_video'
                    args={'remote_token':remote_token} if remote_token else {}
                    row=self.engine.submit_job({'executor':kind,'arguments':args,'options':{'timeout':self.cfg['timeout']}},private={'source':(p.name,f,limit,info.st_size)})
                    self.order.append(row['id'])
                results.append(row)
            except JobError as e:f.close();raise MediaError(str(e)) from None
            except BaseException:f.close();raise
        return results

    def list_media(self):
        with self.cv:
            return [dict(id=i,number=n+1,name=self.refs[i]['name'],kind=self.refs[i]['kind'],source='reference' if self.refs[i]['imported'] else 'generated',current_board=(i==self.current_board)) for n,i in enumerate(self.order) if i in self.refs]

    def resolve(self,ident,kind=None):
        with self.cv:
            if ident=='current_board':ident=self.current_board
            if ident=='latest_image':ident=next((i for i in reversed(self.order) if i in self.refs and self.refs[i]['kind']=='image'),None)
            if ident not in self.refs:raise MediaError('参照素材が見つかりません．list_media で確認してください')
            r=self.refs[ident]
            if kind and r['kind']!=kind:raise MediaError('画像を指定してください')
            return ident,dict(r)

    def set_board(self,ident):
        with self.cv:self.current_board=ident if ident in self.refs else None

    def submit(self,kind,prompt,reference_ids=(),context='',job_context=None,options=None):
        if kind not in ('image','edit','video'):raise MediaError('生成指示が不正です')
        try:
            return self.submit_job({'executor':kind,'arguments':{'prompt':prompt,'reference_ids':list(reference_ids),'context':context},'options':options or {},'context':job_context or {}})
        except JobError as e:raise MediaError(str(e)) from None

    def status(self,ident):
        with self.cv:
            try:row=self.get_status(ident)
            except JobError:row=next((r for r in self.old_rows if r['id']==ident),None)
            if row is None:raise MediaError('タスクIDが見つかりません')
            return {k:row[k] for k in ('id','kind','title','state','stage','created','started','ended','progress','media_id') if k in row}

    def close(self,timeout=5):
        if not self.engine.close(timeout):return False
        if self.temp:shutil.rmtree(self.temp,ignore_errors=True)
        if self.temp_lock is not None:os.close(self.temp_lock);self.temp_lock=None
        return not self.temp or not self.temp.exists()
