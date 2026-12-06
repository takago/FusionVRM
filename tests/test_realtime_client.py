import unittest, json, asyncio, base64
from realtime_client import DEFAULTS, endpoint, session_update, Transport
class TestRealtime(unittest.TestCase):
    def test_endpoint(self):
        self.assertEqual(endpoint('wss://example.org/v1/realtime?model=old','a b'),'wss://example.org/v1/realtime?model=a+b')
        for url in ('https://example.org','wss://a:b@example.org','wss://example.org/#a'):
            with self.assertRaises(ValueError):endpoint(url,'test')
    def test_session(self):
        s=session_update({**DEFAULTS,'voice':'voice1','instructions':'日本語','interrupt':False})['session']
        self.assertEqual(s['instructions'],'日本語');self.assertEqual(s['audio']['output']['voice'],'voice1');self.assertEqual(s['audio']['input']['turn_detection']['speech_start_ms'],160);self.assertFalse(s['audio']['input']['turn_detection']['interrupt_response'])
        self.assertNotIn('output',session_update(DEFAULTS)['session']['audio'])
    def test_transport(self):
        from websockets.asyncio.server import serve
        async def run():
            events=[];received=[]
            async def handler(ws):
                received.append(ws.request.headers['Authorization']);await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));received.append(json.loads(await ws.recv()));await ws.send(json.dumps({'type':'session.updated'}));received.append(json.loads(await ws.recv()));await ws.close()
            async with serve(handler,'127.0.0.1',0) as server:
                port=server.sockets[0].getsockname()[1];t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{port}/v1/realtime','model':'test'},'key',lambda t,e:(events.append(e),t.audio(b'\x00\x01') if e['type']=='session.updated' else None),lambda *a:None);await asyncio.wait_for(t.connect(),5)
            self.assertEqual(received[0],'Bearer key');self.assertEqual(received[1]['type'],'session.update');self.assertEqual(base64.b64decode(received[2]['audio']),b'\x00\x01');self.assertEqual(events[-1]['type'],'session.updated')
        asyncio.run(run())
