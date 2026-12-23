"""Yeniden kullanılabilir arayüz bileşenleri (tasarım sistemi).

Sayfalar renk ve punto yazmaz; buradaki bileşenleri ve `theme` nesne adlarını kullanır.
Her yenilemede (30 FPS) `setStyleSheet` çağırmak Qt'de stili yeniden ayrıştırır: değişmedikçe
uygulamamak için `set_css` ve `set_role` kullanılır.
"""
from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QSlider, QToolButton, QVBoxLayout, QWidget)

from ..config import JOG_PERIOD_S, Joint
from . import icons, theme

# Metin rolleri: düz metin yerine bu sabitler kullanılır (yazım hatası stili sessizce kaybettiriyordu).
DIM = "dim"
FAINT = "faint"
MONO = "mono"
HEAD = "h"
CARDTITLE = "cardtitle"
READOUT = "readout"
READOUT_SM = "readout_sm"
WARNTEXT = "warntext"
ALARMTEXT = "alarmtext"
OKTEXT = "oktext"
EMPTY = "empty"
FIELDERROR = "fielderror"
_ROLES = {"", DIM, FAINT, MONO, HEAD, CARDTITLE, READOUT, READOUT_SM, "readout_warn", "readout_dim",
          WARNTEXT, ALARMTEXT, OKTEXT, EMPTY, FIELDERROR, "pagetitle", "jointkey", "ledsmall", "unit",
          "badge", "badge_ok", "badge_warn", "brand", "brandsub", "subtitle"}


def set_css(w: QWidget, css: str) -> None:
    """Stil yalnızca değiştiyse uygulanır (yoksa her karede yeniden ayrıştırılır)."""
    if getattr(w, "_css_cache", None) == css:
        return
    w._css_cache = css
    w.setStyleSheet(css)


def set_role(w: QWidget, role: str) -> None:
    """Nesne adını (QSS rolü) yalnızca değiştiyse değiştirir ve stili yeniler."""
    if w.objectName() == role:
        return
    w.setObjectName(role)
    st = w.style()
    st.unpolish(w)
    st.polish(w)


class Card(QFrame):
    """Başlıklı cam kart. body: QVBoxLayout. header_right: başlık satırının sağına widget.

    Kartın QSS'teki `margin`i (theme.SHADOW) gölge payıdır: yumuşak gölgeyi kart kendisi bu
    paya çizer. QGraphicsEffect kullanılmaz (içindeki 3B görünüm her karede yeniden
    çizildiğinde ekran dışı bir kopya daha çizilmesin).
    """

    def __init__(self, title: str = "", parent=None, readonly: bool = False):
        super().__init__(parent)
        self.setObjectName("card_ro" if readonly else "card")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(theme.SPACE_4, theme.SPACE_3, theme.SPACE_4, theme.SPACE_3)
        self.outer.setSpacing(theme.SPACE_2)
        self.header = QHBoxLayout()
        self.header.setSpacing(theme.SPACE_2)
        self.title = None
        if title:
            self.title = QLabel(title)
            self.title.setObjectName(CARDTITLE)
            self.header.addWidget(self.title)
        self.header.addStretch(1)
        self.outer.addLayout(self.header)
        self.body = QVBoxLayout()
        self.body.setSpacing(theme.SPACE_2)
        self.outer.addLayout(self.body)

    def add_header_widget(self, w: QWidget):
        self.header.addWidget(w)

    def paintEvent(self, ev):  # noqa: N802 (Qt adı)
        m = theme.SHADOW
        r = QRectF(self.rect()).adjusted(m, m, -m, -m)
        if r.width() > 0 and r.height() > 0:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            rad = theme.RADIUS_LG
            # Katmanlı yumuşak gölge: kenardan dışa doğru sönümlenen birkaç yuvarlak dikdörtgen.
            for i, a in enumerate((34, 20, 10, 5)):
                d = i + 1
                col = QColor(*theme.SHADOW_RGB)
                col.setAlpha(a)
                p.setBrush(col)
                p.drawRoundedRect(r.adjusted(-d, -d + 2, d, d + 2), rad + d, rad + d)
            p.end()
        super().paintEvent(ev)

    def set_title_suffix(self, suffix: str):
        """Başlığa durum eki ekler (ör. '· değişiklik var'). Boş metin eki kaldırır."""
        if self.title is None:
            return
        base = getattr(self, "_title_base", None)
        if base is None:
            base = self._title_base = self.title.text()
        self.title.setText(f"{base} {suffix}" if suffix else base)


