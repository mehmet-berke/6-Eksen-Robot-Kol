"""Hareketli arayüz parçaları (v1.13): nabız, tik çizimi, kenar parlaması, bildirimler, döngülü kol.

Hepsi QVariantAnimation ile, temanın renkleriyle çizilir; dışarıdan dosya (GIF) yüklenmez.

Güvenlik kuralları (fx.py ile aynı):
- E-STOP, STOP ve jog butonlarına hiçbir efekt takılmaz.
- Üste binen katmanlar fare olayı almaz (WA_TransparentForMouseEvents): altındaki düğme her zaman
  tıklanır. Yalnızca kendi düğmesi olan boş durum katmanı (EmptyArm) tıklanır.
- Animasyon hiçbir zaman hata fırlatmaz: Qt'nin sıfırlanırken yolladığı geçersiz değer atlanır
  (yakalanmayan hata kancası güvenlik gereği acil duruş gönderir).
"""
from __future__ import annotations

import math
import time
from collections import deque
from typing import Callable, Optional

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import icons, theme


def anim(parent: QObject, ms: int, on_value: Callable[[float], None], ease=QEasingCurve.OutCubic,
         start: float = 0.0, end: float = 1.0, loops: int = 1, name: str = "") -> QVariantAnimation:
    """Geçersiz değeri (None) atlayan küçük QVariantAnimation kurucusu."""
    a = QVariantAnimation(parent)
    if name:
        a.setObjectName(name)
    a.setDuration(ms)
    a.setEasingCurve(ease)
    a.setStartValue(float(start))
    a.setEndValue(float(end))
    a.setLoopCount(loops)

    def step(v):
        if v is None:
            return
        try:
            on_value(float(v))
        except RuntimeError:            # sahibi silinmiş widget: sessizce dur
            a.stop()
    a.valueChanged.connect(step)
    return a


def mix(a: str | QColor, b: str | QColor, k: float) -> QColor:
    ca, cb = QColor(a), QColor(b)
    k = max(0.0, min(1.0, k))
    return QColor(int(ca.red() + (cb.red() - ca.red()) * k), int(ca.green() + (cb.green() - ca.green()) * k),
                  int(ca.blue() + (cb.blue() - ca.blue()) * k), int(ca.alpha() + (cb.alpha() - ca.alpha()) * k))


# ==================================================================== tik çizimi
def tick_path(rect: QRectF) -> QPainterPath:
    w, h = rect.width(), rect.height()
    p = QPainterPath(QPointF(rect.left() + 0.2 * w, rect.top() + 0.53 * h))
    p.lineTo(rect.left() + 0.42 * w, rect.top() + 0.74 * h)
    p.lineTo(rect.left() + 0.80 * w, rect.top() + 0.30 * h)
    return p


def draw_tick(p: QPainter, rect: QRectF, progress: float, color: QColor, width: float):
    """Tik işaretini `progress` (0..1) oranında çizer: kalem yol boyunca ilerler."""
    path = tick_path(rect)
    total = path.length()
    if total <= 0 or progress <= 0:
        return
    pen = QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    pen.setDashPattern([total / width * min(1.0, progress), total / width * 2])
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def tick_pixmap(progress: float, color: str, size: int = 18, ring: bool = True) -> QPixmap:
    ratio = icons.device_ratio()
    px = max(1, int(round(size * ratio)))
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(1.5 * ratio, 1.5 * ratio, px - 3 * ratio, px - 3 * ratio)
    c = QColor(color)
    if ring:
        rc = QColor(c)
        rc.setAlphaF(0.25 + 0.55 * min(1.0, progress * 1.6))
        p.setPen(QPen(rc, 1.5 * ratio))
        p.drawEllipse(r)
    draw_tick(p, r, min(1.0, progress * 1.15), c, 2.0 * ratio)
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    return pm


def play_tick_icon(btn: QPushButton, color: str | None = None, hold_ms: int = 1300,
                   restore: Optional[QIcon] = None) -> QVariantAnimation:
    """Düğmenin ikonunda tik çizilir, `hold_ms` sonra eski ikon geri gelir."""
    col = color or theme.OK_LED
    old = restore if restore is not None else btn.icon()
    size = max(14, btn.iconSize().height())
    for a in btn.findChildren(QVariantAnimation, "fx_tick"):
        a.stop()
    a = anim(btn, 360, lambda k: btn.setIcon(QIcon(tick_pixmap(k, col, size))), name="fx_tick")
    a.finished.connect(lambda: QTimer.singleShot(hold_ms, lambda: _restore_icon(btn, old)))
    btn.setProperty("fx_tick_restore", old)
    a.start()
    return a


