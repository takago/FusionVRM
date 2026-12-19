"""Shared native window controls for floating panels and dialogs."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


def request_native_move(window):
    """Ask the window manager to move at the original pointer press."""
    handle = window.windowHandle()
    return bool(handle is not None and handle.startSystemMove())


def request_native_resize(window, left, top):
    """Ask the window manager to resize from the selected corner."""
    edges = (Qt.Edge.LeftEdge if left else Qt.Edge.RightEdge) | (Qt.Edge.TopEdge if top else Qt.Edge.BottomEdge)
    handle = window.windowHandle()
    return bool(handle is not None and handle.startSystemResize(edges))


class CornerGrip(QWidget):
    def __init__(self, board, left, top):
        super().__init__(board);self.board=board;self.left=left;self.top=top;self.start=None
        self.setFixedSize(18,18);self.setCursor(Qt.CursorShape.SizeFDiagCursor if left==top else Qt.CursorShape.SizeBDiagCursor)
        self.setMouseTracking(True)
    def enterEvent(self,event):self.update();super().enterEvent(event)
    def leaveEvent(self,event):self.update();super().leaveEvent(event)
    def grip_color(self):
        return QColor(220,240,250,220 if self.underMouse() else 110)
    def paintEvent(self,event):
        painter=QPainter(self);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(0 if self.left else self.width(),0 if self.top else self.height())
        painter.scale(1 if self.left else -1,1 if self.top else -1)
        pen=QPen(self.grip_color(),1.25)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap);painter.setPen(pen)
        for n in (9,13,17):painter.drawLine(3,n,n,3)
    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return
        self.start=None
        if request_native_resize(self.board, self.left, self.top):event.accept();return
        self.start=(event.globalPosition().toPoint(),self.board.geometry());event.accept()
    def mouseMoveEvent(self,event):
        if self.start is None or not event.buttons() & Qt.MouseButton.LeftButton:return
        point,r=self.start;delta=event.globalPosition().toPoint()-point
        w=max(self.board.minimumWidth(),r.width()+(-delta.x() if self.left else delta.x()))
        h=max(self.board.minimumHeight(),r.height()+(-delta.y() if self.top else delta.y()))
        self.board.setGeometry(r.x()+r.width()-w if self.left else r.x(),r.y()+r.height()-h if self.top else r.y(),w,h);event.accept()
    def mouseReleaseEvent(self,event):self.start=None;event.accept()

def position_grips(window):
    for grip in getattr(window, 'grips', []):
        grip.move(0 if grip.left else window.width()-grip.width(),
                  0 if grip.top else window.height()-grip.height())
        grip.raise_()


def show_dialog(dialog):
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()


def cached_dialog(owner, attribute, factory):
    dialog = getattr(owner, attribute, None)
    if dialog is None:
        dialog = factory()
        setattr(owner, attribute, dialog)
    return dialog
