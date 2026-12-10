"""Linux /proc sampling, only called while the resource tab is visible."""
import os
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Process:
    pid: int
    parent: int
    name: str
    ticks: int
    start: int
    rss: int


def parse_stat(raw, page_size):
    # comm can contain spaces and parentheses; fields after the last ')' are fixed.
    begin, end = raw.index('('), raw.rindex(')')
    fields = raw[end+2:].split()
    return Process(int(raw[:begin].strip()), int(fields[1]), raw[begin+1:end],
                   int(fields[11])+int(fields[12]), int(fields[19]),
                   max(0, int(fields[21]))*page_size)


def descendants(processes, root):
    children = {}
    for p in processes.values():
        children.setdefault(p.parent, []).append(p.pid)
    seen, todo = set(), [root]
    while todo:
        pid = todo.pop()
        if pid in seen or pid not in processes:
            continue
        seen.add(pid)
        todo.extend(children.get(pid, ()))
    return [processes[pid] for pid in sorted(seen)]


class ProcessMonitor:
    def __init__(self, root=None, proc='/proc', clock=time.monotonic):
        self.root = os.getpid() if root is None else root
        self.proc = Path(proc)
        self.clock = clock
        self.hz = os.sysconf('SC_CLK_TCK')
        self.page = os.sysconf('SC_PAGE_SIZE')
        self.reset()

    def reset(self):
        self.previous = {}
        self.last = None

    def sample(self, vox_pid=None, gpu_pid=None):
        processes = {}
        for path in self.proc.iterdir():
            if not path.name.isdigit():
                continue
            try:
                p = parse_stat((path/'stat').read_text(errors='replace'), self.page)
                processes[p.pid] = p
            except (OSError, ValueError, IndexError):
                continue  # processes can exit between directory listing and read
        now = self.clock()
        elapsed = now-self.last if self.last is not None else 0
        rows = []
        current = {}
        for p in descendants(processes, self.root):
            key = (p.pid, p.start)
            before = self.previous.get(key)
            cpu = (p.ticks-before)/self.hz/elapsed*100 if before is not None and elapsed>0 and p.ticks>=before else None
            current[key] = p.ticks
            label = ('FusionVRM本体' if p.pid==self.root else 'VoxLock CUDA' if p.pid==gpu_pid else 'VoxLock' if p.pid==vox_pid else
                     'QtWebEngine' if p.name.startswith('QtWebEngine') else p.name)
            rows.append((p.pid, label, cpu, p.rss/1048576))
        self.previous, self.last = current, now
        return rows
