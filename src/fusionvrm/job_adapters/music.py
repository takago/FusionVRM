"""YuE2-Turbo native HTTP API adapter. All network work runs in asyncjob."""
import asyncio
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from asyncjob import Prepared, JobError
from fusionvrm.media.client import client_for, request
from .io import watch


def validate_config(cfg):
    if not cfg.get('music_enabled'):
        return
    try:
        u = urlsplit(cfg['music_base_url']); port = u.port
        if (u.scheme not in ('http', 'https') or not u.hostname or port == 0 or
                u.username or u.password or u.query or u.fragment or not u.path.rstrip('/').endswith('/v1')):
            raise ValueError()
    except ValueError:
        raise JobError('YuE2-Turbo Base URLはHTTP(S)の /v1 まで指定してください') from None
    if any(ord(c) < 32 or ord(c) > 126 for c in cfg['music_api_key']):
        raise JobError('音楽APIキーが不正です')
    if not 30 <= cfg['music_timeout'] <= 7200:
        raise JobError('音楽生成タイムアウトが不正です')
    if cfg['music_cot'] not in ('full', 'melody', 'off'):
        raise JobError('YuE2-Turbo CoT設定が不正です')


def validate_args(args):
    if set(args) - {'title', 'lyrics', 'direction', 'autoplay'}:
        raise JobError('音楽生成引数が不正です')
    for key, limit in [('title', 200), ('lyrics', 12000), ('direction', 2000)]:
        value = args.get(key, 'オリジナル曲' if key == 'title' else None)
        if not isinstance(value, str) or not value.strip() or len(value) > limit or '\x00' in value:
            raise JobError('曲名・歌詞・曲調が不正です')
    if 'autoplay' in args and type(args['autoplay']) is not bool:
        raise JobError('autoplay が不正です')


class YuE2Turbo:
    def __init__(self, cfg, client):
        self.base = cfg['music_base_url'].rstrip('/') + '/jobs'
        self.client = client
        self.headers = {'Accept': 'application/json'}
        if cfg['music_api_key']:
            self.headers['Authorization'] = 'Bearer ' + cfg['music_api_key']

    async def json(self, method, suffix='', **kwargs):
        raw, _ = await request(self.client, method, self.base + suffix, self.headers,
                               limit=512 * 1024, **kwargs)
        try:
            data = json.loads(raw)
            if not isinstance(data, dict): raise ValueError()
            return data
        except (ValueError, TypeError):
            raise JobError('YuE2-Turbo JSON応答が不正です') from None


async def fetch_song(cfg, args, j, stage, update):
    async with client_for(cfg['music_base_url'], 60) as client:
        api = YuE2Turbo(cfg, client)
        handle = None
        terminal = False
        try:
            update('running', '楽曲生成を依頼中')
            j.check()
            # No automatic POST retries. Wait for the ID even on local cancellation,
            # so that the finally block can cancel the upstream job.
            payload = {'style': args['direction'], 'lyrics': args['lyrics'], 'cot': cfg['music_cot'], 'n': 1}
            r = await asyncio.wait_for(api.json('POST', json=payload), max(1, min(60, j.deadline-time.monotonic())))
            handle = r.get('id')
            if not isinstance(handle, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', handle):
                handle = None
                raise JobError('YuE2-Turbo job IDが不正です')
            update('running', '楽曲生成中', remote_id=handle)
            while True:
                j.check()
                state = r.get('status')
                if state in ('succeeded', 'truncated', 'failed', 'cancelled'):
                    terminal = True
                    if state in ('failed', 'cancelled'):
                        raise JobError('YuE2-Turbo 楽曲生成失敗または中止')
                    break
                if state not in ('queued', 'running', 'cancelling'):
                    raise JobError('YuE2-Turbo ジョブ状態が不正です')
                stage_name = r.get('stage')
                label = '生成待ち' if state == 'queued' else '楽曲生成中'
                if isinstance(stage_name, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,50}', stage_name):
                    label += ' (' + stage_name + ')'
                update('running', label)
                await watch(asyncio.sleep(1), j.check)
                r = await watch(api.json('GET', '/' + handle), j.check)
                if r.get('id') != handle:
                    raise JobError('YuE2-Turbo ジョブIDが一致しません')
            update('running', '楽曲を受信中')
            dest = stage / 'song.flac'
            # Construct the URL from the configured origin and validated ID. Ignore
            # provider URLs: never forward the passthrough key to a different host.
            await watch(request(client, 'GET', api.base + '/' + handle + '/audio', api.headers,
                                limit=512*1024**2, dest=dest), j.check)
            with dest.open('rb') as f:
                if f.read(4) != b'fLaC':
                    raise JobError('YuE2-Turbo FLAC応答が不正です')
            return state
        finally:
            if handle and not terminal:
                try:
                    await asyncio.wait_for(api.json('POST', '/' + handle + '/cancel'), 5)
                except Exception:
                    pass


def execute_music(manager, j):
    cfg = j.private; args = j.arguments; validate_args(args)
    root = manager.output_root(cfg) / 'music'; root.mkdir(parents=True, exist_ok=True, mode=0o700)
    stage = Path(tempfile.mkdtemp(prefix='.music-', dir=root)); final = root / j.id; published = False
    update = lambda state, label, **extra: j.progress(state, label, **extra)
    try:
        state = asyncio.run(fetch_song(cfg, args, j, stage, update))
        metadata = {'title': args.get('title', 'オリジナル曲'), 'lyrics': args['lyrics'],
                    'style': args['direction'], 'truncated': state == 'truncated'}
        (stage / 'song.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        artifacts = [{'role': 'music', 'path': str(final/'song.flac'), 'mime_type': 'audio/flac'},
                     {'role': 'metadata', 'path': str(final/'song.json'), 'mime_type': 'application/json'}]
        result = {'artifacts': artifacts, **metadata}
        def commit():
            nonlocal published
            stage.rename(final); published = True
        j.complete(result, summary=artifacts[0]['path'], commit=commit)
        return result
    finally:
        if not published: shutil.rmtree(stage, ignore_errors=True)


def register_music(bridge, jobs):
    def prepare(request, private):
        if private is not None or not bridge.cfg['music_enabled']:
            raise JobError('音楽生成が無効です')
        args = request['arguments']; validate_args(args)
        return Prepared(dict(bridge.cfg), {'prompt': args['lyrics'], 'song_title': args.get('title', 'オリジナル曲')})
    jobs.add_lane('music')
    jobs.register_executor('music', lambda job: execute_music(bridge, job), lane='music', title='音楽生成', prepare=prepare)
