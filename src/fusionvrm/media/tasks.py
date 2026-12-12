"""Independent task lifecycle. Qt is intentionally absent from this module."""
import asyncio
import fcntl
import json
import os
import shutil
import stat
import tempfile
import threading
import time
import uuid
from pathlib import Path
from datetime import datetime
from .client import (settings, validate, generate, image_convert, video_convert, reference_png,
                     MediaError, Cancelled, IMAGE_EXT, VIDEO_EXT, MAX_IMAGE, MAX_VIDEO)
from fusionvrm.core.config_store import write_config

from fusionvrm.async_jobs import AsyncJobManager, JobError, ACTIVE
KINDS={'image':'画像生成','edit':'画像編集','video':'動画生成','import_image':'画像取り込み','import_video':'動画取り込み'}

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

class TaskManager(AsyncJobManager):
    def __init__(self, data_dir, raw=None, llm=None, callback=None, generator=generate):
        super().__init__(callback)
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
        if self.temp:
            self.add_lane('media',4,lambda:max(1,min(4,int(self.cfg['parallel']))))
            for kind,title in KINDS.items():self.register_executor(kind,self._run,lane='media',title=title)
            from fusionvrm.async_jobs.music import execute_music
            self.add_lane('music');self.register_executor('music',lambda j:execute_music(self,j),lane='music',title='音楽生成')

    def register_motion(self,tm):
        if self.temp:
            from fusionvrm.async_jobs.motion import execute_motion
            self.add_lane('motion');self.register_executor('motion',lambda j:execute_motion(self,tm,j),lane='motion',title='モーション生成')

    def submit_job(self,request):
        # Preserve reference validation and file-descriptor snapshots in media adapter.
        try:request=json.loads(json.dumps(request,allow_nan=False))
        except (ValueError,TypeError):raise JobError('ジョブはJSON互換データで指定してください') from None
        if not isinstance(request,dict) or set(request)-{'executor','arguments','options','context'} or not all(isinstance(request.get(k,{}),dict) for k in ('arguments','options','context')):raise JobError('ジョブ形式が不正です')
        if request.get('executor') in ('image','edit','video'):
            args=request.get('arguments',{})
            refs=args.get('reference_ids',[])
            if set(args)-{'prompt','reference_ids','context'} or not isinstance(refs,list) or not all(isinstance(r,str) for r in refs):raise JobError('画像・動画生成引数が不正です')
            return self.submit(request['executor'],args.get('prompt',''),args.get('reference_ids',()),context=args.get('context',''),job_context=request.get('context',{}),options=request.get('options',{}))
        if request.get('executor')=='motion':
            from fusionvrm.async_jobs.motion import validate_args
            validate_args(request.get('arguments',{}))
        if self.temp_error:raise MediaError(self.temp_error)
        return super().submit_job(request)

    def configure(self,raw,llm=None):
        if self.temp_error and isinstance(raw,dict) and (raw.get('enabled') or raw.get('music_enabled')):raise MediaError(self.temp_error)
        cfg=settings(raw,llm);validate(cfg);self.prepare_output(cfg)
        with self.cv:self.cfg=cfg;self.cfg_error=None;self.cv.notify_all()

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
        return super().snapshot()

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
                records=json.loads(path.read_text())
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

    def count(self):
        with self.cv:return sum(j['public']['state'] in ACTIVE for j in self.jobs.values())

    def _persist(self):
        # Imported filenames and reference paths are not persisted. No keys or server URLs.
        rows=[{k:v for k,v in j['public'].items() if k not in ('job_result','job_context','remote_id') or (k=='job_result' and j['public']['kind']=='music') or (k=='remote_id' and j['public']['kind']=='video')} for j in self.jobs.values() if not j['public']['kind'].startswith('import_')]
        # Preserve complete prompts while keeping history readable by the existing bounded loader.
        bounded=[];size=0
        for row in reversed(rows[-300:]):
            n=len(json.dumps(row,ensure_ascii=False).encode('utf-8'))+128
            if size+n>7*1024**2:break
            bounded.append(row);size+=n
        try:write_config(self.history,list(reversed(bounded)))
        except OSError:self.errors.append('タスク履歴の保存失敗');self.errors=self.errors[-10:]

    def _submit(self,kind,prompt='',refs=(),source=None,metadata=None,job_context=None,options=None):
        with self.cv:
            if self.closed:raise MediaError('終了処理中です')
            if self.temp_error:raise MediaError(self.temp_error)
            if self.count()>=32:raise MediaError('タスクキューが満杯です')
            if len(self.jobs)>=500:
                raise MediaError('セッションのタスク上限に達しました．再起動してください')
            cfg=dict(self.cfg);ident=uuid.uuid4().hex;root=self.output_dir()
            row=dict(id=ident,kind=kind,title=KINDS[kind],prompt=prompt,state='queued',stage='実行待ち',created=time.time(),started=None,ended=None,progress=None,result=None,remote_id=None)
            row.update(metadata or {})
            options=options or {}; timeout=options.get('timeout',cfg['timeout']);group=options.get('group');policy=options.get('policy','parallel')
            if set(options)-{'timeout','group','policy'} or type(timeout) not in (int,float) or not 1<=timeout<=7200 or policy not in ('parallel','replace') or (group is not None and not isinstance(group,str)) or (policy=='replace' and not group):raise MediaError('実行条件が不正です')
            cfg['timeout']=timeout
            j=dict(public=row,executor=kind,prompt=prompt,cfg=cfg,refs=tuple(refs),source=source,root=root,cancel=threading.Event(),timeout=timeout,job_context=job_context or {},group=group,policy=policy)
            try:result=self._enqueue(j)
            except JobError as e:raise MediaError(str(e)) from None
            self.order.append(ident)
            return result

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
                    if self.import_bytes+info.st_size>2*1024**3 or sum(j.get('source') is not None and j['public']['state'] not in ('failed','cancelled') for j in self.jobs.values())>=64:raise MediaError('参照素材のセッション上限（2 GiB / 64件）に達しました')
                    row=self._submit('import_image' if ext in IMAGE_EXT else 'import_video',source=(p.name,f,limit,info.st_size),metadata={'remote_token':remote_token} if remote_token else None);self.import_bytes+=info.st_size
                results.append(row)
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
        if kind not in ('image','edit','video') or not isinstance(prompt,str) or not prompt.strip() or len(prompt)>16000:raise MediaError('生成指示が不正です')
        with self.cv:
            cfg=validate(dict(self.cfg))
            if not cfg['enabled']:raise MediaError('画像・動画生成が無効です')
            model=cfg['video_model'] if kind=='video' else (cfg['edit_model'] or cfg['image_model'] if kind=='edit' else cfg['image_model'])
            if not model:raise MediaError('生成モデルが未設定です')
            if (kind=='image' and reference_ids) or (kind=='edit' and not reference_ids) or (kind=='video' and len(reference_ids)>1) or len(reference_ids)>4:raise MediaError('参照画像の枚数が不正です')
            if kind=='edit' and len(reference_ids)>1 and not cfg['multiple_edits']:raise MediaError('複数参照画像は設定で有効にしてください')
            refs=[]; resolved=[]
            try:
                for i in reference_ids:
                    ident,r=self.resolve(i,'image');resolved.append(ident);p=r.get('reference_path',r['path'])
                    fd=os.open(p,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW);f=os.fdopen(fd,'rb');refs.append(f)
                    st=os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=MAX_IMAGE:raise MediaError('参照画像サイズが不正です')
                from .guides import guide
                preset,_=guide(cfg,kind,bool(refs))
                return self._submit(kind,prompt.strip(),refs,metadata=dict(model=model,guide=preset,context=str(context)[:8000],reference_ids=resolved),job_context=job_context,options=options)
            except BaseException:
                for f in refs:f.close()
                raise

    def status(self,ident):
        with self.cv:
            j=self.jobs.get(ident)
            row=j['public'] if j else next((r for r in self.old_rows if r['id']==ident),None)
            if row is None:raise MediaError('タスクIDが見つかりません')
            return {k:row[k] for k in ('id','kind','title','state','stage','created','started','ended','progress','media_id') if k in row}

    def _prepare(self,j):
        if j['executor']=='music':
            from fusionvrm.async_jobs.music import validate_args
            if not self.cfg['music_enabled']:raise MediaError('音楽生成が無効です')
            validate_args(j['arguments']);j['private_cfg']=dict(self.cfg)

    def _cleanup(self,j):
        source=j.get('source')
        if source:
            source[1].close()
            if j['public']['state']!='completed':self.import_bytes-=source[3]
        for f in j.get('refs',()):f.close()

    async def _fetch(self,j,kind,refs,work,deadline):
        task=asyncio.create_task(self.generator(j['cfg'],kind,j['prompt'],refs,work,lambda state,stage,**kw:self._update(j,state,stage,**kw) if not j['cancel'].is_set() else None))
        try:
            while not task.done():
                if j['cancel'].is_set():raise Cancelled()
                if time.monotonic()>=deadline:raise MediaError('生成タイムアウト（サーバ側は継続する場合があります）')
                await asyncio.wait({task},timeout=.15)
            return task.result()
        finally:
            if not task.done():
                task.cancel();await asyncio.gather(task,return_exceptions=True)

    def _run(self,j):
        row=j['public'];kind=row['kind'];ident=row['id'];cfg=j['cfg'];cancel=j['cancel'];deadline=time.monotonic()+float(cfg['timeout'])
        work=self.temp/ident;work.mkdir(mode=0o700);raw=None;target=None;published=None;stage=None
        imported=kind.startswith('import_');image=kind in ('image','edit','import_image');ext='.webp' if image else '.webm'
        def check():
            if cancel.is_set():raise Cancelled()
            if time.monotonic()>=deadline:raise MediaError('タスクタイムアウト')
        try:
            check()
            if imported:
                name,f,limit,reserved=j['source'];raw=work/'input.bin';n=0
                with raw.open('wb') as out:
                    while chunk:=f.read(1024**2):
                        check();n+=len(chunk)
                        if n>limit or n>reserved:raise MediaError('ファイルサイズが取り込み中に変化しました')
                        out.write(chunk)
            else:
                refs=[];total=0
                for i,f in enumerate(j['refs']):
                    private=work/f'ref{i}.bin';n=0
                    with private.open('wb') as out:
                        while chunk:=f.read(1024**2):
                            check();n+=len(chunk)
                            if n>MAX_IMAGE:raise MediaError('参照画像サイズ上限超過')
                            out.write(chunk)
                    ref=work/f'ref{i}.png';reference_png(private,ref);private.unlink();refs.append(ref);total+=ref.stat().st_size;check()
                if total>180*1024**2:raise MediaError('参照画像の合計サイズ上限超過')
                raw=asyncio.run(self._fetch(j,kind,refs,work,deadline));check()
                name=datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+ident[:12]+ext
            self._update(j,'converting','WebP変換中' if image else 'WebM変換中',progress=None)
            check()
            target=work/('media'+ext)
            if image:image_convert(raw,target)
            else:video_convert(raw,target,cfg,cancel,deadline,lease_fd=self.temp_lock)
            check()
            if imported:published=target
            else:
                folder=j['root']/('images' if image else 'videos');folder.mkdir(parents=True,exist_ok=True,mode=0o700)
                published=folder/name
                # Copy outside the shared lock: large videos must not block GUI status queries.
                fd,stage=tempfile.mkstemp(dir=folder,prefix='.media-')
                with os.fdopen(fd,'wb') as out,target.open('rb') as inp:
                    while chunk:=inp.read(1024**2):check();out.write(chunk)
            with self.cv:
                check()
                if stage:os.link(stage,published)
                self.refs[ident]=dict(path=published,name=name,kind='image' if image else 'video',imported=imported)
                if image:self.refs[ident]['reference_path']=raw if imported else target
                self._update(j,'completed','完了',ended=time.time(),progress=100,result=str(published) if not imported else None,media_id=ident,job_result={'artifacts':[{'path':str(published),'role':'image' if image else 'video','mime_type':'image/webp' if image else 'video/webm'}]})
        except Cancelled:raise
        except Exception:
            if not imported and raw and raw.is_file() and raw.stat().st_size and row['state']=='converting':
                # Preserve received bytes on conversion failure (not on user cancel).
                try:
                    rescue=j['root']/'recovery';rescue.mkdir(parents=True,exist_ok=True,mode=0o700)
                    path=rescue/(ident+'.bin');shutil.copyfile(raw,path);os.chmod(path,0o600)
                    row['recovery']=str(path)
                except OSError:pass
            raise
        finally:
            if stage:
                try:os.unlink(stage)
                except OSError:pass
            if (imported or image) and published and row['state']=='completed':
                try:
                    for p in work.iterdir():
                        if p!=target and not (imported and p==raw):p.unlink(missing_ok=True)
                except OSError:pass # completed results must not become failed during cleanup
            else:shutil.rmtree(work,ignore_errors=True)

    def close(self,timeout=5):
        if not super().close(timeout):return False
        if self.temp:shutil.rmtree(self.temp,ignore_errors=True)
        if self.temp_lock is not None:os.close(self.temp_lock);self.temp_lock=None
        return not self.temp or not self.temp.exists()
