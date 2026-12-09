"""Text entry into the normal Realtime voice session (not the test session)."""
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QPlainTextEdit,QLabel,QPushButton
from fusionvrm.realtime.receive_progress import BUSY_PHASES

class Entry(QPlainTextEdit):
    preedit=False
    def inputMethodEvent(self,event):
        self.preedit=bool(event.preeditString());super().inputMethodEvent(event)
    def keyPressEvent(self,event):
        # Leave IME preedit handling to Qt; explicit button also works for IMEs.
        if not self.preedit and event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and event.modifiers()==Qt.KeyboardModifier.NoModifier:
            self.parent().submit();event.accept();return
        super().keyPressEvent(event)

class TextInput(QDialog):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.pending=None
        self.setWindowTitle('FusionVRM — テキスト対話');self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True);self.resize(480,220)
        layout=QVBoxLayout(self);self.entry=Entry(self);self.entry.setPlaceholderText('メッセージを入力（Enter：送信，Shift＋Enter：改行）');layout.addWidget(self.entry)
        self.status=QLabel();layout.addWidget(self.status);self.button=QPushButton('送信');self.button.setAutoDefault(False);self.button.clicked.connect(self.submit);layout.addWidget(self.button)
        self.timer=QTimer(self);self.timer.setInterval(150);self.timer.timeout.connect(self.refresh)
    def showEvent(self,event):
        super().showEvent(event);self.timer.start();self.refresh();self.entry.setFocus()
    def hideEvent(self,event):
        self.timer.stop();super().hideEvent(event)
    def refresh(self):
        d=self.window.realtime_dialog
        if self.pending and (not d or d.transport is not self.pending):self.pending=None
        ready=bool(d and d.transport and d.ready and not d.listening and d.progress.phase not in BUSY_PHASES|{'listen','recognize'} and not (d.audio and d.audio.state()[0]))
        self.button.setEnabled(ready and self.pending is None)
        self.entry.setReadOnly(self.pending is not None)
        self.status.setText('送信処理中' if self.pending else ('入力できます' if ready else '接続・応答終了を待っています' if d and d.transport else '未接続：リアルタイムチャットを開始してください'))
    def submit(self):
        self.refresh();text=self.entry.toPlainText().strip()
        if not self.button.isEnabled() or not text:return
        d=self.window.realtime_dialog
        try:
            d.transport.send({'type':'local.text_turn','text':text});self.pending=d.transport;self.refresh()
        except Exception as exc:self.status.setText('送信失敗：'+str(exc))
    def result(self,transport,accepted):
        if transport is not self.pending:return
        self.pending=None;self.refresh()
        if accepted:self.entry.clear();self.hide()
        else:self.status.setText('応答中のため未送信です．再度送信してください．')
