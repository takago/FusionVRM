"""Split generation: real request payloads, mock model, no renderer or Qt."""
import json
import threading
import time
from collections import Counter
from unittest.mock import patch

import pytest
from asyncjob.protocol import Cancelled
from fusionvrm.studio.director import DirectorError, DirectorProgress, request_director
from fusionvrm.studio.director_plan import PARTS, assemble, validate_part, validate_plan
from fusionvrm.studio.scene import validate_scene

CFG={'base_url':'http://localhost/v1','model':'test','api_key':'secret'}
SVG='<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="40"/></svg>'


def data(value, finish='stop'):
    content=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
    return json.dumps({'choices':[{'message':{'content':content},'finish_reason':finish}]}).encode()


def plan(parts, beats=(), scene=None, **extra):
    return {'reply':'演出案','scene':{} if scene is None else scene,'parts':parts,'beats':[{'at':at,'goal':f'event {at}'} for at in beats],**extra}


def simulated(values, *, on_call=None):
    counts=Counter();contexts=[];lock=threading.Lock()
    def backend(req, **kwargs):
        ctx=json.loads(json.loads(req.data)['messages'][-1]['content'])
        name=ctx.get('brief','plan')
        with lock:
            counts[name]+=1;index=counts[name]-1;contexts.append((name,ctx))
        if on_call:on_call(name,kwargs)
        if kwargs['update']:kwargs['update']('reason '+name,'some output')
        value=values[name][index]
        if isinstance(value,Exception):raise value
        return data(value)
    return backend,counts,contexts


def test_multi_part_retry_and_atomic_merge():
    previous=validate_scene({'duration':60,'base':{'background':{'top':'#112233'}},'timeline':[{'at':30,'set':{'camera':{'yaw':20},'lighting':{'key_intensity':1.5}}}]})
    p=plan({'lighting':'light','particles':'fx','motion':'act'},[30,50])
    progress=DirectorProgress()
    backend,counts,contexts=simulated({'plan':[p],'light':[{'base':{'lighting':{'key_intensity':8}}},{'base':{'lighting':{'key_intensity':2}},'timeline':[{'at':30,'set':{'lighting':{'key_intensity':3}}}]}], 'fx':[{'base':{'particles':[{'id':'star','svg':SVG}]},'timeline':[{'at':30,'set':{'particles':[{'id':'star','count':10}]}}]}], 'act':[{'base':{'motion':{'mode':'autonomous','prompt':'walk'}},'timeline':[{'at':50,'set':{'motion':{'prompt':'dance'}}}]}]})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        out=request_director(CFG,'stage',previous,preview=progress)
    assert counts=={'plan':1,'light':2,'fx':1,'act':1}
    assert any(n=='light' and 'validation_feedback' in c for n,c in contexts)
    s=out['scene'];assert s['base']['background']['top']=='#112233'
    assert s['timeline'][0]['at']==30 and set(s['timeline'][0]['set'])=={'camera','lighting','particles'}
    assert s['timeline'][0]['set']['camera']['yaw']==20
    assert s['timeline'][0]['set']['particles'][0]['svg']==s['base']['particles'][0]['svg']
    assert s['timeline'][1]['at']==50 and s['timeline'][1]['set']['motion']['mode']=='autonomous'
    assert validate_scene(s)==s
    assert all(state=='done' for _,state,_,_ in progress.progress_snapshot())
    assert next(row for row in progress.progress_snapshot() if row[0]=='照明')[2]==2
    assert previous['base']['motion']['mode']=='keep'


def test_simple_change_preserves_other_tracks_and_old_timeline():
    old=validate_scene({'duration':60,'timeline':[{'at':20,'set':{'floor':{'glow':.4},'background':{'top':'#333333'}}}]})
    backend,counts,_=simulated({'plan':[plan({'background':'bg'})],'bg':[{'base':{'background':{'bottom':'#abcdef'}}}]})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        s=request_director(CFG,'background only',old)['scene']
    assert counts=={'plan':1,'bg':1} and s['timeline']==old['timeline']
    assert s['base']['floor']==old['base']['floor']


def test_clear_only_selected_timeline():
    old=validate_scene({'timeline':[{'at':20,'set':{'floor':{'glow':.4},'background':{'top':'#333333'}}}]})
    s=assemble(plan({'background':'bg'}),old,{'background':{'timeline':[]}})
    assert s['timeline']==[{'at':20.0,'set':{'floor':{'glow':.4}}}]


