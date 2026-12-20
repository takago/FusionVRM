from pathlib import Path
from types import SimpleNamespace, MethodType
import ast
import pytest
def test_follow_scroll_after_layout_growth():
    # Execute actual follow methods without Qt. Simulate deferred layout and manual scroll.
    path=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/text_input.py'
    cls=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='TextInput')
    names={'pause_follow','scroll_range_changed','scroll_latest'}
    methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names]
    scheduled=[];ns={'QTimer':SimpleNamespace(singleShot=lambda delay,fn:scheduled.append(fn))}
    exec(compile(ast.Module(body=methods,type_ignores=[]),str(path),'exec'),ns)
    class Scroll:
        end=100;value=0
        def maximum(self):return self.end
        def setValue(self,v):self.value=v
    bar=Scroll();w=SimpleNamespace(scroll=SimpleNamespace(verticalScrollBar=lambda:bar),follow_latest=False)
    for name in names:setattr(w,name,MethodType(ns[name],w))
    w.scroll_latest();assert bar.value==100
    bar.end=200;w.scroll_range_changed();assert bar.value==200
    w.pause_follow();bar.value=50;bar.end=300;w.scroll_range_changed();scheduled.pop()();assert bar.value==50
    w.scroll_latest();assert bar.value==300
    bar.end=400;scheduled.pop()();assert bar.value==400


def test_qt_chat_new_messages_and_streaming(monkeypatch,tmp_path):
    pytest.importorskip('PySide6')
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication,QWidget
    from PySide6.QtCore import QSettings
    from fusionvrm.ui.text_input import TextInput
    from fusionvrm.realtime.conversation_log import ConversationLog
    app=QApplication.instance() or QApplication([])
    QSettings.setPath(QSettings.Format.NativeFormat,QSettings.Scope.UserScope,str(tmp_path))
    from types import SimpleNamespace
    # Character-only chat still constructs the Director controls.
    director = SimpleNamespace(configure=lambda: None, stop=lambda: None,
                               resume_camera=lambda: None,
                               changed=SimpleNamespace(connect=lambda callback: None))
    class Owner(QWidget):
        ai_director=director
        config={};realtime_dialog=None
        def cancel_realtime_response(self):pass
    owner=Owner();chat=TextInput(owner);chat.resize(400,350);chat.show();chat.timer.stop()
    def flush():
        for _ in range(12):app.processEvents()
    log=ConversationLog()
    for i in range(12):log.append_user('メッセージ '+str(i)+' 長い本文 '*15)
    chat.sync_messages(log,'アイ','test');flush()
    bar=chat.scroll.verticalScrollBar();assert bar.maximum()>0 and bar.value()==bar.maximum()
    chat.pause_follow();bar.setValue(0);chat.sync_messages(log,'アイ','test');flush();assert bar.value()==0
    log.append_user('新しい入力');chat.sync_messages(log,'アイ','test');flush();assert bar.value()==bar.maximum()
    log.delta('response','最初の応答');chat.sync_messages(log,'アイ','test');flush()
    chat.pause_follow();bar.setValue(0);log.delta('response','追加の応答 '*200);chat.sync_messages(log,'アイ','test');flush();assert bar.value()==bar.maximum()
    chat.hide();chat.deleteLater();owner.deleteLater();flush()