def _restore_icon(btn: QPushButton, icon: QIcon):
    try:
        if not any(a.state() == QVariantAnimation.Running for a in btn.findChildren(QVariantAnimation, "fx_tick")):
            btn.setIcon(icon)
    except RuntimeError:
        pass


class TickBadge(QWidget):
    """Yuvarlak rozet içinde kendini çizen tik (hazırlık adımı tamamlandığında)."""

    def __init__(self, size: int = 20, color: str | None = None, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._k = 0.0
        self._color = color or theme.OK_LED
        self._anim = anim(self, 420, self._set)
        self.setAccessibleName("Tamamlandı")

    def _set(self, k: float):
        self._k = k
        self.update()

    @property
    def progress(self) -> float:
        return self._k

    def play(self):
        self._anim.stop()
        self._anim.start()

    def reset(self):
        self._anim.stop()
        self._set(0.0)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        c = QColor(self._color)
        bg = QColor(theme.OK_DK)
        bg.setAlphaF(min(1.0, self._k * 2))
        p.setPen(QPen(mix(theme.BORDER, c, min(1.0, self._k * 2)), 1.2))
        p.setBrush(bg)
        p.drawEllipse(r)
        draw_tick(p, r.adjusted(2, 2, -2, -2), self._k, c, 2.0)
        p.end()


# ==================================================================== nabız noktası
class PulseDot(QWidget):
    """Durum noktası: renk yumuşak geçer, `beat()` ile çevresinden bir halka yayılıp söner."""

    BEAT_MS = 700
    BEAT_GAP_S = 3.0          # nabızlar arası en az süre: sürekli yeniden çizim işlemciyi yormasın (jog akıcılığı)

    def __init__(self, size: int = 7, color: str | None = None, parent=None):
        super().__init__(parent)
        self._size = size
        self._color = QColor(color or theme.IDLE_LED)
        self._from = QColor(self._color)
        self._to = QColor(self._color)
        self._beat = 0.0
        self._last_beat = -1e9
        self.setFixedSize(size + 6, size + 6)     # eski noktayla aynı yer: üst bar sığmaya devam etsin
        self._col_anim = anim(self, 260, self._col_step)
        self._beat_anim = anim(self, self.BEAT_MS, self._beat_step, ease=QEasingCurve.OutQuad)

    def _col_step(self, k: float):
        self._color = mix(self._from, self._to, k)
        self.update()

    def _beat_step(self, k: float):
        # 8 kademe yeter: her kare yeniden çizim yarı saydam üst barı ve pencereyi de boyatıyordu
        q = min(1.0, round(k * 8) / 8)
        if q == self._beat:
            return
        self._beat = q
        self.update()

    def set_color(self, c: QColor | str):
        c = QColor(c)
        if c == self._to:
            return
        self._from, self._to = QColor(self._color), c
        if self.isVisible():
            self._col_anim.stop()
            self._col_anim.start()
        else:
            self._color = QColor(c)
            self.update()

    def beat(self) -> bool:
        """Son nabızdan BEAT_GAP_S geçtiyse yenisini başlatır (40 Hz telemetri nabzı hızlandırmaz, ekranı
        sürekli yeniden çizdirmez)."""
        now = time.monotonic()
        if self._beat_anim.state() == QVariantAnimation.Running or now - self._last_beat < self.BEAT_GAP_S:
            return False
        self._last_beat = now
        self._beat_anim.start()
        return True

    @property
    def beating(self) -> bool:
        return self._beat_anim.state() == QVariantAnimation.Running

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self._size / 2
        if 0.0 < self._beat < 1.0:
            ring = QColor(self._color)
            ring.setAlphaF(0.55 * (1.0 - self._beat))
            p.setBrush(ring)
            rr = r + 3.0 * self._beat
            p.drawEllipse(c, rr, rr)
        halo = QColor(self._color)
        halo.setAlpha(55)
        p.setBrush(halo)
        p.drawEllipse(c, r + 2, r + 2)
        p.setBrush(self._color)
        p.drawEllipse(c, r - 0.5, r - 0.5)
        p.end()


# ==================================================================== kenar parlaması
class _Tracker(QObject):
    """Katmanı hedef widget'ın boyutunda tutar."""

    def __init__(self, overlay: "Overlay"):
        super().__init__(overlay)
        self.overlay = overlay

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() in (QEvent.Resize, QEvent.Move, QEvent.Show):
            self.overlay.sync()
        return False


class Overlay(QWidget):
    """Hedef widget'ın üstünde, onunla aynı boyutta duran katman. Varsayılan: fare olayı almaz."""

    def __init__(self, target: QWidget, inset: int = 0, mouse: bool = False):
        super().__init__(target)
        self.target = target
        self.inset = inset
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not mouse)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._tracker = _Tracker(self)
        target.installEventFilter(self._tracker)
        self.sync()

    def sync(self):
        self.setGeometry(self.target.rect().adjusted(self.inset, self.inset, -self.inset, -self.inset))
        self.raise_()


