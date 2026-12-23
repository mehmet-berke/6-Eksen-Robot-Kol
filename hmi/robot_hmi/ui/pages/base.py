from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from .. import theme

from ...controller import RobotController
from ...store import EventBuffer, LogBuffer, RingBuffer, RobotSnapshot, RobotStateStore


@dataclass
class Ctx:
    """Sayfaların ortak bağlamı."""
    store: RobotStateStore
    ring: RingBuffer
    log: LogBuffer
    events: EventBuffer
    ctl: RobotController
    window: QWidget

    def notify(self, level: str, text: str):
        self.events.add(level, text)

    def confirm(self, title: str, text: str, ok: str = "Devam", danger: bool = False) -> bool:
        box = QMessageBox(self.window)
        box.setWindowTitle(title)
        box.setText(text)
        box.setIcon(QMessageBox.Warning if danger else QMessageBox.Question)
        yes = box.addButton(ok, QMessageBox.AcceptRole)
        box.addButton("Vazgeç", QMessageBox.RejectRole)
        box.setDefaultButton(yes if not danger else None)
        box.exec()
        return box.clickedButton() is yes

    def require_engineer(self, action: str) -> bool:
        """Mühendis gerektiren işlem: Operatör'deyse PIN sorulur (fark analizi #7). Geçilirse True."""
        if self.ctl.engineer:
            return True
        ask = getattr(self.window, "request_engineer", None)
        if ask is not None and ask(action):
            return True
        self.notify("warn", self.ctl.role_block(action) or "Mühendis yetkisi gerekir")
        return False

    def report(self, result, ok_text: str = "") -> bool:
        """Safety Gate sonucunu kullanıcıya bildir."""
        if result.ok:
            if ok_text:
                self.notify("info", ok_text)
            return True
        if result.reason:
            self.notify("warn", result.reason)
        return False


class Page(QWidget):
    title = ""

    def __init__(self, ctx: Ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("page")
        self.root = QVBoxLayout(self)
        # Kartların gölge payı (theme.SHADOW) kenar boşluğunun bir parçasıdır.
        self.root.setContentsMargins(14, 10, 14, 8)
        self.root.setSpacing(6)

    def header(self, title: str, subtitle: str = "") -> QHBoxLayout:
        h = QHBoxLayout()
        v = QVBoxLayout()
        v.setContentsMargins(theme.SHADOW, 0, 0, 0)    # başlık, kartın görünen kenarıyla hizalı
        v.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("pagetitle")
        v.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("subtitle")
            v.addWidget(s)
        h.addLayout(v)
        h.addStretch(1)
        self.root.addLayout(h)
        return h

    def refresh(self, s: RobotSnapshot):
        """30 FPS, yalnızca sayfa görünürken."""

    def on_shown(self, visible: bool):
        pass


def align_right(w):
    w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    return w
