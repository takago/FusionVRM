import unittest, json, asyncio, base64
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS, endpoint, session_update
class TestRealtime(unittest.TestCase):
    def test_endpoint(self):
        self.assertEqual(endpoint('wss://example.org/v1/realtime?model=old','a b'),'wss://example.org/v1/realtime?model=a+b')
        for url in ('https://example.org','wss://a:b@example.org','wss://example.org/#a'):
            with self.assertRaises(ValueError):endpoint(url,'test')
    def test_session(self):
        s=session_update({**DEFAULTS,'voice':'voice1','instructions':'日本語','interrupt':False})['session']
        self.assertEqual(s['instructions'],'日本語');self.assertEqual(s['audio']['output']['voice'],'voice1');self.assertNotIn('speech_start_ms',s['audio']['input']['turn_detection']);self.assertFalse(s['audio']['input']['turn_detection']['interrupt_response'])
        self.assertNotIn('output',session_update(DEFAULTS)['session']['audio'])
    def test_transcription_selection(self):
        s=session_update({**DEFAULTS,'transcription_model':'stt-test','transcription_language':'en'})['session']
        self.assertEqual(s['audio']['input']['transcription'],{'model':'stt-test','language':'en'})
        self.assertEqual(session_update({**DEFAULTS,'transcription_language':''})['session']['audio']['input']['transcription'],{'language':None})
        self.assertNotIn('speech_start_ms',s['audio']['input']['turn_detection'])
    def test_local_onset_does_not_change_wire_protocol(self):
        self.assertEqual(session_update({**DEFAULTS,'speech_start_ms':32}),
                         session_update({**DEFAULTS,'speech_start_ms':1000}))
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

    def test_text_session_and_turn(self):
        from fusionvrm.realtime.protocol import text_turn
        session=session_update({**DEFAULTS,'text_test':True})['session']
        self.assertIsNone(session['audio']['input']['turn_detection'])
        self.assertEqual(session['output_modalities'],['text'])
        for audio in (False,True):
            item,response=text_turn(' こんにちは ',audio)
            self.assertEqual(item['item']['content'],[{'type':'input_text','text':'こんにちは'}])
            self.assertEqual(response['response']['output_modalities'],['audio' if audio else 'text'])
        with self.assertRaises(ValueError):text_turn(' ')

    def test_proxy_rejection_and_bypass(self):
        import os
        from unittest.mock import patch
        from websockets.exceptions import InvalidProxyStatus
        from fusionvrm.realtime.protocol import connection_error
        from websockets.asyncio.server import serve
        async def run():
            requests=[]
            async def proxy(reader,writer):
                requests.append(await reader.readuntil(b'\r\n\r\n'))
                writer.write(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n');await writer.drain();writer.close();await writer.wait_closed()
            async def handler(ws):
                await ws.close()
            async with await asyncio.start_server(proxy,'127.0.0.1',0) as ps:
                pp=ps.sockets[0].getsockname()[1]
                async with serve(handler,'127.0.0.1',0) as target:
                    port=target.sockets[0].getsockname()[1]
                    cfg={**DEFAULTS,'url':f'ws://127.0.0.1:{port}/v1/realtime','model':'test'}
                    # Exercise environment discovery, independent of the host desktop's
                    # GNOME ignore-hosts/mode and Qt's system proxy selection.
                    with (patch.dict(os.environ,{'ws_proxy':f'http://127.0.0.1:{pp}'},clear=True),
                          patch('fusionvrm.network.system_proxy._gnome_settings', return_value=None),
                          patch('fusionvrm.network.system_proxy._qt_query', return_value=None)):
                        t=Transport(cfg,'secret-key',lambda *a:None,lambda *a:None)
                        with self.assertRaises(InvalidProxyStatus) as ctx:await asyncio.wait_for(t.connect(),5)
                        msg=connection_error(ctx.exception)
                        self.assertIn('HTTP 403',msg);self.assertNotIn('secret-key',msg)
                        self.assertTrue(requests[0].startswith(f'CONNECT 127.0.0.1:{port} '.encode()))
                        self.assertNotIn(b'secret-key',requests[0])
                        os.environ['no_proxy']='127.0.0.1'
                        t=Transport(cfg,'secret-key',lambda *a:None,lambda *a:None)
                        await asyncio.wait_for(t.connect(),5)
                        self.assertEqual(len(requests),1)
        asyncio.run(run())
