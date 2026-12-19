"""HTTP transport for backend APIs, using the same desktop policy as Realtime.

Do not modify global proxy settings or retry rejected connections directly.
Use the standard TLS verification and preserve the no-redirect API policy.
"""
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener, getproxies

from fusionvrm.network.system_proxy import resolve_proxy


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def backend_proxy(url):
    """Resolve a supported HTTP proxy using the shared desktop policy."""
    selected, diagnostic = resolve_proxy(url)
    scheme = urlsplit(url).scheme
    if selected is True:
        selected = getproxies().get(scheme)
        diagnostic += ' / ' + ('プロキシ経由' if selected else '直接接続')
    if selected is None:
        # Explicit empty handler prevents urllib from re-reading http(s)_proxy.
        proxies = {}
    else:
        # urllib supports HTTP proxies (including CONNECT to HTTPS targets),
        # but not SOCKS or TLS-to-proxy reliably. Fail closed for these routes.
        proxy_url = selected if '://' in selected else 'http://' + selected
        try:
            parsed = urlsplit(proxy_url)
            supported = parsed.scheme == 'http' and bool(parsed.hostname)
            port = parsed.port
            supported = supported and (port is None or 0 < port <= 65535)
        except ValueError:
            supported = False
        if not supported:
            raise RuntimeError('HTTP API: 非対応のプロキシ方式 (HTTPプロキシが必要) [' + diagnostic + ']')
        proxies = {scheme: proxy_url}
    return proxies, diagnostic


def backend_opener(url):
    """Return a private opener and credential-free route description."""
    proxies, diagnostic = backend_proxy(url)
    return build_opener(ProxyHandler(proxies), NoRedirect()), diagnostic


def read_backend(request, *, timeout, limit, label):
    """Read a bounded response; retain safe route diagnostics on errors."""
    opener, diagnostic = backend_opener(request.full_url)
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.read(limit + 1)
    except HTTPError as exc:
        raise RuntimeError(f'{label} HTTP {exc.code} [{diagnostic}]') from None
    except (URLError, OSError) as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        detail = type(reason).__name__
        if isinstance(reason, ssl.SSLError) and getattr(reason, 'reason', None):
            detail += ': ' + reason.reason
        elif isinstance(reason, OSError) and reason.errno is not None:
            detail += f' (errno={reason.errno})'
        raise RuntimeError(f'{label} 接続エラー: {detail} [{diagnostic}]') from None