class BorderGlow(Overlay):
    """Hedefin kenarında renkli parlama: `flash()` bir kez, `pulse()` sürekli nabız (stop() ile biter)."""

    def __init__(self, target: QWidget, color: str, radius: float = theme.RADIUS_LG, inset: int = 0,
                 width: float = 2.0):
        super().__init__(target, inset)
        self.color = color
        self.radius = radius
        self.width_px = width
        self._lvl = 0.0
        self._loop = anim(self, 1100, self._set, ease=QEasingCurve.InOutSine, loops=-1)
        self._loop.setKeyValueAt(0.5, 1.0)
        self._loop.setEndValue(0.0)
        self._once = anim(self, 900, self._set, ease=QEasingCurve.OutQuad)
        self._once.setKeyValueAt(0.25, 1.0)
        self._once.setEndValue(0.0)
        self._once.finished.connect(self._done)
        self.hide()

    def _set(self, k: float):
        self._lvl = k
        self.update()

    def _done(self):
        if self._loop.state() != QVariantAnimation.Running:
            self.hide()

    @property
    def pulsing(self) -> bool:
        return self._loop.state() == QVariantAnimation.Running

    def flash(self, color: str | None = None, times: int = 1):
        if color:
            self.color = color
        self._loop.stop()
        self._once.setLoopCount(max(1, times))
        self.sync()
        self.show()
        self._once.stop()
        self._once.start()

    def pulse(self, color: str | None = None):
        if color:
            self.color = color
        if self.pulsing:
            return
        self._once.stop()
        self.sync()
        self.show()
        self._loop.start()

    def stop(self):
        if self.pulsing:
            self._loop.stop()
        self._set(0.0)
        self.hide()

    def paintEvent(self, _e):  # noqa: N802
        if self._lvl <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        for i, a in enumerate((0.85, 0.35, 0.15)):
            c = QColor(self.color)
            c.setAlphaF(a * self._lvl)
            p.setPen(QPen(c, self.width_px + i * 2.5))
            p.setBrush(Qt.NoBrush)
            d = i * 1.2
            p.drawRoundedRect(r.adjusted(d, d, -d, -d), max(2.0, self.radius - d), max(2.0, self.radius - d))
        p.end()


