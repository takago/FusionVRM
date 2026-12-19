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
    'sun': '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
    'moon': '<path d="M20 15A8.5 8.5 0 0 1 9 4a8.5 8.5 0 1 0 11 11Z"/>',
    'send': '<path d="M12 20V4m-7 7 7-7 7 7"/>',
    'copy': '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    'more': '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3.5"/>',
    'switch': '<path d="M4 8h16l-4-4M20 16H4l4 4"/>',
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
