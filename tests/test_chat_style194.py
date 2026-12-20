from fusionvrm.ui.chat_style import chat_palette, chat_stylesheet, normalize_opacity


def test_opacity_normalization():
    assert normalize_opacity(None)==92
    assert normalize_opacity('bad')==92
    assert normalize_opacity(float('inf'))==92
    assert normalize_opacity(0)==70
    assert normalize_opacity('80')==80
    assert normalize_opacity(150)==100


def test_only_panel_background_varies_with_opacity():
    for dark in (True,False):
        a,b=chat_stylesheet(dark,70),chat_stylesheet(dark,100)
        assert a.replace(f"rgba({chat_palette(dark)['bg']},178)",f"rgba({chat_palette(dark)['bg']},255)")==b
        assert 'QFrame#userBubble' in a and 'QFrame#aiBubble' in a
        assert 'QDialog {background:transparent;}' in a


def test_chat_window_controls(monkeypatch,tmp_path):
    import pytest
    pytest.importorskip('PySide6')
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication,QWidget
    from PySide6.QtCore import Qt,QSettings
    from fusionvrm.ui.text_input import TextInput
    app=QApplication.instance() or QApplication([])
    QSettings.setPath(QSettings.Format.NativeFormat,QSettings.Scope.UserScope,str(tmp_path))
    from types import SimpleNamespace
    # Character-only chat still constructs the Director controls.
    director = SimpleNamespace(configure=lambda: None, stop=lambda: None,
                               resume_camera=lambda: None,
                               changed=SimpleNamespace(connect=lambda callback: None))
    class Owner(QWidget):
        ai_director=director
        config={}
        realtime_dialog=None
        def cancel_realtime_response(self):pass
    owner=Owner();chat=TextInput(owner)
    chat.show();app.processEvents()
    assert chat.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert chat.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert len(chat.grips)==4
    chat.entry.setPlainText('保持する入力')
    chat.set_opacity(80);dark=chat.dark;chat.toggle_theme();assert chat.dark!=dark
    chat.hide_button.click();app.processEvents();assert not chat.isVisible()
    chat.show();app.processEvents();assert chat.entry.toPlainText()=='保持する入力'
    chat.hide();chat.deleteLater();owner.deleteLater();app.processEvents()


def test_director_palette_distinct_for_both_themes():
    for dark in (True, False):
        assert chat_palette(dark, True)['bg'] != chat_palette(dark)['bg']
        assert chat_palette(dark, True)['accent'] != chat_palette(dark)['accent']
        assert chat_stylesheet(dark, 80, True) != chat_stylesheet(dark, 80)
        assert 'rgba('+chat_palette(dark, True)['bg']+',204)' in chat_stylesheet(dark,80,True)


def test_director_neutral_palette_and_profile_hover():
    for dark in (True, False):
        palette=chat_palette(dark,True)
        for key in ('bg','user','ai','composer','border','hover'):
            assert len(set(palette[key].split(',')))==1
        for key in ('fg','muted','accent','scroll'):
            assert len(set(bytes.fromhex(palette[key][1:])))==1
        for director in (True,False):
            css=chat_stylesheet(dark,92,director)
            assert 'QFrame#profileSwitch:hover' in css
            assert 'QFrame#profileSwitch:focus' in css