def test_explicit_reset_discards_old_tracks_but_does_not_invent_music():
    old=validate_scene({'music':'song','timeline':[{'at':20,'set':{'floor':{'glow':.4}}}]})
    s=assemble(plan({'motion':'act'},reset=True),old,{'motion':{'base':{'motion':{'prompt':'dance'}}}})
    assert s['timeline']==[] and 'music' not in s and s['clock']=='elapsed'


def test_transport_only_and_music_selection():
    music={'library':[{'id':'song','title':'Song'}]}
    p={'reply':'停止','scene':None,'parts':{},'beats':[],'music_action':'stop'}
    backend,counts,_=simulated({'plan':[p]})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        assert request_director(CFG,'stop',None,music=music)=={'reply':'停止','scene':None,'music_action':'stop'}
    assert counts=={'plan':1}
    assert validate_plan(plan({},scene={'music':'song'}),None,music)['scene']['music']=='song'
    with pytest.raises(ValueError):validate_plan(plan({},scene={'music':'fake'}),None,music)


@pytest.mark.parametrize('part,value',[('camera',{'base':{'motion':{'prompt':'walk'}}}),('lighting',{'timeline':[{'at':17,'set':{'lighting':{'key_intensity':2}}}]}),('particles',{'base':{'particles':[{'id':'x','svg':'<svg><script/></svg>'}]}}),('cues',{'cues':[{'at':100,'speech':'hi'}]})])
def test_reject_cross_track_invalid_time_and_active_svg(part,value):
    with pytest.raises(ValueError):validate_part(value,part,{},60,[{'at':30,'goal':'event'}])


def test_permanent_part_failure_no_scene_returned():
    progress=DirectorProgress()
    backend,counts,_=simulated({'plan':[plan({'particles':'fx'})],'fx':['invalid JSON',{'base':{'particles':[{'id':'bad'}]}}]})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        with pytest.raises(DirectorError,match='パーティクル'):
            request_director(CFG,'stage',None,preview=progress)
    assert counts=={'plan':1,'fx':2}
    assert any(label=='パーティクル' and state=='failed' for label,state,_,_ in progress.progress_snapshot())


def test_retry_length_only_in_failed_part():
    p=plan({'camera':'cam','motion':'act'})
    counts=Counter();lock=threading.Lock()
    def backend(req,**kw):
        name=json.loads(json.loads(req.data)['messages'][-1]['content']).get('brief','plan')
        with lock:counts[name]+=1;n=counts[name]
        if name=='plan':return data(p)
        if name=='cam' and n==1:return data('{','length')
        return data({'base':{'camera':{'enabled':True}}} if name=='cam' else {'base':{'motion':{'prompt':'dance'}}})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        assert request_director(CFG,'stage',None)['scene']['base']['camera']['enabled']
    assert counts=={'plan':1,'cam':2,'act':1}


def test_parallelism_is_bounded_and_real():
    names=list(PARTS);p=plan({n:n for n in names})
    lock=threading.Lock();active=0;peak=0
    barrier=threading.Barrier(3)
    def backend(req,**kw):
        nonlocal active,peak
        name=json.loads(json.loads(req.data)['messages'][-1]['content']).get('brief','plan')
        if name=='plan':return data(p)
        with lock:active+=1;peak=max(peak,active)
        try:
            if name in names[:3]:barrier.wait(timeout=3)
            time.sleep(.01)
            return data({'cues':[]} if name=='cues' else {'base':{}})
        finally:
            with lock:active-=1
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        assert request_director(CFG,'stage',None)['scene']
    assert peak==3


def test_cancel_parallel_workers():
    cancelled=threading.Event();progress=DirectorProgress()
    def check():
        if cancelled.is_set():raise Cancelled()
    def backend(req,**kw):
        name=json.loads(json.loads(req.data)['messages'][-1]['content']).get('brief','plan')
        if name=='plan':return data(plan({'camera':'cam','lighting':'light'}))
        cancelled.set();kw['check']()
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        with pytest.raises(Cancelled):request_director(CFG,'stage',None,check=check,preview=progress)
    assert all(state in ('done','cancelled') for _,state,_,_ in progress.progress_snapshot())


