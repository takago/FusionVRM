"""Regression tests for fixed slots and request isolation, without a running GUI."""
import ast
import asyncio
import json
from pathlib import Path
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fusionvrm.board.ids import BOARD_IDS,board_id
from fusionvrm.mcp.realtime_tools import LocalTools
from fusionvrm.realtime.protocol import session_update, DEFAULTS
from test_board_layers2912 import method

@pytest.mark.parametrize('value',[0,6,-1,True,'2',2.0,None])
def test_bad_ids(value):
    with pytest.raises(ValueError):board_id(value)

def fake_board(n):
    b=SimpleNamespace(board_number=n,revision=0,status='未表示',active=False,desired_visible=False,source_kind='empty',media_type=None,media_id=None,opacity_slider=Mock(),view=Mock())
    b.opacity_slider.value.return_value=100
    def html(source, *, music=False):
        b.is_music=music
        b.revision+=1;b.status='読込中';b.source_kind='html';b.active=True;b.desired_visible=True;b.content=source
    def hide(**kw):b.active=b.desired_visible=False
    def show(**kw):b.active=b.desired_visible=True
    b.html=Mock(side_effect=html);b.hide_board=Mock(side_effect=hide);b.show_board=Mock(side_effect=show);b.media=Mock()
    return b

def test_targeted_pages_finish_independently():
    a,b,c=map(fake_board,(1,2,5));send=Mock();timer=Mock()
    g=SimpleNamespace(board=a,layers={2:b,5:c},layer_requests={},restore_layers=[])
    def bind(name):return lambda *args:method('board/browser_process.py',name,send=send,QTimer=timer)(g,*args)
    g.cancel_layer_request=bind('cancel_layer_request')
    run=bind('targeted');loaded=bind('layer_loaded')
    run({'op':'html','html':'two','request':20},2);run({'op':'html','html':'five','request':50},5)
    assert b.content=='two' and c.content=='five' and a.source_kind=='empty' and not b.is_music and not c.is_music
    assert g.layer_requests=={2:(20,1),5:(50,1)}
    run({'op':'html','html':'busy','request':21},2)
    assert send.call_args.kwargs['report']['retryable'] and b.content=='two'
    c.revision+=1;bind('layer_started')(c);c.status='読込完了';loaded(c,True)
    assert send.call_args.kwargs['request']==50 and send.call_args.kwargs['report']['ok'] and g.layer_requests=={2:(20,1)}
    b.status='読込完了';loaded(b,True)
    assert send.call_args.kwargs['request']==20 and not g.layer_requests
    run({'op':'board_set_opacity','opacity':45,'request':22},2);b.opacity_slider.setValue.assert_called_once_with(45);c.opacity_slider.setValue.assert_not_called()
    run({'op':'board_set_opacity','opacity':0,'request':25},2);b.opacity_slider.setValue.assert_called_with(0)
    run({'op':'hide','request':23},2);assert not b.active and c.active
    run({'op':'show','request':24},2);assert b.active and b.content=='two'

def test_uncreated_slot_does_not_open_on_hide_or_inspection():
    send=Mock();g=SimpleNamespace(board=None,layers={},ensure_layer=Mock(),restore_layers=[])
    state=method('board/browser_process.py','slot_state')(g,4)
    assert state['board_id']==4 and not state['exists']
    method('board/browser_process.py','targeted',send=send)(g,{'op':'hide','request':4},4)
    g.ensure_layer.assert_not_called();assert send.call_args.kwargs['report']==dict(ok=True,board_id=4,visible=False)

def test_late_media_completion_only_matches_original_slot():
    p=SimpleNamespace(layer_remote={2:dict(token='a',job='job-a'),5:dict(token='b',job='job-b')},owner=SimpleNamespace(media=Mock()),send=Mock())
    p.owner.media.resolve.return_value=('media-b',dict(path='/tmp/test.png',kind='image',name='test'))
    f=method('board/browser_proxy.py','layer_remote_completed')
    row=dict(id='job-b',state='completed',media_id='media-b')
    assert not f(p,row,'a');p.send.assert_not_called()
    assert f(p,row,'b');assert list(p.layer_remote)==[2]
    p.send.assert_called_once_with('media',board_id=5,path='/tmp/test.png',kind='image',media_id='media-b',name='test')
    assert not f(p,row,'b')

