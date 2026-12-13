"""Cross-thread event notification for an asyncio consumer."""
import asyncio
import threading


class LoopWakeup:
    def __init__(self):
        self._lock = threading.Lock()
        self._loop = None
        self._event = None

    def bind(self):
        with self._lock:
            self._loop = asyncio.get_running_loop()
            self._event = asyncio.Event()

    def notify(self):
        with self._lock:
            if self._loop is not None:
                try:
                    self._loop.call_soon_threadsafe(self._event.set)
                except RuntimeError:
                    pass  # Loop has already closed.

    def clear(self):
        self._event.clear()

    async def wait(self, timeout):
        try:
            await asyncio.wait_for(self._event.wait(), timeout)
        except TimeoutError:
            pass

    def close(self):
        with self._lock:
            self._loop = self._event = None