class RingOverlay(Overlay):
    """Düğmenin sağ ucunda küçük ilerleme halkası (Hedefe git, Home'a git). Fare olayı almaz."""

    def __init__(self, target: QWidget, size: int = 16):
        super().__init__(target)
        from . import addons
        self.ring = addons.ProgressRing(size=size, stroke=3, parent=self)
        self.ring.setRange(0, 100)
        self.ring.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._size = size
        self.hide()

    def sync(self):
        super().sync()
        ring = getattr(self, "ring", None)
        if ring is not None:
            ring.move(self.width() - self._size - 8, (self.height() - self._size) // 2)

    def set_fraction(self, frac: float):
        self.ring.setValue(int(round(max(0.0, min(1.0, frac)) * 100)))
        if not self.isVisible():
            self.sync()
            self.show()

    def finish(self, delay_ms: int = 600):
        self.ring.setValue(100)
        QTimer.singleShot(delay_ms, self._end)

    def _end(self):
        try:
            self.hide()
            self.ring.setValue(0)
        except RuntimeError:
            pass


# ==================================================================== bildirimler
class Toast(QWidget):
    """Tek bildirim: sağdan kayarak ve belirerek gelir, süresi dolunca söner."""

    W = 340

    def __init__(self, parent: QWidget, level: str, text: str, secs: float):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)     # altındaki düğmeleri kapatmaz
        self.level, self.text = level, text
        color, ic, _ = theme.level_info(level)
        self._color = QColor(color)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(theme.SPACE_3, theme.SPACE_2, theme.SPACE_3, theme.SPACE_2)
        lay.setSpacing(theme.SPACE_2)
        icon = QLabel()
        icon.setPixmap(icons.pixmap(ic, color, 16))
        lay.addWidget(icon, 0, Qt.AlignTop)
        self.lbl = QLabel(text)
        self.lbl.setWordWrap(True)
        self.lbl.setObjectName("toasttext")
        lay.addWidget(self.lbl, 1)
        self.setFixedWidth(self.W)
        self.adjustSize()
        self._fade = QGraphicsOpacityEffect(self)       # alt widget'lar (metin) da birlikte solar
        self._fade.setOpacity(0.0)
        self.setGraphicsEffect(self._fade)
        self._k = 0.0
        self._in = anim(self, 260, self._step)
        self._out = anim(self, 320, self._step, ease=QEasingCurve.InCubic, start=1.0, end=0.0)
        self._out.finished.connect(self.deleteLater)
        self._life = QTimer(self)
        self._life.setSingleShot(True)
        self._life.setInterval(int(secs * 1000))
        self._life.timeout.connect(self.dismiss)
        self.dx = 0.0

    def _step(self, k: float):
        self._k = k
        self._fade.setOpacity(max(0.0, min(1.0, k)))
        self.dx = (1.0 - k) * 40
        host = self.parentWidget()
        if isinstance(getattr(host, "toast_host", None), ToastHost):
            host.toast_host.layout_toasts()
        self.update()

    def start(self):
        self.show()
        self._in.start()
        self._life.start()

    def dismiss(self):
        if self._out.state() == QVariantAnimation.Running:
            return
        self._life.stop()
        self._in.stop()
        self._out.setStartValue(self._k)
        self._out.start()

    @property
    def opacity(self) -> float:
        return self._k

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.CARD))
        p.drawRoundedRect(r, theme.RADIUS_MD, theme.RADIUS_MD)
        p.setPen(Qt.NoPen)
        p.setBrush(self._color)
        p.drawRoundedRect(QRectF(r.left(), r.top() + 6, 3, r.height() - 12), 1.5, 1.5)
        p.end()


class ToastHost(QObject):
    """Ana pencerenin sağ altında bildirim yığını (en fazla `MAX`, en yenisi altta)."""

    MAX = 3
    SECS = {"error": 8.0, "warn": 6.0}

    def __init__(self, host: QWidget, bottom_margin: Callable[[], int] = lambda: 0):
        super().__init__(host)
        self.host = host
        host.toast_host = self
        self.bottom_margin = bottom_margin
        self.toasts: list[Toast] = []
        self._recent: deque = deque(maxlen=8)
        host.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Resize:
            self.layout_toasts()
        return False

    def show(self, level: str, text: str) -> Optional[Toast]:
        now = time.monotonic()
        if any(t == text and now - ts < 2.0 for t, ts in self._recent):
            return None                                    # aynı mesaj art arda: tek bildirim
        self._recent.append((text, now))
        self.toasts = [t for t in self.toasts if _alive(t)]
        while len(self.toasts) >= self.MAX:
            old = self.toasts.pop(0)
            old.dismiss()
        t = Toast(self.host, level, text, self.SECS.get(level, 4.0))
        t.destroyed.connect(lambda *_: self._forget(t))
        self.toasts.append(t)
        self.layout_toasts()
        t.start()
        t.raise_()
        return t

    def _forget(self, t):
        self.toasts = [x for x in self.toasts if x is not t and _alive(x)]
        self.layout_toasts()

    def layout_toasts(self):
        try:
            live = [t for t in self.toasts if _alive(t)]
            y = self.host.height() - theme.SPACE_4 - self.bottom_margin()
            for t in reversed(live):
                y -= t.height()
                t.move(int(self.host.width() - t.width() - theme.SPACE_4 + t.dx), int(y))
                y -= theme.SPACE_2
        except RuntimeError:            # pencere kapanırken: ana widget silinmiş
            pass


