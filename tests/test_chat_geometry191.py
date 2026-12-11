from fusionvrm.ui.chat_geometry import bubble_width


def test_bubbles_follow_content_and_viewport():
    for role in ('User','AI'):
        short=bubble_width(500,30,90,role)
        medium=bubble_width(500,180,90,role)
        long=bubble_width(500,10000,90,role)
        assert short < medium < long <= 500
        assert bubble_width(300,10000,90,role)<long
        assert bubble_width(500,5,150,role)>=174
        assert bubble_width(500,30,90,role)==short


def test_qt_message_measurement(monkeypatch):
    import pytest
    pytest.importorskip('PySide6')
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication,QWidget
    from fusionvrm.ui.text_input import Message
    app=QApplication.instance() or QApplication([])
    parent=QWidget()
    row=Message('AI','アイ','こんにちは',parent)
    initial=row.body.natural_width
    row.update_text('こんにちは．今日は何をして過ごそうかという長いメッセージです．'*5)
    assert row.body.natural_width>initial
    row.update_text('短文')
    assert row.body.natural_width<initial
    parent.deleteLater();app.processEvents()
