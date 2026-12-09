import http.client
import socket
import unittest
from fusionvrm.proactive.events import EventQueue, EventServer
from fusionvrm.realtime.realtime_client import DEFAULTS
from fusionvrm.realtime.realtime_preferences import preferences

class BindTests(unittest.TestCase):
    def test_defaults_and_migration(self):
        self.assertEqual(preferences(DEFAULTS,{})['proactive_host'],'127.0.0.1')
        self.assertEqual(preferences(DEFAULTS,{'proactive_host':'invalid'})['proactive_host'],'127.0.0.1')
        self.assertEqual(preferences(DEFAULTS,{'proactive_host':'0.0.0.0'})['proactive_host'],'0.0.0.0')

    def test_bind_validation(self):
        with self.assertRaises(ValueError): EventServer(EventQueue(),0,'secret0123456789',host='invalid')
        with self.assertRaises(ValueError): EventServer(EventQueue(),0,'short',host='0.0.0.0')

    def test_wildcard_authenticated(self):
        q=EventQueue();s=EventServer(q,0,'secret0123456789',host='0.0.0.0');s.start()
        try:
            self.assertEqual(s.server.server_address[0],'0.0.0.0')
            c=http.client.HTTPConnection('127.0.0.1',s.server.server_port,timeout=3)
            try:
                c.request('POST','/events',body='{"message":"done"}')
                r=c.getresponse();self.assertEqual(r.status,401);r.read()
                self.assertIsNone(q.peek())
                c.request('POST','/events',body='{"message":"done"}',headers={'Authorization':'Bearer secret0123456789'})
                r=c.getresponse();self.assertEqual(r.status,202);r.read()
                self.assertEqual(q.peek().message,'done')
            finally:c.close()
        finally:s.close()
