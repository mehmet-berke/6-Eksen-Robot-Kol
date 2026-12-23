"""Dış kütüphane bileşenleri, temanın renkleriyle (v1.12).

- **QFluentWidgets** (PySide6-Fluent-Widgets, GPLv3): akarak dolan ilerleme çubuğu, ilerleme halkası ve
  belirsiz (bekleme) çubuğu. Kütüphanenin kendi teması (açık/koyu, Segoe renkleri) KULLANILMAZ:
  renkler `barColor()` ile tema token'larından gelir, küresel `setTheme` çağrılmaz.
- **superqt** (BSD): kayan anahtar (`QToggleSwitch`); topuz yana kayarak geçer.

Kütüphane kurulu değilse (eski sanal ortam) uygulama çökmez: aynı API'li yerleşik Qt yedeği
kullanılır, yalnızca animasyon eksik kalır. `available()` hangisinin yüklendiğini söyler.
"""
from __future__ import annotations

import contextlib
import io
import os

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QCheckBox, QProgressBar

from . import theme

os.environ.setdefault("QT_API", "pyside6")     # superqt / qtpy başka bir bağlama seçmesin

try:
    # Kütüphane içe aktarılırken stdout'a reklam satırı basıyor: yut (exe'de stdout yok).
    with contextlib.redirect_stdout(io.StringIO()):
        import qfluentwidgets as _qfw
except Exception:  # noqa: BLE001 (kurulu değil ya da Qt sürümü uyumsuz: yedek kullanılır)
    _qfw = None

try:
    from superqt import QToggleSwitch as _QToggleSwitch
except Exception:  # noqa: BLE001
    _QToggleSwitch = None


def available() -> dict:
    return {"qfluentwidgets": _qfw is not None, "superqt": _QToggleSwitch is not None}


def _state_color(bar) -> QColor:
    if bar.isError():
        return QColor(theme.ALARM)
    if bar.isPaused():
        return QColor(theme.WARN)
    return QColor(theme.ACCENT)


# ---------------------------------------------------------------- ilerleme çubukları
if _qfw is not None:

    class ProgressBar(_qfw.ProgressBar):
        """Yeni değere 150 ms'de akarak giden çubuk; hata (kırmızı) ve duraklama (turuncu) durumu."""

        HEIGHT = 6

        def __init__(self, parent=None):
            super().__init__(parent, useAni=True)
            self.setFixedHeight(self.HEIGHT)
            self.setTextVisible(False)
            self.setCustomBackgroundColor(QColor(theme.OVERLAY), QColor(theme.OVERLAY))

        def barColor(self):  # noqa: N802 (Qt adı)
            return _state_color(self)

        def shown_value(self) -> float:
            return float(self.val)

        def paintEvent(self, _e):  # noqa: N802
            # Kütüphane izi 1 px çizgi çiziyor; koyu temada görünmüyordu: tam yükseklikte yuvarlak iz.
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            r = self.height() / 2.0
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.OVERLAY))
            p.drawRoundedRect(QRectF(self.rect()), r, r)
            span = self.maximum() - self.minimum()
            if span > 0:
                w = max(0.0, min(1.0, (self.val - self.minimum()) / span)) * self.width()
                if w > 0.5:
                    p.setBrush(self.barColor())
                    p.drawRoundedRect(QRectF(0, 0, max(w, 2 * r), self.height()), r, r)
            p.end()

    class ProgressRing(_qfw.ProgressRing):
        """Küçük yüzde halkası (gripper açıklığı): yay yeni değere akarak döner."""

        def __init__(self, size: int = 28, stroke: int = 4, parent=None):
            super().__init__(parent, useAni=True)
            self.setFixedSize(size, size)
            self.setStrokeWidth(stroke)
            self.setTextVisible(False)
            self.setCustomBackgroundColor(QColor(theme.OVERLAY), QColor(theme.OVERLAY))
            self.holding = False

        def set_holding(self, on: bool):
            """Nesne tutulurken halka yeşile döner."""
            if self.holding != on:
                self.holding = on
                self.update()

        def barColor(self):  # noqa: N802
            if not self.isEnabled():
                return QColor(theme.TEXT_FAINT)
            if self.holding and not (self.isError() or self.isPaused()):
                return QColor(theme.OK_LED)
            return _state_color(self)

        def shown_value(self) -> float:
            return float(self.val)

    class IndeterminateBar(_qfw.IndeterminateProgressBar):
        """Süresi bilinmeyen bekleme (ör. çipe bağlanma): iki parça soldan sağa akar."""

        def __init__(self, parent=None):
            super().__init__(parent, start=False)
            self.setFixedHeight(ProgressBar.HEIGHT)

        def barColor(self):  # noqa: N802
            return QColor(theme.ALARM) if self.isError() else QColor(theme.ACCENT)

