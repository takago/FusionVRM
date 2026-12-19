"""Chat menu and native gamepad policy, without Qt/WebEngine."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from test_stage_panels271 import compile_method, ROOT


@pytest.mark.parametrize('chat_active,modal,popup,visible,expected', [
    (True,False,False,True,False),
    (False,False,False,True,False),
    (True,True,False,True,True),
    (True,False,True,True,True),
    (True,False,False,False,True),
])
def test_native_pad_policy(chat_active,modal,popup,visible,expected):
    app=SimpleNamespace(activeModalWidget=lambda:modal,activePopupWidget=lambda:popup)
    pad={'buttons':[False]*16,'axes':[0]*4}
    w=SimpleNamespace(quitting=False,walk_mode=False,config={},ctl=Mock(),stage_gamepad=SimpleNamespace(poll=lambda:pad,status='native'),isVisible=lambda:visible,text_input=SimpleNamespace(isActiveWindow=lambda:chat_active),_stage_pad=None,_stage_pad_sent=0.)
    w.ctl.snapshot.return_value={'ready':True}
    poll=compile_method('ui/main_stage.py','poll_stage_pad',QApplication=app,time=SimpleNamespace(monotonic=lambda:0.1))
    poll(w)
    event=w.ctl.dispatch.emit.call_args.args[0]
    assert event['pad'] is pad
    assert event['paused'] is expected
    assert 'mode_only' not in event
    poll(w);assert w.ctl.dispatch.emit.call_count==1


@pytest.mark.parametrize('walk_mode',[False,True])
def test_mode_action_allowed_with_chat_focus(walk_mode):
    app=SimpleNamespace(activeModalWidget=Mock(return_value=None),activePopupWidget=Mock(return_value=None))
    w=SimpleNamespace(quitting=False,desktop_stage=True,walk_mode=walk_mode,config={},isVisible=lambda:True,text_input=SimpleNamespace(isActiveWindow=lambda:True),set_walk_mode=Mock())
    action=compile_method('ui/main_stage.py','stage_action',QApplication=app)
    target='desktop' if walk_mode else 'stage'
    action(w,'mode',target);w.set_walk_mode.assert_called_once_with(not walk_mode)
    w.set_walk_mode.reset_mock();app.activePopupWidget.return_value=True
    action(w,'mode',target);w.set_walk_mode.assert_not_called()
    app.activePopupWidget.return_value=None;app.activeModalWidget.return_value=True
    action(w,'mode',target);w.set_walk_mode.assert_not_called()
    app.activeModalWidget.return_value=None;w.isVisible=lambda:False
    action(w,'mode',target);w.set_walk_mode.assert_not_called()


def test_chat_menu_uses_existing_toggle():
    src=(ROOT/'src/fusionvrm/ui/main_menu.py').read_text()
    assert "a=m.addAction('チャット表示');a.setCheckable(True);a.setChecked(bool(chat and chat.isVisible()));a.triggered.connect(self.toggle_stage_chat)" in src
    assert "m.addAction('テキスト対話…'" not in src
