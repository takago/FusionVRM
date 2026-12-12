"""Shared image/video preparation and conversion, outside the job engine."""
import asyncio
import os
import shutil
import stat
import tempfile
import time
from datetime import datetime
from asyncjob import Prepared, Cancelled
from fusionvrm.media.client import (validate, image_convert, video_convert, reference_png,
                                     MediaError, MAX_IMAGE)
from fusionvrm.media.guides import guide
from .io import watch, copy_chunks

class MediaAdapter:
    executors = ()

    def __init__(self, bridge):
        self.bridge = bridge

    def register(self, jobs):
        for name, title in self.executors:
            jobs.register_executor(name, self.execute, lane='media', title=title,
                                   prepare=self.prepare, cleanup=self.cleanup)
        return tuple(name for name, _ in self.executors)

    def prepare(self,request,private):
        b=self.bridge;kind=request['executor'];args=request['arguments']
        cfg=validate(dict(b.cfg));cfg['timeout']=request['options']['timeout']
        root=b.output_root(cfg)
        if kind.startswith('import_'):
            if private is None or set(args)-{'remote_token'}:raise MediaError('取り込み引数が不正です')
            source=private['source'];size=source[3]
            active_imports = sum(r['kind'].startswith('import_') and r['state'] not in ('failed','cancelled') for r in b.snapshot())
            b.catalog.reserve_import(size, active_imports)
            return Prepared(dict(cfg=cfg,source=source,refs=(),root=root),dict(prompt='',**args))
        if private is not None:raise MediaError('生成引数が不正です')
        prompt=args.get('prompt','');reference_ids=args.get('reference_ids',[])
        if set(args)-{'prompt','reference_ids','context'} or not isinstance(reference_ids,list) or not all(isinstance(r,str) for r in reference_ids):raise MediaError('画像・動画生成引数が不正です')
        if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>16000:raise MediaError('生成指示が不正です')
        if not cfg['enabled']:raise MediaError('画像・動画生成が無効です')
        model=cfg['video_model'] if kind=='video' else (cfg['edit_model'] or cfg['image_model'] if kind=='edit' else cfg['image_model'])
        if not model:raise MediaError('生成モデルが未設定です')
        if (kind=='image' and reference_ids) or (kind=='edit' and not reference_ids) or (kind=='video' and len(reference_ids)>1) or len(reference_ids)>4:raise MediaError('参照画像の枚数が不正です')
        if kind=='edit' and len(reference_ids)>1 and not cfg['multiple_edits']:raise MediaError('複数参照画像は設定で有効にしてください')
        refs=[];resolved=[]
        try:
            for i in reference_ids:
                ident,r=b.resolve(i,'image');resolved.append(ident);p=r.get('reference_path',r['path'])
                fd=os.open(p,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW);f=os.fdopen(fd,'rb');refs.append(f)
                st=os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=MAX_IMAGE:raise MediaError('参照画像サイズが不正です')
            preset,_=guide(cfg,kind,bool(refs))
            return Prepared(dict(cfg=cfg,refs=tuple(refs),root=root),dict(prompt=prompt.strip(),model=model,guide=preset,context=str(args.get('context',''))[:8000],reference_ids=resolved))
        except BaseException:
            for f in refs:f.close()
            raise

    def cleanup(self,j):
        source=j.private.get('source')
        if source:
            source[1].close()
            if j.state!='completed':self.bridge.catalog.release_import(source[3])
        for f in j.private.get('refs',()):f.close()

    async def _fetch(self, j, kind, refs, work, deadline):
        def check():
            if j.cancel_event.is_set():
                raise Cancelled()
            if time.monotonic() >= deadline:
                raise MediaError('生成タイムアウト（サーバ側は継続する場合があります）')

        def update(state, stage, **metadata):
            if not j.cancel_event.is_set():
                j.progress(state, stage, checkpoint=bool(metadata.get('remote_id')), **metadata)

        return await watch(self.bridge.generator(j.private['cfg'], kind,
                            j.arguments.get('prompt', '').strip(), refs, work, update), check)

    def execute(self,j):
        kind=j.executor;ident=j.id;cfg=j.private['cfg'];cancel=j.cancel_event;deadline=j.deadline
        work=self.bridge.temp/ident;work.mkdir(mode=0o700);raw=None;target=None;published=None;stage=None
        imported=kind.startswith('import_');image=kind in ('image','edit','import_image');ext='.webp' if image else '.webm'
        def check():
            if cancel.is_set():raise Cancelled()
            if time.monotonic()>=deadline:raise MediaError('タスクタイムアウト')
        try:
            check()
            if imported:
                name,f,limit,reserved=j.private['source'];raw=work/'input.bin'
                with raw.open('wb') as out:
                    copy_chunks(f, out, check, limit=min(limit,reserved),
                                error=lambda: MediaError('ファイルサイズが取り込み中に変化しました'))
            else:
                refs=[];total=0
                for i,f in enumerate(j.private['refs']):
                    private=work/f'ref{i}.bin'
                    with private.open('wb') as out:
                        copy_chunks(f, out, check, limit=MAX_IMAGE,
                                    error=lambda: MediaError('参照画像サイズ上限超過'))
                    ref=work/f'ref{i}.png';reference_png(private,ref);private.unlink();refs.append(ref);total+=ref.stat().st_size;check()
                if total>180*1024**2:raise MediaError('参照画像の合計サイズ上限超過')
                raw=asyncio.run(self._fetch(j,kind,refs,work,deadline));check()
                name=datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+ident[:12]+ext
            j.progress('converting','WebP変換中' if image else 'WebM変換中',progress=None)
            check()
            target=work/('media'+ext)
            if image:image_convert(raw,target)
            else:video_convert(raw,target,cfg,cancel,deadline,lease_fd=self.bridge.temp_lock)
            check()
            if imported:published=target
            else:
                folder=j.private['root']/('images' if image else 'videos');folder.mkdir(parents=True,exist_ok=True,mode=0o700)
                published=folder/name
                # Copy outside the shared lock: large videos must not block GUI status queries.
                fd,stage=tempfile.mkstemp(dir=folder,prefix='.media-')
                with os.fdopen(fd,'wb') as out,target.open('rb') as inp:
                    copy_chunks(inp, out, check)
            def commit():
                if stage:os.link(stage,published)
                self.bridge.catalog.publish(ident, path=published, name=name,
                                            kind='image' if image else 'video', imported=imported,
                                            reference_path=(raw if imported else target) if image else None)
            j.complete({'artifacts':[{'path':str(published),'role':'image' if image else 'video','mime_type':'image/webp' if image else 'video/webm'}]},summary=str(published) if not imported else None,media_id=ident,commit=commit)
        except Cancelled:raise
        except Exception:
            if not imported and raw and raw.is_file() and raw.stat().st_size and j.state=='converting':
                # Preserve received bytes on conversion failure (not on user cancel).
                try:
                    rescue=j.private['root']/'recovery';rescue.mkdir(parents=True,exist_ok=True,mode=0o700)
                    path=rescue/(ident+'.bin');shutil.copyfile(raw,path);os.chmod(path,0o600)
                    j.progress('converting','変換失敗・復旧データ保存',recovery=str(path))
                except OSError:pass
            raise
        finally:
            if stage:
                try:os.unlink(stage)
                except OSError:pass
            if (imported or image) and published and j.state=='completed':
                try:
                    for p in work.iterdir():
                        if p!=target and not (imported and p==raw):p.unlink(missing_ok=True)
                except OSError:pass # completed results must not become failed during cleanup
            else:shutil.rmtree(work,ignore_errors=True)

