"""Small, font-independent vector icons for native board controls."""
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

_PATHS = {
    'play': '<path d="M7 4l13 8-13 8z" fill="currentColor" stroke="none"/>',
    'pause': '<path d="M8 5v14M16 5v14" stroke-width="3.5"/>',
    'stop': '<rect x="6" y="6" width="12" height="12" rx="1" fill="currentColor" stroke="none"/>',
    'repeat': '<path d="m17 2 4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4m14-1v2a3 3 0 0 1-3 3H3"/>',
    'volume': '<path d="M3 9v6h4l5 4V5L7 9zM16 9a4 4 0 0 1 0 6m2-9a8 8 0 0 1 0 12"/>',
    'mute': '<path d="M3 9v6h4l5 4V5L7 9zM16 9l6 6m0-6-6 6"/>',
    'close': '<path d="m6 6 12 12M18 6 6 18"/>',
}


def vector_icon(name, color='#f1f3f5', checked_color=None):
    icon = QIcon()
    for state, tint in ((QIcon.State.Off, color), (QIcon.State.On, checked_color or color)):
        for mode, shade in ((QIcon.Mode.Normal, tint), (QIcon.Mode.Active, tint), (QIcon.Mode.Disabled, '#777d85')):
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{shade}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + _PATHS[name].replace('currentColor', shade) + '</svg>')
            # Multiple raster sizes preserve crisp edges on high-DPI screens.
            for size in (24, 48):
                renderer = QSvgRenderer(QByteArray(svg.encode()))
                if renderer.isValid():
                    pix = QPixmap(size, size)
                    pix.fill(Qt.GlobalColor.transparent)
                    painter = QPainter(pix)
                    renderer.render(painter)
                    painter.end()
                    icon.addPixmap(pix, mode, state)
    return icon
