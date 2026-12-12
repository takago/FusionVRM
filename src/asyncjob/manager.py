"""Domain-neutral threaded scheduler. All application logic is injected."""
import copy
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from .protocol import JobError, Cancelled, json_copy, request_copy
from .executor import Execution, Prepared

ACTIVE = frozenset({'queued', 'running', 'converting', 'cancelling'})
TERMINAL = frozenset({'completed', 'failed', 'cancelled'})
_RESERVED = frozenset({'id','kind','title','state','stage','created','started','ended','progress','result','job_result','job_context','checkpoint'})

@dataclass(frozen=True)
class _Registration:
    handler: object
    lane: str
    title: str
    prepare: object = None
    cleanup: object = None

class AsyncJobManager:
    def __init__(self, callback=None, *, lock=None, store=None, max_active=32, max_jobs=500):
        self._cv = threading.Condition(lock if lock is not None else threading.RLock())
        self._jobs = {}; self._queue = deque(); self._closed = False
        self._callback = callback; self._store = store
        self._subscribers = []; self._executors = {}; self._workers = []
        self._limits = {}; self._running = {}; self._groups = {}
        self._max_active = max_active; self._max_jobs = max_jobs

    def add_lane(self, lane, workers=1, limit=None):
        with self._cv:
            if self._closed or lane in self._limits or type(workers) is not int or workers < 1: raise JobError('invalid lane')
            self._limits[lane] = limit or (lambda: workers)
            self._running[lane] = 0
            for i in range(workers):
                t = threading.Thread(target=self._worker, args=(lane,), daemon=True, name=f'async-{lane}-{i}')
                self._workers.append(t); t.start()

    def register_executor(self, name, handler, *, lane='default', title=None, prepare=None, cleanup=None):
        with self._cv:
            if self._closed or name in self._executors or lane not in self._limits: raise JobError('invalid executor registration')
            self._executors[name] = _Registration(handler, lane, title or name, prepare, cleanup)

    def executor_names(self):
        with self._cv: return tuple(self._executors)

    def wake(self):
        """Notify workers after the caller changes a dynamic lane limit."""
        with self._cv: self._cv.notify_all()

    def subscribe(self, callback):
        with self._cv: self._subscribers.append(callback)
        def unsubscribe():
            with self._cv:
                if callback in self._subscribers: self._subscribers.remove(callback)
        return unsubscribe

    def _persist(self):
        if self._store is not None:
            try: self._store.save(list(reversed(self.snapshot())))
            except Exception: pass  # storage errors must not strand running jobs

    def _update(self, j, state, stage, *, checkpoint=False, **extra):
        with self._cv:
            if j['public']['state'] not in ACTIVE: return
            if state=='completed' and j['cancel'].is_set(): raise Cancelled()
            if state in ('running','converting') and j['cancel'].is_set(): return
            previous=j['public']['state']
            j['public'].update(state=state, stage=stage, **extra)
            if state not in ACTIVE or state=='queued' or checkpoint: self._persist()
            row = copy.deepcopy(j['public'])
            event = {'version':'1.0','event_id':uuid.uuid4().hex,'job_id':row['id'],
                     'type':'job.'+('started' if state=='running' and previous=='queued' else {'running':'progress','converting':'progress'}.get(state,state)),
                     'executor':j['executor'],'status':state,'timestamp':time.time(),
                     'stage':stage,'progress':row.get('progress'),
                     'result':copy.deepcopy(row.get('job_result')) if state=='completed' else None,
                     'error':stage if state=='failed' else None,
                     'context':copy.deepcopy(row['job_context'])}
            # Preserve event order. Callbacks must be nonblocking (e.g. queued signals).
            callbacks = [(s,event) for s in tuple(self._subscribers)]
            if self._callback: callbacks.insert(0,(self._callback,row))
            for cb, payload in callbacks:
                try: cb(copy.deepcopy(payload))
                except Exception: pass

    @staticmethod
    def _metadata(data, allowed=()):
        data=json_copy(data or {})
        if not isinstance(data,dict) or (set(data) & (_RESERVED-set(allowed))): raise JobError('ジョブの付加情報が不正です')
        return data

    def _progress(self, j, state, stage, checkpoint, metadata):
        data=self._metadata(metadata, ('progress',))
        self._update(j,state,str(stage),checkpoint=checkpoint,**data)

    def _complete(self, j, result, summary, metadata, commit=None):
        with self._cv:
            if j['public']['state'] not in ACTIVE: return
            if not isinstance(result,dict): raise JobError('実行結果が不正です')
            data=self._metadata(metadata)
            result=json_copy(result);summary=json_copy(summary)
            Execution(self,j).check()
            if commit is not None:commit()
            self._update(j,'completed','完了',ended=time.time(),progress=100,result=summary,job_result=result,**data)

    def count(self):
        with self._cv: return sum(j['public']['state'] in ACTIVE for j in self._jobs.values())

    def get_status(self, ident):
        with self._cv:
            if ident not in self._jobs: raise JobError('タスクIDが見つかりません')
            return copy.deepcopy(self._jobs[ident]['public'])

    def get_result(self, ident):
        row=self.get_status(ident)
        return row.get('job_result') if row['state']=='completed' else None

    def snapshot(self):
        with self._cv: return [copy.deepcopy(j['public']) for j in reversed(list(self._jobs.values()))]

    def submit_job(self, request, *, private=None):
        """Register JSON request; optional private data is local/trusted, never serialized."""
        r=request_copy(request); name=r['executor']; opts=r['options']; group=opts['group']; policy=opts['policy']
        with self._cv:
            if self._closed: raise JobError('終了処理中です')
            if name not in self._executors: raise JobError('未登録の実行処理です')
            if self.count()>=self._max_active and not (group and policy=='replace' and any(x.get('group')==group and x['public']['state']=='queued' for x in self._jobs.values())): raise JobError('タスクキューが満杯です')
            if len(self._jobs)>=self._max_jobs: raise JobError('セッションのタスク上限に達しました')
            registration=self._executors[name]
            prepared=registration.prepare(copy.deepcopy(r),private) if registration.prepare else Prepared(private)
            if not isinstance(prepared,Prepared): raise JobError('実行器の準備結果が不正です')
            ident=uuid.uuid4().hex
            row=dict(id=ident,kind=name,title=registration.title,state='queued',stage='実行待ち',created=time.time(),started=None,ended=None,progress=None,result=None,job_context=r['context'])
            j=dict(public=row,executor=name,arguments=r['arguments'],private=prepared.private,group=group,policy=policy,timeout=opts['timeout'],cancel=threading.Event(),lane=registration.lane)
            try: row.update(self._metadata(prepared.metadata))
            except BaseException:
                self._cleanup(j); raise
            if group and policy=='replace':
                for other in list(self._jobs.values()):
                    if other.get('group')==group and other['public']['state'] in ACTIVE: self.cancel(other['public']['id'])
                self._groups[group]=ident
            self._jobs[ident]=j; self._queue.append(j)
            self._update(j,'queued','実行待ち'); self._cv.notify_all()
            return copy.deepcopy(row)

    def is_current(self, ident, group):
        with self._cv: return self._groups.get(group)==ident

    def cancel_group(self, group):
        with self._cv:
            self._groups.pop(group,None)
            for j in list(self._jobs.values()):
                if j.get('group')==group: self.cancel(j['public']['id'])

    def _cleanup(self,j):
        cleanup=self._executors[j['executor']].cleanup
        try:
            if cleanup: cleanup(Execution(self,j))
        except Exception: pass
        finally: j['private']=None  # release private resources, never persist them

    def cancel(self, ident):
        with self._cv:
            j=self._jobs.get(ident)
            if not j or j['public']['state'] not in ACTIVE:return False
            j['cancel'].set()
            if j['public']['state']=='queued':
                self._queue.remove(j)
                self._update(j,'cancelled','中止',ended=time.time())
                self._cleanup(j)
            else:self._update(j,'cancelling','中止処理中')
            self._cv.notify_all();return True

    def _worker(self, lane):
        while True:
            with self._cv:
                self._cv.wait_for(lambda:self._closed or (any(j['lane']==lane for j in self._queue) and self._running[lane]<self._limits[lane]()))
                if self._closed:return
                j=next(j for j in self._queue if j['lane']==lane);self._queue.remove(j)
                self._running[lane]+=1;j['deadline']=time.monotonic()+j['timeout']
                self._update(j,'running','処理中',started=time.time())
            execution=Execution(self,j)
            try:
                execution.check()
                result=self._executors[j['executor']].handler(execution)
                with self._cv:
                    if j['public']['state'] in ACTIVE: execution.complete(result)
            except Cancelled:self._update(j,'cancelled','中止（サーバ側は継続する場合があります）',ended=time.time(),progress=None)
            except Exception as e:
                if j['cancel'].is_set():self._update(j,'cancelled','中止',ended=time.time(),progress=None)
                else:self._update(j,'failed',str(e)[:250] if isinstance(e,JobError) else type(e).__name__,ended=time.time(),progress=None)
            finally:
                with self._cv:
                    self._cleanup(j);self._running[lane]-=1;self._cv.notify_all()

    @staticmethod
    def check(execution): execution.check()

    def close(self, timeout=5):
        with self._cv:
            self._closed=True
            for j in list(self._jobs.values()):self.cancel(j['public']['id'])
            self._cv.notify_all()
        end=time.monotonic()+timeout
        for t in self._workers:t.join(max(0,end-time.monotonic()))
        return not any(t.is_alive() for t in self._workers)
