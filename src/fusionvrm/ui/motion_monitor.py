"""On-demand visualization of the renderer's normalized VRM pose."""
from collections import deque
import math
import time

from PySide6.QtCore import Qt, QTimer, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QQuaternion, QVector3D
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QWidget, QSizePolicy

from fusionvrm.motion.music_dance import posture

ROWS = (
    ('腰の上下', 'cm', -15, 15, ('基準差',)),
    ('膝の曲がり', '°', 0, 180, ('左', '右')),
    ('胸の傾き', '°', -90, 90, ('前後', '左右')),
    ('上腕の高さ', '°', 0, 180, ('左', '右')),
    ('関節の平均角速度', '°/s', 0, 120, ('全身',)),
)
COLORS = ('#54dcce', '#ffb866')


def measure(pose, previous, dt):
    stats = posture(pose)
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
    return ((stats['hip_delta_cm'],), (stats['left_knee_deg'], stats['right_knee_deg']),
            tilt, (arm('left', 1), arm('right', -1)), (speed,))


class History(QWidget):
    def __init__(self):
        super().__init__()
        self.samples = deque(maxlen=600)
        self.setMinimumSize(610, 380)

    def paintEvent(self, event):
        now = time.monotonic()
        while self.samples and self.samples[0][0] < now-60:
            self.samples.popleft()
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#122134'))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, width = 165, self.width()-198
        height = (self.height()-32)/len(ROWS)
        for i, (title, unit, low, high, labels) in enumerate(ROWS):
            top = 12+i*height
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

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle('モーションモニター — FusionVRM')
        self.resize(850, 635)
        layout = QVBoxLayout(self)
        self.header = QLabel()
        self.graph = History()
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
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)
        self.arrived.connect(self.receive, Qt.QueuedConnection)
        self.pending = self.previous = self.model = None

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()
        self.poll()

    def hideEvent(self, event):
        self.timer.stop()
        self.pending = self.previous = None
        self.graph.samples.clear()
        super().hideEvent(event)

    def poll(self):
        state = self.ctl.snapshot()
        model = state.get('model') if state.get('ready') else None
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
        motion = state.get('motion')
        info = self.ctl.continuous_motion.playback_info(motion)
        prompt, decision = info or ('', None)
        title = motion or '待機・自由動作'
        if decision:
            reasons = [label for key,label in [('low','腰の低下'),('bent','両膝の曲がり')] if decision[key]]
            title = decision['move'] + ('   立位復帰（'+'・'.join(reasons)+'）' if reasons else '')
        self.header.setText('直近60秒    '+title)
        if self.prompt.text() != prompt:
            self.prompt.setText(prompt)
            self.prompt.setToolTip(prompt)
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
