"""Inspect direct HTTP media without involving Chromium or sending API credentials.

All network/file work runs outside the GUI. Media is passed through the existing
private import/conversion pipeline; web documents retain ordinary browser behavior.
"""
import asyncio
import contextvars
import logging
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl, urljoin, urlsplit

import httpx
from fusionvrm.media.client import (MAX_IMAGE, MAX_VIDEO, MAX_REDIRECTS,
                                    MediaError, Cancelled, client_for)

MIME = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp',
        'video/mp4': '.mp4', 'video/webm': '.webm', 'video/quicktime': '.mov',
        'video/x-matroska': '.mkv', 'application/mp4': '.mp4'}
BINARY = {'', 'application/octet-stream', 'binary/octet-stream'}
SIGNED_KEYS = {'signature', 'sig', 'token', 'access_token', 'x-amz-signature',
               'x-goog-signature', 'policy', 'key-pair-id'}
FETCH_SECONDS = 45
_private_request = contextvars.ContextVar('board_remote_request', default=False)


class _PrivateHTTPLog(logging.Filter):
    def filter(self, record):
        # httpx INFO includes the full URL, and httpcore DEBUG can include headers.
        return not _private_request.get()


for _name in ('httpx', 'httpcore.connection', 'httpcore.http11', 'httpcore.http2',
              'httpcore.proxy', 'httpcore.socks', 'httpcore'):
    logging.getLogger(_name).addFilter(_PrivateHTTPLog())


def signed_url(url):
    return any(k.lower() in SIGNED_KEYS for k, _ in parse_qsl(urlsplit(url).query))


def checked_url(url):
    if not isinstance(url, str) or not url or len(url)>65536 or any(ord(c)<=32 or ord(c)==127 or c=='\\' for c in url):
        raise MediaError('HTTP(S) URLが不正です')
    try:
        p=urlsplit(url)
        if p.scheme not in ('http','https') or not p.hostname or p.username is not None or p.password is not None or p.port==0:
            raise ValueError()
        httpx.URL(url)
    except (ValueError, httpx.InvalidURL):
        raise MediaError('HTTP(S) URLが不正です') from None
    return url


def sniff(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'):return '.png'
    if data.startswith(b'\xff\xd8\xff'):return '.jpg'
    if data[:4]==b'RIFF' and data[8:12]==b'WEBP':return '.webp'
    if data.startswith(b'\x1a\x45\xdf\xa3'):return '.webm'
    if data[4:8] in (b'ftyp',b'moov',b'mdat',b'wide',b'free'):return '.mp4'
    return None


async def download(url, folder, cancel):
    """Return a downloaded file, or None for an ordinary browser document.

    Never pass cookies, bearer keys, or referer headers. Follow only HTTP(S)
    redirects and never downgrade HTTPS. No HEAD assumption for signed GET URLs.
    """
    url=checked_url(url); private=signed_url(url)
    def check():
        if cancel.is_set():raise Cancelled()
    for hop in range(MAX_REDIRECTS+1):
        check();ext=None
        try:
            async with client_for(url, 10) as client:
                async with client.stream('GET',url,headers={'Accept':'*/*','Accept-Encoding':'identity'},follow_redirects=False) as r:
                    if r.status_code in (301,302,303,307,308):
                        loc=r.headers.get('location')
                        if not loc or hop==MAX_REDIRECTS:raise MediaError('メディアURLのリダイレクトに失敗しました')
                        target=checked_url(urljoin(url,loc))
                        if urlsplit(url).scheme=='https' and urlsplit(target).scheme!='https':raise MediaError('HTTPSからHTTPへのリダイレクトを拒否しました')
                        private=private or signed_url(target);url=target;continue
                    if r.status_code!=200:
                        if private or r.headers.get('content-type','').split(';')[0].lower() in MIME:
                            raise MediaError(f'メディア取得失敗（HTTP {r.status_code}）')
                        return None
                    typ=r.headers.get('content-type','').split(';')[0].strip().lower()
                    ext=MIME.get(typ)
                    if ext is None and typ not in BINARY:
                        if private:raise MediaError('署名URLが対応する画像・動画を返しませんでした')
                        return None
                    chunks=r.aiter_bytes(chunk_size=64*1024)
                    first=await anext(chunks,b'');check()
                    if not ext:ext=sniff(first)
                    if not ext:
                        if private:raise MediaError('署名URLのメディア形式を判別できません')
                        return None
                    limit=MAX_IMAGE if ext in ('.png','.jpg','.webp') else MAX_VIDEO
                    length=r.headers.get('content-length','')
                    if length.isdecimal() and int(length)>limit:raise MediaError('リモートメディアのサイズ上限超過')
                    path=folder/('remote-media'+ext);n=len(first)
                    with path.open('xb') as out:
                        if n>limit:raise MediaError('リモートメディアのサイズ上限超過')
                        out.write(first)
                        async for chunk in chunks:
                            check();n+=len(chunk)
                            if n>limit:raise MediaError('リモートメディアのサイズ上限超過')
                            out.write(chunk)
                    if not n:raise MediaError('空のメディアです')
                    check();return path
        except (httpx.HTTPError, OSError, ValueError) as exc:
            # Ordinary pages may depend on browser cookies, UA, proxies, etc.
            # Never fall back to Chromium for known signed URLs or known media.
            if private or ext:
                raise MediaError('リモートメディアの取得に失敗しました') from None
            return None
    raise MediaError('メディアURLのリダイレクト上限超過')


async def _bounded(url, folder, cancel):
    task=asyncio.create_task(download(url,folder,cancel))
    try:
        async with asyncio.timeout(FETCH_SECONDS):
            while not task.done():
                if cancel.is_set():raise Cancelled()
                await asyncio.wait({task},timeout=.15)
            return task.result()
    except TimeoutError:
        raise MediaError('リモートメディア取得タイムアウト') from None
    finally:
        if not task.done():
            task.cancel();await asyncio.gather(task,return_exceptions=True)


def load_url(url, manager, token, cancel):
    """Worker entry point. Temporary downloads are removed after import opens FD."""
    context=_private_request.set(True)
    try:
        if cancel.is_set():raise Cancelled()
        # Existing media session directory is private; a distinct folder avoids
        # retaining the download after the import pipeline has copied its FD.
        with tempfile.TemporaryDirectory(prefix='remote-',dir=manager.temp) as folder:
            path=asyncio.run(_bounded(url,Path(folder),cancel))
            if cancel.is_set():raise Cancelled()
            if path is None:return None
            named=path.with_name('remote-media-'+token[:8]+path.suffix)
            path.rename(named)
            rows=manager.import_files([named],remote_token=token)
            if len(rows)!=1:raise MediaError('リモートメディアを取り込めません')
            if cancel.is_set():
                manager.cancel(rows[0]['id']);raise Cancelled()
            return rows[0]['id']
    finally:
        _private_request.reset(context)
