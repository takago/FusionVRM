"""Threaded job engine with JSON-compatible requests and events.

Executors are trusted, registered callables; no arbitrary commands or URLs are
interpreted here. Cancellation is cooperative. The caller owns GUI dispatch.
"""
import copy
import json
import threading
import time
import uuid
from collections import deque

ACTIVE = {'queued', 'running', 'converting', 'cancelling'}

class JobError(Exception): pass
class Cancelled(Exception): pass

class AsyncJobManager:
    def __init__(self, callback=None):
        self.cv = threading.Condition(threading.RLock())
        self.jobs = {}; self.queue = deque(); self.closed = False
        self.callback = callback or (lambda _: None)
        self.subscribers = []; self.executors = {}; self.workers = []
        self.limits = {}; self.running = {}; self.active = 0; self.groups = {}

    def add_lane(self, lane, workers=1, limit=None):
        with self.cv:
            if self.closed or lane in self.limits: raise JobError('invalid lane')
            self.limits[lane] = limit or (lambda: workers)
            self.running[lane] = 0
            for i in range(workers):
                t = threading.Thread(target=self._worker, args=(lane,), daemon=True, name=f'async-{lane}-{i}')
                self.workers.append(t); t.start()

    def register_executor(self, name, handler, *, lane='default', title=None):
        with self.cv:
            if name in self.executors or lane not in self.limits: raise JobError('invalid executor registration')
            self.executors[name] = (handler, lane, title or name)

    def subscribe(self, callback):
        with self.cv: self.subscribers.append(callback)
        def unsubscribe():
            with self.cv:
                if callback in self.subscribers: self.subscribers.remove(callback)
        return unsubscribe

    def _persist(self): pass
    def _cleanup(self, j): pass
    def _prepare(self, j): pass

    def _update(self, j, state, stage, **extra):
        with self.cv:
            if j['public']['state'] not in ACTIVE: return
            if state=='completed' and j['cancel'].is_set():raise Cancelled()
            if state in ('running','converting') and j['cancel'].is_set(): return
            previous=j['public']['state']
            j['public'].update(state=state, stage=stage, **extra)
            if state not in ACTIVE or extra.get('remote_id'): self._persist()
            row = copy.deepcopy(j['public'])
            event = {'version':'1.0','event_id':uuid.uuid4().hex,'job_id':row['id'],
                     'type':'job.'+('started' if state=='running' and previous=='queued' else {'running':'progress','converting':'progress'}.get(state,state)),
                     'executor':j['executor'],'status':state,'timestamp':time.time(),
                     'stage':stage,'progress':row.get('progress'),
                     'result':copy.deepcopy(row.get('job_result')) if state=='completed' else None,
                     'error':stage if state=='failed' else None,
                     'context':copy.deepcopy(j.get('job_context',{}))}
            subscribers = tuple(self.subscribers)
        # Callbacks must be nonblocking; Qt clients use queued signals.
        for cb, payload in [(self.callback,row)]+[(s,event) for s in subscribers]:
            try: cb(copy.deepcopy(payload))
            except Exception: pass

    def count(self):
        with self.cv: return sum(j['public']['state'] in ACTIVE for j in self.jobs.values())

    def get_status(self, ident):
        with self.cv:
            if ident not in self.jobs:raise JobError('タスクIDが見つかりません')
            return copy.deepcopy(self.jobs[ident]['public'])

    def get_result(self, ident):
        row=self.get_status(ident)
        return row.get('job_result') if row['state']=='completed' else None

    def snapshot(self):
        with self.cv: return [copy.deepcopy(j['public']) for j in reversed(list(self.jobs.values()))]

    def _enqueue(self, j):
        with self.cv:
            if self.closed: raise JobError('終了処理中です')
            if self.count()>=32 and not (j.get('group') and j.get('policy')=='replace' and any(x.get('group')==j['group'] and x['public']['state']=='queued' for x in self.jobs.values())): raise JobError('タスクキューが満杯です')
            if len(self.jobs)>=500: raise JobError('セッションのタスク上限に達しました')
            if j['executor'] not in self.executors: raise JobError('未登録の実行処理です')
            j['lane']=self.executors[j['executor']][1]
            self._prepare(j)
            group=j.get('group'); policy=j.get('policy','parallel')
            if group and policy=='replace':
                for other in list(self.jobs.values()):
                    if other.get('group')==group and other['public']['state'] in ACTIVE: self.cancel(other['public']['id'])
                self.groups[group]=j['public']['id']
            j['public']['job_context']=copy.deepcopy(j.get('job_context',{}))
            self.jobs[j['public']['id']]=j; self.queue.append(j)
            self._persist(); self._update(j,'queued','実行待ち'); self.cv.notify_all()
            return copy.deepcopy(j['public'])

    def submit_job(self, request):
        # Only public data; the executor can obtain private config via its closure.
        try: r=json.loads(json.dumps(request,allow_nan=False))
        except (ValueError,TypeError): raise JobError('ジョブはJSON互換データで指定してください') from None
        if not isinstance(r,dict) or set(r)-{'executor','arguments','options','context'}: raise JobError('ジョブ形式が不正です')
        name=r.get('executor'); args=r.get('arguments',{}); opts=r.get('options',{}); ctx=r.get('context',{})
        if not isinstance(name,str) or name not in self.executors or not all(isinstance(x,dict) for x in (args,opts,ctx)): raise JobError('ジョブ形式が不正です')
        if set(opts)-{'timeout','group','policy'}: raise JobError('実行条件が不正です')
        timeout=opts.get('timeout',900); group=opts.get('group'); policy=opts.get('policy','parallel')
        if type(timeout) not in (int,float) or not 1<=timeout<=7200 or policy not in ('parallel','replace') or (group is not None and not isinstance(group,str)) or (policy=='replace' and not group): raise JobError('実行条件が不正です')
        ident=uuid.uuid4().hex
        row=dict(id=ident,kind=name,title=self.executors[name][2],prompt=str(args.get('prompt',args.get('lyrics','')))[:16000],state='queued',stage='実行待ち',created=time.time(),started=None,ended=None,progress=None,result=None,remote_id=None)
        return self._enqueue(dict(public=row,executor=name,arguments=args,job_context=ctx,group=group,policy=policy,timeout=timeout,cancel=threading.Event()))

    def is_current(self, ident, group):
        with self.cv: return self.groups.get(group)==ident

    def cancel_group(self, group):
        with self.cv:
            self.groups.pop(group,None)
            for j in list(self.jobs.values()):
                if j.get('group')==group: self.cancel(j['public']['id'])

    def cancel(self, ident):
        with self.cv:
            j=self.jobs.get(ident)
            if not j or j['public']['state'] not in ACTIVE:return False
            j['cancel'].set()
            if j['public']['state']=='queued':
                self.queue.remove(j)
                try:self._cleanup(j)
                except Exception:pass
                self._update(j,'cancelled','中止',ended=time.time())
            else:self._update(j,'cancelling','中止処理中')
            self.cv.notify_all();return True

    def _worker(self, lane):
        while True:
            with self.cv:
                self.cv.wait_for(lambda:self.closed or (any(j['lane']==lane for j in self.queue) and self.running[lane]<self.limits[lane]()))
                if self.closed:return
                j=next(j for j in self.queue if j['lane']==lane);self.queue.remove(j)
                self.active+=1;self.running[lane]+=1
                self._update(j,'running','処理中',started=time.time())
            try:
                j['deadline']=time.monotonic()+j.get('timeout',900)
                result=self.executors[j['executor']][0](j)
                with self.cv:
                    if j['public']['state'] in ACTIVE:
                        self.check(j)
                        if not isinstance(result,dict):raise JobError('実行結果が不正です')
                        result=json.loads(json.dumps(result,allow_nan=False))
                        artifacts=result.get('artifacts',[])
                        path=artifacts[0].get('path') if artifacts else None
                        self._update(j,'completed','完了',ended=time.time(),progress=100,result=path,job_result=result)
            except Cancelled:self._update(j,'cancelled','中止（サーバ側は継続する場合があります）',ended=time.time(),progress=None)
            except Exception as e:
                if j['cancel'].is_set():self._update(j,'cancelled','中止',ended=time.time(),progress=None)
                else:self._update(j,'failed',str(e)[:250] if isinstance(e,JobError) else type(e).__name__,ended=time.time(),progress=None)
            finally:
                with self.cv:
                    try:self._cleanup(j)
                    except Exception:pass
                    finally:self.active-=1;self.running[lane]-=1;self.cv.notify_all()

    @staticmethod
    def check(j):
        if j['cancel'].is_set():raise Cancelled()
        if time.monotonic()>=j['deadline']:raise JobError('タスクタイムアウト（サーバ側は継続する場合があります）')

    def close(self, timeout=5):
        with self.cv:
            self.closed=True
            for j in list(self.jobs.values()):self.cancel(j['public']['id'])
            self.cv.notify_all()
        end=time.monotonic()+timeout
        for t in self.workers:t.join(max(0,end-time.monotonic()))
        return not any(t.is_alive() for t in self.workers)
