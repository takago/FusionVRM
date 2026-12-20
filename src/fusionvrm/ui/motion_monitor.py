"""On-demand visualization of the renderer's normalized VRM pose."""
from collections import deque
import math
import html
from fusionvrm.ui.motion_prompts import MotionPrompts
from fusionvrm.ui.x11_transient import publish_parent, is_below_parent
from fusionvrm.motion.diagnostic_history import DiagnosticHistory
from fusionvrm.studio.motion_status import behavior_label as format_behavior, reason_label
import time
import os

from PySide6.QtCore import Qt, QTimer, QRectF, Signal, QSettings, QEvent
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QQuaternion, QVector3D
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QVBoxLayout, QWidget, QSizePolicy, QHBoxLayout, QPushButton, QSlider



BEHAVIOR_TIMES={'recognition_seconds':'認識','planning_seconds':'計画','generation_seconds':'生成','gap_seconds':'完了通知から次の送信'}


ROWS = (
    ('腰の上下', 'cm', -15, 15, ('基準差',)),
    ('膝の曲がり', '°', 0, 180, ('左', '右')),
    ('胸の傾き', '°', -90, 90, ('前後', '左右')),
    ('上腕の高さ', '°', 0, 180, ('左', '右')),
    ('関節の平均角速度', '°/s', 0, 120, ('全身',)),
)
DIAG_ROWS = (
    ('VRM最小化', '', 0, 1, ('最小化',)),
    ('ページ可視', '', 0, 1, ('可視',)),
    ('VRMアクティブ', '', 0, 1, ('アクティブ',)),
    ('UI動作抑制', '', 0, 1, ('待機要求',)),
    ('新規動作不可', '', 0, 1, ('開始抑制',)),
    ('姿勢通知途絶', '', 0, 1, ('途絶',)),
    ('診断FPS', '', 0, 60, ('姿勢受信', 'JS更新')),
)
COLORS = ('#54dcce', '#ffb866')
DIAG_COLORS = ('#78afff', '#ffb866')


def measure(pose, previous, dt):
    def knee(side):
        x, _, z, _ = pose['rotations'][side+'LowerLeg']
        return math.degrees(math.acos(max(-1., min(1., 1-2*(x*x+z*z)))))
    rotations = pose['rotations']
    q = {k: QQuaternion(w, x, y, z).normalized() for k, (x, y, z, w) in rotations.items()}
    hips = q['hips']
    # Remove heading so a turn in place doesn't exchange forward and lateral tilt.
    forward = hips.rotatedVector(QVector3D(0, 0, 1))
    yaw = math.degrees(math.atan2(forward.x(), forward.z()))
    chest = hips * q['spine'] * q['chest'] * q['upperChest']
    up = (QQuaternion.fromAxisAndAngle(0, 1, 0, -yaw) * chest).rotatedVector(QVector3D(0, 1, 0))
    tilt = [math.degrees(math.atan2(v, up.y())) for v in (up.z(), up.x())]

    def arm(side, sign):
        orientation = chest * q[side+'Shoulder'] * q[side+'UpperArm']
        y = orientation.rotatedVector(QVector3D(sign, 0, 0)).y()
        return math.degrees(math.acos(max(-1, min(1, -y))))

    speed = None
    if previous and .01 <= dt <= .4:
        angles = []
        for name, quat in rotations.items():
            prev = previous['rotations'][name]
            dot = abs(sum(a*b for a,b in zip(quat,prev))) / (math.hypot(*quat)*math.hypot(*prev))
            angles.append(math.degrees(2*math.acos(min(1, dot))))
        speed = sum(angles) / len(angles) / dt
    return ((100*pose['hipsOffset'][1],), (round(knee('left'), 2), round(knee('right'), 2)),
            tilt, (arm('left', 1), arm('right', -1)), (speed,))


class DragTitle(QLabel):
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.offset = event.globalPosition().toPoint() - self.window().pos()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and hasattr(self, 'offset'):
            self.window().move(event.globalPosition().toPoint() - self.offset)