def _alive(w) -> bool:
    try:
        w.isVisible()
        return True
    except RuntimeError:
        return False


# ==================================================================== gezinme rozeti
class CountBadge(Overlay):
    """Gezinme düğmesinin sağ üst köşesinde sayı rozeti; sayı artınca küçük bir "pop" yapar."""

    def __init__(self, target: QWidget, color: str = theme.ALARM):
        super().__init__(target)
        self.count = 0
        self.color = color
        self._scale = 1.0
        self._pop = anim(self, 320, self._set, ease=QEasingCurve.OutBack, start=0.55, end=1.0)
        self.hide()

    def _set(self, k: float):
        self._scale = k
        self.update()

    def set_count(self, n: int, color: str | None = None):
        if color:
            self.color = color
        grew = n > self.count
        self.count = n
        self.setVisible(n > 0)
        if grew:
            self._pop.stop()
            self._pop.start()
        self.update()

    def paintEvent(self, _e):  # noqa: N802
        if self.count <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        txt = str(self.count) if self.count < 100 else "99+"
        d = 18 * self._scale
        w = max(d, (8 + 7 * len(txt)) * self._scale)
        c = QPointF(self.width() - 12, 12)
        r = QRectF(c.x() - w / 2, c.y() - d / 2, w, d)
        p.setPen(QPen(QColor(theme.SURFACE), 2))
        p.setBrush(QColor(self.color))
        p.drawRoundedRect(r, d / 2, d / 2)
        f = p.font()
        f.setPixelSize(max(8, int(11 * self._scale)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_ON_DANGER))
        p.drawText(r, Qt.AlignCenter, txt)
        p.end()


