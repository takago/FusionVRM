"""Text-to-VRMA adapter. No renderer calls from the worker."""
import math
import shutil
import time
from pathlib import Path
from .manager import JobError


def validate_args(args):
    if set(args)-{'prompt','duration','play','save'} or not isinstance(args.get('prompt'),str) or not 1<=len(args['prompt'].strip())<=4000:
        raise JobError('モーション指示が不正です')
    d=args.get('duration')
    if d is not None and (type(d) not in (int,float) or not math.isfinite(d) or not 1<=d<=10):raise JobError('モーション時間が不正です')
    if any(type(args.get(k,default)) is not bool for k,default in [('play',True),('save',False)]):raise JobError('モーション引数が不正です')


def execute_motion(manager,tm,j):
    args=j['arguments'];validate_args(args);manager.check(j)
    directory=manager.temp/j['public']['id'];directory.mkdir(mode=0o700)
    ok=False;tm.begin_priority()
    try:
        cfg=tm.settings();duration=args.get('duration') if cfg['engine']=='ardy' else None
        # A busy autonomous request is allowed to finish; explicit motion has priority.
        while True:
            manager.check(j);cfg['timeout']=max(1,min(float(cfg['timeout']),j['deadline']-time.monotonic()))
            try:
                r=tm.generate(args['prompt'],duration,override=cfg,save=False,preview_dir=directory,initial_pose=None if args.get('play',True) else False);break
            except RuntimeError as e:
                if str(e)!='Motion generation already in progress':raise
                time.sleep(.1)
        with manager.cv:
            manager.check(j)
            if args.get('save') or not args.get('play',True):
                path=tm.save_preview(r,Path(r['path']).name,r.get('description',''))
                r.update(path=str(path),name=path.relative_to(tm.root).with_suffix('').as_posix(),saved=True)
            result={'artifacts':[{'path':r['path'],'role':'motion','mime_type':'model/gltf-binary'}], 'name':r['name'],'saved':r.get('saved',False)}
            manager._update(j,'completed','完了',ended=time.time(),progress=100,result=r['path'],job_result=result)
            ok=True;return result
    finally:
        tm.end_priority()
        if not ok or args.get('save') or not args.get('play',True):shutil.rmtree(directory,ignore_errors=True)
