"""Bounded OpenAI Chat Completions SSE reader, with cancellable HTTP I/O."""
import asyncio
import json
import ssl
from urllib.parse import urlsplit

import httpx
from fusionvrm.network.backend_http import backend_proxy


def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ''.join(p['text'] for p in value if isinstance(p, dict) and isinstance(p.get('text'), str))
    return ''


class SSE:
    def __init__(self, update=None, limit=512*1024):
        self.update = update
        self.buffer = b''
        self.event = []
        self.content = []
        self.content_bytes = 0
        self.limit = limit
        self.finish = None
        self.done = False

    def feed(self, data):
        self.buffer += data
        while b'\n' in self.buffer and not self.done:
            line, self.buffer = self.buffer.split(b'\n', 1)
            line = line.rstrip(b'\r')
            if not line:
                self.dispatch()
            elif line.startswith(b'data:'):
                self.event.append(line[5:].lstrip(b' '))

    def dispatch(self):
        if not self.event:
            return
        data = b'\n'.join(self.event)
        self.event.clear()
        if data.strip() == b'[DONE]':
            self.done = True
            return
        try:
            obj = json.loads(data)
            if not isinstance(obj, dict) or obj.get('error'):
                raise ValueError()
            choices = obj.get('choices', [])
            for choice in choices:
                if choice.get('index', 0) != 0:
                    continue
                delta = choice.get('delta') or {}
                content = _text(delta.get('content'))
                reasoning = _text(delta.get('reasoning_content')) or _text(delta.get('reasoning'))
                if content:
                    self.content_bytes += len(content.encode())
                    if self.content_bytes > self.limit:
                        raise RuntimeError('AI Director SSE response too large')
                    self.content.append(content)
                if self.update and (reasoning or content):
                    self.update(reasoning, content)
                if choice.get('finish_reason') is not None:
                    self.finish = choice['finish_reason']
        except (ValueError, TypeError, AttributeError, KeyError):
            raise RuntimeError('AI Director SSE response invalid') from None

    def result(self):
        if self.buffer.strip() and not self.done:
            self.feed(b'\n')
        self.dispatch()
        if not self.done and self.finish is None:
            raise RuntimeError('AI Director SSE response interrupted')
        if self.finish not in (None, 'stop', 'length'):
            raise RuntimeError('AI Director SSE response invalid')
        return json.dumps({'choices': [{'message': {'content': ''.join(self.content)}, 'finish_reason': self.finish}]}, ensure_ascii=False).encode()


async def _receive(request, timeout, limit, update):
    proxies, _ = backend_proxy(request.full_url)
    proxy = proxies.get(urlsplit(request.full_url).scheme)
    async with httpx.AsyncClient(proxy=proxy, trust_env=False, verify=ssl.create_default_context(), follow_redirects=False, timeout=timeout) as client:
        async with client.stream('POST', request.full_url, content=request.data, headers=dict(request.header_items())) as response:
            if not 200 <= response.status_code < 300:
                raise RuntimeError(f'AI Director HTTP {response.status_code}')
            sse = SSE(update, limit)
            # Some compatible backends ignore stream=true and return a full JSON response.
            is_sse = 'text/event-stream' in response.headers.get('content-type', '').lower()
            raw = bytearray()
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > (max(limit, 8*1024*1024) if is_sse else limit):
                    raise RuntimeError('AI Director SSE response too large')
                if is_sse:
                    sse.feed(chunk)
                    if sse.done:
                        break
                else:
                    raw.extend(chunk)
            return sse.result() if is_sse else bytes(raw)


async def _run(request, timeout, limit, check, update):
    task = asyncio.create_task(_receive(request, timeout, limit, update))
    try:
        deadline = asyncio.get_running_loop().time() + timeout
        while not task.done():
            if check:
                check()
            if asyncio.get_running_loop().time() >= deadline:
                raise RuntimeError('AI Director 接続エラー: TimeoutError')
            await asyncio.wait({task}, timeout=.1)
        if check:
            check()
        return await task
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def stream_backend(request, *, timeout, limit, check=None, update=None):
    try:
        return asyncio.run(_run(request, timeout, limit, check, update))
    except httpx.HTTPError as exc:
        raise RuntimeError('AI Director 接続エラー: '+type(exc).__name__) from None