else:  # ------------------------------------------------------------ yedek (animasyonsuz)

    class _FallbackMixin:
        def _init_state(self):
            self._err = False
            self._paused = False

        def error(self):
            self._err = True

        def setError(self, on: bool):  # noqa: N802
            self._err = bool(on)

        def isError(self):  # noqa: N802
            return self._err

        def pause(self):
            self._paused = True

        def setPaused(self, on: bool):  # noqa: N802
            self._paused = bool(on)

        def isPaused(self):  # noqa: N802
            return self._paused

        def resume(self):
            self._err = self._paused = False

        def shown_value(self) -> float:
            return float(self.value())

    class ProgressBar(_FallbackMixin, QProgressBar):
        HEIGHT = 6

        def __init__(self, parent=None):
            super().__init__(parent)
            self._init_state()
            self.setFixedHeight(self.HEIGHT)
            self.setTextVisible(False)

    class ProgressRing(ProgressBar):
        def __init__(self, size: int = 28, stroke: int = 4, parent=None):
            super().__init__(parent)
            self.setFixedSize(size, size)
            self.holding = False

        def set_holding(self, on: bool):
            self.holding = on

    class IndeterminateBar(_FallbackMixin, QProgressBar):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._init_state()
            self.setRange(0, 0)
            self.setFixedHeight(ProgressBar.HEIGHT)
            self.setTextVisible(False)

        def start(self):
            pass

        def stop(self):
            pass

        def isStarted(self):  # noqa: N802
            return False


# ---------------------------------------------------------------- anahtar
if _QToggleSwitch is not None:

    class ToggleSwitch(_QToggleSwitch):
        """Onay kutusunun yerine kayan anahtar. QCheckBox ile aynı sinyal/API (toggled, setChecked).

        Kütüphane odak halkası çizmiyor: klavye odağında anahtarın çevresine tema halkası çizilir
        (tasarım sistemi kuralı). Metin rengi temanın ikincil metnidir.
        """

        def __init__(self, text: str = "", parent=None):
            super().__init__(text, parent)
            self.setFocusPolicy(Qt.StrongFocus)
            self.setAnimationDuration(160)
            self.onColor = QColor(theme.ACCENT)
            self.offColor = QColor(theme.BORDER_STRONG)
            self.handleColor = QColor(theme.TEXT)
            self.switchWidth = 30
            self.switchHeight = 16
            self.handleSize = 18
            pal = self.palette()
            for role in (QPalette.ButtonText, QPalette.WindowText):
                pal.setColor(role, QColor(theme.TEXT_DIM))
                pal.setColor(QPalette.Disabled, role, QColor(theme.TEXT_FAINT))
            self.setPalette(pal)

        def drawGroove(self, painter, rect, option):  # noqa: N802 (kütüphane adı)
            super().drawGroove(painter, rect, option)
            if self.hasFocus():
                painter.save()
                painter.setOpacity(1.0)
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor(theme.ACCENT_HI), 2))
                r = rect.adjusted(-2, -2, 2, 2)
                painter.drawRoundedRect(r, r.height() / 2, r.height() / 2)
                painter.restore()

        def _text_rect(self, opt):  # kütüphane metni anahtara yapıştırıyor: tema boşluğu ekle
            r = super()._text_rect(opt)
            return r.adjusted(theme.SPACE_2, 0, 0, 0)

        def sizeHint(self):  # noqa: N802
            sh = super().sizeHint()
            return sh + QSize(theme.SPACE_2, 0)

        def focusInEvent(self, e):  # noqa: N802
            super().focusInEvent(e)
            self.update()

        def focusOutEvent(self, e):  # noqa: N802
            super().focusOutEvent(e)
            self.update()

else:

    class ToggleSwitch(QCheckBox):
        """superqt yoksa: aynı API'li düz onay kutusu."""
