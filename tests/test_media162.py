import pytest
from PIL import Image
from test_media160 import cfg,png,wait
from fusionvrm.media.tasks import TaskManager
from fusionvrm.media.tools import MediaTools
from fusionvrm.media.client import settings,MediaError
from fusionvrm.media.guides import guide


def test_board_current_overrides_stale_reference_and_preserves_explicit(tmp_path):
    seen=[]
    async def generator(cfg,kind,prompt,refs,work,update):
        seen.append(Image.open(refs[0]).getpixel((0,0)))
        p=work/'response.png';p.write_bytes(png('green'));return p
    m=TaskManager(tmp_path/'data',cfg(),generator=generator)
    try:
        a=tmp_path/'a.png';b=tmp_path/'b.png';a.write_bytes(png('red'));b.write_bytes(png('blue'))
        x=m.import_files([a])[0]['id'];y=m.import_files([b])[0]['id']
        assert wait(m,x)['state']=='completed';assert wait(m,y)['state']=='completed'
        m.set_board(y);m.set_board(x)
        t=MediaTools(m,lambda _:None)
        r=t.execute('edit_image',{'prompt':'edit A','reference_images':[y],'context':'prior discussion'})
        assert r['ok'];row=wait(m,r['task_id']);assert row['reference_ids']==[x] and row['context']=='prior discussion'
        r=t.execute('edit_image',{'prompt':'edit B','reference_images':[y],'reference_selection':'explicit'})
        assert r['ok'];assert wait(m,r['task_id'])['state']=='completed'
        assert seen==[(255,0,0),(0,0,255)]
        m.set_board(None)
        assert not t.execute('edit_image',{'prompt':'edit','reference_images':[y]})['ok']
    finally:m.close()


def test_guides_per_mode_and_validation(tmp_path):
    c=cfg(prompt_presets={'custom':'Write in Japanese.'},image_guide='custom',i2v_guide='動作・カメラワーク重視')
    assert guide(c,'image')==('custom','Write in Japanese.')
    assert guide(c,'video',False)==('','')
    assert guide(c,'video',True)[0]=='動作・カメラワーク重視'
    with pytest.raises(MediaError):settings(dict(c,image_guide='missing'))
    m=TaskManager(tmp_path/'data',c)
    try:
        defs={x['name']:x for x in MediaTools(m,lambda _:None).definitions()}
        assert 'Write in Japanese.' in defs['generate_image']['description']
        assert 'preceding conversation' in defs['generate_image']['description']
        assert 'Write in Japanese.' not in defs['edit_image']['description']
        assert 'context' in defs['generate_video']['parameters']['properties']
    finally:m.close()


def test_board_proxy_ignores_previous_display_ack():
    import ast,json
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock
    source=Path(__file__).resolve().parents[1]/'src/fusionvrm/board/browser_proxy.py'
    cls=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='BrowserProxy')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='read')
    namespace={'json':json};exec(compile(ast.Module(body=[method],type_ignores=[]),str(source),'exec'),namespace)
    events=[{'display_ack':1,'source_kind':'media','media_id':'B','desired_visible':True,'status':'読込完了'},
            {'source_kind':'media','media_id':'B','desired_visible':True,'status':'読込完了'},
            {'display_ack':2,'source_kind':'media','media_id':'A','desired_visible':True,'status':'読込完了'}]
    p=SimpleNamespace(buffer=b'',process=Mock(),pending_display=2,display_seq=2,callbacks={},owner=Mock(),source_kind='media',media_id='A',desired_visible=True,status='メディア表示要求')
    p.process.readAllStandardOutput.return_value=('\n'.join(json.dumps(e) for e in events)+'\n').encode()
    namespace['read'](p)
    assert p.pending_display is None and p.media_id=='A'
    p.owner.media.set_board.assert_called_once_with('A')
    p.process.readAllStandardOutput.return_value=b'{"source_kind":"media","media_id":"A","desired_visible":false,"status":"loaded"}\n'
    namespace['read'](p)
    p.owner.media.set_board.assert_called_with(None)


def test_current_board_is_separate_from_limited_media_listing():
    from types import SimpleNamespace
    from threading import RLock
    items=[dict(id=str(i),current_board=i==0) for i in range(110)]
    manager=SimpleNamespace(cfg={'enabled':True},cv=RLock(),list_media=lambda:items)
    result=MediaTools(manager,lambda _:None).execute('list_media',{})
    assert result['current_board']['id']=='0'
    assert len(result['media'])==100 and all(x['id']!='0' for x in result['media'])


def test_prepared_board_selection_rejects_changed_reference(tmp_path):
    m=TaskManager(tmp_path/'data',cfg())
    try:
        a=tmp_path/'a.png';a.write_bytes(png('red'));i=m.import_files([a])[0]['id']
        assert wait(m,i)['state']=='completed';m.set_board(i)
        t=MediaTools(m,lambda _:None)
        r=t.execute('edit_image',{'prompt':'edit old board','expected_board_id':'old-id'})
        assert not r['ok'] and '変わりました' in r['message'] and m.count()==0
    finally:m.close()
