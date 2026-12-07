"""Board-only loopback HTTP proxy; select routes with the shared API policy.

HTTPS is tunneled without TLS termination. No upstream refusal is retried directly.
The listener is ephemeral, loopback-only and requires a per-process random secret.
"""
import base64
import hmac
import ipaddress
import re
import http.client
import os
import secrets
import select
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
from urllib.request import getproxies

from fusionvrm.network.system_proxy import _gnome_settings, resolve_proxy

TIMEOUT = 30
HOP = {'connection', 'proxy-connection', 'proxy-authorization', 'proxy-authenticate',
       'keep-alive', 'te', 'trailer', 'transfer-encoding', 'upgrade'}


def basic(user, password):
    return 'Basic ' + base64.b64encode((user + ':' + password).encode()).decode('ascii')


def select_route(url, resolver=resolve_proxy):
    selected, diagnostic = resolver(url)
    if selected is True:
        selected = getproxies().get(urlsplit(url).scheme)
        if not selected:
            desktop = _gnome_settings()
            # An active desktop proxy with no resolvable route is not permission
            # to bypass it. Do not retry direct after a failed lookup.
            if desktop and desktop[0] in ('auto', 'manual'):
                raise RuntimeError('desktop proxy route unavailable')
    if not selected:
        return None, diagnostic
    p = urlsplit(selected if '://' in selected else 'http://' + selected)
    if p.scheme != 'http' or not p.hostname or (p.port is not None and not 0 < p.port <= 65535):
        raise ValueError('unsupported board upstream proxy')
    return p, diagnostic


def route_auth(proxy):
    return basic(unquote(proxy.username or ''), unquote(proxy.password or '')) if proxy.username is not None or proxy.password is not None else None


def target(url):
    p = urlsplit(url)
    if p.scheme not in ('http', 'https') or not p.hostname or p.username is not None or p.password is not None or p.fragment:
        raise ValueError('invalid target')
    if p.port is not None and not 0 < p.port <= 65535:
        raise ValueError('invalid port')
    return p


def tunnel(left, right):
    # CONNECT passes bytes verbatim: certificates, SNI and end-to-end TLS stay in Chromium.
    peers = {left: right, right: left}
    while peers:
        ready, _, _ = select.select(list(peers), [], [], 300)
        if not ready:
            break
        for src in ready:
            data = src.recv(65536)
            dst = peers[src]
            if not data:
                peers.pop(src)
                try: dst.shutdown(socket.SHUT_WR)
                except OSError: pass
            else:
                dst.sendall(data)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    rbufsize = 0
    def setup(self):
        self.request.settimeout(TIMEOUT)
        super().setup()

    def log_message(self, *args):
        pass  # Never log URLs, cookies or proxy credentials.

    def parse_request(self):
        if not super().parse_request():
            return False
        self.close_connection = True
        if not hmac.compare_digest(self.headers.get('Proxy-Authorization', '').encode(), self.server.authorization.encode()):
            self.send_response(407)
            self.send_header('Proxy-Authenticate', 'Basic realm="FusionVRM board"')
            self.send_header('Content-Length', '0')
            self.send_header('Connection', 'close')
            self.end_headers()
            return False
        return True

    def handle_expect_100(self):
        # Do not receive an unauthenticated upload or wait for an upstream 100.
        self.send_error(417, 'Expect not supported by board proxy')
        return False

    def fail(self, exc):
        print('Board proxy: ' + type(exc).__name__, file=sys.stderr, flush=True)
        self.send_error(502, 'Board proxy connection failed')

    def route(self, url):
        proxy, diagnostic = select_route(url, self.server.resolver)
        print('Board proxy: ' + ('upstream HTTP proxy' if proxy else 'direct') + ' [' + diagnostic + ']', file=sys.stderr, flush=True)
        return proxy

    def do_CONNECT(self):
        conn = None
        sock = None
        established = False
        try:
            p = target('https://' + self.path)
            if p.path or p.query or p.port is None:
                raise ValueError('CONNECT requires host:port')
            proxy = self.route('https://' + p.netloc + '/')
            if proxy:
                conn = http.client.HTTPConnection(proxy.hostname, proxy.port or 80, timeout=TIMEOUT)
                auth = route_auth(proxy)
                conn.set_tunnel(p.hostname, p.port, {'Proxy-Authorization': auth} if auth else {})
                conn.connect()
                sock = conn.sock
            else:
                sock = socket.create_connection((p.hostname, p.port), timeout=TIMEOUT)
            self.send_response_only(200, 'Connection established')
            self.end_headers()
            self.wfile.flush()
            established = True
            tunnel(self.connection, sock)
        except (OSError, ValueError, RuntimeError, http.client.HTTPException) as exc:
            if not established:
                self.fail(exc)
        finally:
            if conn: conn.close()
            elif sock: sock.close()

    def forward(self):
        conn = None
        sent = False
        try:
            p = target(self.path)
            if p.scheme != 'http':
                raise ValueError('HTTPS must use CONNECT')
            if self.headers.get('Transfer-Encoding') or self.headers.get('Upgrade'):
                self.send_error(501, 'Chunked request or HTTP upgrade not supported by board proxy')
                return
            lengths = self.headers.get_all('Content-Length', [])
            if len(lengths) > 1 or (lengths and not lengths[0].isdigit()):
                raise ValueError('invalid content length')
            length = int(lengths[0]) if lengths else 0
            if length > 64 * 1024 * 1024:
                self.send_error(413); return
            proxy = self.route(self.path)
            host = proxy.hostname if proxy else p.hostname
            port = (proxy.port or 80) if proxy else (p.port or 80)
            conn = http.client.HTTPConnection(host, port, timeout=TIMEOUT)
            path = self.path if proxy else (p.path or '/') + ('?' + p.query if p.query else '')
            conn.putrequest(self.command, path, skip_host=True, skip_accept_encoding=True)
            excluded = HOP | {x.strip().lower() for x in self.headers.get('Connection', '').split(',')} | {'host', 'expect', 'content-length'}
            conn.putheader('Host', p.netloc)
            for key, value in self.headers.items():
                if key.lower() not in excluded:
                    conn.putheader(key, value)
            if lengths:
                conn.putheader('Content-Length', lengths[0])
            conn.putheader('Connection', 'close')
            if proxy and route_auth(proxy):
                conn.putheader('Proxy-Authorization', route_auth(proxy))
            conn.endheaders()
            while length:
                data = self.rfile.read(min(length, 65536))
                if not data: raise OSError('incomplete request')
                conn.send(data); length -= len(data)
            response = conn.getresponse()
            if proxy and response.status == 407:
                raise OSError('upstream proxy authentication failed')
            self.send_response_only(response.status, response.reason)
            excluded = HOP | {x.strip().lower() for x in (response.getheader('Connection') or '').split(',')}
            if response.chunked:
                excluded.add('content-length')
            for key, value in response.getheaders():
                if key.lower() not in excluded:
                    self.send_header(key, value)
            self.send_header('Connection', 'close'); self.end_headers(); sent = True
            if self.command != 'HEAD':
                while True:
                    data = response.read1(65536)
                    if not data: break
                    self.wfile.write(data)
        except (OSError, ValueError, RuntimeError, http.client.HTTPException) as exc:
            if not sent: self.fail(exc)
        finally:
            if conn: conn.close()

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = forward


