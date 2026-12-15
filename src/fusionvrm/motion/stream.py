"""Bounded ARDY transport and playback. No job history or GUI dependencies."""
import asyncio
import base64
import json
import ssl
import time
import uuid
from urllib.parse import urlsplit
from urllib.request import getproxies

from fusionvrm.network.system_proxy import resolve_proxy

MAX_FILE = 64 * 1024 * 1024
MAX_RECORD = 4 * ((MAX_FILE + 2) // 3) + 4096


class MotionStream:
    """One renderer session. Only the first chunk starts a new body command."""

    def __init__(self, submit, check=lambda: None, **ownership):
        self.submit = submit
        self.check = check
        self.motion_prompt = ownership.pop('motion_prompt', None)
        self.ownership = ownership
        self.id = uuid.uuid4().hex
        self.name = 'stream/' + self.id
        self.started = False
        self.first_ms = None

    async def send(self, op, **data):
        self.check()
        if op == 'motion' and self.motion_prompt:
            data['motion_prompt'] = self.motion_prompt
        ack = self.submit(op, stream_id=self.id, **self.ownership, **data)
        try:
            result = await asyncio.wait_for(asyncio.wrap_future(ack), 10)
        finally:
            if not ack.done():
                ack.cancel()
        if not result.get('ok'):
            raise RuntimeError(result.get('error') or 'Motion stream superseded')

    def abort(self):
        if self.started:
            self.started = False
            self.submit('stream_abort', stream_id=self.id)

    async def consume(self, response, expected_pose=None):
        total = frames = index = size = 0
        start = self.request_started
        pending = bytearray()
        async for block in response.aiter_bytes():
            size += len(block)
            if size > 2 * MAX_RECORD:
                raise ValueError('Motion stream too large')
            pending.extend(block)
            while (end := pending.find(b'\n')) >= 0:
                if end > MAX_RECORD:
                    raise ValueError('Motion record too large')
                line = pending[:end]
                del pending[:end + 1]
                if not line.strip():
                    continue
                if line.startswith(b':'):
                    continue
                if not line.startswith(b'data:'):
                    raise ValueError('Unexpected VRM-Motion-API event')
                line = line[5:].strip()
                if line == b'[DONE]':
                    raise ValueError('Missing final VRMA')
                event = json.loads(line)
                kind = event['type']
                if kind == 'error':
                    raise RuntimeError(str(event.get('error', 'ARDY error'))[:300])
                if kind == 'meta' and not total:
                    if expected_pose:
                        flags = event.get('poseConstraints') or {}
                        if any(flags.get(k) is not v for k,v in expected_pose.items()):
                            raise ValueError('Missing ARDY stream pose confirmation')
                    total, fps = event['numFrames'], event['fps']
                    if type(fps) not in (int,float) or not 1 <= fps <= 120 or type(total) is not int or not 1 <= total <= 7200:
                        raise ValueError('Invalid ARDY metadata')
                elif kind == 'chunk' and total:
                    count = len(event['hips'])
                    if (event['index'] != index or event['startFrame'] != frames or
                            not 1 <= count <= 240 or frames + count > total or end > 2**20):
                        raise ValueError('Invalid ARDY chunk')
                    if index == 0:
                        self.started = True
                        await self.send('motion', piece=event, name=self.name, loop=False, fade=.25, speed=1.)
                        self.first_ms = round((time.monotonic() - start) * 1000)
                    else:
                        await self.send('stream_append', piece=event)
                    frames += count
                    index += 1
                elif kind == 'final' and frames and frames == total:
                    data = base64.b64decode(event['vrma_base64'], validate=True)
                    if len(data) > MAX_FILE:
                        raise ValueError('VRMA too large')
                    return data
                else:
                    raise ValueError('Unexpected ARDY event')
            if len(pending) > MAX_RECORD:
                raise ValueError('Motion record too large')
        raise ValueError('Incomplete ARDY stream')

    async def request(self, url, headers, payload, timeout):
        import httpx
        selected, _ = resolve_proxy(url)
        if selected is True:
            selected = getproxies().get(urlsplit(url).scheme)
        if selected and '://' not in selected:
            selected = 'http://' + selected
        if selected and urlsplit(selected).scheme != 'http':
            raise ValueError('Unsupported HTTP proxy')
        headers = {**headers, 'Accept': 'text/event-stream'}
        # Match urllib and the media client while keeping proxy selection explicit.
        async with httpx.AsyncClient(proxy=selected, trust_env=False, verify=ssl.create_default_context(),
                                     timeout=timeout, follow_redirects=False) as client:
            async with client.stream('POST', url, headers=headers, json={**payload, 'stream': True}) as response:
                expected = {key: key+'Pose' in payload for key in ('initial','target')}
                if response.status_code != 200:
                    raise RuntimeError(f'VRM-Motion-API HTTP {response.status_code}')
                if response.headers.get('content-type','').partition(';')[0].strip().lower() != 'text/event-stream':
                    raise ValueError('VRM-Motion-API のSSE応答を取得できませんでした．')
                return await self.consume(response, expected if any(expected.values()) else None)

    async def receive(self, url, headers, payload, timeout):
        self.check()
        self.request_started = time.monotonic()
        task = asyncio.create_task(self.request(url, headers, payload, timeout))
        try:
            async with asyncio.timeout(timeout):
                while not task.done():
                    await asyncio.wait([task], timeout=.1)
                    self.check()
                return task.result()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
