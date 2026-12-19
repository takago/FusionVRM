"""Regression checks for the optimized paths without requiring native Qt."""
import ast
import copy
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import time

import numpy as np
import pytest
from asyncjob.manager import AsyncJobManager, ACTIVE
from fusionvrm.audio.direct_voice import vad_frame
from fusionvrm.audio.input_test import LocalVad
from fusionvrm.audio.realtime_audio import pcm
from fusionvrm.job_bridge import TaskManager, MAX_HISTORY_ROWS
from fusionvrm.realtime.conversation_log import ConversationLog
from fusionvrm.studio.scene import validate_scene, PRESETS

ROOT=Path(__file__).resolve().parents[1]/'src/fusionvrm'


def extracted(path, name, methods, **namespace):
    """Execute the actual method bodies with a minimal superclass if Qt is absent."""
    tree=ast.parse((ROOT/path).read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
    cls.body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in methods]
    cls.bases=[ast.Name(id='Base',ctx=ast.Load())];cls.decorator_list=[]
    class Base:
        def showEvent(self,e):pass
        def hideEvent(self,e):pass
    namespace['Base']=Base
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),str(path),'exec'),namespace)
    return namespace[name]


def test_active_kind_matches_snapshot_without_copy():
    m=AsyncJobManager()
    class NoCopy:
        def __deepcopy__(self,memo):raise AssertionError('must not copy payload')
    for i,state in enumerate(('completed','failed','cancelled',*sorted(ACTIVE))):
        m._jobs[str(i)]={'public':{'kind':'motion','state':state,'result':NoCopy()}}
        assert m.has_active('motion')==(state in ACTIVE)
        assert not m.has_active('music')
        m._jobs.clear()


def test_bounded_history_preserves_order_and_copies_only_visible_rows():
    m=AsyncJobManager()
    class NoCopy:
        def __deepcopy__(self,memo):raise AssertionError('outside requested limit')
    m._jobs['old']={'public':{'id':'old','data':NoCopy()}}
    for i in range(MAX_HISTORY_ROWS):m._jobs[str(i)]={'public':{'id':str(i),'data':[]}}
    bridge=SimpleNamespace(engine=m,old_rows=[{'id':'previous'}])
    rows=TaskManager.history_rows(bridge)
    assert [r['id'] for r in rows]==[str(i) for i in reversed(range(MAX_HISTORY_ROWS))]
    rows[0]['data'].append(1);assert m._jobs[rows[0]['id']]['public']['data']==[]
    m._jobs.clear();m._jobs['new']={'public':{'id':'new'}}
    assert TaskManager.history_rows(bridge)==[{'id':'new'},{'id':'previous'}]
    assert m.snapshot()==[{'id':'new'}]


def test_vad_shared_conversion_is_byte_exact():
    rng=np.random.default_rng(456);frames=rng.integers(-32768,32768,(100,768),dtype=np.int16)
    model=Mock(return_value=0.);vad=LocalVad(model=model)
    for frame in frames:
        raw=frame.astype('<i2').tobytes();x=frame.astype(np.float32)
        p=np.arange(512)*1.5;i=p.astype(int);f=p-i
        expected=pcm(x[i]*(1-f)+x[i+1]*f)
        assert vad_frame(raw)==expected
        vad.feed(raw);assert model.call_args.args[0]==expected
    with pytest.raises(ValueError):vad_frame(b'')


@pytest.mark.parametrize('path,name,refresh', [('ui/motion_test.py','MotionTest','poll'),('ui/media_dialog.py','MediaTasks','refresh')])
def test_dialog_timer_only_visible(path,name,refresh):
    cls=extracted(path,name,{'showEvent','hideEvent'})
    obj=cls();obj.timer=Mock();setattr(obj,refresh,Mock())
    obj.showEvent(None);obj.timer.start.assert_called_once();getattr(obj,refresh).assert_called_once()
    obj.hideEvent(None);obj.timer.stop.assert_called_once()
    obj.showEvent(None);assert obj.timer.start.call_count==2


def test_motion_poll_reads_state_after_future_completion_once():
    cls=extracted('ui/motion_test.py','MotionTest',{'poll'})
    obj=cls();obj.repeat_token=None;obj.current='walk';obj.status=Mock();obj.update_expressions=Mock()
    obj.waiting=False;obj.future=Future();obj.future.set_result({'ok':True})
    obj.ctl=SimpleNamespace(snapshot=Mock(return_value={'motion':'walk','expressions':[]}))
    obj.poll();assert obj.waiting;obj.ctl.snapshot.assert_called_once()
    obj.ctl.snapshot.return_value['motion']=None;obj.poll();assert not obj.waiting
    obj.status.setText.assert_called_with('再生終了')


