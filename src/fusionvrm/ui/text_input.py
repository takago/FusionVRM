"""Non-modal text chat, using the same Realtime session as voice conversation."""
import uuid
from PySide6.QtCore import Qt,QTimer,QSettings,QByteArray,QBuffer,QIODevice,QEvent,QSize
from PySide6.QtGui import QTextDocument,QTextOption,QPixmap,QImageReader,QColor
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QPlainTextEdit,
    QLabel,QPushButton,QTextBrowser,QScrollArea,QWidget,QFrame,QSizePolicy,QMenu,QMessageBox,QGridLayout,QInputDialog,QProgressBar)
from fusionvrm.realtime.receive_progress import BUSY_PHASES
from fusionvrm.character.character_profiles import active,model_path
from fusionvrm.core.asset_manager import model_thumbnail
from fusionvrm.ui.chat_geometry import bubble_width
from fusionvrm.ui.window_controls import CornerGrip, position_grips, request_native_resize, request_native_move
from fusionvrm.ui.x11_transient import publish_parent
from fusionvrm.board.icons import vector_icon
from fusionvrm.ui.chat_style import chat_palette, chat_stylesheet, normalize_opacity


class ChatGrip(CornerGrip):
    """Native-only resize with theme-aware lines."""
    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return
        if request_native_resize(self.board, self.left, self.top):event.accept();return
        event.ignore()
    def grip_color(self):
        color=QColor(chat_palette(self.board.dark,self.board.agent=='director')['muted']);color.setAlpha(225 if self.underMouse() else 135)
        return color


class ProfileSwitch(QFrame):
    """Switch agents without initiating a window move."""
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.press=None
        self.setObjectName('profileSwitch')
        self.setAttribute(Qt.WidgetAttribute.WA_Hover,True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName('対話相手を切替')
        self.setToolTip('クリックで対話相手を切替')
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.press=event.globalPosition().toPoint();event.accept()
        else:super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self.press is not None:
            if not event.buttons() & Qt.MouseButton.LeftButton or (event.globalPosition().toPoint()-self.press).manhattanLength()>=QApplication.startDragDistance():
                self.press=None
            event.accept()
        else:super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.press is not None:
            click=(event.globalPosition().toPoint()-self.press).manhattanLength()<QApplication.startDragDistance() and self.rect().contains(event.position().toPoint())
            self.press=None
            if click:self.owner.toggle_agent()
            event.accept()
        else:super().mouseReleaseEvent(event)
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space):
            self.owner.toggle_agent();event.accept()
        else:super().keyPressEvent(event)


class MoveHeader(QFrame):
    """Request a native window move at the original button press."""
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner
        self.setObjectName('chatMoveHandle')
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip('ドラッグでウィンドウを移動')
        self.setAccessibleName('ウィンドウ移動')
        self.setMinimumWidth(32)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            if request_native_move(self.owner):
                event.accept();return
            event.ignore();return
        super().mousePressEvent(event)


def icon_button(name,tooltip,parent,callback):
    button=QPushButton(parent);button.setObjectName('iconButton');button.setFixedSize(32,32)
    button.setIcon(vector_icon(name));button.setIconSize(QSize(18,18));button.setToolTip(tooltip)
    button.setAccessibleName(tooltip);button.setAutoDefault(False);button.clicked.connect(callback)
    return button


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
        self.copy=icon_button('copy','コピー',self,lambda:QApplication.clipboard().setText(self.text));self.copy.setObjectName('quiet');self.copy.setFixedSize(25,24);self.copy.setIconSize(QSize(15,15));header.addWidget(self.copy);layout.addLayout(header);self.header=header
        self.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Fixed)
        self.body=MessageText(self);layout.addWidget(self.body);self.body.show_text(text,role!='User')
    def set_icon_color(self,color):
        self.copy.setIcon(vector_icon('copy',color))
    def update_text(self,text):
        if text!=self.text:self.text=text;self.body.show_text(text,self.role!='User')