class History(QWidget):
    def __init__(self):
        super().__init__()
        self.samples = deque(maxlen=600)
        self.compact = False
        self.diagnostics = None
        self.show_diagnostics = False
        self.setMinimumSize(610, 405)

    def paintEvent(self, event):
        now = time.monotonic()
        while self.samples and self.samples[0][0] < now-60:
            self.samples.popleft()
        painter = QPainter(self)
        rows = list((0, 2, 4) if self.compact else range(len(ROWS)))
        all_rows = ROWS + DIAG_ROWS
        diag_samples = self.diagnostics.recent() if self.show_diagnostics and self.diagnostics else []
        if self.show_diagnostics:
            rows.extend(range(len(ROWS), len(all_rows)))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, width = 165, self.width()-198
        height = (self.height()-32)/len(rows)
        for row_index, i in enumerate(rows):
            title, unit, low, high, labels = all_rows[i]
            is_diag = i >= len(ROWS)
            binary = is_diag and i < len(all_rows)-1
            top = 12+row_index*height
            h = height-19
            series = [(t, values[i-len(ROWS)]) for t, values in diag_samples] if is_diag else [(t, values[i]) for t, values in self.samples]
            if i in (0, 2, 4) or (is_diag and not binary):
                peak = max((abs(v) for _, row in series for v in row if v is not None), default=0)
                while high < peak:
                    low, high = low*2, high*2
            painter.setPen(QColor('#edf4ff'))
            painter.drawText(12, int(top+13), title)
            for j in range(7):
                x = int(left+j*width/6)
                painter.setPen(QColor('#2b4057'))
                painter.drawLine(x, int(top), x, int(top+h))
                if i == 0:
                    painter.setPen(QColor('#b7c9e0'))
                    painter.drawText(x-10, self.height()-9, f'{10*j-60}s' if j<6 else '現在')
            for value in (high, low) if binary else (high, (low+high)/2, low):
                y = int(top+h*(high-value)/(high-low))
                painter.setPen(QColor('#52677c' if value==0 else '#2b4057'))
                painter.drawLine(left, y, left+width, y)
                painter.setPen(QColor('#adbed0'))
                painter.drawText(QRectF(left-39,y-10,34,20), Qt.AlignRight|Qt.AlignVCenter, f'{value:g}')
            for k, label in enumerate(labels):
                color = QColor((DIAG_COLORS if is_diag else COLORS)[k])
                painter.setPen(color)
                last = series[-1][1][k] if series and now-series[-1][0]<(.75 if is_diag else .5) else None
                text = '—' if last is None else ('ON' if last else 'OFF') if binary else f'{last:.1f}{unit}'
                painter.drawText(12, int(top+34+18*k), f'{label}  {text}')
                line = QPainterPath()
                before = previous_y = None
                for t, row in series:
                    if row[k] is None:
                        before = None
                        continue
                    x = left+width*(1-(now-t)/60)
                    y = top+h*(high-row[k])/(high-low)
                    if before is None or t-before > (.75 if is_diag else .4):
                        line.moveTo(x,y)
                    else:
                        if binary:
                            line.lineTo(x,previous_y)
                        line.lineTo(x,y)
                    before, previous_y = t, y
                painter.setPen(QPen(color, 1.6))
                painter.drawPath(line)
        painter.end()


