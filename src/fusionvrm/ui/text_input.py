"""Non-modal text chat, using the same Realtime session as voice conversation."""
from PySide6.QtCore import Qt,QTimer,QSettings,QByteArray,QBuffer,QIODevice,QEvent
from PySide6.QtGui import QTextDocument,QTextOption,QPixmap,QImageReader
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QPlainTextEdit,
    QLabel,QPushButton,QTextBrowser,QScrollArea,QWidget,QFrame,QSizePolicy)
from fusionvrm.realtime.receive_progress import BUSY_PHASES
from fusionvrm.character.character_profiles import active,model_path
from fusionvrm.core.asset_manager import model_thumbnail
from fusionvrm.ui.chat_geometry import bubble_width

class Entry(QPlainTextEdit):
    def __init__(self, owner):
        super().__init__(owner);self.owner=owner;self.preedit=False
    def inputMethodEvent(self,event):
        self.preedit=bool(event.preeditString());super().inputMethodEvent(event)
    def keyPressEvent(self,event):
        if not self.preedit and event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and event.modifiers()==Qt.KeyboardModifier.NoModifier:
            self.owner.submit();event.accept();return
        super().keyPressEvent(event)

class LocalDocument(QTextDocument):
    def loadResource(self,kind,url):
        return None

class MessageText(QTextBrowser):
    """Markdown without embedded HTML or network/local-file resource loading."""
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setDocument(LocalDocument(self))
        self.setOpenLinks(False);self.setOpenExternalLinks(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(2)
        self.natural_width=0
        self.document().documentLayout().documentSizeChanged.connect(self.adjust_height)
    def loadResource(self,kind,url):
        # Even Markdown image references must never fetch local or remote data.
        return None
    def show_text(self,text,markdown):
        if markdown:
            features=QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML
            self.document().setMarkdown(text,features)
        else:self.setPlainText(text)
        # Measure an independent, unconstrained document so previous wrapping
        # cannot trap short messages at the width of the existing bubble.
        probe=LocalDocument();probe.setDefaultFont(self.document().defaultFont());probe.setDocumentMargin(2)
        if markdown:probe.setMarkdown(text,features)
        else:probe.setPlainText(text)
        probe.setTextWidth(-1);self.natural_width=probe.idealWidth()
        self.adjust_height()
    def adjust_height(self,*_):
        raw=int(self.document().size().height()+8)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if raw>20000 else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        height=max(28,min(20000,raw))
        if height!=self.height():self.setFixedHeight(height)
    def resizeEvent(self,event):
        super().resizeEvent(event);self.adjust_height()

class Message(QFrame):
    def __init__(self,role,name,text,parent):
        super().__init__(parent);self.role=role;self.text=text;self.setObjectName('userBubble' if role=='User' else 'aiBubble')
        layout=QVBoxLayout(self);layout.setContentsMargins(12,8,12,8);layout.setSpacing(4)
        header=QHBoxLayout();self.label=QLabel('あなた' if role=='User' else name);self.label.setObjectName('messageName');self.label.setTextFormat(Qt.TextFormat.PlainText);header.addWidget(self.label);header.addStretch()
        copy=QPushButton('コピー');copy.setObjectName('quiet');copy.setAutoDefault(False);copy.clicked.connect(lambda:QApplication.clipboard().setText(self.text));header.addWidget(copy);layout.addLayout(header);self.header=header
        self.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Fixed)
        self.body=MessageText(self);layout.addWidget(self.body);self.body.show_text(text,role!='User')
    def update_text(self,text):
        if text!=self.text:self.text=text;self.body.show_text(text,self.role!='User')

