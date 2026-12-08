from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QColor,QFont

def draw_timestamp(painter,area,stamp):
    if not stamp:return
    font=QFont('monospace');size=max(8,round(area.width()*.023));font.setPixelSize(size);painter.setFont(font)
    fm=painter.fontMetrics()
    if fm.horizontalAdvance(stamp)+12>area.width():
        font.setPixelSize(max(6,int(size*(area.width()-12)/max(1,fm.horizontalAdvance(stamp)))));painter.setFont(font);fm=painter.fontMetrics()
    w=min(area.width(),fm.horizontalAdvance(stamp)+12);h=fm.height()+8
    rect=QRectF(max(area.left(),area.right()-w-5),max(area.top(),area.bottom()-h-5),w,h)
    painter.fillRect(rect,QColor(0,0,0,190));painter.setPen(QColor('white'));painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,stamp)

