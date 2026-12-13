import os
import unittest
from enum import Enum
from unittest.mock import patch
from fusionvrm.network.system_proxy import resolve_proxy, _gnome_settings, _matches_ignore

class Types(Enum):
    NoProxy=0
    DefaultProxy=1
    HttpProxy=2
    Socks5Proxy=3
    HttpCachingProxy=4

class Proxy:
    def __init__(self, kind, host='proxy.example', port=8080, user='', password=''):
        self.values=kind,host,port,user,password
    def type(self): return self.values[0]
    def hostName(self): return self.values[1]
    def port(self): return self.values[2]
    def user(self): return self.values[3]
    def password(self): return self.values[4]

class TestProxy(unittest.TestCase):
    url='wss://gateway.example:18765/v1/realtime?model=test'
    def resolve(self, *proxies, env=None):
        with patch.dict(os.environ, env or {}, clear=True), patch('fusionvrm.network.system_proxy._gnome_settings', return_value=None):
            return resolve_proxy(self.url, lambda _: (proxies, Types))
    def test_qt_direct_overrides_environment(self):
        arg, msg=self.resolve(Proxy(Types.NoProxy),env={'https_proxy':'http://other:8080'})
        self.assertIsNone(arg);self.assertIn('Qt',msg)
    def test_http_credentials_and_ipv6(self):
        arg,msg=self.resolve(Proxy(Types.HttpProxy,'::1',8080,'a@b','p:/'))
        self.assertEqual(arg,'http://a%40b:p%3A%2F@[::1]:8080')
        self.assertNotIn('a@b',msg);self.assertNotIn('p:/',msg)
    def test_explicit_bypass(self):
        arg,msg=self.resolve(Proxy(Types.HttpProxy),env={'no_proxy':'gateway.example'})
        self.assertIsNone(arg);self.assertIn('no_proxy',msg)
    def test_fallback(self):
        self.assertIs(self.resolve()[0],True)
        self.assertIs(self.resolve(Proxy(Types.DefaultProxy))[0],True)
    def test_socks(self):
        self.assertEqual(self.resolve(Proxy(Types.Socks5Proxy))[0],'socks5h://proxy.example:8080')
    def test_unsupported(self):
        with self.assertRaises(ValueError): self.resolve(Proxy(Types.HttpCachingProxy))
        self.assertIsNone(self.resolve(Proxy(Types.HttpCachingProxy),Proxy(Types.NoProxy))[0])
    def test_transport_uses_qt_selection(self):
        from fusionvrm.realtime.realtime_client import Transport
        from fusionvrm.realtime.protocol import DEFAULTS
        with patch('fusionvrm.realtime.realtime_client.resolve_proxy',return_value=(None,'Qt direct')) as resolve:
            t=Transport({**DEFAULTS,'url':self.url,'model':'test'},'key',lambda *a:None,lambda *a:None)
        self.assertIsNone(t.proxy);resolve.assert_called_once_with(t.url)

class TestDesktopProxy(unittest.TestCase):
    def test_campus_bypass(self):
        url='wss://golem.info.kanazawa-it.ac.jp:18765/v1/realtime'
        with patch('fusionvrm.network.system_proxy._gnome_settings', return_value=('auto',['*.kanazawa-it.ac.jp'])), patch.dict(os.environ, {'https_proxy':'http://proxy:8080'},clear=True):
            def unexpected(_):
                self.fail('Qt must not be queried for excluded hosts')
            arg, msg=resolve_proxy(url, unexpected)
        self.assertIsNone(arg)
        self.assertIn('ignore-hosts',msg)
    def test_none_mode(self):
        with patch('fusionvrm.network.system_proxy._gnome_settings',return_value=('none',[])):
            self.assertIsNone(resolve_proxy('wss://external.example')[0])
    def test_nonmatching_host_uses_qt(self):
        with patch('fusionvrm.network.system_proxy._gnome_settings',return_value=('auto',['*.kanazawa-it.ac.jp'])), patch.dict(os.environ,{},clear=True):
            self.assertEqual(resolve_proxy('wss://external.example',lambda _:([Proxy(Types.HttpProxy)],Types))[0],'http://proxy.example:8080')
    def test_patterns(self):
        self.assertTrue(_matches_ignore('192.168.2.3',['192.168.0.0/16']))
        self.assertTrue(_matches_ignore('::1',['::1/128']))
        self.assertTrue(_matches_ignore('LOCALHOST',['localhost']))
        self.assertFalse(_matches_ignore('evilkanazawa-it.ac.jp',['*.kanazawa-it.ac.jp']))
        self.assertFalse(_matches_ignore('a.kanazawa-it.ac.jp.example',['*.kanazawa-it.ac.jp']))
    def test_gsettings_parse(self):
        from subprocess import CompletedProcess
        out="org.gnome.system.proxy mode 'auto'\norg.gnome.system.proxy ignore-hosts ['localhost', '*.kanazawa-it.ac.jp']\n"
        with patch('fusionvrm.network.system_proxy.sys.platform','linux'), patch('fusionvrm.network.system_proxy.subprocess.run',return_value=CompletedProcess([],0,out,'')):
            self.assertEqual(_gnome_settings(),('auto',['localhost','*.kanazawa-it.ac.jp']))
    def test_unavailable(self):
        with patch('fusionvrm.network.system_proxy.sys.platform','linux'), patch('fusionvrm.network.system_proxy.subprocess.run',side_effect=FileNotFoundError):
            self.assertIsNone(_gnome_settings())
