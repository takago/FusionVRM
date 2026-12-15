"""On-demand visualization of the renderer's normalized VRM pose."""
from collections import deque
import math
import threading
import html
from fusionvrm.motion.prompt_label import PromptLabel, japanese_text, translate_prompt
import time

from PySide6.QtCore import Qt, QTimer, QRectF, Signal, QSettings
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QQuaternion, QVector3D
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QWidget, QSizePolicy, QHBoxLayout, QPushButton, QSlider



ROWS = (
    ('腰の上下', 'cm', -15, 15, ('基準差',)),
    ('膝の曲がり', '°', 0, 180, ('左', '右')),
    ('胸の傾き', '°', -90, 90, ('前後', '左右')),
    ('上腕の高さ', '°', 0, 180, ('左', '右')),
    ('関節の平均角速度', '°/s', 0, 120, ('全身',)),
)
COLORS = ('#54dcce', '#ffb866')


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


def describe(values, detailed=False):
    (hip,), knees, (pitch, roll), arms, (speed,) = values
    parts = []
    if abs(pitch) > 120 and abs(roll) > 120:
        parts.append('上体が逆さ')
    elif abs(pitch) > 65 and abs(pitch) >= abs(roll):
        parts.append('うつ伏せ方向' if pitch > 0 else '仰向け方向')
    elif abs(roll) > max(20, abs(pitch)):
        parts.append('左に傾く' if roll > 0 else '右に傾く')
    elif abs(pitch) > 20:
        parts.append('前傾' if pitch > 0 else '後傾')
    if min(knees) > 45 and hip < -8:
        parts.append('腰を落としている')
    elif max(knees) > 55:
        parts.append(('両膝' if min(knees)>55 else '左膝' if knees[0]>55 else '右膝')+'を曲げている')
    if max(arms) > 75:
        parts.append(('両腕' if min(arms)>75 else '左腕' if arms[0]>75 else '右腕')+'を上げている')
    if not parts and speed is not None and speed >= 35:
        parts.append('身体を動かしている')
    if not parts:
        parts.append('上体は直立' if abs(hip)<8 else '腰の位置が低い' if hip<0 else '腰の位置が高い')
    text = '・'.join(parts[:3])
    if detailed:
        text += f' ｜ 腰 {hip:+.0f}cm　膝 左{knees[0]:.0f}° 右{knees[1]:.0f}°'
        if speed is not None:
            text += f'　関節 {speed:.0f}°/s'
    return text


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
        self.setMinimumSize(610, 405)

    def paintEvent(self, event):
        now = time.monotonic()
        while self.samples and self.samples[0][0] < now-60:
            self.samples.popleft()
        painter = QPainter(self)
        rows = (0, 2, 4) if self.compact else range(len(ROWS))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, width = 165, self.width()-198
        height = (self.height()-32)/len(rows)
        for row_index, i in enumerate(rows):
            title, unit, low, high, labels = ROWS[i]
            top = 12+row_index*height
            h = height-19
            series = [(t, values[i]) for t, values in self.samples]
            if i in (0, 2, 4):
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
            for value in (high, (low+high)/2, low):
                y = int(top+h*(high-value)/(high-low))
                painter.setPen(QColor('#52677c' if value==0 else '#2b4057'))
                painter.drawLine(left, y, left+width, y)
                painter.setPen(QColor('#adbed0'))
                painter.drawText(QRectF(left-39,y-10,34,20), Qt.AlignRight|Qt.AlignVCenter, f'{value:g}')
            for k, label in enumerate(labels):
                color = QColor(COLORS[k])
                painter.setPen(color)
                last = series[-1][1][k] if series and now-series[-1][0]<.5 else None
                text = '—' if last is None else f'{last:.1f}{unit}'
                painter.drawText(12, int(top+34+18*k), f'{label}  {text}')
                line = QPainterPath()
                before = None
                for t, row in series:
                    if row[k] is None:
                        before = None
                        continue
                    x = left+width*(1-(now-t)/60)
                    y = top+h*(high-row[k])/(high-low)
                    if before is None or t-before > .4:
                        line.moveTo(x,y)
                    else:
                        line.lineTo(x,y)
                    before = t
                painter.setPen(QPen(color, 1.6))
                painter.drawPath(line)
        painter.end()