def label(text: str, obj: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if obj:
        if obj not in _ROLES:   # yazım hatasını sessizce yutmak yerine geliştirme sırasında yakala
            raise ValueError(f"bilinmeyen metin rolü: {obj!r}")
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


def badge(text: str, kind: str = "") -> QLabel:
    """Küçük rozet: '', 'ok' veya 'warn'."""
    lb = QLabel(text)
    lb.setObjectName("badge" if not kind else f"badge_{kind}")
    return lb


def empty_state(text: str) -> QLabel:
    """Boş tablo/liste yerine yönlendirme metni."""
    lb = QLabel(text)
    lb.setObjectName(EMPTY)
    lb.setWordWrap(True)
    lb.setAlignment(Qt.AlignCenter)
    return lb


def icon_button(name: str, tip: str, color: str | None = None) -> QToolButton:
    """İkonlu araç çubuğu düğmesi; dokunma hedefi en az 32 px (temadan)."""
    b = QToolButton()
    b.setObjectName("iconbtn")
    b.setIcon(icons.icon(name, color or theme.TEXT_DIM, active=theme.TEXT, size=18))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    return b


class Toolbar(QWidget):
    """Kart başlığında ya da satır başında duran yatay düğme şeridi."""

    def __init__(self, spacing: int = theme.SPACE_1):
        super().__init__()
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(spacing)

    def add(self, w: QWidget) -> QWidget:
        self.lay.addWidget(w)
        return w

    def add_icon(self, name: str, tip: str) -> QToolButton:
        return self.add(icon_button(name, tip))

    def add_stretch(self):
        self.lay.addStretch(1)


class FieldRow:
    """Etiket + sayı girdisi + birim + (gerekirse) hata satırı. `KeyValueGrid` ile kullanılır."""

    def __init__(self, text: str, lo: float, hi: float, step: float, unit: str = "",
                 decimals: int = 1, tip: str = ""):
        self.label = label(text, DIM)
        self.label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(decimals)
        self.spin.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spin.setAccessibleName(f"{text} ({lo:g}–{hi:g}{(' ' + unit) if unit else ''})")
        self.spin.setToolTip(tip or f"Aralık: {lo:g} – {hi:g}{(' ' + unit) if unit else ''}")
        self.label.setBuddy(self.spin)
        self.unit = label(unit, "unit") if unit else None
        self.error = label("", FIELDERROR)
        self.error.setVisible(False)

    def set_error(self, msg: str):
        """Hata metnini alanın yanında gösterir ve kenarı kırmızıya çevirir."""
        self.spin.setProperty("error", bool(msg))
        st = self.spin.style()
        st.unpolish(self.spin)
        st.polish(self.spin)
        self.error.setText(msg)
        self.error.setVisible(bool(msg))


class KeyValueGrid(QWidget):
    """Etiket | değer (| birim) ızgarası: salt okunur bilgi ve form alanları için tek düzen."""

    def __init__(self, value_width: int = 0):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(theme.SPACE_3)
        self.grid.setVerticalSpacing(theme.SPACE_2)
        self.grid.setColumnStretch(0, 0)
        self.grid.setColumnStretch(1, 1)
        self._row = 0
        self._vw = value_width

    def add_text(self, key: str, value: str, role: str = MONO) -> QLabel:
        k = label(key, DIM)
        k.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        v = label(value, role)
        v.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.grid.addWidget(k, self._row, 0)
        self.grid.addWidget(v, self._row, 1)
        self._row += 1
        return v

    def add_field(self, field: FieldRow) -> FieldRow:
        if self._vw:
            field.spin.setMinimumWidth(self._vw)
        self.grid.addWidget(field.label, self._row, 0)
        self.grid.addWidget(field.spin, self._row, 1)
        if field.unit is not None:
            self.grid.addWidget(field.unit, self._row, 2)
        self._row += 1
        self.grid.addWidget(field.error, self._row, 1, 1, 2)
        self._row += 1
        return field

    def add_widget(self, w: QWidget, span: int = 2) -> QWidget:
        self.grid.addWidget(w, self._row, 0, 1, span)
        self._row += 1
        return w


class StatusLed(QWidget):
    """Renkli durum noktası + etiket."""

    def __init__(self, text: str, small: bool = False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(theme.SPACE_1 + 2)
        self._dot = _Dot(QColor(theme.IDLE_LED), 7 if small else 10)
        self._lbl = QLabel(text)
        self._lbl.setObjectName("ledsmall" if small else DIM)
        lay.addWidget(self._dot)
        lay.addWidget(self._lbl)
        self._text = text

    def set(self, color: str, text: Optional[str] = None):
        self._dot.set_color(QColor(color))
        if text is not None and text != self._text:
            self._text = text
            self._lbl.setText(text)
            self.setAccessibleName(text)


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
    """FSM durumunu renkli hap olarak gösterir. Genişlik sabit değil: uzun durum metni kırpılmaz."""

    def __init__(self):
        super().__init__("")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._key = None

    def set_state(self, text: str, color: str):
        key = (text, color)
        if key == self._key:
            return
        self._key = key
        c = QColor(color)
        bg = f"rgba({c.red()},{c.green()},{c.blue()},38)"
        self.setText(text)
        self.setAccessibleName(f"Durum: {text}")
        set_css(self, f"QLabel {{ background:{bg}; color:{color}; border:1px solid {color};"
                      f" border-radius:{theme.RADIUS_FULL}px; padding:5px 14px;"
                      f" font-size:{theme.TYPE['md'][0]}px; font-weight:700; letter-spacing:.4px; }}")


class Segmented(QWidget):
    """Tek seçimli düğme grubu. Klavyeyle erişilebilir (odak alır)."""
    changed = Signal(int)

    def __init__(self, items: Sequence[str], current: int = 0, name: str = ""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, t in enumerate(items):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setObjectName("seg_first" if i == 0 else ("seg_last" if i == len(items) - 1 else "seg"))
            if name:
                b.setAccessibleName(f"{name}: {t}")
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.group.button(current).setChecked(True)
        self.group.idClicked.connect(self.changed)

    def index(self) -> int:
        return self.group.checkedId()

    def set_index(self, i: int):
        b = self.group.button(i)
        if b is not None:
            b.setChecked(True)


class JogButton(QPushButton):
    """Dead-man: basılı kaldıkça her JOG_PERIOD_S'de `tick`; bırakma/odak kaybında `released_hold`.
    hold_mode=False iken (adım modu) her tıklama tek `step` sinyali üretir.

    Basılı tutulurken `driving` özelliği açılır: tema bunu aksan rengiyle gösterir, böylece
    komutun gerçekten aktığı görülür (eskiden yalnız `:pressed` rengi vardı)."""
    tick = Signal()
    released_hold = Signal()
    step = Signal()

    def __init__(self, text: str, tip: str = ""):
        super().__init__(text)
        self.setObjectName("jog")
        self.setAutoRepeat(False)
        # Dead-man düğmesi odak almaz: Space ile tetiklenmesi E-STOP kısayolunu gölgeler.
        self.setFocusPolicy(Qt.NoFocus)
        if tip:
            self.setToolTip(tip)
            self.setAccessibleName(tip)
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

    def _set_driving(self, on: bool):
        if bool(self.property("driving")) == on:
            return
        self.setProperty("driving", on)
        st = self.style()
        st.unpolish(self)
        st.polish(self)

    def _begin(self):
        if not self.hold_mode:
            self.step.emit()
            return
        self._holding = True
        self._set_driving(True)
        # Zamanlayıcı ilk tikten ÖNCE başlar: ilk tik reddedilip force_release çağrılırsa
        # zamanlayıcıyı da durdurur. Ters sırada tik reddedilince zamanlayıcı yine başlıyor,
        # düğme bırakıldıktan sonra da JOG göndermeye devam ediyordu.
        self._timer.start()
        self.tick.emit()

    def force_release(self):
        if not self._holding:
            return
        self._holding = False
        self._set_driving(False)
        self._timer.stop()
        self.released_hold.emit()

    def setEnabled(self, on: bool):
        if not on:
            self.force_release()
        if on != self.isEnabled():
            super().setEnabled(on)


class LimitBar(QWidget):
    """Eklem aralığı: iz, sıfır çizgisi, mevcut açı işaretçisi, (varsa) hedef işaretçisi.

    v1.12: dolgu, topuz ve hedef çizgisi yeni değere kısa bir animasyonla (`GLIDE_MS`) kayar; eklem
    hareket ederken topuzun çevresinde hafif bir hale yanar; limit uyarısı rengi yumuşakça geçer.
    `value`/`target`/`warn` her zaman gerçek (son) değerdir; yalnızca çizim animasyonludur, açının
    sayısal okuması (satırdaki metin) animasyonsuz ve gecikmesizdir.
    """

    GLIDE_MS = 140      # telemetri ~30 Hz: bir sonraki örnek gelmeden yetişir, gecikme hissettirmez
    WARN_MS = 220

    def __init__(self, lo: float, hi: float):
        super().__init__()
        self.lo, self.hi = lo, hi
        self.value: Optional[float] = None
        self.target: Optional[float] = None
        self.warn = False
        self._sv: Optional[float] = None       # çizilen (animasyonlu) değer
        self._st: Optional[float] = None       # çizilen hedef
        self._sw = 0.0                         # uyarı rengi karışımı 0..1
        self._glow = 0.0                       # hareket halesi 0..1
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(self.GLIDE_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._step)
        self._from = (0.0, 0.0)
        self._to = (0.0, 0.0)
        self._warn_anim = QVariantAnimation(self)
        self._warn_anim.setDuration(self.WARN_MS)
        self._warn_anim.setEasingCurve(QEasingCurve.InOutQuad)
        self._warn_anim.valueChanged.connect(self._warn_step)
        self._glow_anim = QVariantAnimation(self)
        self._glow_anim.setDuration(600)
        self._glow_anim.setEasingCurve(QEasingCurve.OutQuad)
        self._glow_anim.valueChanged.connect(self._glow_step)
        self.setFixedHeight(14)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, value: Optional[float], target: Optional[float] = None, warn: bool = False):
        key = (None if value is None else round(value, 1), None if target is None else round(target, 1), warn)
        if key == (None if self.value is None else round(self.value, 1),
                   None if self.target is None else round(self.target, 1), self.warn):
            return
        moved = value is not None and self.value is not None and abs(value - self.value) >= 0.05
        self.value, self.target, self.warn = value, target, warn
        live = self.isVisible()
        if value is None or self._sv is None or not live:
            self._anim.stop()
            self._sv = value
        if target is None or self._st is None or not live:
            self._st = target
        if live and (value is not None and self._sv is not None) and (self._sv != value or (
                target is not None and self._st is not None and self._st != target)):
            self._from = (self._sv, self._st if self._st is not None else 0.0)
            self._to = (value, target if target is not None else 0.0)
            self._anim.stop()
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.start()
        if live:
            self._warn_anim.stop()
            self._warn_anim.setStartValue(self._sw)
            self._warn_anim.setEndValue(1.0 if warn else 0.0)
            self._warn_anim.start()
        else:
            self._sw = 1.0 if warn else 0.0
        if moved and live:
            self._glow = 1.0
            self._glow_anim.stop()
            self._glow_anim.setStartValue(1.0)
            self._glow_anim.setEndValue(0.0)
            self._glow_anim.start()
        self.update()

    # ---------------------------------------------------------------- animasyon
    def _step(self, k):
        if k is None:                          # animasyon sıfırlanırken gelen geçersiz değer
            return
        k = float(k)
        if self.value is not None:
            self._sv = self._from[0] + (self._to[0] - self._from[0]) * k
        if self.target is not None and self._st is not None:
            self._st = self._from[1] + (self._to[1] - self._from[1]) * k
        self.update()

    def _warn_step(self, v):
        if v is not None:
            self._sw = float(v)
            self.update()

    def _glow_step(self, v):
        if v is not None:
            self._glow = float(v)
            self.update()

    def shown(self) -> tuple:
        """Çizilen (animasyonlu) değer ve hedef: testler ve ekran görüntüleri için."""
        return self._sv, self._st

    def settle(self):
        """Animasyonları bitirir (ekran görüntüsü / test)."""
        for a in (self._anim, self._warn_anim, self._glow_anim):
            a.stop()
        self._sv, self._st = self.value, self.target
        self._sw, self._glow = (1.0 if self.warn else 0.0), 0.0
        self.update()

    def _x(self, v: float) -> float:
        w = self.width() - 12
        return 6 + w * (max(self.lo, min(self.hi, v)) - self.lo) / (self.hi - self.lo)

    def _fill(self) -> QColor:
        a, b = QColor(theme.ACCENT), QColor(theme.WARN)
        k = max(0.0, min(1.0, self._sw))
        return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k),
                      int(a.blue() + (b.blue() - a.blue()) * k))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        cy = h / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.SUNKEN))
        p.drawRoundedRect(QRectF(6, cy - 3, self.width() - 12, 6), 3, 3)
        x0 = self._x(0.0)
        fill = self._fill()
        if self._sv is not None:
            xv = self._x(self._sv)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(min(x0, xv), cy - 3, abs(xv - x0), 6), 3, 3)
        p.setPen(QPen(QColor(theme.TEXT_FAINT), 1))
        p.drawLine(int(x0), int(cy - 5), int(x0), int(cy + 5))
        if self._st is not None:
            xt = self._x(self._st)
            p.setPen(QPen(QColor(theme.OK_LED), 2))
            p.drawLine(int(xt), 1, int(xt), h - 1)
        if self._sv is not None:
            xv = self._x(self._sv)
            if self._glow > 0.01:
                halo = QColor(fill)
                halo.setAlphaF(0.35 * self._glow)
                p.setPen(Qt.NoPen)
                p.setBrush(halo)
                p.drawEllipse(QPointF(xv, cy), 7 + 3 * self._glow, 7 * min(1.0, h / 14.0))
            p.setPen(QPen(QColor(theme.BG), 2))
            p.setBrush(QColor(theme.WARN) if self._sw > 0.5 else QColor(theme.TEXT))
            p.drawEllipse(QRectF(xv - 6, cy - 6, 12, 12))


