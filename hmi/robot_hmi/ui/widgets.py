from __future__ import annotations
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from ..config import JOG_PERIOD_S, Joint
from . import theme


class StatusLed(QWidget):
    """Küçük renkli durum noktası + etiket. Renk yalnızca durum bildirir."""

    def __init__(self, label: str):
        super().__init__()
        self._color = QColor(theme.IDLE_LED)
        self._text = label
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(7)
        self._dot = _Dot(self._color)
        self._lbl = QLabel(label)
        self._lbl.setObjectName("dim")
        self._lay.addWidget(self._dot)
        self._lay.addWidget(self._lbl)

    def set(self, color: str, text: str | None = None):
        self._dot.set_color(QColor(color))
        if text is not None and text != self._text:
            self._text = text
            self._lbl.setText(text)


class _Dot(QWidget):
    def __init__(self, color: QColor):
        super().__init__()
        self._color = color
        self.setFixedSize(12, 12)

    def set_color(self, c: QColor):
        if c != self._color:
            self._color = c
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        halo = QColor(self._color); halo.setAlpha(60)
        p.setBrush(halo); p.drawEllipse(0, 0, 12, 12)
        p.setBrush(self._color); p.drawEllipse(2, 2, 8, 8)


class JogButton(QPushButton):
    """Dead-man: basılı kaldıkça her JOG_PERIOD_S'de `tick`; bırakma/odak kaybında `released_hold`."""
    tick = Signal()
    released_hold = Signal()

    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("jog")
        self.setAutoRepeat(False)
        self.setFocusPolicy(Qt.NoFocus)
        self._timer = QTimer(self)
        self._timer.setInterval(int(JOG_PERIOD_S * 1000))
        self._timer.timeout.connect(self.tick)
        self._holding = False
        self.pressed.connect(self._begin)
        self.released.connect(self.force_release)

    def _begin(self):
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
        super().setEnabled(on)


class JointRow(QFrame):
    """Tek eklem: sol jog(−) | [key/ad + açı + limit çubuğu] | sağ jog(+)."""

    def __init__(self, joint: Joint):
        super().__init__()
        self.joint = joint
        self.setProperty("class", "jointrow")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 6, 2, 6)
        lay.setSpacing(12)

        self.minus = JogButton("−")
        self.plus = JogButton("+")
        lay.addWidget(self.minus)

        mid = QVBoxLayout()
        mid.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        key = QLabel(joint.key); key.setObjectName("jointkey")
        name = QLabel(joint.name); name.setObjectName("dim")
        self.readout = QLabel("+0.00°"); self.readout.setObjectName("readout")
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(key)
        top.addWidget(name)
        top.addStretch(1)
        top.addWidget(self.readout)
        mid.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(int(joint.min_deg * 100), int(joint.max_deg * 100))
        self.bar.setTextVisible(False)
        mid.addWidget(self.bar)

        rng = QHBoxLayout()
        lo = QLabel(f"{joint.min_deg:.0f}°"); lo.setObjectName("faint")
        hi = QLabel(f"{joint.max_deg:.0f}°"); hi.setObjectName("faint")
        rng.addWidget(lo); rng.addStretch(1); rng.addWidget(hi)
        mid.addLayout(rng)

        lay.addLayout(mid, 1)
        lay.addWidget(self.plus)

    def set_angle(self, deg: float):
        self.readout.setText(f"{deg:+.2f}°")
        v = max(self.joint.min_deg, min(self.joint.max_deg, deg))
        self.bar.setValue(int(v * 100))

    def set_at_limit(self, low: bool, high: bool):
        self.readout.setStyleSheet(f"color: {theme.WARN};" if (low or high) else "")
