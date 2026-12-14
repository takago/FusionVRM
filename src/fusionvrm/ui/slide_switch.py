"""Compact native, keyboard-accessible two-state slide switch."""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton


class SlideSwitch(QAbstractButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(64, 30)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(lambda _: self.update())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(.45)
        on = self.isChecked()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#247c65' if on else '#53616d'))
        p.drawRoundedRect(QRectF(2, 3, 60, 24), 12, 12)
        p.setBrush(QColor('#f8fafc'))
        p.drawEllipse(QRectF(40 if on else 5, 6, 18, 18))
        p.setPen(QColor('#ffffff'))
        p.drawText(QRectF(4 if on else 24, 3, 35, 24), Qt.AlignmentFlag.AlignCenter, 'ON' if on else 'OFF')
        if self.hasFocus():
            p.setPen(QPen(QColor('#aee8ff'), 1, Qt.PenStyle.DashLine));p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(1, 1, 62, 28), 13, 13)
        p.end()