def test_remote_cancel_is_per_slot():
    a,b=Future(),Future();cb=Mock();cancel=Mock();other=Mock()
    p=SimpleNamespace(layer_remote={2:dict(cancel=cancel,future=a,job='j',callback=cb),5:dict(cancel=other,future=b)},owner=SimpleNamespace(media=Mock()))
    method('board/browser_proxy.py','cancel_layer_remote')(p,2)
    assert a.cancelled() and not b.cancelled() and list(p.layer_remote)==[5]
    p.owner.media.cancel.assert_called_once_with('j');other.set.assert_not_called();assert cb.call_args.args[0]['board_id']==2

def test_tool_definitions_and_dispatch_bounds():
    # Compile the actual MCP registration functions against a fake registry.
    from pydantic import Field,TypeAdapter
    from typing import Annotated
    path=Path(__file__).resolve().parents[1]/'src/fusionvrm/mcp/control_server.py'
    tree=ast.parse(path.read_text());create=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='create_mcp')
    nodes=[n for n in create.body if isinstance(n,ast.AsyncFunctionDef) and n.name.startswith('board_')]
    registered={}
    class Registry:
        def tool(self):
            def register(f):registered[f.__name__]=f;return f
            return register
    class Controller:
        async def call(self,op,**kw):return dict(ok=True,op=op,**kw)
    ns=dict(m=Registry(),c=Controller(),BoardID=Annotated[int,Field(strict=True,ge=1,le=5)],BoardOpacity=Annotated[int,Field(strict=True,ge=0,le=100)],bounded=lambda v,lo,hi:v)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),ns)
    async def check():
        import inspect
        class ToolRegistry:
            async def list_tools(self):
                entries=[]
                for name,f in registered.items():
                    props={k:TypeAdapter(p.annotation).json_schema() for k,p in inspect.signature(f).parameters.items()}
                    required=[k for k,p in inspect.signature(f).parameters.items() if p.default is p.empty]
                    entries.append(SimpleNamespace(name=name,description=f.__doc__,inputSchema=dict(type='object',properties=props,required=required)))
                return entries
            async def call_tool(self,name,args):return await registered[name](**args)
        tools=LocalTools(ToolRegistry());defs=await tools.definitions();assert len(defs)==10
        for n in BOARD_IDS:
            result=json.loads(await tools.execute(dict(name='board_show_html',arguments=json.dumps(dict(board_id=n,html='<p>test</p>')))))
            assert result['ok'] and result['board_id']==n
        for n in (0,6,'2',True):
            result=json.loads(await tools.execute(dict(name='board_show_html',arguments=json.dumps(dict(board_id=n,html='<p>test</p>')))))
            assert not result['ok']
        assert (await registered['board_hide']())['board_id']==1
        assert (await registered['board_set_opacity'](4,60))['opacity']==60
        result=json.loads(await tools.execute(dict(name='board_set_opacity',arguments=json.dumps(dict(board_id=4,opacity=0)))))
        assert result['ok'] and result['opacity']==0
        assert 'board_id' in session_update(DEFAULTS,defs)['session']['instructions']
    asyncio.run(check())


def test_targeted_music_page_and_control_events():
    a,b,c=map(fake_board,(1,3,5));send=Mock()
    g=SimpleNamespace(board=a,layers={3:b,5:c},layer_requests={},restore_layers=[],cancel_layer_request=Mock())
    g.boards=lambda:[a,b,c]
    def controls(ident,seq): b.music_id=ident;b.music_seq=seq
    b.show_music_controls=Mock(side_effect=controls)
    method('board/browser_process.py','targeted',send=send)(g,{'op':'html','html':'lyrics','music_id':'track','display_seq':42},3)
    b.show_music_controls.assert_called_once_with('track',42)
    assert b.is_music
    assert a.source_kind==c.source_kind=='empty'
    f=method('board/browser_process.py','music_action',send=send)
    f(g,b,'track',41,'pause');send.assert_not_called()
    f(g,b,'track',42,'pause');send.assert_called_once_with(music_action='pause',music_id='track',music_seq=42,board_id=3)
    b.desired_visible=False;f(g,b,'track',42,'pause');assert send.call_count==1


def test_music_state_targets_correct_slot():
    p=SimpleNamespace(process=Mock(),layer_music={3:('track',42),5:('other',43)},send=Mock())
    QProcess=SimpleNamespace(ProcessState=SimpleNamespace(NotRunning=0));p.process.state.return_value=1
    f=method('board/browser_proxy.py','music_state',QProcess=QProcess)
    f(p,'track','paused',board_id=5);p.send.assert_not_called()
    f(p,'track','paused',board_id=3)
    p.send.assert_called_once_with('music_state',music_id='track',music_seq=42,state='paused',board_id=3)
