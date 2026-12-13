import ast, asyncio, json, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call
from websockets.asyncio.server import serve
from fusionvrm.realtime.realtime_client import Transport
from fusionvrm.realtime.protocol import DEFAULTS

ROOT=Path(__file__).resolve().parents[1]

def test_video_attachment_deferred_and_old_source_discarded():
    source=ROOT/'src/fusionvrm/board/media_panel.py'
    cls=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef))
    methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in ('schedule_video','attach_video','clear')]
    ns={'print':Mock(),'sys':SimpleNamespace(stderr=None),'QUrl':lambda: 'empty'}
    exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),'exec'),ns)
    p=SimpleNamespace(kind='video',want_play=False,maybe_play=Mock(),isVisible=Mock(return_value=False),player=Mock(),attach_timer=Mock(),pending_source='new',pix=None,image=Mock(),controls=Mock(),cancel_poster=Mock(),duration_changed=Mock(),position_changed=Mock())
    ns['schedule_video'](p);ns['attach_video'](p)
    p.player.setSource.assert_not_called();p.attach_timer.start.assert_not_called()
    p.isVisible.return_value=True;ns['schedule_video'](p);p.attach_timer.start.assert_called_once_with(0)
    ns['attach_video'](p)
    assert p.player.method_calls==[call.setSource('new')]
    ns['attach_video'](p);p.player.setSource.assert_called_once_with('new')
    p.pending_source='stale';ns['clear'](p);ns['attach_video'](p)
    assert p.pending_source is None and p.kind is None
    assert p.player.setSource.call_args_list==[call('new'),call('empty')]

class TextTurnTests(unittest.IsolatedAsyncioTestCase):
    async def test_text_uses_same_audio_session_and_rejects_busy(self):
        received=[];events=[];rejected=asyncio.Event()
        async def handler(ws):
            await ws.send(json.dumps({'type':'session.created','session':{'type':'realtime'}}));await ws.recv()
            await ws.send(json.dumps({'type':'session.updated'}))
            for _ in range(3):received.append(json.loads(await ws.recv()))
            await ws.send(json.dumps({'type':'response.created','response':{'id':'r'}}))
            await asyncio.wait_for(rejected.wait(),2)
            await ws.send(json.dumps({'type':'response.done','response':{'id':'r','status':'completed','output':[]}}));await ws.close()
        def event(t,e):
            events.append(e)
            if e['type']=='session.updated':t.send({'type':'local.text_turn','text':'こんにちは'})
            if e['type']=='response.created':t.send({'type':'local.text_turn','text':'二重送信'})
            if e['type']=='local.text_rejected':rejected.set()
        async with serve(handler,'127.0.0.1',0) as server:
            t=Transport({**DEFAULTS,'url':f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}','model':'test'},'key',event,lambda *a:None)
            await asyncio.wait_for(t.connect(),5)
        self.assertEqual([e['type'] for e in received],['input_audio_buffer.clear','conversation.item.create','response.create'])
        self.assertEqual(received[1]['item']['content'][0]['text'],'こんにちは')
        self.assertEqual(received[2]['response']['output_modalities'],['audio'])
        self.assertTrue(any(e['type']=='local.text_accepted' for e in events))