def test_global_limit_keeps_old_scene():
    old=validate_scene({'duration':100,'timeline':[{'at':i,'set':{'camera':{'yaw':i}}} for i in range(1,49)]})
    with pytest.raises(ValueError):assemble(plan({'floor':'floor'},[60]),old,{'floor':{'timeline':[{'at':60,'set':{'floor':{'glow':1}}}]}})
    assert len(old['timeline'])==48


def test_planner_retry_for_invalid_schema():
    backend,counts,_=simulated({'plan':[{'reply':'bad','scene':{'base':{}}},plan({})]})
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        assert request_director(CFG,'stage',None)['scene']
    assert counts=={'plan':2}


def test_ui_progress_snapshot_labels_and_counts():
    p=DirectorProgress();p.begin(['plan']);p.stage('plan','generating',1);p.update_for('plan')('thought','123');p.stage('plan','done',1);p.extend(['camera','merge']);p.stage('camera','retrying',2);p.update_for('camera')('camera thought','12')
    assert p.progress_snapshot()==[('全体企画','done',1,3),('カメラ','retrying',2,2),('統合・検証','waiting',0,0)]
    assert p.snapshot()[1:]==(len('thoughtcamera thought'),5)


def test_progress_widget_uses_real_stage_counts_and_hides_when_idle():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from test_redundancy458 import extracted
    cls=extracted('ui/text_input.py','TextInput',{'refresh_director_progress'})
    widget=cls();widget.director_progress=Mock();widget.director_progress_detail=Mock()
    preview=DirectorProgress();preview.begin(['plan']);preview.stage('plan','generating',1)
    a=SimpleNamespace(pending='job',preview=preview)
    widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：○  全体企画中（工程数未確定）'
    preview.stage('plan','done',1)
    widget.refresh_director_progress(a)
    assert '工程数を確認中' in widget.director_progress.setText.call_args.args[0]
    preview.extend(['lighting','merge']);preview.stage('lighting','retrying',2)
    widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：●○○  1/3 完了'
    assert '照明：再生成中（2回目）' in widget.director_progress_detail.setText.call_args.args[0]
    assert '照明：再生成中（2回目）' in widget.director_progress.setToolTip.call_args.args[0]
    preview.stage('lighting','failed',2);preview.stage('merge','cancelled')
    widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：●××  1/3 完了'
    a.pending=None;widget.refresh_director_progress(a)
    widget.director_progress.setVisible.assert_called_with(False)


def test_progress_widget_proposals_and_out_of_order_completion():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from test_redundancy458 import extracted
    cls=extracted('ui/text_input.py','TextInput',{'refresh_director_progress'})
    widget=cls();widget.director_progress=Mock();widget.director_progress_detail=Mock()
    preview=DirectorProgress();a=SimpleNamespace(pending='job',preview=preview)
    widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：○  準備中…'
    preview.begin(['proposal']);preview.stage('proposal','generating',1)
    widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：○  0/1 完了'
    preview.stage('proposal','done',1);widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：●  1/1 完了'
    preview.begin(['plan','lighting','camera','merge']);preview.stage('plan','done',1);preview.stage('camera','done',1)
    widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：●●○○  2/4 完了'
    preview.stage('lighting','done',1);preview.stage('merge','done');widget.refresh_director_progress(a)
    assert widget.director_progress.setText.call_args.args[0]=='準備状況：●●●●  4/4 完了'


def test_progress_summary_is_above_chat_history():
    from pathlib import Path
    source=(Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/text_input.py').read_text()
    assert source.index('layout.addWidget(self.director_progress)')<source.index('layout.addWidget(self.scroll,1)')


def test_split_director_accepts_more_than_12_distinct_speeches():
    cues=[{'at':i*4,'speech':f'セリフ{i}','expression':{'name':'happy'}} for i in range(14)]
    backend,counts,_=simulated({'plan':[plan({'cues':'dialogue','motion':'act'},scene={'duration':90})], 'dialogue':[{'cues':cues}]*2, 'act':[{'base':{'motion':{'mode':'autonomous','prompt':'walk'}}}]})
    progress=DirectorProgress()
    with patch('fusionvrm.studio.director.stream_backend',side_effect=backend):
        scene=request_director(CFG,'演技',None,preview=progress)['scene']
    assert counts=={'plan':1,'dialogue':1,'act':1}
    assert [c['speech'] for c in scene['cues']]==[c['speech'] for c in cues]
    assert scene['base']['motion']['mode']=='autonomous'
    assert all(state=='done' for _,state,_,_ in progress.progress_snapshot())
