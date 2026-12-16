"""Arayüz efektleri: buton parlaması ve sayfa geçişi (QPropertyAnimation / QVariantAnimation).

QSS renk geçişini canlandıramaz; bu yüzden efektler burada, temanın renkleriyle yapılır.
- Buton parlaması: üzerine gelince butonun çevresinde yumuşak bir hale belirir, basınca kısa bir
  nabız atar. Efekt yalnızca gerektiği sürece takılı kalır (QGraphicsEffect ekran dışı çizim
  yapar; boşta yüzlerce butona sürekli takmak gereksiz yük olurdu).
- Sayfa geçişi: yeni sayfa gezinme yönünde birkaç piksel kayarak yerine oturur (aşağıdaki
  sayfaya sağdan, yukarıdakine soldan): kullanıcı nereye gittiğini hisseder.

Güvenlik: E-STOP, STOP ve jog butonlarına hiçbir efekt takılmaz; olaylar asla yutulmaz
(eventFilter her zaman False döner), yani kısayollar ve E-STOP önceliği etkilenmez.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QVariantAnimation
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QPushButton, QToolButton, QWidget

from . import theme

GLOW_NAME = "fx_glow"
# Güvenlik/yerleşim gereği efekt almayanlar: acil durdurma, jog (basılı tutulur), bitişik
# segment butonları (hale komşusunun üstüne taşar), gezinme ve alarm bandı butonları.
SKIP = frozenset({"estop", "stopbtn", "jog", "seg", "seg_first", "seg_last", "nav", "onband"})

HOVER_MS = 160
PULSE_MS = 320
SLIDE_MS = 170
SLIDE_DX = 20


def _glow_color(btn: QWidget) -> QColor:
    name = btn.objectName()
    if name == "danger":
        return QColor(theme.ALARM)
    if name == "primary":
        return QColor(theme.ACCENT)
    return QColor(theme.ACCENT_HI)


def _peak_alpha(btn: QWidget) -> int:
    return 150 if btn.objectName() in ("primary", "danger") else 90


class ButtonGlow(QObject):
    """Uygulama geneli olay süzgeci: QPushButton/QToolButton'lara hover/basma efekti."""

    def eventFilter(self, obj, ev):  # noqa: N802 (Qt adı)
        t = ev.type()
        if t not in (QEvent.Enter, QEvent.Leave, QEvent.MouseButtonPress, QEvent.EnabledChange):
            return False
        if not isinstance(obj, (QPushButton, QToolButton)) or obj.objectName() in SKIP:
            return False
        if t == QEvent.Enter and obj.isEnabled():
            self.animate(obj, 1.0, HOVER_MS)
        elif t == QEvent.Leave or (t == QEvent.EnabledChange and not obj.isEnabled()):
            self.animate(obj, 0.0, HOVER_MS)
        elif t == QEvent.MouseButtonPress and obj.isEnabled():
            self.pulse(obj)
        return False

    # ------------------------------------------------------------ efekt yönetimi
    @staticmethod
    def effect(btn: QWidget, create: bool = True):
        eff = btn.graphicsEffect()
        if isinstance(eff, QGraphicsDropShadowEffect) and eff.objectName() == GLOW_NAME:
            return eff
        if eff is not None or not create:
            return None                      # başka bir efekt varsa ona dokunma
        eff = QGraphicsDropShadowEffect(btn)
        eff.setObjectName(GLOW_NAME)
        eff.setOffset(0, 0)
        eff.setProperty("lvl", 0.0)
        btn.setGraphicsEffect(eff)
        _apply(btn, eff, 0.0)
        return eff

    def _anim(self, btn: QWidget) -> QVariantAnimation:
        anim = btn.findChild(QVariantAnimation, GLOW_NAME)
        if anim is None:
            anim = QVariantAnimation(btn)
            anim.setObjectName(GLOW_NAME)
            anim.valueChanged.connect(lambda v, b=btn: self._step(b, v))
            anim.finished.connect(lambda b=btn: self._done(b))
        anim.stop()
        return anim

    def animate(self, btn: QWidget, target: float, ms: int):
        eff = self.effect(btn, create=target > 0)
        if eff is None:
            return
        anim = self._anim(btn)
        anim.setDuration(ms)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        # Anahtarlar tek seferde verilir: tek tek kurarken (bitmiş animasyonda) Qt ara adımda
        # geçersiz değer yayınlıyordu.
        anim.setKeyValues([(0.0, float(eff.property("lvl") or 0.0)), (1.0, float(target))])
        anim.start()

    def pulse(self, btn: QWidget):
        eff = self.effect(btn)
        if eff is None:
            return
        anim = self._anim(btn)
        cur = float(eff.property("lvl") or 0.0)
        anim.setDuration(PULSE_MS)
        anim.setEasingCurve(QEasingCurve.Linear)
        anim.setKeyValues([(0.0, cur), (0.3, 1.6), (1.0, 1.0 if btn.underMouse() else 0.0)])
        anim.start()

    def _step(self, btn: QWidget, lvl):
        # Anahtar değerler sıfırlanırken Qt geçersiz değer (None) yollar: atla. Süs efekti asla
        # hata fırlatmamalı; yakalanmayan her hata güvenlik gereği acil duruş gönderir.
        if lvl is None:
            return
        eff = self.effect(btn, create=False)
        if eff is not None:
            _apply(btn, eff, float(lvl))

    def _done(self, btn: QWidget):
        eff = self.effect(btn, create=False)
        if eff is not None and float(eff.property("lvl") or 0.0) <= 0.001:
            btn.setGraphicsEffect(None)      # boşta efekt kalmasın (siler)


def _apply(btn: QWidget, eff: QGraphicsDropShadowEffect, lvl: float):
    lvl = max(0.0, lvl)
    eff.setProperty("lvl", lvl)
    c = _glow_color(btn)
    c.setAlpha(max(0, min(255, int(_peak_alpha(btn) * lvl))))
    eff.setColor(c)
    eff.setBlurRadius(6 + 16 * lvl)


def install(app: QApplication | None = None) -> ButtonGlow | None:
    """Süzgeci uygulamaya bir kez takar (tekrar çağrılırsa aynısını döndürür)."""
    app = app or QApplication.instance()
    if app is None:
        return None
    glow = app.findChild(ButtonGlow, "fx_button_glow")
    if glow is None:
        glow = ButtonGlow(app)
        glow.setObjectName("fx_button_glow")
        app.installEventFilter(glow)
    return glow


def slide_in(page: QWidget, dx: int = SLIDE_DX, ms: int = SLIDE_MS) -> QPropertyAnimation | None:
    """Sayfayı dx piksel öteden (artı: sağdan, eksi: soldan) kaydırarak yerine oturtur."""
    if not page.isVisible():
        return None
    old = page.findChild(QPropertyAnimation, "fx_slide")
    if old is not None:
        old.stop()
        old.deleteLater()
    parent = page.parentWidget()
    end = parent.contentsRect().topLeft() if parent is not None else QPoint(0, 0)
    anim = QPropertyAnimation(page, b"pos", page)
    anim.setObjectName("fx_slide")
    anim.setDuration(ms)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    anim.setStartValue(end + QPoint(dx, 0))
    anim.setEndValue(end)
    anim.finished.connect(anim.deleteLater)
    anim.start()
    return anim
