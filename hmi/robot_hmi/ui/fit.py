"""Sütun sığdırma: kaydırılan sağ sütun taşarsa bir kartı sol sütuna taşır, yer açılınca geri getirir.

Kontrol ve Program sayfalarında sağ sütun kısa ekranda (1366x768, %125/%150 ölçek) fare tekerleğiyle
kaydırma gerektiriyordu. Kartın yeri yalnız yükseklik değişince yeniden hesaplanır; karar kartın
kendi yüksekliğini hesaba kattığı için iki konum arasında gidip gelmez.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QBoxLayout, QScrollArea, QWidget


def _need(w: QWidget, width: int) -> int:
    if w.hasHeightForWidth():
        h = w.heightForWidth(width)
        if h > 0:
            return h
    return w.minimumSizeHint().height()


class ColumnFit(QObject):
    """`card`, `home` sütununda (scroll içinde) sığmazsa `away` düzeninin sonuna taşınır."""

    def __init__(self, scroll: QScrollArea, card: QWidget, home: QBoxLayout,
                 home_index: Callable[[], int], away: QBoxLayout,
                 first: "ColumnFit | None" = None):
        super().__init__(card)
        # `first` verilirse önce o kart taşınır, geri dönüşte de bu kart önce döner.
        self.first, self.then = first, None
        if first is not None:
            first.then = self
        self.scroll, self.card, self.home, self.away = scroll, card, home, away
        self.home_index = home_index
        self.is_home = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.check)
        scroll.viewport().installEventFilter(self)
        # İçerik yüksekliği de değişebilir (yoğunluk, not satırı, kart görünürlüğü): görünür alan
        # değişmese bile yeniden bak. Yoksa denetim düzen oturmadan çalışıp kaydırma çubuğu kalabiliyordu.
        if scroll.widget() is not None:
            scroll.widget().installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() in (QEvent.Resize, QEvent.LayoutRequest):
            self.schedule()
        return False

    def schedule(self):
        self._timer.start()

    def _gone(self) -> bool:
        """Kart sütunda yer kaplamıyor: taşınmış ya da gizli."""
        return not self.is_home or not self.card.isVisibleTo(self.card.window())

    def check(self):
        if self.is_home and self.first is not None and self.first.is_home:
            self.first.check()
        self._check()
        if self.is_home and self.first is not None and not self.first.is_home:
            # Taşınan kart düzen tarafından kuyruktan gösterilir; ölçüm ondan sonra doğru olur.
            self.first.schedule()

    def _check(self):
        vp = self.scroll.viewport()
        avail, width = vp.height(), vp.width()
        if avail <= 0 or width <= 0:
            return
        need = _need(self.scroll.widget(), width)
        extra = _need(self.card, width) if self.card.isVisibleTo(self.card.window()) else 0
        if self.is_home and need > avail and extra and (self.first is None or self.first._gone()):
            self.away.addWidget(self.card)
            self.is_home = False
        elif (not self.is_home and need + extra <= avail
              and (self.then is None or self.then.is_home)):
            self.home.insertWidget(self.home_index(), self.card)
            self.is_home = True
