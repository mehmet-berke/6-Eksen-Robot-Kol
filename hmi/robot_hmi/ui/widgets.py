"""Yeniden kullanılabilir arayüz bileşenleri."""
from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from ..config import JOG_PERIOD_S, Joint
from . import theme


class Card(QFrame):
    """Başlıklı kart. body: QVBoxLayout. header_right: başlık satırının sağına widget."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(16, 12, 16, 14)
        self.outer.setSpacing(10)
        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        if title:
            self.title = QLabel(title.upper())
            self.title.setObjectName("cardtitle")
            self.header.addWidget(self.title)
        self.header.addStretch(1)
        self.outer.addLayout(self.header)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.outer.addLayout(self.body)

    def add_header_widget(self, w: QWidget):
        self.header.addWidget(w)


def set_css(w, css: str) -> None:
    """Stil tablosunu yalnızca değiştiğinde uygula.

    Qt her setStyleSheet çağrısında stili yeniden ayrıştırıp iç önbelleğini yeniler; 30 FPS
    yenilemede aynı metni tekrar vermek bellek kullanımını saatler içinde yüzlerce MB büyütür.
    """
    if getattr(w, "_css_cache", None) != css:
        w._css_cache = css
        w.setStyleSheet(css)


def label(text: str, obj: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


class StatusLed(QWidget):
    """Renkli durum noktası + etiket."""

    def __init__(self, text: str, small: bool = False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6 if small else 7)
        self._dot = _Dot(QColor(theme.IDLE_LED), 7 if small else 10)
        self._lbl = QLabel(text)
        self._lbl.setObjectName("ledsmall" if small else "dim")
        lay.addWidget(self._dot)
        lay.addWidget(self._lbl)
        self._text = text

    def set(self, color: str, text: Optional[str] = None):
        self._dot.set_color(QColor(color))
        if text is not None and text != self._text:
            self._text = text
            self._lbl.setText(text)


class _Dot(QWidget):
    def __init__(self, color: QColor, size: int = 10):
        super().__init__()
        self._color = color
        self.setFixedSize(size + 4, size + 4)

    def set_color(self, c: QColor):
        if c != self._color:
            self._color = c
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        halo = QColor(self._color); halo.setAlpha(55)
        w = self.width()
        p.setBrush(halo); p.drawEllipse(0, 0, w, w)
        p.setBrush(self._color); p.drawEllipse(3, 3, w - 6, w - 6)


class StatePill(QLabel):
    """FSM durumunu renkli hap olarak gösterir."""

    def __init__(self):
        super().__init__("")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumWidth(120)
        self._key = None

    def set_state(self, text: str, color: str):
        key = (text, color)
        if key == self._key:
            return
        self._key = key
        c = QColor(color)
        bg = f"rgba({c.red()},{c.green()},{c.blue()},38)"
        self.setText(text)
        self.setStyleSheet(f"QLabel {{ background:{bg}; color:{color}; border:1px solid {color};"
                           f" border-radius:13px; padding:4px 14px; font-weight:700; letter-spacing:.4px; }}")


class Segmented(QWidget):
    """Tek seçimli düğme grubu."""
    changed = Signal(int)

    def __init__(self, items: Sequence[str], current: int = 0):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, t in enumerate(items):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setObjectName("seg_first" if i == 0 else ("seg_last" if i == len(items) - 1 else "seg"))
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.group.button(current).setChecked(True)
        self.group.idClicked.connect(self.changed)

    def index(self) -> int:
        return self.group.checkedId()


class JogButton(QPushButton):
    """Dead-man: basılı kaldıkça her JOG_PERIOD_S'de `tick`; bırakma/odak kaybında `released_hold`.
    hold_mode=False iken (adım modu) her tıklama tek `step` sinyali üretir."""
    tick = Signal()
    released_hold = Signal()
    step = Signal()

    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("jog")
        self.setAutoRepeat(False)
        self.setFocusPolicy(Qt.NoFocus)
        self.hold_mode = True
        self._timer = QTimer(self)
        self._timer.setInterval(int(JOG_PERIOD_S * 1000))
        self._timer.timeout.connect(self.tick)
        self._holding = False
        self.pressed.connect(self._begin)
        self.released.connect(self.force_release)

    @property
    def holding(self) -> bool:
        return self._holding

    def _begin(self):
        if not self.hold_mode:
            self.step.emit()
            return
        self._holding = True
        self.tick.emit()
        self._timer.start()

    def force_release(self):
        if not self._holding:
            return
        self._holding = False
        self._timer.stop()
        self.released_hold.emit()

    def setEnabled(self, on: bool):
        if not on:
            self.force_release()
        if on != self.isEnabled():
            super().setEnabled(on)


class LimitBar(QWidget):
    """Eklem aralığı: iz, sıfır çizgisi, mevcut açı işaretçisi, (varsa) hedef işaretçisi."""

    def __init__(self, lo: float, hi: float):
        super().__init__()
        self.lo, self.hi = lo, hi
        self.value: Optional[float] = None
        self.target: Optional[float] = None
        self.warn = False
        self.setFixedHeight(14)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, value: Optional[float], target: Optional[float] = None, warn: bool = False):
        key = (None if value is None else round(value, 1), None if target is None else round(target, 1), warn)
        if key == (None if self.value is None else round(self.value, 1),
                   None if self.target is None else round(self.target, 1), self.warn):
            return
        self.value, self.target, self.warn = value, target, warn
        self.update()

    def _x(self, v: float) -> float:
        w = self.width() - 12
        return 6 + w * (max(self.lo, min(self.hi, v)) - self.lo) / (self.hi - self.lo)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        cy = h / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.BG2))
        p.drawRoundedRect(QRectF(6, cy - 3, self.width() - 12, 6), 3, 3)
        x0 = self._x(0.0)
        if self.value is not None:
            xv = self._x(self.value)
            p.setBrush(QColor(theme.WARN if self.warn else theme.ACCENT))
            p.drawRoundedRect(QRectF(min(x0, xv), cy - 3, abs(xv - x0), 6), 3, 3)
        p.setPen(QPen(QColor(theme.TEXT_FAINT), 1))
        p.drawLine(int(x0), int(cy - 5), int(x0), int(cy + 5))
        if self.target is not None:
            xt = self._x(self.target)
            p.setPen(QPen(QColor(theme.OK_LED), 2))
            p.drawLine(int(xt), 1, int(xt), h - 1)
        if self.value is not None:
            xv = self._x(self.value)
            p.setPen(QPen(QColor(theme.BG), 2))
            p.setBrush(QColor(theme.WARN if self.warn else theme.TEXT))
            p.drawEllipse(QRectF(xv - 6, cy - 6, 12, 12))


class JointRow(QFrame):
    """Tek eklem: jog(−) | ad + açı + aralık çubuğu | jog(+)."""

    def __init__(self, joint: Joint):
        super().__init__()
        self.joint = joint
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        self.minus = JogButton("−")
        self.plus = JogButton("+")
        lay.addWidget(self.minus)

        mid = QVBoxLayout()
        mid.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(joint.key, "jointkey"))
        top.addWidget(label(joint.name, "dim"))
        top.addStretch(1)
        self.readout = label("—", "readout")
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.readout.setMinimumWidth(112)
        top.addWidget(self.readout)
        mid.addLayout(top)
        self.bar = LimitBar(joint.min_deg, joint.max_deg)
        mid.addWidget(self.bar)
        rng = QHBoxLayout()
        rng.addWidget(label(f"{joint.min_deg:+.0f}°", "faint"))
        rng.addStretch(1)
        rng.addWidget(label(f"{joint.max_deg:+.0f}°", "faint"))
        mid.addLayout(rng)
        lay.addLayout(mid, 1)
        lay.addWidget(self.plus)
        self._last_txt = None

    def set_angle(self, deg: Optional[float], homed: bool, target: Optional[float] = None):
        txt = "—" if deg is None else f"{deg:+.2f}°"
        if txt != self._last_txt:
            self._last_txt = txt
            self.readout.setText(txt)
        warn = False
        if deg is not None and homed:
            warn = deg <= self.joint.min_deg + 0.5 or deg >= self.joint.max_deg - 0.5
        set_css(self.readout, f"color:{theme.WARN};" if warn else
                (f"color:{theme.TEXT_DIM};" if not homed else ""))
        self.bar.set(deg, target, warn)

    def set_hold_mode(self, hold: bool):
        for b in (self.minus, self.plus):
            b.force_release()
            b.hold_mode = hold


class CartRow(QFrame):
    """Tek eksen (X/Y/Z): jog(−) | ad + konum | jog(+)."""

    def __init__(self, key: str, name: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        self.minus, self.plus = JogButton("−"), JogButton("+")
        lay.addWidget(self.minus)
        lay.addWidget(label(key, "jointkey"))
        lay.addWidget(label(name, "dim"))
        lay.addStretch(1)
        self.readout = label("—", "readout")
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.readout)
        lay.addWidget(self.plus)

    def set_value(self, mm: Optional[float]):
        txt = "—" if mm is None else f"{mm:+.1f} mm"
        if txt != self.readout.text():
            self.readout.setText(txt)

    set_hold_mode = JointRow.set_hold_mode


def hsep() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background:{theme.BORDER};")
    return f


def vsep() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    f.setFrameShape(QFrame.VLine)
    return f