class MotionMonitor(QDialog):
    arrived = Signal(object)

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._parent_sync_pending = False
        self._stack_check_pending = False
        self._watched_xid = 0
        self._parent_events = None
        self.setWindowTitle('モーションモニター — FusionVRM')
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setSizeGripEnabled(True)
        self.settings = QSettings('FusionVRM', 'MotionMonitor')
        self.setStyleSheet('QLabel{color:#f1f7ff;} QPushButton{color:white;background:#324456;border:0;border-radius:5px;padding:5px 9px;} QPushButton:hover{background:#486378;} QPushButton:checked{background:#15766e;}')
        self.resize(850, 635)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        title = DragTitle('モーションモニター')
        title.setCursor(Qt.SizeAllCursor)
        bar.addWidget(title, 1)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0,100)
        self.opacity.setFixedWidth(70)
        self.opacity.setToolTip('背景の不透明度')
        self.opacity.setValue(self.settings.value('opacity',75,type=int))
        self.percent = QLabel(f'{self.opacity.value()}%')
        self.percent.setFixedWidth(42)
        self.opacity.valueChanged.connect(self.set_alpha)
        self.toggle = QPushButton('縮小')
        self.toggle.setCheckable(True)
        close = QPushButton('×')
        close.setAccessibleName('閉じる')
        close.clicked.connect(self.close)
        for widget in (self.opacity,self.percent,self.toggle,close):
            bar.addWidget(widget)
        self.header = DragTitle()
        self.header.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.graph = History()
        history = getattr(ctl, 'diagnostic_history', None)
        if isinstance(history, DiagnosticHistory):
            self.graph.diagnostics = history
            self.graph.show_diagnostics = True
            self.diagnostic_toggle = QPushButton('診断波形')
            self.diagnostic_toggle.setCheckable(True)
            self.diagnostic_toggle.setChecked(True)
            self.diagnostic_toggle.setToolTip('診断波形の表示切替（計測は継続）')
            bar.insertWidget(bar.count()-1, self.diagnostic_toggle)
            self.diagnostic_toggle.toggled.connect(self.toggle_diagnostics)

        self.prompts = getattr(parent,'motion_prompts',None) or MotionPrompts(ctl,parent or self)
        self.gate_label = QLabel();self.gate_label.setTextFormat(Qt.PlainText);self.gate_label.setWordWrap(True)
        self.gate_label.setVisible(isinstance(history, DiagnosticHistory))
        self.prompt = QLabel()
        self.caption = QLabel(); self.caption.setTextFormat(Qt.PlainText); self.caption.setWordWrap(True); self.caption.hide()
        for label in (self.header, self.prompt):
            label.setTextFormat(Qt.PlainText)
        self.prompt.setWordWrap(True)
        self.prompt.setMinimumWidth(0)
        self.prompt.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.prompt.setFixedHeight(self.fontMetrics().lineSpacing()*3+10)
        self.prompt.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for widget in (self.header, self.gate_label, self.graph, self.prompt, self.caption):
            layout.addWidget(widget, 1 if widget is self.graph else 0)
        self.toggle.toggled.connect(self.compact)
        self.toggle.setChecked(self.settings.value('compact',False,type=bool))
        if self.graph.show_diagnostics:
            self.resize_graph()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)
        self.arrived.connect(self.receive, Qt.QueuedConnection)
        self.pending = self.previous = self.model = None
        QApplication.instance().focusWindowChanged.connect(self.schedule_stack_check)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(160,190,216,110))
        painter.setBrush(QColor(9,18,29,round(2.55*self.opacity.value())))
        painter.drawRoundedRect(self.rect().adjusted(1,1,-1,-1),10,10)
        painter.fillRect(6,4,self.width()-12,36,QColor(22,34,47,215))
        painter.end()

    def set_alpha(self, value):
        self.percent.setText(f'{value}%')
        self.settings.setValue('opacity',value)
        self.update()

    def compact(self, on):
        self.graph.compact = on
        self.toggle.setText('通常' if on else '縮小')
        self.prompt.setVisible(not on)
        self.resize_graph()
        self.settings.setValue('compact',on)
        self.graph.update()

    def toggle_diagnostics(self, on):
        self.graph.show_diagnostics = on
        self.gate_label.setVisible(on)
        self.resize_graph()
        self.graph.update()

    def resize_graph(self):
        extra = 420 if self.graph.show_diagnostics else 0
        compact = self.graph.compact
        self.graph.setMinimumSize(370 if compact else 610, (240 if compact else 405)+extra)
        self.layout().activate()
        self.resize((510 if extra else 435) if compact else 850, (345 if compact else 635)+extra)

    def stop_sampling(self):
        self.timer.stop()
        self.pending = self.previous = None
        self.graph.samples.clear()

    def schedule_parent_sync(self):
        # Coalesce native mapping/property events. No periodic restacking.
        if (self._parent_sync_pending or QApplication.platformName() != 'xcb'
                or not self.isVisible() or self.parentWidget() is None):
            return
        self._parent_sync_pending = True
        QTimer.singleShot(0, self.sync_overlay_parent)

    def sync_overlay_parent(self):
        self._parent_sync_pending = False
        parent = self.parentWidget()
        if (QApplication.platformName() != 'xcb' or not self.isVisible()
                or parent is None or not parent.isVisible()):
            return
        self._watched_xid = int(self.winId())
        if self._parent_events is None:
            from fusionvrm.ui.x11_parent_events import ParentHintEvents
            self._parent_events = ParentHintEvents(self)
            QApplication.instance().installNativeEventFilter(self._parent_events)
        publish_parent(self._watched_xid, int(parent.winId()), 'MotionMonitor')

    def schedule_stack_check(self, *_):
        # One check after a focus/mapping transition, not a periodic raise.
        if (self._stack_check_pending or QApplication.platformName() != 'xcb'
                or not self.isVisible() or self.isMinimized()):
            return
        self._stack_check_pending = True
        QTimer.singleShot(100, self.check_overlay_stack)

    def check_overlay_stack(self):
        self._stack_check_pending = False
        parent = self.parentWidget()
        if (QApplication.platformName() != 'xcb' or not self.isVisible()
                or self.isMinimized() or parent is None or not parent.isVisible()
                or parent.isMinimized()):
            return
        self.sync_overlay_parent()
        child, owner = int(self.winId()), int(parent.winId())
        if is_below_parent(child, owner) is True:
            # Repair only a demonstrated stacking inversion, without focus.
            self.raise_()
            print(f'MotionMonitor: stacking repair 0x{child:x} above 0x{owner:x}', flush=True)

    def event(self, event):
        result = super().event(event)
        if (event.type() == QEvent.Type.WinIdChange
                and hasattr(self, '_parent_sync_pending')):
            self.schedule_parent_sync()
            self.schedule_stack_check()
        return result

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule_parent_sync()
        self.schedule_stack_check()
        if os.getenv("FUSIONVRM_POSE_LOG") == "1": print("MotionMonitor: show", flush=True)
        self.timer.start()
        self.poll()

    def hideEvent(self, event):
        if os.getenv("FUSIONVRM_POSE_LOG") == "1": print("MotionMonitor: hide", flush=True)
        self._watched_xid = 0
        if self._parent_events is not None:
            app = QApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._parent_events)
            self._parent_events = None
        self.stop_sampling()
        super().hideEvent(event)

    def poll(self):
        state = self.ctl.snapshot()
        model = state.get('model') if state.get('ready') else None
        if self.model != model:
            self.model = model
            self.graph.samples.clear()
            self.previous = self.pending = None
        if self.graph.show_diagnostics or not self.graph.samples or time.monotonic()-self.graph.samples[-1][0] > .3:
            self.graph.update()
        if not model:
            self.header.setText('モデルの読み込み待ち')
            self.gate_label.clear()
            self.prompt.clear()
            self.prompt.setToolTip('')
            self.caption.hide()
            return
        if self.isVisible():
            session=getattr(self.ctl,'pose_session',None)
            caption=session.latest_caption() if session else None
            self.caption.setVisible(bool(session and session.recognize and not self.graph.compact))
            self.caption.setText('認識：'+(caption['text']+('（翻訳失敗・原文）' if caption.get('translation_error') else '') if caption else '待機中'))
            info=(session.latest_behavior() if session else None) or {}
            adapter=getattr(self.ctl,'idle_return',None)
            reason=adapter.unavailable_reason() if adapter and adapter.mode()!='off' and not adapter.active else ''
            behavior_label='待機（'+reason_label(reason,self.ctl)+'）' if reason else format_behavior(info,self.ctl) if info else ''
            if info or reason:
                timing=' / '.join(f'{BEHAVIOR_TIMES[k]} {v:.2f}秒' for k,v in info.get('metrics',{}).items() if k in BEHAVIOR_TIMES and type(v) in (int,float))
                detail=' ｜ '.join(x for x in (behavior_label, '次：'+info['next_prompt'] if info.get('next_prompt') else '',timing) if x)
                self.caption.setText(self.caption.text()+'\n'+detail)
                tip='\n'.join(x for x in (caption.get('original_text','') if caption else '', '目的：'+info['goal'] if info.get('goal') else '',detail) if x)
                self.caption.setToolTip(tip);self.header.setToolTip(tip)
            else:
                self.caption.setToolTip(caption.get('original_text','') if caption else '');self.header.setToolTip('')
            motion = state.get('motion')
            display, original = self.prompts.current(state, not self.graph.compact)
            prompt = f'プロンプト：{display}' if display else ''
            title = motion or '待機・自由動作'
            self.header.setText('直近60秒    '+title+(' ｜ '+behavior_label if behavior_label else ''))
            if isinstance(getattr(self.ctl,'diagnostic_history',None),DiagnosticHistory):
                gate=self.ctl.diagnostic_history.latest_gate
                blocked=gate.get('start_blocked');stale=gate.get('pose_stale')
                def flag(value):return '—' if value is None else 'ON' if value else 'OFF'
                diagnostic='描画：'+str(getattr(self.ctl,'draw_mode','raf'))+' ｜ 新規動作不可：'+flag(blocked)+' ｜ 姿勢通知途絶：'+flag(stale)
                if blocked:diagnostic+='（'+reason_label(gate.get('reason'),self.ctl)+'）'
                if adapter:
                    diagnostic+=' ｜ 状態：'+str(getattr(adapter,'phase','?'))+' ｜ Rev：'+str(getattr(adapter,'seq','?'))+'/'+str(info.get('revision','—'))
                if 'recognition_id' in info:
                    diagnostic+=' ｜ 認識#'+str(info['recognition_id'])+'：'+(reason_label(info['recognition_reason'],self.ctl) if info.get('recognition_reason') else '採用可能')
                self.gate_label.setText(diagnostic)
                self.gate_label.setToolTip(diagnostic)
            if self.prompt.text() != prompt:
                self.prompt.setText(prompt)
            tooltip = '<qt>原文　'+html.escape(original)+'</qt>' if original else ''
            if self.prompt.toolTip() != tooltip:
                self.prompt.setToolTip(tooltip)
        # Only one outstanding request. Never block Qt waiting for WebChannel.
        if self.pending is None:
            self.pending = self.ctl.submit('get_body_pose')
            self.pending.add_done_callback(self.arrived.emit)

    def receive(self, future):
        if future is not self.pending or not self.timer.isActive():
            return
        self.pending = None
        if future.cancelled() or future.exception() is not None:
            return
        result = future.result()
        if not result.get('ok') or not result.get('pose'):
            return
        now = time.monotonic()
        pose = result['pose']
        dt = now-self.graph.samples[-1][0] if self.graph.samples else 0
        values = measure(pose, self.previous, dt)
        self.previous = pose
        self.graph.samples.append((now, values))
        self.graph.update()