class _JogRowBase(QFrame):
    """Jog satırlarının paylaşılan iskeleti: eksi düğmesi | orta | artı düğmesi."""

    def __init__(self, neg_glyph: str, pos_glyph: str, neg_tip: str, pos_tip: str):
        super().__init__()
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, theme.SPACE_1, 0, theme.SPACE_1)
        self.lay.setSpacing(theme.SPACE_3)
        self.minus = JogButton(neg_glyph, neg_tip)
        self.plus = JogButton(pos_glyph, pos_tip)

    def set_compact(self, on: bool):
        """Kısa pencerede sıkı düzen: küçük jog düğmeleri (tema `compact` özelliği)."""
        for b in (self.minus, self.plus):
            if b.property("compact") != on:
                b.setProperty("compact", on)
                b.style().unpolish(b)
                b.style().polish(b)
        self.lay.setContentsMargins(0, 1 if on else theme.SPACE_1, 0, 1 if on else theme.SPACE_1)

    def set_hold_mode(self, hold: bool):
        for b in (self.minus, self.plus):
            b.force_release()
            b.hold_mode = hold

    @property
    def driving(self) -> bool:
        return self.minus.holding or self.plus.holding


# Eksen başına yön glifi: yatay "−/+" ile J1 dönüşü ve Z yüksekliği mekânsal karşılık bulmuyordu.
JOINT_GLYPHS = {
    "J1": ("↺", "↻", "Saat yönünün tersine", "Saat yönünde"),
    "J2": ("↓", "↑", "Omuz aşağı", "Omuz yukarı"),
    "J3": ("↓", "↑", "Dirsek aşağı", "Dirsek yukarı"),
    "J4": ("↺", "↻", "Bilek saat yönünün tersine", "Bilek saat yönünde"),
}
CART_GLYPHS = {
    "X": ("←", "→", "X eksi (geri)", "X artı (ileri)"),
    "Y": ("→", "←", "Y eksi (sağ)", "Y artı (sol)"),
    "Z": ("↓", "↑", "Z eksi (aşağı)", "Z artı (yukarı)"),
}


