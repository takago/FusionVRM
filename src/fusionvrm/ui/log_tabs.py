"""Read-only log views; render only the selected, visible tab."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QTabWidget,QPlainTextEdit,
    QPushButton,QFileDialog,QMessageBox,QCheckBox,QLabel)


def revision_reader(model):
    """Avoid rebuilding unchanged transcripts on every GUI timer tick."""
    revision=None;cached=''
    def read():
        nonlocal revision,cached
        current=getattr(model,'revision',None)
        if current is None or revision!=current:
            cached=model.toPlainText();revision=current
        return cached
    return read


class LogTabs(QWidget):
    def __init__(self,conversation,system,parent=None,extra=()):
        super().__init__(parent)
        self.sources=[];self.views=[];self.cached={}
        layout=QVBoxLayout(self);self.tabs=QTabWidget();layout.addWidget(self.tabs)
        self.add_source('会話', 'conversation', revision_reader(conversation), conversation.clear)
        self.chat=self.views[0]
        self.add_source('システム', 'system', revision_reader(system), system.clear)
        for source in extra:self.add_source(*source)
        row=QHBoxLayout();layout.addLayout(row)
        self.follow=QCheckBox('自動スクロール');self.follow.setChecked(True);row.addWidget(self.follow);row.addStretch()
        for name,action in [('コピー',self.copy),('保存…',self.save),('クリア',self.clear)]:
            b=QPushButton(name);b.setAutoDefault(False);b.setDefault(False);b.clicked.connect(action);row.addWidget(b)
            if name=='クリア':self.clear_button=b
        self.timer=QTimer(self);self.timer.timeout.connect(self.sync)
        self.tabs.currentChanged.connect(self.changed)
        self.changed()

    def add_source(self,title,key,read,clear=None,interval=500,note=''):
        view=QPlainTextEdit();view.setReadOnly(True)
        if note:
            page=QWidget();layout=QVBoxLayout(page);label=QLabel(note);label.setWordWrap(True);layout.addWidget(label);layout.addWidget(view)
        else:page=view
        self.tabs.addTab(page,title);self.views.append(view);self.sources.append((key,read,clear,100 if key=='conversation' else interval))

    def showEvent(self,event):
        super().showEvent(event);self.changed()

    def hideEvent(self,event):
        self.timer.stop();super().hideEvent(event)

    def changed(self,*_):
        index=self.tabs.currentIndex()
        if index<0:return
        self.clear_button.setEnabled(self.sources[index][2] is not None)
        self.timer.stop()
        if self.isVisible():
            self.sync();self.timer.start(self.sources[index][3])

    def sync(self):
        if not self.isVisible():return
        i=self.tabs.currentIndex();text=self.sources[i][1]()
        if self.cached.get(i)==text:return
        self.cached[i]=text;view=self.views[i];bar=view.verticalScrollBar();pos=bar.value()
        view.setPlainText(text);bar.setValue(bar.maximum() if self.follow.isChecked() else pos)

    def text(self):
        i=self.tabs.currentIndex()
        # Live monitors are copied from the displayed sample, not sampled twice.
        return self.sources[i][1]() if self.sources[i][2] is not None else self.views[i].toPlainText()

    def copy(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.text())

    def save(self):
        text=self.text();key=self.sources[self.tabs.currentIndex()][0]
        path,_=QFileDialog.getSaveFileName(self,'ログを保存',key+'.txt','Text (*.txt)')
        if path:
            try:
                with open(path,'w',encoding='utf-8') as f:f.write(text)
            except OSError as e:QMessageBox.warning(self,'ログ保存',str(e))

    def clear(self):
        clear=self.sources[self.tabs.currentIndex()][2]
        if clear is not None:clear();self.sync()
