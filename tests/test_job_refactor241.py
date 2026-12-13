"""Regression tests for the application-side boundaries (no Qt or server required)."""
import json
import threading
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fusionvrm.media.catalog import MediaCatalog
from fusionvrm.media.history import history_projection, load_history
from fusionvrm.media.client import MediaError
from fusionvrm.ui.job_events import JobEventDispatcher


def window(tmp_path, kind='image', state='completed', context=None):
    row = dict(id='test', kind=kind, state=state, title='生成', media_id='test')
    media = SimpleNamespace(get_status=Mock(return_value=row),
                            cfg={'auto_show': True, 'notify': True},
                            is_current=Mock(return_value=True), temp=tmp_path)
    ctl = SimpleNamespace(dispatch=Mock(), snapshot=Mock(return_value={'model': 'a.vrm'}),
                          submit=Mock(return_value=Future()))
    w = SimpleNamespace(media=media, ctl=ctl, board=None, _tray_hidden=False, quitting=False,
                        active_realtime=Mock(return_value=None), refresh_feedback=Mock(),
                        show_media=Mock(), on_music_request=Mock(), realtime_dialog=None)
    event = dict(executor=kind, status=state, job_id=row['id'], context=context or {}, result=None)
    outbox = Mock()
    return w, row, event, JobEventDispatcher(w, outbox), outbox


@pytest.mark.parametrize('kind', ['image', 'edit', 'video'])
def test_media_completion(kind, tmp_path):
    w, row, event, router, outbox = window(tmp_path, kind)
    router.dispatch(event)
    w.show_media.assert_called_once_with('test')
    w.ctl.dispatch.emit.assert_called_once()
    assert outbox.add.call_args.args[0]['dedup_key'] == 'test'
    w.refresh_feedback.assert_called_once()


def test_busy_board_and_announcement_policy(tmp_path):
    w, row, event, router, outbox = window(tmp_path, context={'announce': False})
    w.board = SimpleNamespace(remote_token=None, desired_visible=True, source_kind='media', media_type='video')
    w.active_realtime.return_value = SimpleNamespace(progress=SimpleNamespace(phase='answer'))
    router.dispatch(event)
    w.show_media.assert_not_called()
    w.ctl.dispatch.emit.assert_not_called()
    outbox.add.assert_not_called()


@pytest.mark.parametrize('state', ['completed', 'failed', 'cancelled'])
def test_remote_import_token_policy(state, tmp_path):
    w, row, event, router, outbox = window(tmp_path, 'import_video', state)
    row['remote_token'] = 'old'
    w.board = SimpleNamespace(remote_token='new', remote_completed=Mock())
    router.dispatch(event)
    w.board.remote_completed.assert_not_called()
    w.board.remote_token = 'old'
    router.dispatch(event)
    w.board.remote_completed.assert_called_once_with(row, 'old')
    outbox.add.assert_not_called()
    w.show_media.assert_not_called()


def test_music_cancel_and_manual_action(tmp_path):
    w, row, event, router, outbox = window(tmp_path, 'music', context={'action': 'play_music'})
    router.dispatch(event)
    w.on_music_request.assert_called_once_with({'action': 'play', 'id': 'test'})
    outbox.add.assert_called_once()
    row['state'] = event['status'] = 'cancelled'
    router.dispatch(event)
    assert w.on_music_request.call_count == 1
    assert outbox.add.call_count == 2


@pytest.mark.parametrize('current,model,saved', [(False,'a.vrm',False),(True,'b.vrm',False),(True,'a.vrm',False),(False,'a.vrm',True)])
def test_motion_completion_policy(tmp_path, current, model, saved):
    w, row, event, router, outbox = window(tmp_path, 'motion', context={'action':'play_motion','model':model})
    w.media.is_current.return_value = current
    folder = tmp_path / row['id'];folder.mkdir();path = folder / 'result.vrma';path.touch()
    event['result'] = {'artifacts':[{'path':str(path)}], 'name':'result', 'saved':saved}
    router.dispatch(event)
    if current and model=='a.vrm':
        w.ctl.submit.assert_called_once()
        assert path.exists()
        w.ctl.submit.return_value.set_result(None)
    else:
        w.ctl.submit.assert_not_called()
    assert path.exists() == saved
    outbox.add.assert_not_called()


def test_unknown_executor_and_registration(tmp_path):
    w, row, event, router, outbox = window(tmp_path, 'new_executor')
    router.dispatch(event)
    w.show_media.assert_not_called()
    handler = Mock();router.register('new_executor', handler)
    router.dispatch(event)
    handler.assert_called_once_with(event, row)
    with pytest.raises(ValueError):router.register('new_executor', handler)
    event['status'] = 'running';router.dispatch(event)
    assert handler.call_count == 1


def test_history_and_catalog(tmp_path):
    folder = tmp_path / 'images';folder.mkdir()
    ident = 'a'*32;path = folder / ('20261212_'+ident[:12]+'.webp');path.touch()
    row = dict(id=ident, kind='image', title='画像', state='completed', stage='完了', created=1, result=str(path), job_context={'secret':1}, job_result={'secret':2})
    active = dict(row, id='b'*32, state='running', created=2)
    (tmp_path/'history-old.json').write_text(json.dumps([row, active]))
    rows=load_history(tmp_path);assert rows[0]['state']=='unknown'
    assert 'job_context' not in history_projection(row) and 'job_result' not in history_projection(row)
    assert history_projection(dict(row,kind='import_image')) is None
    catalog=MediaCatalog(threading.RLock());catalog.restore(reversed(rows));catalog.set_board(ident)
    assert catalog.resolve('current_board')[1]['path']==path
    assert catalog.list_media()[0]['current_board']
    catalog.reserve_import(2*1024**3,0)
    with pytest.raises(MediaError):catalog.reserve_import(1,0)
    catalog.release_import(2*1024**3);catalog.reserve_import(1,0)


def test_copy_bound_and_cancel():
    from io import BytesIO
    from fusionvrm.job_adapters.io import copy_chunks
    from asyncjob import Cancelled
    destination = BytesIO()
    with pytest.raises(MediaError):
        copy_chunks(BytesIO(b'x'*8), destination, lambda: None, limit=7,
                    error=lambda: MediaError('too large'))
    assert destination.getvalue() == b''
    def stop():
        raise Cancelled()
    with pytest.raises(Cancelled):
        copy_chunks(BytesIO(b'x'), destination, stop)
    assert destination.getvalue() == b''


def test_watch_cancellation_reaps_task():
    import asyncio
    from fusionvrm.job_adapters.io import watch
    from asyncjob import Cancelled
    async def run():
        finished = []
        async def work():
            try:
                await asyncio.sleep(10)
            finally:
                finished.append(True)
        task=asyncio.create_task(work())
        await asyncio.sleep(0)
        def stop():
            raise Cancelled()
        with pytest.raises(Cancelled):
            await watch(task, stop)
        assert task.done() and finished == [True]
    asyncio.run(run())


def test_music_autoplay_carries_display_context(tmp_path):
    w,row,event,router,outbox=window(tmp_path,'music',context={'action':'play_music','board_id':4,'display_css':'pre{color:pink}'})
    router.dispatch(event)
    w.on_music_request.assert_called_once_with({'action':'play','id':'test','board_id':4,'display_css':'pre{color:pink}'})
