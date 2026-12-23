"""Çizgi ikonlar: küçük SVG'ler (QtSvg ile), tema rengine boyanır.

Kurallar (tasarım sistemi):
- Glif 24x24 kutuda, canlı alan 20px (2px kenar payı), optik merkezde.
- Çizgi kalınlığı CİHAZDA sabit 1.5px: viewBox birimi olduğu için boyutla ölçeklenir
  (`stroke = STROKE_PX * 24 / size`), yoksa 16px'te 1.2px, 22px'te 1.65px olurdu.
- Pixmap gerçek `devicePixelRatio` ile üretilir (%125/%150 Windows ölçeğinde bulanıklaşmasın).
- Varsayılan renk temadan gelir; dosyada sert kodlanmış renk yoktur.
"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import theme

STROKE_PX = 1.5   # cihaz pikseli cinsinden çizgi kalınlığı

_P = {
    # Kontrol: joystick (gezinme ailesinde daireden ayrışsın diye silüet farklı)
    "control": '<path d="M12 4v7"/><circle cx="12" cy="13.5" r="3.2"/>'
               '<path d="M6 20h12"/><circle cx="12" cy="4" r="2"/>',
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
    "warning": '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
               '<path d="M12 9v4M12 17h.01"/>',
    "play": '<path d="M5 4l14 8-14 8z"/>',
    # Kuru koşu / önizleme: komut göndermez, bu yüzden Başlat ile aynı glif OLMAZ
    "preview": '<path d="M2 12s3.8-6 10-6 10 6 10 6-3.8 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.6"/>',
    "pause": '<path d="M7 4h3v16H7zM14 4h3v16h-3z"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="1"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "trash": '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
    "up": '<path d="M12 19V5M5 12l7-7 7 7"/>',
    "down": '<path d="M12 5v14M19 12l-7 7-7-7"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "save": '<path d="M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8M7 21v-7h10v7"/>',
    "file": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
    "target": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2.5"/>'
              '<path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
    "record": '<circle cx="12" cy="12" r="7"/>',
    "estop": '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
    "link-off": '<path d="M9 7H7a5 5 0 0 0 0 10h2M15 7h2a5 5 0 0 1 3.5 8.5"/><path d="M4 4l16 16"/>',
    "motor": '<rect x="4" y="8" width="11" height="8" rx="1.5"/><path d="M15 11h3l2-2v6l-2-2h-3"/>'
             '<path d="M7 8V6M12 8V6"/>',
    "csv": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>'
           '<path d="M8 13h3M8 17h6M13 13h3"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4V4h11v1"/>',
    "power": '<path d="M18.4 6.6a9 9 0 1 1-12.8 0M12 2v10"/>',
    "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
    "plug": '<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>',
    "check": '<path d="M5 12l5 5L20 7"/>',
    "cross": '<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>',
    # Öğret: nokta kaydet (artı + nokta)
    "teach": '<circle cx="9" cy="12" r="2.5"/><path d="M17 8v8M13 12h8"/>',
    "undo": '<path d="M3 7v6h6"/><path d="M3.5 13a9 9 0 1 0 2.6-7.1L3 9"/>',
    "calib": '<path d="M3 20h18"/><path d="M6 20v-4M10 20v-7M14 20v-5M18 20v-9"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6"/>'
            '<path d="M12 17h.01"/>',
    "redo": '<path d="M21 7v6h-6"/><path d="M20.5 13a9 9 0 1 1-2.6-7.1L21 9"/>',
}


_ALIAS = {"alert": "warning"}
NAMES = tuple(sorted(_P))          # testler ve denetim için ikon kataloğu

# QtAwesome varsa ikonlar Phosphor setinden gelir (MIT, tutarlı ince çizgi); yoksa yukarıdaki
# SVG çizimleri kullanılır. Ad kataloğu (NAMES) ve çağıran kod iki durumda da aynıdır.
# Oynatma glifleri dolu ("-fill"): küçük boyda ince çizgi üçgen zor seçiliyordu.
QTA = {
    "control": "ph.game-controller", "program": "ph.list-numbers", "monitor": "ph.chart-line",
    "events": "ph.bell", "settings": "ph.gear", "warning": "ph.warning", "play": "ph.play-fill",
    "preview": "ph.eye", "pause": "ph.pause-fill", "stop": "ph.stop-fill", "plus": "ph.plus",
    "trash": "ph.trash", "up": "ph.arrow-up", "down": "ph.arrow-down", "folder": "ph.folder-open",
    "save": "ph.floppy-disk", "file": "ph.file", "target": "ph.crosshair", "record": "ph.record-fill",
    "estop": "ph.warning-octagon", "link-off": "ph.link-break", "motor": "ph.gear-six",
    "csv": "ph.file-text", "info": "ph.info", "clock": "ph.clock", "search": "ph.magnifying-glass",
    "copy": "ph.copy", "power": "ph.power", "home": "ph.house", "plug": "ph.link", "check": "ph.check",
    "cross": "ph.x-circle",
    "teach": "ph.map-pin", "undo": "ph.arrow-counter-clockwise", "calib": "ph.ruler",
    "help": "ph.question", "redo": "ph.arrow-clockwise",
}


def _qta():
    """qtawesome modülü ya da None. QtPy başka bir Qt bağlamasını (PyQt5/6) seçmesin."""
    try:
        import os
        os.environ.setdefault("QT_API", "pyside6")
        import qtawesome
        return qtawesome
    except Exception:
        return None


def backend() -> str:
    return "qtawesome" if _qta() is not None else "svg"


def device_ratio() -> float:
    """Ekranın gerçek piksel oranı (2.0 varsayımı %125/%150 ölçekte bulanıklaştırıyordu)."""
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            r = float(app.devicePixelRatio())
            if r > 0:
                return min(4.0, max(1.0, round(r * 2) / 2))
    except Exception:
        pass
    return 2.0


def _render_qta(name: str, color: str, px: int, ratio: float) -> QPixmap | None:
    qta = _qta()
    key = QTA.get(_ALIAS.get(name, name))
    if qta is None or key is None:
        return None
    try:
        from PySide6.QtCore import QSize
        pm = qta.icon(key, color=color).pixmap(QSize(px, px))
    except Exception:
        return None
    if pm.isNull():
        return None
    pm.setDevicePixelRatio(ratio)
    return pm


@lru_cache(maxsize=512)
def _render(name: str, color: str, size: int, stroke: float, ratio: float) -> QPixmap:
    font_pm = _render_qta(name, color, max(1, int(round(size * ratio))), ratio)
    if font_pm is not None:
        return font_pm
    fill = "currentColor" if name in ("play", "pause", "stop", "record") else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" stroke="{color}" '
           f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" color="{color}">'
           f'{_P[_ALIAS.get(name, name)]}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    px = max(1, int(round(size * ratio)))
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, px, px))
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    return pm


def pixmap(name: str, color: str | None = None, size: int = 20, stroke: float | None = None) -> QPixmap:
    """İkonu cihazda sabit çizgi kalınlığıyla üretir. `stroke` verilirse viewBox birimi sayılır."""
    width = stroke if stroke is not None else STROKE_PX * 24.0 / max(1, size)
    return _render(name, color or theme.TEXT_DIM, size, round(width, 3), device_ratio())


def icon(name: str, color: str | None = None, active: str | None = None, size: int = 20) -> QIcon:
    ic = QIcon(pixmap(name, color, size))
    if active:
        ic.addPixmap(pixmap(name, active, size), QIcon.Normal, QIcon.On)
        ic.addPixmap(pixmap(name, active, size), QIcon.Active, QIcon.Off)
    return ic


SPIN_KEY = "ph.circle-notch"


def spin_icon(widget, color: str | None = None) -> QIcon:
    """Dönen "çalışıyor" ikonu (QtAwesome Spin animasyonu, v1.12). QtAwesome yoksa durağan saat ikonu.

    Animasyon `widget`'ı ~60 Hz yeniden çizer; iş bitince ikon değiştirilince durur.
    """
    qta = _qta()
    col = color or theme.TEXT
    if qta is not None:
        try:
            return qta.icon(SPIN_KEY, color=col, color_disabled=theme.TEXT_FAINT, animation=qta.Spin(widget))
        except Exception:
            pass
    return icon("clock", col)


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
    p.setBrush(QColor(theme.SURFACE))
    p.drawRoundedRect(QRectF(1 * k, 1 * k, 62 * k, 62 * k), 14 * k, 14 * k)
    steel, acc = QColor(theme.TEXT), QColor(theme.ACCENT)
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
