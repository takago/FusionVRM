import http.client
import os
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from fusionvrm.board.board_network import BoardRelay, select_route
from fusionvrm.network.system_proxy import resolve_proxy


class Origin(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        self.server.requests.append((self.path, self.headers.get('Proxy-Authorization')))
        data=b'PNG-test'
        self.send_response(200); self.send_header('Content-Type','image/png')
        self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        data=self.rfile.read(int(self.headers.get('Content-Length',0)))
        self.server.requests.append((self.path, self.headers.get('Proxy-Authorization')))
        self.send_response(200); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_CONNECT(self):
        self.server.requests.append((self.path, self.headers.get('Proxy-Authorization')))
        self.send_error(403)


class BoardNetworkTests(unittest.TestCase):
    def setUp(self):
        self.origin=ThreadingHTTPServer(('127.0.0.1',0),Origin)
        self.origin.requests=[]
        self.thread=threading.Thread(target=self.origin.serve_forever,daemon=True);self.thread.start()
        self.url=f'http://127.0.0.1:{self.origin.server_port}'
        self.relay=None
    def tearDown(self):
        if self.relay:self.relay.close()
        self.origin.shutdown();self.origin.server_close();self.thread.join(timeout=2)
    def start(self,resolver):
        self.relay=BoardRelay(resolver)
    def request(self, method, url, auth=True, data=None):
        c=http.client.HTTPConnection('127.0.0.1',self.relay.server_port,timeout=3)
        try:
            c.request(method,url,body=data,headers={'Proxy-Authorization':self.relay.authorization} if auth else {})
            r=c.getresponse();return r.status,r.read()
        finally:c.close()
    def test_gsettings_cidr_direct_and_image(self):
        def resolver(url):
            return resolve_proxy(url,lambda _:self.fail('excluded address must not query Qt'))
        with patch('fusionvrm.network.system_proxy._gnome_settings',return_value=('auto',['127.0.0.0/8','192.168.0.0/16'])),patch.dict(os.environ,{'http_proxy':'http://127.0.0.1:1'},clear=True):
            self.start(resolver)
            self.assertEqual(self.request('GET',self.url+'/image.png'),(200,b'PNG-test'))
            self.assertEqual(self.request('POST',self.url+'/post',data=b'abc'),(200,b'abc'))
        self.assertEqual(self.origin.requests,[('/image.png',None),('/post',None)])
    def test_no_credentials_no_route(self):
        self.start(lambda _:self.fail('unauthenticated request must not be routed'))
        self.assertEqual(self.request('GET',self.url,auth=False)[0],407)
        self.assertEqual(self.origin.requests,[])
    def test_external_via_proxy_and_auth(self):
        url=f'http://user:password@127.0.0.1:{self.origin.server_port}'
        self.start(lambda _: (url,'test upstream'))
        self.assertEqual(self.request('GET','http://external.invalid/p.png'),(200,b'PNG-test'))
        self.assertEqual(self.origin.requests,[('http://external.invalid/p.png','Basic dXNlcjpwYXNzd29yZA==')])
    def test_upstream_refusal_no_direct_retry(self):
        # If a direct retry occurred, the original target would accept the tunnel.
        self.start(lambda _: (self.url,'test upstream'))
        c=http.client.HTTPConnection('127.0.0.1',self.relay.server_port,timeout=3)
        try:
            c.set_tunnel('127.0.0.1',self.origin.server_port,{'Proxy-Authorization':self.relay.authorization})
            with self.assertRaisesRegex(OSError,'502'):c.connect()
        finally:c.close()
        self.assertEqual(self.origin.requests,[(f'127.0.0.1:{self.origin.server_port}',None)])
    def test_connect_passes_bytes(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(3)
            def echo():
                conn,_=listener.accept()
                with conn:conn.sendall(conn.recv(4096))
            thread=threading.Thread(target=echo,daemon=True);thread.start()
            self.start(lambda _: (None,'direct'))
            c=http.client.HTTPConnection('127.0.0.1',self.relay.server_port,timeout=3)
            try:
                c.set_tunnel('127.0.0.1',listener.getsockname()[1],{'Proxy-Authorization':self.relay.authorization})
                c.connect();c.sock.sendall(b'opaque TLS bytes');self.assertEqual(c.sock.recv(4096),b'opaque TLS bytes')
            finally:c.close();thread.join(timeout=3)
    def test_unresolved_active_desktop_does_not_bypass(self):
        with patch('fusionvrm.board.board_network._gnome_settings',return_value=('auto',['192.168.0.0/16'])),patch.dict(os.environ,{},clear=True):
            with self.assertRaises(RuntimeError):select_route('https://example.invalid',lambda _:(True,'auto'))
    def test_unsupported_proxy_fails_closed(self):
        with self.assertRaises(ValueError):select_route('https://example.invalid',lambda _:('socks5h://127.0.0.1:1080','test'))

class ChromiumStartupTests(unittest.TestCase):
    def test_native_cidr_and_host_rules(self):
        from fusionvrm.board.board_network import chromium_bypass_rules
        self.assertEqual(chromium_bypass_rules(['192.168.0.0/16','*.example.org','localhost','::1','weird?host','x;*']),['192.168.0.0/16','*.example.org','localhost','[::1]'])
    def test_flags_before_webengine(self):
        from fusionvrm.board.board_network import configure_board_proxy
        with patch('fusionvrm.board.board_network._gnome_settings',return_value=('auto',['192.168.0.0/16'])),patch.dict(os.environ,{},clear=True):
            relay=configure_board_proxy()
            try:
                flags=os.environ['QTWEBENGINE_CHROMIUM_FLAGS']
                self.assertIn(f'--proxy-server=http://127.0.0.1:{relay.server_port}',flags)
                self.assertIn('--proxy-bypass-list=192.168.0.0/16',flags)
                self.assertNotIn('--no-proxy-server',flags)
                self.assertNotIn(relay.password,flags)
            finally:relay.close()
    def test_explicit_override_and_none(self):
        from fusionvrm.board.board_network import configure_board_proxy
        with patch.dict(os.environ,{'QTWEBENGINE_CHROMIUM_FLAGS':'--no-proxy-server'},clear=True):
            self.assertIsNone(configure_board_proxy());self.assertEqual(os.environ['QTWEBENGINE_CHROMIUM_FLAGS'],'--no-proxy-server')
        with patch('fusionvrm.board.board_network._gnome_settings',return_value=('none',[])),patch.dict(os.environ,{},clear=True):
            self.assertIsNone(configure_board_proxy());self.assertEqual(os.environ['QTWEBENGINE_CHROMIUM_FLAGS'],'--no-proxy-server')