class BoardRelay(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, resolver=resolve_proxy):
        self.user = 'fusionvrm'
        self.password = secrets.token_urlsafe(32)
        self.authorization = basic(self.user, self.password)
        self.resolver = resolver
        super().__init__(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.shutdown(); self.server_close(); self.thread.join(timeout=2)


def chromium_bypass_rules(patterns):
    """Translate only rules with equivalent Chromium matching semantics.

    More complex GNOME globs are still handled by the relay, not broadened.
    CIDR matching is for literal IP destinations (not DNS results).
    """
    result = []
    for raw in patterns:
        rule = raw.strip().lower().rstrip('.')
        try:
            if '/' in rule:
                rule = str(ipaddress.ip_network(rule, strict=False))
            else:
                addr = ipaddress.ip_address(rule)
                rule = '[' + str(addr) + ']' if addr.version == 6 else str(addr)
        except ValueError:
            if not re.fullmatch(r'(?:\*\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*', rule):
                continue
        if rule not in result:
            result.append(rule)
    return result


def configure_board_proxy():
    """Set Chromium flags before importing QtWebEngine or creating QApplication."""
    flags = os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '')
    if any(flag in flags for flag in ('--no-proxy-server', '--proxy-server', '--proxy-pac-url', '--proxy-auto-detect', '--proxy-bypass-list')):
        print('Board proxy: explicit Chromium flags retained', file=sys.stderr, flush=True)
        return None
    desktop = _gnome_settings()
    if desktop and desktop[0] == 'none':
        os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = (flags + ' --no-proxy-server').strip()
        print('Board proxy: Chromium direct (gsettings mode=none)', file=sys.stderr, flush=True)
        return None
    env_ignore = getproxies().get('no', '')
    if not ((desktop and desktop[1]) or env_ignore):
        print('Board proxy: native system settings', file=sys.stderr, flush=True)
        return None
    relay = BoardRelay()
    # Explicit Chromium proxy avoids Qt's application proxy being ignored by
    # the Chromium network service. Native bypass avoids authentication and
    # CONNECT altogether for known excluded destinations.
    rules = chromium_bypass_rules((desktop[1] if desktop else []) + [r.strip() for r in env_ignore.split(',') if '/' in r])
    extra = f' --proxy-server=http://127.0.0.1:{relay.server_port}'
    if rules:
        extra += ' --proxy-bypass-list=' + ';'.join(rules)
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = (flags + extra).strip()
    print(f'Board proxy: Chromium loopback relay, {len(rules)} native bypass rules', file=sys.stderr, flush=True)
    return relay