# ==================================================================== adım şeridi
class StepStrip(QWidget):
    """Program çalışırken adımlar: biten dolu, çalışan adım dolarak ilerler, kalanlar boş."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(10)
        self.n = 0
        self.idx = 0
        self.frac = 0.0            # hedef
        self._shown = 0.0          # çizilen (yumuşatılmış)
        self.paused = False
        self._t = QTimer(self)
        self._t.setInterval(16)
        self._t.timeout.connect(self._tick)
        self.setAccessibleName("Program ilerlemesi")

    def set_progress(self, n: int, idx: int, frac: float, paused: bool = False):
        if idx != self.idx:
            self._shown = 0.0 if idx > self.idx else self._shown
        self.n, self.idx, self.frac, self.paused = n, idx, max(0.0, min(1.0, frac)), paused
        if not self._t.isActive():
            self._t.start()

    def total(self) -> float:
        return 0.0 if self.n <= 0 else min(1.0, (self.idx + self.frac) / self.n)

    def _tick(self):
        d = self.frac - self._shown
        if abs(d) < 0.002:
            self._shown = self.frac
            self._t.stop()
        else:
            self._shown += d * 0.25
        self.update()

    def paintEvent(self, _e):  # noqa: N802
        if self.n <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        gap = 3.0
        w = (self.width() - gap * (self.n - 1)) / self.n
        h = self.height()
        on = QColor(theme.WARN if self.paused else theme.ACCENT)
        for i in range(self.n):
            x = i * (w + gap)
            r = QRectF(x, 2, max(2.0, w), h - 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.OVERLAY))
            p.drawRoundedRect(r, 2, 2)
            k = 1.0 if i < self.idx else (self._shown if i == self.idx else 0.0)
            if k > 0:
                p.setBrush(on if i == self.idx else mix(theme.ACCENT, theme.ACCENT_DK, 0.35))
                p.drawRoundedRect(QRectF(x, 2, max(2.0, w * k), h - 4), 2, 2)
        p.end()


# ==================================================================== döngülü kol (boş durum)
class ArmLoop(QWidget):
    """Kendi kendine hareket eden küçük üç eklemli kol çizimi (GIF yerine canlı çizim, döngülü)."""

    def __init__(self, parent=None, size: QSize = QSize(220, 150)):
        super().__init__(parent)
        self.setFixedSize(size)
        self._t0 = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self.update)
        self.setAccessibleName("Hareketli kol çizimi")

    def showEvent(self, e):  # noqa: N802
        self._timer.start()
        super().showEvent(e)

    def hideEvent(self, e):  # noqa: N802
        self._timer.stop()
        super().hideEvent(e)

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def pose(self, t: float) -> tuple:
        q2 = math.radians(-25 + 35 * math.sin(t * 1.3))
        q3 = math.radians(70 + 30 * math.sin(t * 1.3 + 1.1))
        return q2, q3

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = time.monotonic() - self._t0
        q2, q3 = self.pose(t)
        w, h = self.width(), self.height()
        base = QPointF(w * 0.38, h - 22)
        l2, l3 = h * 0.42, h * 0.40
        sh = QPointF(base.x(), base.y() - 20)
        el = QPointF(sh.x() + l2 * math.sin(q2), sh.y() - l2 * math.cos(q2))
        a = q2 + q3
        tip = QPointF(el.x() + l3 * math.sin(a), el.y() - l3 * math.cos(a))
        p.setPen(QPen(QColor(theme.BORDER_STRONG), 2))
        p.drawLine(QPointF(14, base.y() + 6), QPointF(w - 14, base.y() + 6))
        trail = QColor(theme.ACCENT)
        for k in range(1, 12):
            qq2, qq3 = self.pose(t - k * 0.06)
            e2 = QPointF(sh.x() + l2 * math.sin(qq2), sh.y() - l2 * math.cos(qq2))
            tp = QPointF(e2.x() + l3 * math.sin(qq2 + qq3), e2.y() - l3 * math.cos(qq2 + qq3))
            trail.setAlphaF(0.35 * (1 - k / 12))
            p.setPen(Qt.NoPen)
            p.setBrush(trail)
            p.drawEllipse(tp, 2.2, 2.2)
        p.setBrush(QColor(theme.OVERLAY))
        p.setPen(QPen(QColor(theme.BORDER_STRONG), 1))
        p.drawRoundedRect(QRectF(base.x() - 22, base.y() - 22, 44, 26), 6, 6)
        for a_, b_, col, wd in ((sh, el, theme.TEXT_DIM, 9), (el, tip, theme.TEXT_DIM, 7)):
            p.setPen(QPen(QColor(col), wd, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a_, b_)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        for c, r in ((sh, 6.5), (el, 5.5), (tip, 4.0)):
            p.drawEllipse(c, r, r)
        p.end()


class EmptyArm(Overlay):
    """Boş durum katmanı: döngülü kol çizimi, bir cümle ve bir düğme. Kendi düğmesi tıklanır."""

    def __init__(self, target: QWidget, text: str, button: str, on_click: Callable[[], None]):
        super().__init__(target, mouse=True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName("emptyoverlay")
        v = QVBoxLayout(self)
        v.addStretch(1)
        self.arm = ArmLoop(self)
        v.addWidget(self.arm, 0, Qt.AlignHCenter)
        self.lbl = QLabel(text)
        self.lbl.setObjectName("empty")
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        self.btn = QPushButton(button)
        self.btn.setObjectName("primary")
        self.btn.setIcon(icons.icon("folder", theme.TEXT))
        self.btn.clicked.connect(on_click)
        v.addWidget(self.btn, 0, Qt.AlignHCenter)
        v.addStretch(1)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.SUNKEN))
        p.drawRoundedRect(QRectF(self.rect()), theme.RADIUS_SM, theme.RADIUS_SM)
        p.end()


# ==================================================================== pencere/geçiş yardımcıları
def fade_in_window(w: QWidget, ms: int = 200) -> Optional[QVariantAnimation]:
    """Üst düzey pencere yumuşakça belirir (pencere saydamlığı desteklenmiyorsa hemen görünür)."""
    try:
        w.setWindowOpacity(0.0)
    except Exception:  # noqa: BLE001
        return None
    a = anim(w, ms, w.setWindowOpacity, ease=QEasingCurve.OutCubic)
    a.finished.connect(lambda: w.setWindowOpacity(1.0))
    a.start()
    return a


def slide_in_widget(w: QWidget, dx: int = 18, ms: int = 220) -> Optional[QVariantAnimation]:
    """Yerleşimdeki bir widget'ı birkaç piksel sağdan kaydırarak bulunduğu yere oturtur."""
    if not w.isVisible():
        return None
    end = w.pos()
    for a in w.findChildren(QVariantAnimation, "fx_slide_w"):
        a.stop()
        a.deleteLater()
    a = anim(w, ms, lambda k: w.move(int(end.x() + dx * (1.0 - k)), end.y()), name="fx_slide_w")
    a.finished.connect(lambda: w.move(end))
    a.start()
    return a


