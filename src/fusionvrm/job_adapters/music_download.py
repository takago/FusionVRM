"""External audio download and shared music executor registration."""
from asyncjob import Prepared, JobError
from .io import watch
from .music_common import publish_download


def register_music(bridge, jobs):
    jobs.add_lane('music')
    from . import music_mcp
    jobs.register_executor('music_mcp', lambda job: music_mcp.execute(bridge, job), lane='music', title='MCP音楽生成', prepare=lambda request, private: music_mcp.prepare(bridge, request, private))
    jobs.register_executor('music_download', lambda job: execute_download(bridge, job), lane='music', title='楽曲取得', prepare=lambda request, private: prepare_download(bridge, request, private))


def prepare_download(bridge, request, private):
    from fusionvrm.media.client import result_url
    if not bridge.cfg.get('music_external_enabled'):
        raise JobError('外部音源の取得が無効です')
    args = request['arguments']
    if set(args) != {'title', 'lyrics'} or not isinstance(private, dict) or set(private) != {'url'}:
        raise JobError('外部音源の引数が不正です')
    for key, limit in [('title', 200), ('lyrics', 12000)]:
        value = args[key]
        if not isinstance(value, str) or len(value) > limit or '\x00' in value:
            raise JobError('曲名または歌詞が不正です')
    url = private['url']
    if not isinstance(url, str) or len(url) > 16384 or not url.startswith(('http://', 'https://')):
        raise JobError('絶対HTTP(S)音源URLを指定してください')
    # Reuse the media downloader's origin policy without trusting the configured
    # generation server or inheriting any credentials. Private LAN is intentional.
    cfg = dict(bridge.cfg, base_url='https://external-music.invalid', timeout=bridge.cfg['music_timeout'])
    url = result_url(url, cfg['base_url'], cfg)
    return Prepared({'cfg': cfg, 'url': url,'display':request.get('context',{})}, {'song_title': args['title'] or '外部楽曲', 'prompt': args['lyrics']})


def execute_download(manager, j):
    from fusionvrm.media.client import download_result
    cfg = j.private['cfg']; url = j.private['url']
    async def fetch(dest):
        j.progress('running', '楽曲をダウンロード中')
        await watch(download_result(cfg, url, cfg['base_url'], {}, dest, 512*1024**2), j.check)
        return False
    return publish_download(manager,j,cfg,fetch)


