"""VRM-Motion-API transport for completed files and live generation."""
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request

from fusionvrm.network.backend_http import read_backend

MOTION_API_URL = 'http://127.0.0.1:28003/v1/motions/generations'


def generation_url(url):
    if not isinstance(url, str):
        raise ValueError('VRM-Motion-API の生成URLを指定してください．')
    url = url.strip().rstrip('/')
    parsed = urlsplit(url)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or
            parsed.username is not None or parsed.query or parsed.fragment or
            not parsed.path.endswith('/v1/motions/generations')):
        raise ValueError('VRM-Motion-API の生成URL（末尾 /v1/motions/generations）を指定してください．')
    return url


class MotionAPI:
    def __init__(self, settings, key):
        self.endpoint = generation_url(settings['endpoint'])
        self.timeout = float(settings['timeout'])
        self.api_key = key.strip()

    def generate(self, payload, playback=None):
        headers = {'Content-Type': 'application/json', 'Accept': 'model/gltf-binary'}
        if self.api_key:
            headers['Authorization'] = 'Bearer ' + self.api_key
        if playback is not None:
            return asyncio.run(playback.receive(self.endpoint, headers, payload, self.timeout))
        request = Request(self.endpoint, data=json.dumps(payload).encode(), headers=headers)
        return read_backend(request, timeout=self.timeout, limit=64*1024*1024, label='VRM-Motion-API')

    def describe(self, path):
        """Send a completed VRMA only on an explicit preview request."""
        import httpx
        with Path(path).open('rb') as source:
            data = source.read(16 * 1024**2 + 1)
        if len(data) > 16 * 1024**2:
            raise ValueError('解析できるVRMAは16 MiBまでです．')
        url = self.endpoint.rsplit('/', 1)[0] + '/descriptions'
        form = httpx.Request('POST', url, data={'model': 'mg-motionllm-m2t'},
                             files={'file': ('motion.vrma', data, 'model/gltf-binary')})
        headers = {'Content-Type': form.headers['content-type'], 'Accept': 'application/json'}
        if self.api_key:
            headers['Authorization'] = 'Bearer ' + self.api_key
        req = Request(url, data=form.read(), headers=headers)
        result = json.loads(read_backend(req, timeout=self.timeout,
                                         limit=2*1024**2, label='VRM-Motion-API'))
        text = result.get('text') if isinstance(result, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise ValueError('動作の説明を取得できませんでした．')
        return text.strip()
