"""Shared cooperative I/O helpers for the application adapters."""
import asyncio


async def watch(awaitable, check, *, interval=.15):
    """Wait without blocking cancellation checks; always reap the local task."""
    task = asyncio.ensure_future(awaitable)
    try:
        while not task.done():
            check()
            await asyncio.wait({task}, timeout=interval)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def copy_chunks(source, target, check, *, limit=None, error=None):
    """Bound file copies without loading large generated media into memory."""
    size = 0
    while chunk := source.read(1024**2):
        check()
        size += len(chunk)
        if limit is not None and size > limit:
            raise error()
        target.write(chunk)
    return size
