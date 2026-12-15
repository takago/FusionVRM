"""VRM-Motion-API adapter. No renderer calls from the worker."""
from fusionvrm.motion.stream import MotionStream
import math
import shutil
import time
from pathlib import Path
from asyncjob import JobError, Prepared
from fusionvrm.motion.text_motion import normalize_segments


def validate_args(args):
    if set(args)-{'prompt','duration','play','save','segments','continuous'} or not isinstance(args.get('prompt',''),str) or len(args.get('prompt','').strip())>4000:
        raise JobError('モーション指示が不正です')
    if args.get('segments') is not None:
        try:normalize_segments(args['segments'])
        except ValueError as e:raise JobError(str(e)) from e
        if args.get('duration') is not None:raise JobError('秒数は各segmentsに指定してください')
    elif not args.get('prompt','').strip():raise JobError('モーション指示が不正です')
    if type(args.get('continuous',True)) is not bool:raise JobError('continuousは真偽値です')
    d=args.get('duration')
    if d is not None and (type(d) not in (int,float) or not math.isfinite(d) or not 1<=d<=10):raise JobError('モーション時間が不正です')
    if any(type(args.get(k,default)) is not bool for k,default in [('play',True),('save',False)]):raise JobError('モーション引数が不正です')


def execute_motion(manager,tm,j):
    args=j.arguments;validate_args(args);j.check()
    directory=manager.temp/j.id;directory.mkdir(mode=0o700)
    playback=None
    ok=False;tm.begin_priority()
    try:
        cfg=tm.settings();duration=args.get('duration')
        # A busy autonomous request is allowed to finish; explicit motion has priority.
        while True:
            j.check();cfg['timeout']=max(1,min(float(cfg['timeout']),j.deadline-time.monotonic()))
            try:
                sequence={'segments':args['segments'],'continuous':args.get('continuous',True)} if args.get('segments') is not None else {}
                if cfg.get('stream') and args.get('play',True) and getattr(tm,'stream_submit',None):
                    prompt=args.get('prompt') or ' → '.join(s['text'] for s in args.get('segments') or [])
                    playback=MotionStream(tm.stream_submit,j.check,async_motion_job=j.id,motion_prompt=prompt)
                    sequence['playback']=playback
                r=tm.generate(args.get('prompt',''),duration,override=cfg,save=False,preview_dir=directory,initial_pose=None if args.get('play',True) else False,**sequence);break
            except RuntimeError as e:
                if str(e)!='Motion generation already in progress':raise
                time.sleep(.1)
        with manager.cv:
            j.check()
            if args.get('save') or not args.get('play',True):
                path=tm.save_preview(r,Path(r['path']).name,r.get('description',''))
                r.update(path=str(path),name=path.relative_to(tm.root).with_suffix('').as_posix(),saved=True)
            result={'artifacts':[{'path':r['path'],'role':'motion','mime_type':'model/gltf-binary'}], 'name':r['name'],'saved':r.get('saved',False)}
            if r.get('streamed'):result.update(streamed=True,first_chunk_ms=r['first_chunk_ms'])
            j.complete(result,summary=r['path'])
            ok=True;return result
    finally:
        if not ok and playback:playback.abort()
        tm.end_priority()
        if not ok or args.get('save') or not args.get('play',True):shutil.rmtree(directory,ignore_errors=True)


def register_motion(bridge, tm, jobs):
    def prepare(request, private):
        if private is not None:raise JobError('モーション引数が不正です')
        args=request['arguments'];validate_args(args)
        return Prepared(metadata={'prompt':args.get('prompt') or ' → '.join(s['text'] for s in args.get('segments',[]))})
    jobs.add_lane('motion')
    jobs.register_executor('motion',lambda job:execute_motion(bridge,tm,job),lane='motion',title='モーション生成',prepare=prepare)
