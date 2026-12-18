import json
from pathlib import Path
from unittest.mock import Mock
import httpx
import pytest
from fusionvrm.job_bridge import TaskManager
from fusionvrm.media.tools import MediaTools
from fusionvrm.media import client
from fusionvrm.realtime.protocol import DEFAULTS, session_update
from test_async_jobs230 import wait
from test_job_refactor241 import window


@pytest.mark.parametrize('ext,payload', [('mp3', b'ID3\x04\x00\x00\x00\x00\x00\x00mock'), ('flac', b'fLaCmock'), ('wav', b'RIFF\x04\x00\x00\x00WAVEmock')])
def test_download_and_restore(tmp_path, monkeypatch, ext, payload):
    calls=[]
    async def handler(req):
        calls.append(req)
        assert req.url.query == b'expires=123&signature=secret'
        assert 'authorization' not in req.headers
        return httpx.Response(200, content=payload)
    monkeypatch.setattr(client,'client_for',lambda url,timeout:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    cfg={'music_external_enabled':True,'music_enabled':False,'music_api_key':'never-send','music_timeout':30}
    m=TaskManager(tmp_path,cfg);control=Mock();tools=MediaTools(m,Mock(),control)
    try:
        definitions=tools.definitions();names={d['name'] for d in definitions}
        assert 'generate_music' not in names and {'play_music','stop_music','pause_music','resume_music'} <= names
        assert not tools.execute('generate_music',{})['ok']
        prompt=session_update(DEFAULTS,definitions)['session']['instructions']
        assert 'HTML audio' in prompt and '外部MCP' in prompt
        r=tools.execute('play_music',{'url':'http://music.test/song?expires=123&signature=secret','title':'春','lyrics':'春の風','board_id':2})
        assert r['ok'] and r['status']=='queued',r
        row=wait(m,r['task_id']);assert row['state']=='completed',row
        path=Path(row['result']);assert path.name=='song.'+ext and path.read_bytes()==payload
        assert json.loads(path.with_name('song.json').read_text())['lyrics']=='春の風'
        assert 'signature=secret' not in m.history.read_text() and 'never-send' not in m.history.read_text()
        assert len(calls)==1
        assert tools.execute('play_music',{'task_id':row['id']})['ok'];control.assert_called_once()
    finally:m.close()
    m=TaskManager(tmp_path,cfg)
    try:
        assert m.status(row['id'])['kind']=='music_download'
        assert MediaTools(m,Mock(),Mock()).execute('play_music',{'task_id':row['id']})['ok']
        assert len(calls)==1
    finally:m.close()


def test_url_policy_and_invalid_payload(tmp_path, monkeypatch):
    async def handler(req):return httpx.Response(200,content=b'<html>not audio</html>')
    monkeypatch.setattr(client,'client_for',lambda url,timeout:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    m=TaskManager(tmp_path,{'music_external_enabled':True,'result_origins':'https://music.test'});tools=MediaTools(m,Mock(),Mock())
    try:
        for url in ['file:///tmp/foo.mp3','/v1/jobs/a/audio','http://127.0.0.1/a','https://bad.test/a','https://user:pass@music.test/a']:
            assert not tools.execute('play_music',{'url':url})['ok'],url
        assert not tools.execute('play_music',{'url':'https://music.test/a','task_id':'a'})['ok']
        assert not tools.execute('play_music',{})['ok']
        r=tools.execute('play_music',{'url':'https://music.test/a'});assert r['ok']
        assert wait(m,r['task_id'])['state']=='failed'
        assert not list((m.output_dir()/'music').iterdir())
    finally:m.close()


def test_completion_routes_to_existing_player(tmp_path):
    w,row,event,router,outbox=window(tmp_path,'music_download',context={'action':'play_music','board_id':2})
    router.dispatch(event)
    w.on_music_request.assert_called_once_with({'action':'play','id':'test','board_id':2})


def test_old_saved_song_still_playable(tmp_path):
    path=tmp_path/'generated'/'music'/'old-song'/'song.flac'
    path.parent.mkdir(parents=True)
    path.write_bytes(b'fLaCmock')
    path.with_name('song.json').write_text(json.dumps({'title':'旧楽曲','lyrics':'歌詞'}))
    history=tmp_path/'tasks'/'history-old.json'
    history.parent.mkdir()
    row={'id':'old-song','kind':'music','title':'音楽生成','song_title':'旧楽曲','state':'completed','stage':'完了','created':1,'result':str(path)}
    history.write_text(json.dumps([row]))
    m=TaskManager(tmp_path,{'music_external_enabled':True})
    try:
        control=Mock();tools=MediaTools(m,Mock(),control)
        assert tools.execute('play_music',{'task_id':'old-song'})['ok']
        control.assert_called_once_with({'action':'play','id':'old-song','board_id':1,'display_css':''})
    finally:m.close()
