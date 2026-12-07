import os
import ssl
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch, Mock
from urllib.error import URLError
from urllib.request import Request
from fusionvrm.network.backend_http import backend_opener, read_backend
from fusionvrm.network.system_proxy import resolve_proxy


class TestBackendHTTP(unittest.TestCase):
    def test_desktop_bypass_all_protocols(self):
        with patch('fusionvrm.network.system_proxy._gnome_settings', return_value=('auto',['*.example.edu'])), patch.dict(os.environ, {'https_proxy':'http://proxy.invalid:8080'}, clear=True):
            for scheme in ('https','http','wss','ws'):
                with self.subTest(scheme=scheme):
                    self.assertIsNone(resolve_proxy(scheme+'://gateway.example.edu:18765/v1/test')[0])

    def test_actual_http_routing_and_redirect(self):
        calls=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append(self.path)
                self.rfile.read(int(self.headers['Content-Length']))
                if self.path.endswith('/redirect'):
                    self.send_response(307); self.send_header('Location','http://other.invalid/'); self.end_headers()
                else:
                    self.send_response(200); self.end_headers(); self.wfile.write(b'ok')
            def log_message(self,*args): pass
        with HTTPServer(('127.0.0.1',0),Handler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
            try:
                base=f'http://127.0.0.1:{server.server_port}'
                def read(url):
                    return read_backend(Request(url,data=b'{}'),timeout=2,limit=10,label='test')
                with patch('fusionvrm.network.system_proxy._gnome_settings',return_value=('auto',['127.0.0.0/8'])), patch.dict(os.environ,{'http_proxy':'http://127.0.0.1:1'},clear=True):
                    self.assertEqual(read(base+'/direct'),b'ok')
                    with self.assertRaisesRegex(RuntimeError,'HTTP 307.*ignore-hosts'):
                        read(base+'/redirect')
                with patch('fusionvrm.network.backend_http.resolve_proxy',return_value=(base,'Qt proxy')), patch.dict(os.environ,{},clear=True):
                    self.assertEqual(read('http://backend.invalid/v1/test'),b'ok')
                self.assertEqual(calls,['/direct','/redirect','http://backend.invalid/v1/test'])
            finally:
                server.shutdown();thread.join()

    def test_fallback_and_unsupported(self):
        with patch('fusionvrm.network.backend_http.resolve_proxy',return_value=(True,'auto')), patch.dict(os.environ,{'https_proxy':'http://proxy.invalid:8080'},clear=True):
            opener, msg=backend_opener('https://example.org')
            from urllib.request import ProxyHandler
            handler=next(h for h in opener.handlers if isinstance(h,ProxyHandler))
            self.assertEqual(handler.proxies,{'https':'http://proxy.invalid:8080'})
        for proxy in ('socks5h://user:secret@proxy.invalid:1080','https://proxy.invalid:443'):
            with patch('fusionvrm.network.backend_http.resolve_proxy',return_value=(proxy,'Qt proxy')):
                with self.assertRaises(RuntimeError) as error:backend_opener('https://example.org')
                self.assertNotIn('secret',str(error.exception))

    def test_tls_diagnostic(self):
        with patch('fusionvrm.network.backend_http.backend_opener') as make:
            opener=make.return_value=(Mock(),'direct')
            opener[0].open.side_effect=URLError(ssl.SSLError('sensitive details'))
            with self.assertRaisesRegex(RuntimeError,'SSLError.*direct') as error:
                read_backend(Request('https://example.org'),timeout=1,limit=10,label='LLM')
            self.assertNotIn('sensitive',str(error.exception))
