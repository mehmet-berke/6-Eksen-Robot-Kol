"""Çizgi ikonlar: küçük SVG'ler (QtSvg ile), tema rengine boyanır."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_P = {
    "control": '<circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/>'
               '<circle cx="12" cy="12" r="8"/>',
    "program": '<path d="M8 6h13M8 12h13M8 18h13"/><path d="M3 6l1.5 1.5L3 9M3 12h.01M3 18h.01"/>',
    "monitor": '<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>',
    "events": '<path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8'
                'l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5'
                ' 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3'
                'a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1'
                'a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0'
                ' 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1'
                ' 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "alert": '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
             '<path d="M12 9v4M12 17h.01"/>',
    "play": '<path d="M6 4l14 8-14 8z"/>',
    "pause": '<path d="M7 4h3v16H7zM14 4h3v16h-3z"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="1"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "trash": '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
    "up": '<path d="M12 19V5M5 12l7-7 7 7"/>',
    "down": '<path d="M12 5v14M19 12l-7 7-7-7"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "save": '<path d="M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8M7 21v-7h10v7"/>',
    "file": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>',
    "record": '<circle cx="12" cy="12" r="7"/>',
    "power": '<path d="M18.4 6.6a9 9 0 1 1-12.8 0M12 2v10"/>',
    "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
    "plug": '<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>',
    "check": '<path d="M5 12l5 5L20 7"/>',
    "teach": '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3"/>',
    "undo": '<path d="M3 7v6h6"/><path d="M3.5 13a9 9 0 1 0 2.6-7.1L3 9"/>',
    "calib": '<path d="M3 20h18"/><path d="M6 20v-4M10 20v-7M14 20v-5M18 20v-9"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6"/>'
            '<path d="M12 17h.01"/>',
    "redo": '<path d="M21 7v6h-6"/><path d="M20.5 13a9 9 0 1 1-2.6-7.1L21 9"/>',
}


@lru_cache(maxsize=256)
def pixmap(name: str, color: str = "#9ba4ae", size: int = 20, stroke: float = 1.8) -> QPixmap:
    fill = "currentColor" if name in ("play", "pause", "stop", "record") else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" stroke="{color}" '
           f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" color="{color}">'
           f'{_P[name]}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    img = QImage(size * 2, size * 2, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, size * 2, size * 2))
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(2.0)
    return pm


def icon(name: str, color: str = "#9ba4ae", active: str | None = None, size: int = 20) -> QIcon:
    ic = QIcon(pixmap(name, color, size))
    if active:
        ic.addPixmap(pixmap(name, active, size), QIcon.Normal, QIcon.On)
        ic.addPixmap(pixmap(name, active, size), QIcon.Active, QIcon.Off)
    return ic


def app_icon() -> QIcon:
    """Uygulama simgesi: koyu zemin üstünde çelik mavisi 3 eklemli kol."""
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(QPixmap.fromImage(render_app_icon(s)))
    return ic


def render_app_icon(s: int) -> QImage:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QBrush, QPen
    img = QImage(s, s, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    k = s / 64.0
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1a2129"))
    p.drawRoundedRect(QRectF(1 * k, 1 * k, 62 * k, 62 * k), 14 * k, 14 * k)
    steel, acc = QColor("#c9d1da"), QColor("#5aa2e0")
    p.setBrush(steel)
    p.drawRoundedRect(QRectF(14 * k, 50 * k, 26 * k, 6 * k), 2 * k, 2 * k)
    pen = QPen(steel, 7 * k, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    pts = [QPointF(27 * k, 48 * k), QPointF(22 * k, 26 * k), QPointF(46 * k, 16 * k)]
    p.drawLine(pts[0], pts[1]); p.drawLine(pts[1], pts[2])
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(acc))
    for c, r in ((pts[0], 5.5), (pts[1], 5), (pts[2], 4)):
        p.drawEllipse(c, r * k, r * k)
    p.setPen(QPen(acc, 3 * k, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(46 * k, 16 * k), QPointF(52 * k, 24 * k))
    p.end()
    return img