class MotionMonitor(QDialog):
    arrived = Signal(object)
    translated = Signal(str, str)

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle('モーションモニター — FusionVRM')
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setSizeGripEnabled(True)
        self.settings = QSettings('FusionVRM', 'MotionMonitor')
        self.caption = 'off'
        self.last_text = self.candidate = ''
        self.since = self.last_good = self.last_emit = 0.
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
        self.translated.connect(self.remember_translation, Qt.QueuedConnection)
        self.translations = {}
        self.translating = None
        self.prompt = QLabel()
        for label in (self.header, self.prompt):
            label.setTextFormat(Qt.PlainText)
        self.prompt.setWordWrap(True)
        self.prompt.setMinimumWidth(0)
        self.prompt.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.prompt.setFixedHeight(self.fontMetrics().lineSpacing()*3+10)
        self.prompt.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for widget in (self.header, self.graph, self.prompt):
            layout.addWidget(widget, 1 if widget is self.graph else 0)
        self.toggle.toggled.connect(self.compact)
        self.toggle.setChecked(self.settings.value('compact',False,type=bool))
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)
        self.arrived.connect(self.receive, Qt.QueuedConnection)
        self.pending = self.previous = self.model = None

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
        self.graph.setMinimumSize(*((370,240) if on else (610,405)))
        self.layout().activate()
        self.resize(*((435,345) if on else (850,635)))
        self.settings.setValue('compact',on)
        self.graph.update()

    def publish(self, text):
        if text != self.last_text:
            self.ctl.dispatch.emit(dict(op='pose_caption',text=text))
            self.last_text = text

    def set_caption(self, mode):
        self.caption = mode
        self.candidate = ''
        self.publish('')
        if mode != 'off':
            if not self.timer.isActive():
                self.timer.start()
                self.poll()
        elif not self.isVisible():
            self.stop_sampling()

    def stop_sampling(self):
        self.timer.stop()
        self.pending = self.previous = None
        self.graph.samples.clear()

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()
        self.poll()

    def hideEvent(self, event):
        if self.caption == 'off':
            self.stop_sampling()
        super().hideEvent(event)

    def remember_translation(self, original, ja):
        self.translating = None
        if len(self.translations) >= 64:
            self.translations.pop(next(iter(self.translations)))
        # An unavailable backend must not trigger a new request every 100 ms.
        self.translations[original] = (ja, time.monotonic())

    def display_text(self, info):
        if isinstance(info, PromptLabel):
            return info.japanese, info.original
        if not info or not isinstance(info, str):
            return '', ''
        if japanese_text(info):
            return info, info
        cached = self.translations.get(info)
        if cached and (cached[0] or time.monotonic()-cached[1] < 30):
            return cached[0] or info, info
        cfg = getattr(self.parent(), 'auto_cfg', None)
        llm = cfg.get('llm', {}) if isinstance(cfg, dict) else {}
        if not llm.get('enabled') or not llm.get('model','').strip():
            return info, info
        if self.translating is None and not self.graph.compact:
            self.translating = info
            settings = dict(llm)
            def translate():
                try:
                    text = translate_prompt(info, settings)
                except Exception:
                    text = ''
                # Only cache the result. The next poll selects the active clip.
                try:
                    self.translated.emit(info, text)
                except RuntimeError:
                    pass  # Window already destroyed.
            threading.Thread(target=translate, daemon=True).start()
        return ('日本語に翻訳中…' if self.translating == info else info), info

    def poll(self):
        state = self.ctl.snapshot()
        model = state.get('model') if state.get('ready') else None
        if self.model != model or time.monotonic()-self.last_good > .6:
            self.publish('')
            self.candidate = ''
        if self.model != model:
            self.model = model
            self.graph.samples.clear()
            self.previous = self.pending = None
        if not self.graph.samples or time.monotonic()-self.graph.samples[-1][0] > .3:
            self.graph.update()
        if not model:
            self.header.setText('モデルの読み込み待ち')
            self.prompt.clear()
            self.prompt.setToolTip('')
            return
        if self.isVisible():
            motion = state.get('motion')
            ident = state.get('motion_id')
            info = self.ctl.playing_prompt(ident) if ident else None
            if not info:
                info = self.ctl.continuous_motion.playback_info(motion)
            display, original = self.display_text(info)
            prompt = f'生成プロンプト　{display}' if display else ''
            title = motion or '待機・自由動作'
            self.header.setText('直近60秒    '+title)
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
        self.last_good = now
        if self.caption != 'off':
            label = describe(values)
            if label != self.candidate:
                self.candidate, self.since = label, now
                if now-self.last_emit > .8:
                    self.publish('')
            elif now-self.since >= .28 and now-self.last_emit >= .28:
                self.publish(describe(values, self.caption=='detail'))
                self.last_emit = now
        self.previous = pose
        self.graph.samples.append((now, values))
        self.graph.update()