class JointRow(_JogRowBase):
    """Tek eklem: jog(−) | ad + açı + aralık çubuğu | jog(+)."""

    def __init__(self, joint: Joint):
        ng, pg, nt, pt = JOINT_GLYPHS.get(joint.key, ("−", "+", "Eksi yön", "Artı yön"))
        super().__init__(ng, pg, f"{joint.key} {joint.name}: {nt}", f"{joint.key} {joint.name}: {pt}")
        self.joint = joint
        self.lay.addWidget(self.minus)

        mid = QVBoxLayout()
        mid.setSpacing(theme.SPACE_1)
        top = QHBoxLayout()
        top.setSpacing(theme.SPACE_2)
        top.addWidget(label(joint.key, "jointkey"))
        self.name_lbl = label(joint.name, DIM)
        top.addWidget(self.name_lbl)
        top.addStretch(1)
        self._compact = False
        self.readout = label("—", READOUT)
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.readout.setMinimumWidth(112)
        top.addWidget(self.readout)
        mid.addLayout(top)
        self.bar = LimitBar(joint.min_deg, joint.max_deg)
        mid.addWidget(self.bar)
        rng = QHBoxLayout()
        self.lo_lbl = label(f"{joint.min_deg:+.0f}°", FAINT)
        rng.addWidget(self.lo_lbl)
        rng.addStretch(1)
        self.limit_note = label("", WARNTEXT)
        rng.addWidget(self.limit_note)
        rng.addStretch(1)
        self.hi_lbl = label(f"{joint.max_deg:+.0f}°", FAINT)
        rng.addWidget(self.hi_lbl)
        self.rng_row = QWidget()
        self.rng_row.setLayout(rng)
        rng.setContentsMargins(0, 0, 0, 0)
        mid.addWidget(self.rng_row)
        self.lay.addLayout(mid, 1)
        self.lay.addWidget(self.plus)
        self._last_txt = None

    def set_compact(self, on: bool):
        super().set_compact(on)
        if on == self._compact:
            return
        self._compact = on
        # Sıkı düzende aralık satırı gizlenir; limit notu adın yanına geçer (yalnız renk yetmez).
        self.rng_row.setVisible(not on)
        self._show_note()
        r = self.readout.objectName()
        if r in (READOUT, "readout_sm"):
            set_role(self.readout, "readout_sm" if on else READOUT)

    def _show_note(self):
        note = self.limit_note.text()
        self.name_lbl.setText(f"{self.joint.name}   {note}" if (self._compact and note) else self.joint.name)
        set_role(self.name_lbl, WARNTEXT if (self._compact and note) else DIM)

    def set_range(self, lo: float, hi: float):
        """Ayarlanabilir sınırlı eklem (J4): aralık çubuğu ve etiketler yeni sınırları izler."""
        from dataclasses import replace     # yerel: dosya başı içe aktarmaları tasarım dalıyla çakışmasın
        if (lo, hi) == (self.joint.min_deg, self.joint.max_deg):
            return
        self.joint = replace(self.joint, min_deg=lo, max_deg=hi)
        self.bar.lo, self.bar.hi = lo, hi
        self.bar.update()
        self.lo_lbl.setText(f"{lo:+.0f}°")
        self.hi_lbl.setText(f"{hi:+.0f}°")

    def set_angle(self, deg: Optional[float], homed: bool, target: Optional[float] = None,
                  note: str = ""):
        txt = "—" if deg is None else f"{deg:+.2f}°"
        if txt != self._last_txt:
            self._last_txt = txt
            self.readout.setText(txt)
        warn = False
        if deg is not None and homed:
            warn = deg <= self.joint.min_deg + 0.5 or deg >= self.joint.max_deg - 0.5
        normal = "readout_sm" if self._compact else READOUT
        set_role(self.readout, "readout_warn" if warn else (normal if homed else "readout_dim"))
        # Yalnız renkle anlatmak yeterli değil: limitte metin de çıkar.
        note = "⚠ limitte" if warn else note
        if self.limit_note.text() != note:
            self.limit_note.setText(note)
            self._show_note()
        self.bar.set(deg, target, warn)


