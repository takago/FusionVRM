"""Exercise the actual report handler without a Qt runtime."""
import ast
import json
import threading
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


def handler(name='report'):
    p=Path(__file__).resolve().parents[1]/'src/fusionvrm/character/character_controller.py'
    tree=ast.parse(p.read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Controller')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==name)
    method.decorator_list=[]
    import time, uuid
    ns={'json':json,'Future':Future,'time':time,'uuid':uuid};exec(compile(ast.Module(body=[method],type_ignores=[]),str(p),'exec'),ns)
    return ns[name]


def test_stale_completion_and_result_do_not_clear_new_playback():
    f=Future();g=Future()
    c=SimpleNamespace(lock=threading.RLock(),state={'motion':'old','motion_id':'a','motion_loading':'b'},pending={'a':(f,'motion',{'name':'old'}),'b':(g,'motion',{'name':'new','user_motion_token':7,'motion_prompt':'Raise right hand'})},pending_deadlines={},autonomous=SimpleNamespace(log=Mock(),user_motion=Mock()),view_window=None)
    report=handler()
    def emit(event,**kw):report(c,json.dumps(dict(event=event,**kw)))
    emit('motion_started',motion_id='b')
    emit('motion_done',motion_id='a',reason='replaced')
    emit('result',id='a',ok=True)
    assert c._playing_prompt=='Raise right hand' and 'motion_prompt' not in c.state
    assert c.state['motion']=='new' and c.state['motion_loading']=='b'
    emit('motion_done',motion_id='b')
    emit('result',id='b',ok=True)
    assert c._playing_prompt is None
    assert c.state['motion'] is None and c.state['motion_loading'] is None
    c.autonomous.user_motion.motion_done.assert_called_once_with('new',7)
    assert g.result()['ok']


def test_voice_metadata_is_private_and_bound_to_playback():
    c=SimpleNamespace(lock=threading.RLock(), state={}, pending={}, pending_deadlines={},
                      dispatch=Mock(), invalidate_idle_return=Mock(), autonomous=None, view_window=None)
    handler('submit')(c,'motion',name='stream/test',autonomous=True,motion_prompt='Wave')
    command=c.dispatch.emit.call_args.args[0]
    assert 'motion_prompt' not in command
    ident=command['id']
    prompt=handler('playing_prompt')
    report=handler()
    assert prompt(c,ident) is None
    report(c,json.dumps(dict(event='motion_started',motion_id=ident)))
    assert prompt(c,ident)=='Wave' and prompt(c,'old') is None
    assert 'Wave' not in json.dumps(c.state)
    report(c,json.dumps(dict(event='loaded')))
    assert prompt(c,ident) is None and c._playing_prompt is None
