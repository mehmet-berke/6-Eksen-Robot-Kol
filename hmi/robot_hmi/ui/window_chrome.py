"""Çerçevesiz pencere: sağ üstte küçült / büyüt / kapat düğmeleri (Windows sırası), sürükleme ve kenardan
boyutlandırma.

Üst bar başlık çubuğu olarak da çalışır: boş yerinden sürüklenir, çift tıklanınca büyür/küçülür.
Taşıma ve boyutlandırma işletim sisteminin kendi işlemiyle yapılır (QWindow.startSystemMove /
startSystemResize): Windows'ta ekran kenarına yaslama (snap) çalışmaya devam eder.

Güvenlik: hiçbir olay yutulmaz; yalnız üst barın boş alanındaki sol tık ve pencere kenarındaki
ince tutamaklar kullanılır. E-STOP / STOP düğmeleri bu alanların dışındadır.
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from . import theme

GRIP = 5            # kenar tutamağının kalınlığı (px)
DOT = 13            # düğme çapı
GAP = 8


class _Dot(QWidget):
    """Tek pencere düğmesi: renkli daire; grubun üzerine gelince simgesi görünür."""
    clicked = Signal()

    def __init__(self, color: str, glyph: str, tip: str):
        super().__init__()
        self.color, self.glyph = color, glyph
        self.hover = False
        self.active = True
        self.setFixedSize(QSize(DOT, DOT))
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, ev):  # noqa: N802
        ev.accept()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()
        ev.accept()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        ev.accept()                      # başlık çubuğuna geçip pencereyi büyütmesin

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, DOT - 1, DOT - 1)
        fill = QColor(self.color if (self.active or self.hover) else theme.WIN_IDLE)
        p.setBrush(fill)
        edge = QColor(0, 0, 0, 60)
        p.setPen(QPen(edge, 0.8))
        p.drawEllipse(r)
        if self.hover:
            pen = QPen(QColor(theme.WIN_GLYPH), 1.4)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            c = QPointF(DOT / 2, DOT / 2)
            k = 3.0
            if self.glyph == "close":
                p.drawLine(c + QPointF(-k, -k), c + QPointF(k, k))
                p.drawLine(c + QPointF(-k, k), c + QPointF(k, -k))
            elif self.glyph == "min":
                p.drawLine(c + QPointF(-k - 0.5, 0), c + QPointF(k + 0.5, 0))
            else:
                p.drawLine(c + QPointF(-k - 0.5, 0), c + QPointF(k + 0.5, 0))
                p.drawLine(c + QPointF(0, -k - 0.5), c + QPointF(0, k + 0.5))


class TrafficLights(QWidget):
    """Küçült · büyüt · kapat (soldan sağa, Windows sırası: kapat en sağda). Üst barın sağ ucunda durur."""

    def __init__(self, window: QWidget):
        super().__init__()
        self.win = window
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 2, 0)
        lay.setSpacing(GAP)
        self.btn_close = _Dot(theme.WIN_CLOSE, "close", "Kapat")
        self.btn_min = _Dot(theme.WIN_MIN, "min", "Küçült")
        self.btn_max = _Dot(theme.WIN_MAX, "max", "Büyüt / eski boyut")
        self.dots = (self.btn_min, self.btn_max, self.btn_close)
        for d in self.dots:
            lay.addWidget(d)
        self.btn_close.clicked.connect(window.close)
        self.btn_min.clicked.connect(window.showMinimized)
        self.btn_max.clicked.connect(lambda: toggle_maximized(window))
        self.setAttribute(Qt.WA_Hover, True)

    def event(self, ev):
        t = ev.type()
        if t in (QEvent.HoverEnter, QEvent.HoverLeave):
            on = t == QEvent.HoverEnter
            for d in self.dots:
                d.hover = on
                d.update()
        return super().event(ev)

    def set_active(self, on: bool):
        for d in self.dots:
            d.active = on
            d.update()


def toggle_maximized(win: QWidget):
    if win.isMaximized() or win.isFullScreen():
        win.showNormal()
    else:
        win.showMaximized()


class _Grip(QWidget):
    """Pencere kenarında görünmez boyutlandırma tutamağı."""

    def __init__(self, win: QWidget, edges: Qt.Edges, cursor: Qt.CursorShape):
        super().__init__(win)
        self.win, self.edges = win, edges
        self.setCursor(cursor)
        self.setAttribute(Qt.WA_NoSystemBackground, True)

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton and self.win.windowHandle() is not None:
            self.win.windowHandle().startSystemResize(self.edges)
        ev.accept()


class WindowChrome(QObject):
    """Çerçevesiz ana pencereye başlık çubuğu davranışı ve kenar tutamakları ekler."""

    def __init__(self, win: QWidget, titlebar: QWidget):
        super().__init__(win)
        self.win, self.bar = win, titlebar
        titlebar.installEventFilter(self)
        win.installEventFilter(self)
        E = Qt.Edge
        self.grips = [
            _Grip(win, E.LeftEdge, Qt.SizeHorCursor),
            _Grip(win, E.RightEdge, Qt.SizeHorCursor),
            _Grip(win, E.TopEdge, Qt.SizeVerCursor),
            _Grip(win, E.BottomEdge, Qt.SizeVerCursor),
            _Grip(win, E.TopEdge | E.LeftEdge, Qt.SizeFDiagCursor),
            _Grip(win, E.BottomEdge | E.RightEdge, Qt.SizeFDiagCursor),
            _Grip(win, E.TopEdge | E.RightEdge, Qt.SizeBDiagCursor),
            _Grip(win, E.BottomEdge | E.LeftEdge, Qt.SizeBDiagCursor),
        ]
        self.lights: TrafficLights | None = None
        self._layout_grips()

    def eventFilter(self, obj, ev):  # noqa: N802
        t = ev.type()
        if obj is self.win:
            if t in (QEvent.Resize, QEvent.WindowStateChange, QEvent.Show):
                self._layout_grips()
            elif t in (QEvent.WindowActivate, QEvent.WindowDeactivate) and self.lights is not None:
                self.lights.set_active(t == QEvent.WindowActivate)
            return False
        if obj is self.bar:
            if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
                h = self.win.windowHandle()
                if h is not None and not self.win.isFullScreen():
                    h.startSystemMove()
            elif t == QEvent.MouseButtonDblClick and ev.button() == Qt.LeftButton:
                toggle_maximized(self.win)
        return False

    def _layout_grips(self):
        w, h = self.win.width(), self.win.height()
        show = not (self.win.isMaximized() or self.win.isFullScreen())
        g, c = GRIP, GRIP * 2
        rects = [(0, c, g, h - 2 * c), (w - g, c, g, h - 2 * c), (c, 0, w - 2 * c, g), (c, h - g, w - 2 * c, g),
                 (0, 0, c, c), (w - c, h - c, c, c), (w - c, 0, c, c), (0, h - c, c, c)]
        for grip, (x, y, gw, gh) in zip(self.grips, rects):
            grip.setGeometry(x, y, max(gw, 0), max(gh, 0))
            grip.setVisible(show)
            if show:
                grip.raise_()


def frameless_flags() -> Qt.WindowFlags:
    return (Qt.Window | Qt.FramelessWindowHint | Qt.WindowSystemMenuHint
            | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)


def polish_native(win: QWidget):
    """Windows 11: yuvarlak köşe ve sistem gölgesi; görev çubuğundan küçültme. Başka yerde etkisiz."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = wintypes.HWND(int(win.winId()))
        dwm = ctypes.windll.dwmapi
        pref = ctypes.c_int(2)                                    # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))

        class MARGINS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]
        dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 1, 0)))
        u32 = ctypes.windll.user32
        GWL_STYLE, WS_MINIMIZEBOX, WS_SYSMENU = -16, 0x00020000, 0x00080000
        get = getattr(u32, "GetWindowLongPtrW", u32.GetWindowLongW)
        put = getattr(u32, "SetWindowLongPtrW", u32.SetWindowLongW)
        put(hwnd, GWL_STYLE, get(hwnd, GWL_STYLE) | WS_MINIMIZEBOX | WS_SYSMENU)
    except Exception:       # eski Windows ya da yetki: çerçevesiz pencere yine çalışır
        pass
