"""Shared desktop proxy policy for WebSocket and backend HTTP connections."""
import ast
import fnmatch
import ipaddress
import subprocess
import sys

from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import proxy_bypass, getproxies


def _gnome_settings():
    """Read desktop settings without altering environment or executing PAC code."""
    if not sys.platform.startswith('linux'):
        return None
    try:
        result = subprocess.run(
            ['gsettings', 'list-recursively', 'org.gnome.system.proxy'],
            capture_output=True, text=True, timeout=2, check=True)
        values = {}
        for line in result.stdout.splitlines():
            parts = line.split(maxsplit=2)
            if len(parts) == 3 and parts[0] == 'org.gnome.system.proxy':
                values[parts[1]] = parts[2]
        mode = ast.literal_eval(values['mode'])
        raw = values.get('ignore-hosts', '[]')
        hosts = ast.literal_eval(raw.removeprefix('@as '))
        if mode not in ('none', 'manual', 'auto') or not isinstance(hosts, list):
            return None
        if not all(isinstance(item, str) for item in hosts):
            return None
        return mode, hosts
    except (OSError, subprocess.SubprocessError, ValueError, SyntaxError, KeyError):
        return None


def _matches_ignore(host, patterns):
    if not host:
        return False
    host = host.lower().rstrip('.')
    for pattern in patterns:
        pattern = pattern.strip().lower().rstrip('.')
        if not pattern:
            continue
        if '/' in pattern:
            try:
                if ipaddress.ip_address(host) in ipaddress.ip_network(pattern, strict=False):
                    return True
            except ValueError:
                pass
        elif fnmatch.fnmatchcase(host, pattern):
            return True
    return False


def _qt_query(url):
    from PySide6.QtCore import QCoreApplication, QUrl
    from PySide6.QtNetwork import QNetworkProxy, QNetworkProxyFactory, QNetworkProxyQuery

    if QCoreApplication.instance() is None:
        return None
    p = urlsplit(url)
    # PAC / desktop proxy resolvers understand HTTP(S); preserve destination port.
    target = QUrl(urlunsplit(('https' if p.scheme in ('wss', 'https') else 'http',
                            p.netloc, p.path, '', '')))
    return QNetworkProxyFactory.systemProxyForQuery(QNetworkProxyQuery(target)), QNetworkProxy.ProxyType


def resolve_proxy(url, query=None):
    """Return (None for direct, True for automatic, or proxy URL; safe diagnostic), without changing the OS.

    GNOME desktop bypass and explicit environment bypass take precedence.
    Qt's ordered answer is authoritative for remaining destinations;
    fall back to websockets discovery only if Qt isn't available or has no answer.
    Never retry a rejected proxy connection directly.
    """
    p = urlsplit(url)
    if p.scheme not in ('http', 'https', 'ws', 'wss') or not p.hostname:
        raise ValueError('Invalid backend endpoint')
    automatic = 'websockets' if p.scheme in ('ws', 'wss') else 'urllib'
    desktop = _gnome_settings()
    if desktop is not None:
        mode, hosts = desktop
        if mode == 'none':
            return None, '直接接続 (gsettings: mode=none)'
        if _matches_ignore(p.hostname, hosts):
            return None, '直接接続 (gsettings: ignore-hosts)'
    if proxy_bypass(p.netloc) or _matches_ignore(p.hostname, [rule.strip() for rule in getproxies().get('no', '').split(',') if '/' in rule]):
        return None, '直接接続 (no_proxy / システム除外)'
    try:
        result = (query or _qt_query)(url)
    except (ImportError, RuntimeError, OSError):
        result = None
    if result is None or not result[0]:
        return True, f'{automatic} 自動検出 (Qtの応答なし)'
    proxies, types = result
    for proxy in proxies:
        kind = proxy.type()
        if kind == types.NoProxy:
            return None, '直接接続 (Qtシステムプロキシ)'
        if kind == types.DefaultProxy:
            return True, f'{automatic} 自動検出 (Qt既定)'
        if kind not in (types.HttpProxy, types.Socks5Proxy):
            continue
        host, port = proxy.hostName(), proxy.port()
        if not host or not 0 < port <= 65535:
            continue
        if ':' in host and not host.startswith('['):
            host = '[' + host + ']'
        scheme = 'http' if kind == types.HttpProxy else 'socks5h'
        auth = ''
        if proxy.user() or proxy.password():
            auth = quote(proxy.user(), safe='') + ':' + quote(proxy.password(), safe='') + '@'
        return f'{scheme}://{auth}{host}:{port}', f'{scheme} プロキシ (Qtシステム設定)'
    raise ValueError('Qtシステムプロキシに対応する接続方式がありません')
