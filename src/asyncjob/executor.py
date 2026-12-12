"""Public adapter contract: prepare, execute, cleanup; no application imports."""
from dataclasses import dataclass
from .protocol import Cancelled, JobError
import time

@dataclass(frozen=True)
class Prepared:
    """Private local resources and optional JSON-compatible display metadata.

    Private resources (e.g. open files) never enter protocol messages or storage.
    Metadata cannot override reserved lifecycle fields.
    """
    private: object = None
    metadata: dict | None = None


class Execution:
    """Per-job capability, not a mutable reference to the engine's job table."""
    def __init__(self, manager, job):
        self.__manager = manager
        self.__job = job

    @property
    def id(self): return self.__job['public']['id']
    @property
    def executor(self): return self.__job['executor']
    @property
    def arguments(self): return self.__job['arguments']
    @property
    def private(self): return self.__job['private']
    @property
    def deadline(self): return self.__job['deadline']
    @property
    def cancel_event(self): return self.__job['cancel']
    @property
    def state(self): return self.__job['public']['state']

    def __getitem__(self, key):
        # Compatibility for simple v1 executors using job['arguments'].
        if key == 'arguments': return self.arguments
        raise KeyError(key)

    def check(self):
        if self.cancel_event.is_set(): raise Cancelled()
        if time.monotonic() >= self.deadline: raise JobError('タスクタイムアウト（サーバ側は継続する場合があります）')

    def progress(self, state, stage, *, checkpoint=False, **metadata):
        if state not in ('running', 'converting'): raise JobError('進捗状態が不正です')
        self.__manager._progress(self.__job, state, stage, checkpoint, metadata)

    def complete(self, result, *, summary=None, commit=None, **metadata):
        """Publish a terminal result. Optional commit runs after validation and
        the last cancellation/deadline check, inside the transition lock.

        Returning a dict from execute also completes a job (with no summary).
        """
        self.__manager._complete(self.__job, result, summary, metadata, commit)
