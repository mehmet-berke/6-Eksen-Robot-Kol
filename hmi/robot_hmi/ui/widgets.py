from __future__ import annotations
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout)

from ..config import JOG_PERIOD_S, Joint


class JogButton(QPushButton):
    """Dead-man: basılı kaldıkça her JOG_PERIOD_S'de tick; bırakma/odak kaybında `released_hold`."""
    tick = Signal()
    released_hold = Signal()

    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("jog")
        self.setAutoRepeat(False)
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
    def __init__(self, joint: Joint):
        super().__init__()
        self.joint = joint
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(10)

        name = QVBoxLayout()
        k = QLabel(joint.key); k.setStyleSheet("font-weight:700; font-size:16px;")
        n = QLabel(joint.name); n.setObjectName("dim")
        name.addWidget(k); name.addWidget(n)
        lay.addLayout(name)

        self.minus = JogButton("◀  −")
        self.plus = JogButton("+  ▶")
        lay.addWidget(self.minus)

        mid = QVBoxLayout()
        self.readout = QLabel("0.00°"); self.readout.setObjectName("readout")
        self.readout.setAlignment(Qt.AlignCenter)
        self.bar = QProgressBar()
        self.bar.setRange(int(joint.min_deg * 100), int(joint.max_deg * 100))
        self.bar.setTextVisible(False)
        rng = QLabel(f"{joint.min_deg:.0f}°  …  {joint.max_deg:.0f}°"); rng.setObjectName("dim")
        rng.setAlignment(Qt.AlignCenter)
        mid.addWidget(self.readout); mid.addWidget(self.bar); mid.addWidget(rng)
        lay.addLayout(mid, 1)
        lay.addWidget(self.plus)

    def set_angle(self, deg: float):
        self.readout.setText(f"{deg:+.2f}°")
        self.bar.setValue(int(max(self.joint.min_deg, min(self.joint.max_deg, deg)) * 100))

    def set_jog_enabled(self, on: bool):
        self.minus.setEnabled(on)
        self.plus.setEnabled(on)