class TextInput(QDialog):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.pending={};self.error='';self.rows=[];self.last_entries=[];self.last_key=None;self.last_revision=None;self.avatar_key=None;self.follow_latest=True
        self.agent='character';self.drafts={'character':'','director':''}
        self.setWindowTitle('FusionVRM — テキストチャット')
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint,True);self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,True)
        self.resize(520,680);self.setMinimumSize(340,320)
        self.settings=QSettings('FusionVRM','TextChat');self.dark=self.settings.value('dark',True,type=bool)
        self.opacity=normalize_opacity(self.settings.value('opacity',92))
        geo=self.settings.value('geometry');self.has_geometry=bool(geo and self.restoreGeometry(geo))
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
        self.panel=QFrame(self);self.panel.setObjectName('chatPanel');outer.addWidget(self.panel)
        layout=QVBoxLayout(self.panel);layout.setContentsMargins(18,14,18,18);layout.setSpacing(10)
        header=QHBoxLayout();header.setSpacing(4)
        self.profile_switch=ProfileSwitch(self);profile=QHBoxLayout(self.profile_switch);profile.setContentsMargins(4,4,4,4);profile.setSpacing(2)
        self.profile_switch.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Expanding)
        self.avatar=QLabel('F');self.avatar.setObjectName('avatar');self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter);self.avatar.setFixedSize(42,42);self.avatar.setTextFormat(Qt.TextFormat.PlainText);profile.addWidget(self.avatar)
        self.switch_icon=QLabel();self.switch_icon.setObjectName('profileSwitchIcon');self.switch_icon.setFixedSize(16,20);self.switch_icon.setAlignment(Qt.AlignmentFlag.AlignCenter);profile.addWidget(self.switch_icon)
        header.addWidget(self.profile_switch)
        self.move_header=MoveHeader(self);names=QVBoxLayout(self.move_header);names.setContentsMargins(4,4,4,4);names.setSpacing(1)
        brand=QLabel('FusionVRM');brand.setObjectName('eyebrow');names.addWidget(brand)
        self.name=QLabel('FusionVRM');self.name.setObjectName('chatName');self.name.setTextFormat(Qt.TextFormat.PlainText);self.name.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);names.addWidget(self.name)
        self.connection_icon=QLabel();self.connection_icon.setFixedSize(22,22)
        self.connection=QLabel('待機');self.connection.setObjectName('connection')
        connection_row=QHBoxLayout();connection_row.setSpacing(5)
        connection_row.addWidget(self.connection_icon);connection_row.addWidget(self.connection,1)
        names.addLayout(connection_row)
        self._feedback_icon_key=None
        for label in (self.avatar,brand,self.name,self.connection_icon,self.connection,self.switch_icon):label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        header.addWidget(self.move_header,1)
        self.theme=icon_button('sun','ライト／ダーク切替',self.panel,self.toggle_theme);header.addWidget(self.theme)
        self.more=icon_button('more','チャット表示設定',self.panel,self.open_appearance);header.addWidget(self.more)
        self.hide_button=icon_button('close','チャットを閉じる',self.panel,self.hide);header.addWidget(self.hide_button);layout.addLayout(header)
        stats=QHBoxLayout();self.tokens=QLabel('会話トークン数（概算）：0');self.tokens.setObjectName('secondary');self.tokens.setWordWrap(True);stats.addWidget(self.tokens,1)
        self.clear_button=QPushButton('会話をクリア…');self.clear_button.setAutoDefault(False);self.clear_button.clicked.connect(self.clear_conversation);stats.addWidget(self.clear_button);layout.addLayout(stats)
        line=QFrame();line.setObjectName('headerLine');line.setFixedHeight(1);layout.addWidget(line)
        self.scroll=QScrollArea();self.scroll.setObjectName('chatScroll');self.scroll.setWidgetResizable(True);self.scroll.setFrameShape(QFrame.Shape.NoFrame);self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);layout.addWidget(self.scroll,1)
        self.scroll.viewport().setObjectName('chatViewport');self.scroll.viewport().setAutoFillBackground(False)
        self.messages=QWidget();self.messages.setObjectName('messages');self.messages.setAutoFillBackground(False);self.message_layout=QVBoxLayout(self.messages);self.message_layout.setContentsMargins(2,8,2,8);self.message_layout.setSpacing(12)
        self.empty=QLabel('メッセージを送って会話を始めましょう．');self.empty.setWordWrap(True);self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter);self.empty.setObjectName('secondary');self.message_layout.addWidget(self.empty);self.message_layout.addStretch(1);self.scroll.setWidget(self.messages);self.scroll.viewport().installEventFilter(self)
        scroll=self.scroll.verticalScrollBar();scroll.rangeChanged.connect(self.scroll_range_changed);scroll.sliderPressed.connect(self.pause_follow);scroll.actionTriggered.connect(self.pause_follow)
        self.director_controls=QWidget(self.panel);dc=QHBoxLayout(self.director_controls);dc.setContentsMargins(0,0,0,0);dc.setSpacing(4)
        director=self.window.ai_director
        for label,callback in (('設定',director.configure),('元に戻す',director.undo),('やり直す',director.redo),('演出停止',director.stop)):
            b=QPushButton(label);b.setAutoDefault(False);b.clicked.connect(callback);dc.addWidget(b)
        presets=QPushButton('プリセット');presets.setAutoDefault(False);presets.clicked.connect(lambda:director.presets(self,presets));dc.addWidget(presets);layout.addWidget(self.director_controls);self.director_controls.hide()
        self.proposal_controls=QWidget(self.panel);pc=QHBoxLayout(self.proposal_controls);pc.setContentsMargins(0,0,0,0);pc.setSpacing(4)
        self.propose_button=QPushButton('3案を提案');self.propose_button.setAutoDefault(False);self.propose_button.clicked.connect(self.propose_scene);pc.addWidget(self.propose_button)
        self.choose_button=QPushButton('演出案を選択');self.choose_button.setAutoDefault(False);self.choose_button.clicked.connect(self.choose_scene);pc.addWidget(self.choose_button)
        music=QPushButton('楽曲');music.setAutoDefault(False);music.clicked.connect(lambda:director.music_menu(self,music));pc.addWidget(music)
        layout.addWidget(self.proposal_controls);self.proposal_controls.hide()
        self.operation_toggle=QPushButton('スタジオ操作設定 ▾');self.operation_toggle.setCheckable(True);self.operation_toggle.setAutoDefault(False);layout.addWidget(self.operation_toggle);self.operation_toggle.hide()
        self.operation_panel=QWidget(self.panel);op_layout=QGridLayout(self.operation_panel);op_layout.setContentsMargins(0,0,0,0);op_layout.setSpacing(4);self.operation_buttons={}
        for i,(key,label) in enumerate((('rotate','視点回転'),('zoom','ズーム'),('pan','視点移動'),('move','キャラ移動'),('touch','タッチ'),('director_camera','Directorカメラ'),('grid','グリッドライン'),('follow','カメラ追従'),('effects_follow','演出追従'))):
            b=QPushButton();b.setCheckable(True);b.setAutoDefault(False);b.setAccessibleName(label)
            b.toggled.connect(lambda checked,k=key:director.set_operation(k,checked));self.operation_buttons[key]=(b,label);op_layout.addWidget(b,i//2,i%2)
        self.resume_camera_button=QPushButton('自動視点に戻す');self.resume_camera_button.setAutoDefault(False);self.resume_camera_button.clicked.connect(director.resume_camera);op_layout.addWidget(self.resume_camera_button,5,0,1,2)
        layout.addWidget(self.operation_panel);self.operation_panel.hide();self.operation_toggle.toggled.connect(self.show_operations)
        self.director_progress=QProgressBar();self.director_progress.setTextVisible(True);self.director_progress.hide();layout.addWidget(self.director_progress)
        self.director_progress_detail=QLabel();self.director_progress_detail.setWordWrap(True);self.director_progress_detail.setObjectName('secondary');self.director_progress_detail.hide();layout.addWidget(self.director_progress_detail)
        self.reasoning_toggle=QPushButton('推論内容を表示');self.reasoning_toggle.setCheckable(True);self.reasoning_toggle.setAutoDefault(False);layout.addWidget(self.reasoning_toggle);self.reasoning_toggle.hide()
        self.reasoning_preview=QPlainTextEdit();self.reasoning_preview.setReadOnly(True);self.reasoning_preview.setMaximumHeight(150);layout.addWidget(self.reasoning_preview);self.reasoning_preview.hide()
        self.reasoning_toggle.toggled.connect(self.refresh)
        self.status=QLabel();self.status.setWordWrap(True);self.status.setObjectName('secondary');layout.addWidget(self.status)
        composer=QFrame();composer.setObjectName('composer');cl=QVBoxLayout(composer);cl.setContentsMargins(10,8,10,8);cl.setSpacing(6)
        self.entry=Entry(self);self.entry.setPlaceholderText('メッセージを入力…');self.entry.setFrameShape(QFrame.Shape.NoFrame);self.entry.setTabChangesFocus(True);self.entry.setMinimumHeight(55);self.entry.setMaximumHeight(160);self.entry.textChanged.connect(self.resize_entry);self.entry.textChanged.connect(self.refresh)
        cl.addWidget(self.entry);bar=QHBoxLayout();hint=QLabel('Enter：送信 / Shift＋Enter：改行');hint.setObjectName('secondary');hint.setWordWrap(True);bar.addWidget(hint,1)
        self.stop_button=QPushButton('停止');self.stop_button.setAutoDefault(False);self.stop_button.clicked.connect(self.stop_response);bar.addWidget(self.stop_button)
        self.button=QPushButton('送信');self.button.setIconSize(QSize(17,17));self.button.setObjectName('send');self.button.setAutoDefault(False);self.button.clicked.connect(self.submit);bar.addWidget(self.button);cl.addLayout(bar);layout.addWidget(composer)
        self.grips=[ChatGrip(self,left,top) for left,top in ((True,True),(False,True),(True,False),(False,False))];self.position_grips()
        self.timer=QTimer(self);self.timer.setInterval(150);self.timer.timeout.connect(self.refresh);self.window.ai_director.changed.connect(self.refresh);self.apply_theme();self.resize_entry()
    def apply_theme(self):
        palette=chat_palette(self.dark,self.agent=='director')
        self.setStyleSheet(chat_stylesheet(self.dark,self.opacity,self.agent=='director'))
        color=palette['fg'];muted=palette['muted']
        self.theme.setIcon(vector_icon('sun' if self.dark else 'moon',color))
        self.theme.setToolTip('ライトに切替' if self.dark else 'ダークに切替')
        self.theme.setAccessibleName(self.theme.toolTip())
        self.switch_icon.setPixmap(vector_icon('switch',muted).pixmap(QSize(18,18)))
        self.more.setIcon(vector_icon('more',color));self.hide_button.setIcon(vector_icon('close',color))
        self.button.setIcon(vector_icon('send','#ffffff'));self.stop_button.setIcon(vector_icon('stop',color))
        for row in self.rows:row.set_icon_color(muted);row.body.viewport().update()
        for grip in self.grips:grip.update()
        self.position_grips();self.size_bubbles()
    def toggle_theme(self):
        self.dark=not self.dark;self.settings.setValue('dark',self.dark);self.apply_theme()
    def open_appearance(self):
        menu=QMenu(self);menu.addSection('チャット背景の不透明度')
        for value in (70,80,92,100):
            action=menu.addAction(f'{value}%');action.setCheckable(True);action.setChecked(self.opacity==value)
            action.triggered.connect(lambda checked=False,v=value:self.set_opacity(v))
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))
    def set_opacity(self,value):
        self.opacity=normalize_opacity(value);self.settings.setValue('opacity',self.opacity);self.apply_theme()
    def position_grips(self):
        position_grips(self)
    def resize_entry(self):
        height=max(55,min(160,round(self.entry.document().size().height()*self.entry.fontMetrics().lineSpacing()+14)))
        self.entry.setFixedHeight(height)
    def sync_overlay_parent(self):
        if QApplication.platformName()=='xcb' and self.isVisible():
            publish_parent(int(self.winId()),int(self.window.winId()),'Chat')
    def event(self,event):
        result=super().event(event)
        if event.type()==QEvent.Type.WinIdChange and hasattr(self,'window') and self.isVisible():
            QTimer.singleShot(0,self.sync_overlay_parent)
        return result
    def showEvent(self,event):
        super().showEvent(event)
        # QWidget showEvent precedes native mapping; publish after it completes.
        QTimer.singleShot(0,self.sync_overlay_parent)
        feedback=getattr(self.window,'_tray_feedback',None)
        if feedback is not None:self.set_tray_feedback(*feedback)
        self.timer.start();self.refresh();self.scroll_latest();self.entry.setFocus()
    def hideEvent(self,event):
        self.timer.stop();self.settings.setValue('geometry',self.saveGeometry());super().hideEvent(event)
    def sync_messages(self,log,name,key):
        revision=(log,log.revision) if log is not None else (None,None)
        if key==self.last_key and revision==self.last_revision:return
        entries=[tuple(e) for e in log.entries] if log else []
        self.last_revision=revision
        if key==self.last_key and entries==self.last_entries:return
        self.follow_latest=True
        prefix=0
        if key==self.last_key:
            while prefix<min(len(entries),len(self.last_entries)) and entries[prefix]==self.last_entries[prefix]:prefix+=1
            # A streaming response extends its existing message without recreating it.
            if prefix<len(entries) and prefix<len(self.last_entries) and entries[prefix][:2]==self.last_entries[prefix][:2] and entries[prefix][1]=='AI':
                self.rows[prefix].update_text(entries[prefix][2]);prefix+=1
        while len(self.rows)>prefix:
            row=self.rows.pop();self.message_layout.removeWidget(row);row.hide();row.deleteLater()
        for _,role,text in entries[prefix:]:
            row=Message(role,name,text,self.messages);row.set_icon_color(chat_palette(self.dark,self.agent=='director')['muted']);self.rows.append(row)
            if role=='User':self.message_layout.insertWidget(self.message_layout.count()-1,row,0,Qt.AlignmentFlag.AlignRight)
            else:self.message_layout.insertWidget(self.message_layout.count()-1,row,0,Qt.AlignmentFlag.AlignLeft)
        self.empty.setVisible(not entries);self.last_entries=entries;self.last_key=key;self.size_bubbles()
        self.scroll_latest()
    def pause_follow(self,*_):
        # Allow reading older messages until another message/delta arrives.
        self.follow_latest=False
    def scroll_range_changed(self,*_):
        # QTextDocument and nested layouts can grow after sync_messages returns.
        if self.follow_latest:self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum())
    def scroll_latest(self):
        self.follow_latest=True;self.scroll_range_changed();QTimer.singleShot(0,self.scroll_range_changed)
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
        self.position_grips()
        if hasattr(self,'scroll'):self.size_bubbles()
    def eventFilter(self,watched,event):
        if hasattr(self,'scroll') and watched is self.scroll.viewport():
            if event.type()==QEvent.Type.Resize:QTimer.singleShot(0,self.size_bubbles)
            elif event.type()==QEvent.Type.Wheel:self.pause_follow()
        return super().eventFilter(watched,event)
    def size_bubbles(self):
        width=max(1,self.scroll.viewport().width()-10)
        for row in self.rows:
            target=bubble_width(width,row.body.natural_width,row.header.minimumSize().width(),row.role)
            if row.width()!=target or row.minimumWidth()!=target:row.setFixedWidth(target)
    def set_tray_feedback(self,icon,status,tooltip):
        """Display the exact tray icon, including its current pulse phase."""
        key=icon.cacheKey()
        if key!=self._feedback_icon_key:
            self.connection_icon.setPixmap(icon.pixmap(self.connection_icon.size()))
            self._feedback_icon_key=key
        if self.agent=='character' and self.connection.text()!=status:self.connection.setText(status)
        if self.connection.toolTip()!=tooltip:
            self.connection.setToolTip(tooltip)
            self.connection_icon.setToolTip(tooltip)
            self.profile_switch.setToolTip('クリックで対話相手を切替')

    def toggle_agent(self):
        self.switch_agent('director' if self.agent=='character' else 'character')

    def show_operations(self,expanded):
        self.operation_toggle.setText('スタジオ操作設定 '+('▴' if expanded else '▾'))
        self.operation_panel.setVisible(self.agent=='director' and expanded)

    def sync_operations(self):
        values=self.window.ai_director.operation_settings()
        self.resume_camera_button.setEnabled(values['director_camera'])
        for key,(button,label) in self.operation_buttons.items():
            checked=values[key];button.blockSignals(True);button.setChecked(checked);button.blockSignals(False)
            button.setText(label+'：'+('ON' if checked else 'OFF'))

    def switch_agent(self,agent):
        if agent==self.agent:return
        self.drafts[self.agent]=self.entry.toPlainText();self.agent=agent;self.entry.setPlainText(self.drafts[agent]);self.error=''
        self.director_controls.setVisible(agent=='director');self.proposal_controls.setVisible(agent=='director');self.operation_toggle.setVisible(agent=='director');self.show_operations(self.operation_toggle.isChecked())
        self.entry.setPlaceholderText('演出について指示してください…' if agent=='director' else 'メッセージを入力…');self.apply_theme();self.refresh()

    def refresh_director_progress(self,a):
        stages=a.preview.progress_snapshot()
        visible=bool(a.pending)
        self.director_progress.setVisible(visible);self.director_progress_detail.setVisible(visible)
        if not visible:return
        complete=sum(state=='done' for _,state,_,_ in stages)
        # Planning determines the number of tracks; until then no fake percent.
        if not stages or (len(stages)==1 and stages[0][1]!='done'):
            self.director_progress.setRange(0,0)
        else:
            self.director_progress.setRange(0,len(stages));self.director_progress.setValue(complete);self.director_progress.setFormat(f'{complete}/{len(stages)} 完了')
        labels={'waiting':'待機','generating':'生成中','retrying':'再生成中','validating':'検証中','done':'完了','failed':'失敗','cancelled':'中止'}
        detail=' ／ '.join(f'{name}：{labels[state]}'+(f'（{attempt}回目）' if attempt>1 else '')+(f' {count:,}文字' if count and state in ('generating','retrying') else '') for name,state,attempt,count in stages) or '準備中…'
        if self.director_progress_detail.text()!=detail:self.director_progress_detail.setText(detail)

    def refresh(self):
        if self.agent=='director':
            self.sync_operations()
            a=self.window.ai_director;self.refresh_director_progress(a);self.propose_button.setEnabled(bool(self.entry.toPlainText().strip()));self.choose_button.setEnabled(not a.pending and bool(a.proposals));reasoning,nr,nc=a.preview.snapshot();self.reasoning_toggle.setVisible(bool(nr));self.reasoning_toggle.setText('推論内容を隠す' if self.reasoning_toggle.isChecked() else '推論内容を表示');self.reasoning_preview.setVisible(bool(nr) and self.reasoning_toggle.isChecked())
            if self.reasoning_preview.isVisible() and self.reasoning_preview.toPlainText()!=reasoning:
                self.reasoning_preview.setPlainText(reasoning);self.reasoning_preview.verticalScrollBar().setValue(self.reasoning_preview.verticalScrollBar().maximum())
            self.name.setText('AI Director');self.update_avatar({},'D');self.connection.setText('演出生成中' if a.pending else 'AI Director');self.status.setText(self.error or (f'{"演出案" if a.pending_proposal else "演出"}を生成中（合計 {nc:,}文字）' if a.pending and nc else f'推論中（{nr:,}文字）' if a.pending and nr else a.status + ('\n'+a.motion_status if a.motion_status else '') + ('\n'+a.cue_status if a.cue_status else '') + ('\n'+a.music_status if getattr(a,'music_status','') else '')))
            self.button.setEnabled(bool(self.entry.toPlainText().strip()));self.stop_button.setEnabled(bool(a.pending));self.entry.setReadOnly(False)
            self.tokens.setText(a.log.token_label());self.clear_button.setEnabled(bool(a.log.entries or a.pending));self.sync_messages(a.log,'AI Director',('director',));return
        self.director_progress.hide();self.director_progress_detail.hide();self.reasoning_toggle.hide();self.reasoning_preview.hide()
        d=self.window.realtime_dialog;p=active(self.window.config) or {};name=p.get('name','FusionVRM');self.name.setText(name);self.update_avatar(p,name)
        self.recover_disconnected(d.transport if d else None)
        connected=bool(d and d.transport and d.ready)
        playing=bool(d and d.audio and d.audio.state()[0]);busy=bool(d and (d.progress.phase in BUSY_PHASES|{'listen','recognize'} or d.listening or playing or self.pending))
        ready=bool(connected and d.progress.phase not in BUSY_PHASES and not playing)
        self.button.setEnabled(connected and bool(self.entry.toPlainText().strip()))
        self.stop_button.setEnabled(bool(connected and (busy or self.error.startswith('未送信'))));self.entry.setReadOnly(False)
        status='送信処理中' if self.pending else ('音声で回答中' if playing else d.status.text() if d and d.transport and not ready else '入力できます' if ready else 'リアルタイムチャットを開始してください')
        self.status.setText(self.error or status)
        log = d.log if d else None
        label = log.token_label() if log else '会話トークン数（概算）：0'
        if self.tokens.text() != label:
            self.tokens.setText(label)
        self.tokens.setToolTip('API値は直近の応答の入力＋出力トークン数（累積ではありません）．概算値は会話テキストのみで，システム指示・ツール・画像等は含みません．上限は不明です．')
        self.clear_button.setEnabled(bool(d and (d.transport or log.entries)))
        self.sync_messages(log,name,(id(d),p.get('id'),name))
    def clear_conversation(self):
        if self.agent=='director':
            if QMessageBox.question(self,'会話をクリア','AI Directorの会話履歴を消去しますか？')==QMessageBox.StandardButton.Yes:self.window.ai_director.clear();self.refresh()
            return
        d = self.window.realtime_dialog
        if not d:
            return
        if QMessageBox.question(self, '会話をクリア', '現在の会話履歴を消去します．応答・音声再生は停止し，接続中の場合は新しいセッションを開始します．よろしいですか？') != QMessageBox.StandardButton.Yes:
            return
        self.pending.clear()
        self.error = ''
        if not d.clear_conversation():
            self.error = d.status.text()
        self.refresh()

    def stop_response(self):
        if self.agent=='director':self.window.ai_director.stop_pending();return
        d = self.window.realtime_dialog
        if d and d.transport:
            d.cancel_response()

    def propose_scene(self):
        text=self.entry.toPlainText().strip()
        if self.agent!='director' or not text:return
        self.error=''
        try:self.window.ai_director.submit(text,propose=True,replace=True);self.entry.clear()
        except Exception as exc:self.error=str(exc)
        self.refresh()

    def choose_scene(self):
        a=self.window.ai_director
        if self.agent!='director' or a.pending or not a.proposals:return
        proposals=a.proposals
        labels=[f'{i+1}．{p["title"]}' for i,p in enumerate(proposals)]
        choice,ok=QInputDialog.getItem(self,'演出案の選択','チャットに提示された演出案を選んでください．',labels,0,False)
        if not ok or a.proposals is not proposals:return
        self.error=''
        try:a.choose_proposal(labels.index(choice))
        except Exception as exc:self.error=str(exc)
        self.refresh()

    def submit(self):
        self.error='';self.refresh();text=self.entry.toPlainText().strip()
        if not self.button.isEnabled() or not text:return
        if self.agent=='director':
            try:self.window.ai_director.submit(text,replace=True);self.entry.clear();self.refresh()
            except Exception as exc:self.error=str(exc);self.refresh()
            return
        d=self.window.realtime_dialog
        ident=uuid.uuid4().hex
        try:
            transport=d.transport
            self.pending[ident]=(transport,text)
            transport.send({'type':'local.text_turn','text':text,'replace':True,'request_id':ident})
            # Clear only the submitted draft. A later ACK must not erase new input.
            self.entry.clear();self.drafts['character']=''
            self.refresh();self.scroll_latest()
        except Exception as exc:
            self.pending.pop(ident,None)
            self.error='送信失敗：'+str(exc);self.refresh()

    def restore_character_text(self,text):
        current=self.entry.toPlainText() if self.agent=='character' else self.drafts['character']
        restored=text+'\n'+current if current else text
        self.drafts['character']=restored
        if self.agent=='character':self.entry.setPlainText(restored)

    def recover_disconnected(self,transport):
        lost=[ident for ident,(owner,_) in self.pending.items() if owner is not transport]
        if not lost:return
        texts=[self.pending.pop(ident)[1] for ident in lost]
        self.error='接続が終了しました．受付未確認の入力を保持しています．'
        self.restore_character_text('\n'.join(texts))

    def result(self,transport,accepted,reason="",request_id=None):
        pending=self.pending.get(request_id)
        if not pending or pending[0] is not transport:return
        _,text=self.pending.pop(request_id)
        if not accepted:
            labels={'voice_cleanup_pending':'音声認識の取り消し待ち','voice_input_pending':'音声入力待ち',
                    'response_active':'応答生成中','response_requested':'応答開始待ち','interrupt_pending':'中断処理中',
                    'tool_active':'ツール実行中','audio_turn_pending':'音声応答開始待ち','camera_active':'カメラ処理中',
                    'audio_playing':'音声再生中','session_not_ready':'接続準備中','empty':'入力なし',
                    'interrupt_timeout':'中断を確認できませんでした（必要なら再接続）'}
            self.error='未送信：'+labels.get(reason,'通信処理中')+'．再度送信してください．'
            self.restore_character_text(text)
        self.refresh()