def test_media_refresh_ignores_inactive_tab():
    cls=extracted('ui/media_dialog.py','MediaTasks',{'refresh'},time=time)
    obj=cls();obj.tabs=Mock();obj.jobs=object();obj.assets=object();obj.fill=Mock()
    obj.owner=SimpleNamespace(media=Mock());obj.owner.media.history_rows.return_value=[];obj.owner.media.list_media.return_value=[]
    obj.tabs.currentIndex.return_value=0;obj.refresh();obj.owner.media.list_media.assert_not_called();obj.fill.assert_called_with(obj.jobs,[])
    obj.tabs.currentIndex.return_value=1;obj.refresh();obj.owner.media.history_rows.assert_called_once();obj.fill.assert_called_with(obj.assets,[])


def test_director_validation_boundary_and_timer():
    validator=Mock(side_effect=validate_scene)
    cls=extracted('ui/ai_director.py','AIDirector',{'_set','apply','undo','redo','stop'},copy=copy,time=time,validate_scene=validator,CueCursor=Mock())
    obj=cls();obj.window=SimpleNamespace(desktop_stage=True,walk_mode=True);obj.timer=Mock();obj.changed=Mock()
    for method in ('close_cue_audio','setup_cue_audio','restore_motion','sync_renderer','stop_pending'):setattr(obj,method,Mock())
    obj.current=None;obj.undo_stack=[];obj.redo_stack=[]
    obj.apply(next(iter(PRESETS.values())));validator.assert_called_once();obj.timer.start.assert_called_once()
    original=copy.deepcopy(obj.current);history=copy.deepcopy(obj.undo_stack)
    with pytest.raises(ValueError):obj.apply({'unknown':True})
    assert obj.current==original and obj.undo_stack==history
    obj.undo();assert obj.current is None;obj.timer.stop.assert_called_once()
    obj.redo();assert obj.current==original;assert validator.call_count==2
    obj.stop();assert obj.current is None;assert obj.timer.stop.call_count==2


def test_unchanged_chat_revision_does_not_iterate_log():
    cls=extracted('ui/text_input.py','TextInput',{'sync_messages'})
    class NoIteration:
        def __iter__(self):raise AssertionError('unchanged log must not be traversed')
    obj=cls();log=ConversationLog();log.entries=NoIteration();obj.last_key='chat';obj.last_revision=(log,log.revision)
    obj.sync_messages(log,'AI','chat')


def test_save_view_cancels_delayed_save_only_on_success():
    write=Mock()
    cls=extracted('ui/main.py','Window',{'save_view'},write_config=write,CONFIG='test',active=lambda cfg:None)
    obj=cls();obj.desktop_stage=False;obj.safe_view=False;obj.view_cfg={'stage_x':1,'stage_y':2};obj.config={};obj.save_timer=Mock()
    obj.x=lambda:1;obj.y=lambda:2;obj.width=lambda:300;obj.height=lambda:400
    assert obj.save_view() is True
    assert obj.config['view']=={'x':1,'y':2,'width':300,'height':400}
    obj.save_timer.stop.assert_called_once();write.assert_called_once_with('test',obj.config)
    write.side_effect=OSError('disk unavailable');assert obj.save_view() is False
    obj.save_timer.stop.assert_called_once()


def test_table_update_skips_unchanged_cells_and_preserves_selection():
    class Item:
        def __init__(self):self.value='';self.writes=0;self.selected=False
        def text(self):return self.value
        def setText(self,value):self.value=value;self.writes+=1
        def isSelected(self):return self.selected
    class Table:
        def __init__(self):self.data={};self.row=-1;self.selections=0
        def currentRow(self):return self.row
        def columnCount(self):return 2
        def item(self,r,c):return self.data.get((r,c))
        def setItem(self,r,c,v):self.data[r,c]=v
        def setRowCount(self,n):self.data={k:v for k,v in self.data.items() if k[0]<n}
        def selectRow(self,r):
            self.row=r;self.selections+=1
            for k,v in self.data.items():v.selected=k[0]==r
        def clearSelection(self):
            for v in self.data.values():v.selected=False
    cls=extracted('ui/media_dialog.py','MediaTasks',{'fill','selected'},QTableWidgetItem=Item)
    obj=cls();table=Table();obj.fill(table,[('old','a'),('second','b')]);table.selectRow(0)
    assert sum(v.writes for v in table.data.values())==4
    obj.fill(table,[('old','a'),('second','b')]);assert sum(v.writes for v in table.data.values())==4;assert table.selections==1
    obj.fill(table,[('new','a'),('second','b')]);assert sum(v.writes for v in table.data.values())==5
    obj.fill(table,[('second','b'),('new','a')]);assert obj.selected(table)=='a';assert table.row==1