class TextInput(QDialog):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.pending=None;self.error='';self.rows=[];self.last_entries=[];self.last_key=None;self.avatar_key=None
        self.setWindowTitle('FusionVRM — テキストチャット');self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True);self.resize(520,680);self.setMinimumSize(340,320)
        self.settings=QSettings('FusionVRM','TextChat');self.dark=self.settings.value('dark',True,type=bool)
        geo=self.settings.value('geometry');self.has_geometry=bool(geo and self.restoreGeometry(geo))
        layout=QVBoxLayout(self);layout.setContentsMargins(16,14,16,12);layout.setSpacing(10)
        header=QHBoxLayout();self.avatar=QLabel('F');self.avatar.setObjectName('avatar');self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter);self.avatar.setFixedSize(42,42);self.avatar.setTextFormat(Qt.TextFormat.PlainText);header.addWidget(self.avatar)
        names=QVBoxLayout();names.setSpacing(2);self.name=QLabel('FusionVRM');self.name.setObjectName('chatName');self.name.setTextFormat(Qt.TextFormat.PlainText);names.addWidget(self.name);self.connection=QLabel('未接続');self.connection.setObjectName('secondary');names.addWidget(self.connection);header.addLayout(names,1)
        self.theme=QPushButton('ライト／ダーク');self.theme.setAutoDefault(False);self.theme.clicked.connect(self.toggle_theme);header.addWidget(self.theme);layout.addLayout(header)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);self.scroll.setFrameShape(QFrame.Shape.NoFrame);self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);layout.addWidget(self.scroll,1)
        self.messages=QWidget();self.messages.setObjectName('messages');self.message_layout=QVBoxLayout(self.messages);self.message_layout.setContentsMargins(2,8,2,8);self.message_layout.setSpacing(12)
        self.empty=QLabel('メッセージを送って会話を始めましょう．');self.empty.setWordWrap(True);self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter);self.empty.setObjectName('secondary');self.message_layout.addWidget(self.empty);self.message_layout.addStretch(1);self.scroll.setWidget(self.messages);self.scroll.viewport().installEventFilter(self)
        self.status=QLabel();self.status.setWordWrap(True);self.status.setObjectName('secondary');layout.addWidget(self.status)
        composer=QFrame();composer.setObjectName('composer');cl=QVBoxLayout(composer);cl.setContentsMargins(10,8,10,8);cl.setSpacing(6)
        self.entry=Entry(self);self.entry.setPlaceholderText('メッセージを入力…');self.entry.setFrameShape(QFrame.Shape.NoFrame);self.entry.setTabChangesFocus(True);self.entry.setMinimumHeight(55);self.entry.setMaximumHeight(160);self.entry.textChanged.connect(self.resize_entry);self.entry.textChanged.connect(self.refresh)
        cl.addWidget(self.entry);bar=QHBoxLayout();hint=QLabel('Enter：送信 / Shift＋Enter：改行');hint.setObjectName('secondary');bar.addWidget(hint,1)
        self.stop_button=QPushButton('停止');self.stop_button.setAutoDefault(False);self.stop_button.clicked.connect(window.cancel_realtime_response);bar.addWidget(self.stop_button)
        self.button=QPushButton('送信 ↑');self.button.setObjectName('send');self.button.setAutoDefault(False);self.button.clicked.connect(self.submit);bar.addWidget(self.button);cl.addLayout(bar);layout.addWidget(composer)
        self.timer=QTimer(self);self.timer.setInterval(150);self.timer.timeout.connect(self.refresh);self.apply_theme();self.resize_entry()
    def apply_theme(self):
        bg,panel,user,fg,muted,border,accent=('#17191f','#242830','#343b4e','#edf0f5','#a4adbc','#414650','#5678b4') if self.dark else ('#f5f6f9','#ffffff','#e3ebfc','#202633','#596579','#d5dae3','#315ea6')
        self.setStyleSheet(f'''QDialog, QWidget#messages, QScrollArea {{background:{bg};color:{fg};}}
            QLabel {{color:{fg};}} QLabel#secondary {{color:{muted};font-size:12px;}} QLabel#chatName {{font-size:17px;font-weight:600;}}
            QLabel#avatar {{background:{accent};color:white;border-radius:21px;font-size:19px;font-weight:600;}}
            QFrame#userBubble {{background:{user};border-radius:13px;}} QFrame#aiBubble {{background:{panel};border-radius:13px;}}
            QLabel#messageName {{color:{muted};font-size:12px;font-weight:600;}}
            QTextBrowser,QPlainTextEdit {{background:transparent;color:{fg};font-size:14px;selection-background-color:{accent};}}
            QFrame#composer {{background:{panel};border:1px solid {border};border-radius:14px;}}
            QPushButton {{background:{panel};color:{fg};border:1px solid {border};border-radius:8px;padding:6px 10px;}}
            QPushButton#quiet {{border:0;background:transparent;color:{muted};font-size:11px;padding:2px 5px;}}
            QPushButton#send {{background:{accent};color:white;border:0;font-weight:600;}}
            QPushButton:disabled {{color:{muted};background:{bg};}}''')
        # QTextDocument uses the widget's palette for default text.
        for row in self.rows:row.body.viewport().update()
    def toggle_theme(self):
        self.dark=not self.dark;self.settings.setValue('dark',self.dark);self.apply_theme()
    def resize_entry(self):
        height=max(55,min(160,round(self.entry.document().size().height()*self.entry.fontMetrics().lineSpacing()+14)))
        self.entry.setFixedHeight(height)
    def showEvent(self,event):
        super().showEvent(event);self.timer.start();self.refresh();self.entry.setFocus()
    def hideEvent(self,event):
        self.timer.stop();self.settings.setValue('geometry',self.saveGeometry());super().hideEvent(event)
    def sync_messages(self,log,name,key):
        entries=[tuple(e) for e in log.entries] if log else []
        if key==self.last_key and entries==self.last_entries:return
        scroll=self.scroll.verticalScrollBar();follow=scroll.maximum()-scroll.value()<45;old=scroll.value()
        prefix=0
        if key==self.last_key:
            while prefix<min(len(entries),len(self.last_entries)) and entries[prefix]==self.last_entries[prefix]:prefix+=1
            # A streaming response extends its existing message without recreating it.
            if prefix<len(entries) and prefix<len(self.last_entries) and entries[prefix][:2]==self.last_entries[prefix][:2] and entries[prefix][1]=='AI':
                self.rows[prefix].update_text(entries[prefix][2]);prefix+=1
        while len(self.rows)>prefix:
            row=self.rows.pop();self.message_layout.removeWidget(row);row.hide();row.deleteLater()
        for _,role,text in entries[prefix:]:
            row=Message(role,name,text,self.messages);self.rows.append(row)
            if role=='User':self.message_layout.insertWidget(self.message_layout.count()-1,row,0,Qt.AlignmentFlag.AlignRight)
            else:self.message_layout.insertWidget(self.message_layout.count()-1,row,0,Qt.AlignmentFlag.AlignLeft)
        self.empty.setVisible(not entries);self.last_entries=entries;self.last_key=key;self.size_bubbles()
        if follow:QTimer.singleShot(0,lambda:scroll.setValue(scroll.maximum()))
        else:scroll.setValue(old)
    def update_avatar(self,profile,name):
        key=(profile.get('id'),profile.get('vrm'),name)
        if key==self.avatar_key:return
        self.avatar_key=key;self.avatar.setText(name[:1] or 'F')
        try:
            data=model_thumbnail(model_path(profile['vrm']))
            if not data:return
            buf=QBuffer();buf.setData(QByteArray(data));buf.open(QIODevice.OpenModeFlag.ReadOnly);reader=QImageReader(buf);size=reader.size()
            if not size.isValid() or size.width()>4096 or size.height()>4096:return
            image=reader.read()
            if not image.isNull():self.avatar.setPixmap(QPixmap.fromImage(image).scaled(42,42,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        except (KeyError,OSError,TypeError,ValueError):pass
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'scroll'):self.size_bubbles()
    def eventFilter(self,watched,event):
        if hasattr(self,'scroll') and watched is self.scroll.viewport() and event.type()==QEvent.Type.Resize:
            QTimer.singleShot(0,self.size_bubbles)
        return super().eventFilter(watched,event)
    def size_bubbles(self):
        width=max(1,self.scroll.viewport().width()-10)
        for row in self.rows:
            target=bubble_width(width,row.body.natural_width,row.header.minimumSize().width(),row.role)
            if row.width()!=target or row.minimumWidth()!=target:row.setFixedWidth(target)
    def refresh(self):
        d=self.window.realtime_dialog;p=active(self.window.config) or {};name=p.get('name','FusionVRM');self.name.setText(name);self.update_avatar(p,name)
        if self.pending and (not d or d.transport is not self.pending):self.pending=None;self.error='接続が終了しました．入力は保持しています．'
        connected=bool(d and d.transport and d.ready)
        playing=bool(d and d.audio and d.audio.state()[0]);busy=bool(d and (d.progress.phase in BUSY_PHASES or playing))
        ready=bool(connected and not d.listening and d.progress.phase not in BUSY_PHASES|{'listen','recognize'} and not playing)
        self.connection.setText('● 接続中' if connected else '接続待ち' if d and d.transport else '未接続')
        self.button.setEnabled(ready and self.pending is None and bool(self.entry.toPlainText().strip()))
        self.stop_button.setEnabled(busy);self.entry.setReadOnly(self.pending is not None)
        status='送信処理中' if self.pending else ('音声で回答中' if playing else d.status.text() if d and d.transport and not ready else '入力できます' if ready else 'リアルタイムチャットを開始してください')
        self.status.setText(self.error or status)
        self.sync_messages(d.log if d else None,name,(id(d),p.get('id'),name))
    def submit(self):
        self.error='';self.refresh();text=self.entry.toPlainText().strip()
        if not self.button.isEnabled() or not text:return
        d=self.window.realtime_dialog
        try:
            d.transport.send({'type':'local.text_turn','text':text});self.pending=d.transport;self.refresh()
        except Exception as exc:self.error='送信失敗：'+str(exc);self.refresh()
    def result(self,transport,accepted):
        if transport is not self.pending:return
        self.pending=None
        if accepted:self.error='';self.entry.clear()
        else:self.error='応答中のため未送信です．再度送信してください．'
        self.refresh()