class CartRow(_JogRowBase):
    """Tek eksen (X/Y/Z): jog(−) | ad + konum | jog(+)."""

    def __init__(self, key: str, name: str):
        ng, pg, nt, pt = CART_GLYPHS.get(key, ("−", "+", "Eksi yön", "Artı yön"))
        super().__init__(ng, pg, f"{key} {name}: {nt}", f"{key} {name}: {pt}")
        self.lay.addWidget(self.minus)
        self.lay.addWidget(label(key, "jointkey"))
        self.lay.addWidget(label(name, DIM))
        self.lay.addStretch(1)
        self.readout = label("—", READOUT)
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.readout.setMinimumWidth(112)   # basamak değişince satır oynamasın
        self.lay.addWidget(self.readout)
        self.unit = label("mm", "unit")
        self.lay.addWidget(self.unit)
        self.lay.addWidget(self.plus)

    def set_value(self, mm: Optional[float]):
        txt = "—" if mm is None else f"{mm:+.1f}"
        if txt != self.readout.text():
            self.readout.setText(txt)


def hsep() -> QFrame:
    f = QFrame()
    f.setObjectName("hsep")
    f.setFixedHeight(1)
    return f


def vsep() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    f.setFrameShape(QFrame.VLine)
    return f


class SpeedBar(QSlider):
    """Üst bardaki hız çarpanı: kendi çizdiği, animasyonlu yatay çubuk.

    QSlider'ın değer/klavye/sinyal davranışı aynen korunur (testler ve kısayollar `setValue`
    kullanır); yalnızca görünüm ve fare elle çizilir. Zemin boyanmaz, üst barla bütün görünür.
    Dolgu ve tutamaç yeni değere kayarak gider; üzerine gelince/basılınca tutamaç büyür ve
    çevresinde yumuşak bir hale belirir. `warn_above` üstünde dolgu uyarı rengine geçer.
    """

    TRACK_H = 6
    KNOB_R = 7.0
    KNOB_R_ACTIVE = 9.0
    HALO_R = 15.0

    def __init__(self, warn_above: int = 50, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.warn_above = warn_above
        self.setObjectName("speedbar")
        self.setFixedHeight(int(2 * self.HALO_R) + 2)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self._shown = float(self.value())      # çizilen (animasyonlu) değer
        self._hover = 0.0                      # 0..1, üzerine gelme/basma vurgusu
        self._dragging = False
        self._val_anim = QVariantAnimation(self)
        self._val_anim.setDuration(220)
        self._val_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._val_anim.valueChanged.connect(self._set_shown)
        self._hov_anim = QVariantAnimation(self)
        self._hov_anim.setDuration(140)
        self._hov_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._hov_anim.valueChanged.connect(self._set_hover)
        self.valueChanged.connect(self._animate_to)

    # ---------------------------------------------------------------- animasyon
    def _set_shown(self, v):
        if v is None:                          # animasyon sıfırlanırken gelen geçersiz değer
            return
        self._shown = float(v)
        self.update()

    def _set_hover(self, v):
        if v is None:
            return
        self._hover = float(v)
        self.update()

    def _animate_to(self, v: int):
        if self._dragging or not self.isVisible():
            self._val_anim.stop()
            self._set_shown(v)                 # sürüklerken parmağı gecikmesiz izle
            return
        self._val_anim.stop()
        self._val_anim.setStartValue(self._shown)
        self._val_anim.setEndValue(float(v))
        self._val_anim.start()

    def _hover_to(self, target: float):
        self._hov_anim.stop()
        self._hov_anim.setStartValue(self._hover)
        self._hov_anim.setEndValue(target)
        self._hov_anim.start()

    def shown_value(self) -> float:
        return self._shown

    # ---------------------------------------------------------------- geometri
    def _track(self) -> QRectF:
        pad = self.HALO_R
        cy = self.height() / 2.0
        return QRectF(pad, cy - self.TRACK_H / 2.0, max(1.0, self.width() - 2 * pad), self.TRACK_H)

    def _x_of(self, v: float) -> float:
        t = self._track()
        span = max(1, self.maximum() - self.minimum())
        return t.left() + (v - self.minimum()) / span * t.width()

    def _value_at(self, x: float) -> int:
        t = self._track()
        frac = min(1.0, max(0.0, (x - t.left()) / t.width()))
        raw = self.minimum() + frac * (self.maximum() - self.minimum())
        step = max(1, self.singleStep())
        return int(min(self.maximum(), max(self.minimum(), round(raw / step) * step)))

    def _fill_color(self, v: float) -> QColor:
        return QColor(theme.WARN if v > self.warn_above else theme.ACCENT)

    # ---------------------------------------------------------------- fare
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        self._dragging = True
        self.setSliderDown(True)
        self._hover_to(1.0)
        self.setValue(self._value_at(e.position().x()))
        e.accept()

    def mouseMoveEvent(self, e):
        if self._dragging:
            self.setValue(self._value_at(e.position().x()))
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._dragging and e.button() == Qt.LeftButton:
            self._dragging = False
            self.setSliderDown(False)
            if not self.underMouse():
                self._hover_to(0.0)
            e.accept()
        else:
            super().mouseReleaseEvent(e)

    def enterEvent(self, e):
        self._hover_to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._dragging:
            self._hover_to(0.0)
        super().leaveEvent(e)

    # ---------------------------------------------------------------- çizim
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._track()
        r = self.TRACK_H / 2.0
        enabled = self.isEnabled()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.OVERLAY))
        p.drawRoundedRect(t, r, r)
        # çeyrek işaretleri: ölçeği okutur, dolgunun altında kalır
        p.setBrush(QColor(theme.BORDER_STRONG))
        for q in (0.25, 0.5, 0.75):
            v = self.minimum() + q * (self.maximum() - self.minimum())
            p.drawEllipse(QPointF(self._x_of(v), t.center().y()), 1.5, 1.5)
        x = self._x_of(self._shown)
        col = self._fill_color(self._shown) if enabled else QColor(theme.TEXT_FAINT)
        fill = QRectF(t.left(), t.top(), max(0.0, x - t.left()), t.height())
        p.setBrush(col)
        p.drawRoundedRect(fill, r, r)
        c = QPointF(x, t.center().y())
        if self._hover > 0.0 and enabled:
            halo = QColor(col)
            halo.setAlphaF(0.22 * self._hover)
            p.setBrush(halo)
            p.drawEllipse(c, self.HALO_R * (0.7 + 0.3 * self._hover), self.HALO_R * (0.7 + 0.3 * self._hover))
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT_HI), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, self.KNOB_R_ACTIVE + 4, self.KNOB_R_ACTIVE + 4)
        kr = self.KNOB_R + (self.KNOB_R_ACTIVE - self.KNOB_R) * self._hover
        p.setPen(QPen(col, 3))
        p.setBrush(QColor(theme.TEXT))
        p.drawEllipse(c, kr, kr)
        p.end()