# ==================================================================== açılış ekranı
class Splash(QWidget):
    """Açılış: kol logosu çizilerek belirir, altında akan çubuk. Ana pencere hazır olunca söner.

    Toplam ek bekleme ~0.6 sn (`run`); `ROBOT_HMI_NO_SPLASH=1` ile hiç gösterilmez.
    """

    def __init__(self, title: str, version: str):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        from . import addons
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(460, 280)
        self.title, self.version = title, version
        self._k = 0.0
        self._draw = anim(self, 600, self._set, ease=QEasingCurve.InOutCubic)
        self.bar = addons.ProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setGeometry(60, 236, 340, 6)
        self.bar.setValue(0)

    def _set(self, k: float):
        self._k = k
        self.update()

    @property
    def progress(self) -> float:
        return self._k

    def run(self, ms: int = 600):
        """Logoyu çizer: `ms` boyunca yerel olay döngüsü (pencere henüz kurulmadı)."""
        from PySide6.QtCore import QEventLoop
        scr = self.screen().availableGeometry() if self.screen() else None
        if scr is not None:
            self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)
        self.show()
        self._draw.setDuration(ms)
        self._draw.start()
        self.bar.setValue(70)
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def finish(self, win: QWidget):
        self.bar.setValue(100)
        a = anim(self, 220, lambda k: self.setWindowOpacity(1.0 - k), ease=QEasingCurve.InCubic)
        a.finished.connect(self.close)
        a.finished.connect(self.deleteLater)
        QTimer.singleShot(160, a.start)
        if win is not None:
            win.raise_()

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.SURFACE))
        p.drawRoundedRect(r, theme.RADIUS_LG, theme.RADIUS_LG)
        k = self._k
        # kol: taban, üst kol, ön kol ve uç sırayla çizilir
        base = QPointF(150, 190)
        pts = [base, QPointF(130, 110), QPointF(230, 72), QPointF(262, 100)]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.TEXT_DIM))
        p.drawRoundedRect(QRectF(110, 192, 84 * min(1.0, k * 4), 10), 3, 3)
        segs = [(0, 1, 9.0, theme.TEXT), (1, 2, 8.0, theme.TEXT), (2, 3, 4.0, theme.ACCENT)]
        for i, (a_, b_, wd, col) in enumerate(segs):
            local = max(0.0, min(1.0, (k - 0.2 - i * 0.22) / 0.25))
            if local <= 0:
                continue
            A, B = pts[a_], pts[b_]
            E = QPointF(A.x() + (B.x() - A.x()) * local, A.y() + (B.y() - A.y()) * local)
            p.setPen(QPen(QColor(col), wd, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(A, E)
        p.setPen(Qt.NoPen)
        for i, (c, rr) in enumerate(((pts[0], 7.0), (pts[1], 6.5), (pts[2], 5.5))):
            local = max(0.0, min(1.0, (k - 0.15 - i * 0.22) / 0.15))
            if local > 0:
                p.setBrush(QColor(theme.ACCENT))
                p.drawEllipse(c, rr * local, rr * local)
        p.setOpacity(min(1.0, k * 1.5))
        p.setPen(QColor(theme.TEXT))
        f = p.font()
        f.setPixelSize(theme.TYPE["xl"][0] if "xl" in theme.TYPE else 20)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(290, 96, 160, 30), Qt.AlignLeft | Qt.AlignVCenter, "Robot Kol")
        f.setBold(False)
        f.setPixelSize(theme.FONT_SIZE_MIN)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(QRectF(290, 124, 160, 20), Qt.AlignLeft | Qt.AlignVCenter, f"HMI · v{self.version}")
        p.end()
