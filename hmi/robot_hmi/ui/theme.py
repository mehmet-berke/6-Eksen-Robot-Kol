"""Tasarım sistemi: "Görev Kontrol" (lacivert zemin, camgöbeği aksan).

Yön (Aralık 2026 tasarım denetimi): telemetri öne çıkan, kokpit/görev kontrol dili. Derin
lacivert yüzeyler, canlı ya da seçili olanı gösteren camgöbeği aksan, ölçüler mono yazıyla.
Görsel kural (CLAUDE.md) değişmedi: kırmızı/kehribar/yeşil yalnızca alarm, acil durum ve durum
göstergeleri için; E-STOP ekrandaki tek dolu kırmızı öğedir.

Bu dosya tek kaynaktır: renk, tipografi, boşluk, yarıçap ve durum eşlemeleri burada tanımlanır.
Sayfa ve bileşen dosyaları renk/punto sayısı yazmaz, buradaki adları ya da QSS nesne adlarını
kullanır (`tests/test_design.py` bunu denetler).

Kontrast: gövde metni ve ikincil metin zeminine karşı en az 4.5:1, etkileşimli bileşen kenarı
en az 3:1 (WCAG 2.1 AA / 1.4.11). Değerler `tests/test_design.py` içinde hesaplanarak denetlenir.
"""

from __future__ import annotations

import os
import tempfile

# ---------------------------------------------------------------- boşluk ve yarıçap
# 4 tabanlı ölçek. Kart dolgusu SPACE_4/SPACE_3, sayfa SPACE_6/SPACE_4, satır arası SPACE_2.
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_6 = 24
SPACE_8 = 32

RADIUS_SM = 4     # rozet, küçük öğe
RADIUS_CTRL = 6   # buton, girdi, segment (tek yarıçap: kontroller aynı aileden görünür)
RADIUS_MD = 10    # kart, jog
RADIUS_FULL = 999  # eski ad; Qt yüksekliğin yarısından büyük yarıçapı yok sayar, hap için PILL_H/2

# Dokunma/tıklama hedefi asgarisi (endüstriyel kullanım, eldivenli el)
HIT_MIN = 34
PILL_H = 30

# ---------------------------------------------------------------- yüzeyler
BG = "#070c16"            # pencere zemini (derin lacivert)
SURFACE = "#0b1322"       # üst bar, gezinme çubuğu
CARD = "#101a2c"          # kart (enstrüman paneli)
CARD_EDGE = "#22324f"     # kartın üst kenar ışığı (panel hissi)
OVERLAY = "#18263d"       # buton, girdi
HOVER = "#213352"         # buton/girdi üzerine gelme
SUNKEN = "#060b14"        # grafik, konsol, tablo, 3B zemini

# Eski adlar (geriye uyumluluk; yeni kodda yüzey adlarını kullan)
BG2 = SUNKEN
CARD_HI = OVERLAY
CARD_HOVER = HOVER

# ---------------------------------------------------------------- kenarlar
BORDER = "#1f2d45"         # ayırıcı, kart kenarı (dekoratif)
BORDER_STRONG = "#5b7096"  # etkileşimli bileşen sınırı (girdi, checkbox, slider) — karta 3.5:1
BORDER_HI = BORDER_STRONG  # eski ad

# ---------------------------------------------------------------- metin
TEXT = "#eaf1fb"           # gövde
TEXT_DIM = "#a9b9cf"       # ikincil (CARD üzerinde 8.7:1)
TEXT_FAINT = "#8a9cb6"     # üçüncül, en küçük punto (CARD 6.2:1, zebra 5.7:1)
TEXT_DISABLED = "#5d6d86"  # devre dışı kontrol (WCAG'de muaf; yine de okunur, CARD 3.3:1)
TEXT_ON_ACCENT = "#03141b"
TEXT_ON_DANGER = "#ffffff"

# ---------------------------------------------------------------- aksan
ACCENT = "#2cc8e8"         # camgöbeği: canlı / seçili / birincil eylem
ACCENT_HI = "#6fdcf2"      # odak halkası, üzerine gelme
ACCENT_DK = "#0b3142"      # seçili zemin
ACCENT_PRESSED = "#0e4559"

# ---------------------------------------------------------------- anlam renkleri
OK_LED = "#3fb37f"
OK_DK = "#10301f"
WARN = "#e8a93a"
WARN_DK = "#3d2e12"
WARN_TEXT = "#ffe7bf"
ALARM = "#e5484d"          # kenarlık ve dolu zemin
ALARM_HI = "#f06a6e"       # koyu zemin üzerinde alarm METNİ (5.8:1)
ALARM_DK = "#4a1719"
ALARM_BAND = "#5c1a1e"     # alarm bandı zemini (eskisinden güçlü; metin 11:1)
ALARM_TEXT = "#ffd9da"
DANGER_SOLID = "#d03a3f"   # E-STOP zemini; beyaz yazıyla 4.8:1
DANGER_SOLID_HI = "#e5484d"
DANGER_SOLID_DOWN = "#a82f33"
DANGER_HOVER = "#5c1d20"
IDLE_LED = "#4a5a73"

# ---------------------------------------------------------------- veri görselleştirme
# J1 mavi, J2 kehribar, J3 turkuaz: mavi-mor çifti renk körlüğünde ayrılmadığı için
# 3. seri turkuaza taşındı. Eğriler ayrıca çizgi deseniyle de ayrılır (SERIES_DASH).
# Arayüz aksanı (camgöbeği) grafik çizgisi olarak kullanılmaz: J3 ile karışır.
SERIES = ("#6fb0e8", "#e0c27a", "#49a8a3")
SERIES_DASH = ("solid", "dash", "dot")
# 3B görünüm: ızgara çizgileri ve eksen üçlüsü (QPainter ile çizilir, QSS kapsamı dışında)
GRID_AXIS = "#2d4160"
GRID_LINE = "#16233a"
AXIS_X = "#e07a7a"
AXIS_Y = "#7ad08a"
AXIS_Z = "#7aa8e0"
GRID_ALPHA = 0.18
ZEBRA = "#14223a"          # tablo zebrası
HUD_PLATE = "#050a12"      # 3B görünüm üstündeki yazıların arka plakası (yarı saydam çizilir)

# ---------------------------------------------------------------- tipografi
FONT = '"Segoe UI", "Inter", "Roboto", "Arial", sans-serif'
# Etiket ve başlık yazısı: Windows'un yerleşik DIN benzeri yüzü (enstrüman paneli havası).
# Yoksa Segoe UI'ye düşer; ek bağımlılık yok.
LABEL_FONT = '"Bahnschrift", "Segoe UI", "Inter", "Arial", sans-serif'
MONO = '"Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", monospace'
LABEL_FAMILIES = ("Bahnschrift", "Segoe UI", "Inter", "Arial")
MONO_FAMILIES = ("Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono")

# (punto, kalınlık). Kalınlık yalnızca 400/600/700 (E-STOP 800 ile tek istisna).
# Mono YALNIZCA ölçüm/okuma ve konsolda kullanılır.
TYPE = {
    "xs": (12, 600),        # tablo başlığı, bölüm etiketi, gezinme
    "sm": (13, 400),        # ikincil metin
    "md": (13, 400),        # gövde (taban)
    "lg": (16, 600),        # marka, eklem anahtarı
    "xl": (22, 700),        # sayfa başlığı
    "readout": (24, 600),   # mono okuma
    "readout_sm": (16, 600),
    "estop": (17, 800),
}
FONT_SIZE_MIN = 12


def _t(key: str) -> str:
    size, weight = TYPE[key]
    return f"font-size: {size}px; font-weight: {weight};"


# ---------------------------------------------------------------- QSS görselleri
# Qt, alt kontrollere (oklar, onay işareti) stil verilince yerleşik çizimi bırakır: oklar boş
# kutu olarak kalıyordu. Küçük SVG'ler geçici klasöre bir kez yazılır, QSS url() ile kullanır.
_SVG = {
    "up": '<path d="M3 10 L8 5 L13 10" fill="none" stroke="{c}" stroke-width="2" '
          'stroke-linecap="round" stroke-linejoin="round"/>',
    "down": '<path d="M3 6 L8 11 L13 6" fill="none" stroke="{c}" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round"/>',
    "check": '<path d="M3 8.5 L6.5 12 L13 4.5" fill="none" stroke="{c}" stroke-width="2.4" '
             'stroke-linecap="round" stroke-linejoin="round"/>',
}


def _asset(name: str, color: str) -> str:
    """SVG'yi yazar, QSS için ileri eğik çizgili yolu döner; yazılamazsa boş metin."""
    try:
        d = os.path.join(tempfile.gettempdir(), "robot_hmi_qss")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"{name}-{color.lstrip('#')}.svg")
        if not os.path.exists(path):
            body = _SVG[name].format(c=color)
            with open(path, "w", encoding="utf-8") as f:
                f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" '
                        f'viewBox="0 0 16 16">{body}</svg>')
        return path.replace("\\", "/")
    except OSError:
        return ""


def _img(name: str, color: str, extra: str = "") -> str:
    path = _asset(name, color)
    return f"image: url({path}); {extra}" if path else ""


STYLESHEET = f"""
* {{ font-family: {FONT}; font-size: {TYPE['md'][0]}px; color: {TEXT}; }}
QMainWindow, QWidget#root, QStackedWidget#pages, QScrollArea, QScrollArea > QWidget > QWidget#page {{ background: {BG}; }}
QWidget#page {{ background: {BG}; }}

/* Üst bar ve gezinme */
QFrame#topbar {{ background: {SURFACE}; border: none; border-bottom: 1px solid {BORDER}; }}
QFrame#navrail {{ background: {SURFACE}; border: none; border-right: 1px solid {BORDER}; }}
QFrame#sep {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}
QFrame#hsep {{ background: {BORDER}; max-height: 1px; min-height: 1px; }}
QLabel#brand {{ font-family: {LABEL_FONT}; {_t('lg')} letter-spacing: .5px; }}
QLabel#brandsub {{ color: {TEXT_FAINT}; {_t('xs')} font-weight: 400; }}

QToolButton#nav {{
    background: transparent; border: 1px solid transparent; border-left: 3px solid transparent;
    border-top-right-radius: {RADIUS_CTRL}px; border-bottom-right-radius: {RADIUS_CTRL}px;
    color: {TEXT_DIM}; padding: 8px 2px 6px 0px; {_t('xs')}
}}
QToolButton#nav:hover {{ background: {OVERLAY}; color: {TEXT}; }}
QToolButton#nav:checked {{ background: {ACCENT_DK}; color: {TEXT}; border-left: 3px solid {ACCENT}; }}
QToolButton#nav:focus {{ color: {TEXT}; border-color: {ACCENT_HI}; }}
QToolButton#nav:checked:focus {{ border-left: 3px solid {ACCENT}; }}

/* Metin rolleri */
QLabel#dim {{ color: {TEXT_DIM}; }}
QLabel#ledsmall {{ color: {TEXT_DIM}; {_t('xs')} font-weight: 400; }}
QLabel#faint {{ color: {TEXT_FAINT}; {_t('sm')} }}
QLabel#h {{ color: {TEXT_DIM}; {_t('xs')} font-weight: 700; letter-spacing: 1px; }}
QLabel#pagetitle {{ font-family: {LABEL_FONT}; {_t('xl')} letter-spacing: .3px; }}
QLabel#readout {{ {_t('readout')} font-family: {MONO}; }}
QLabel#readout_sm {{ {_t('readout_sm')} font-family: {MONO}; color: {ACCENT_HI}; }}
QLabel#readout_warn {{ {_t('readout')} font-family: {MONO}; color: {WARN}; }}
QLabel#readout_dim {{ {_t('readout')} font-family: {MONO}; color: {TEXT_DIM}; }}
QLabel#unit {{ color: {TEXT_FAINT}; {_t('sm')} }}
QLabel#jointkey {{ font-family: {LABEL_FONT}; {_t('lg')} font-weight: 700; color: {ACCENT_HI}; }}
QLabel#mono {{ font-family: {MONO}; color: {TEXT_DIM}; }}
QLabel#warntext {{ color: {WARN}; }}
QLabel#alarmtext {{ color: {ALARM_HI}; }}
QLabel#oktext {{ color: {OK_LED}; }}
QLabel#empty {{ color: {TEXT_FAINT}; {_t('md')} }}
QLabel#fielderror {{ color: {ALARM_HI}; {_t('sm')} }}

/* Kart: enstrüman paneli. Üst kenardaki ince ışık paneli zeminden ayırır. */
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-top: 1px solid {CARD_EDGE};
    border-radius: {RADIUS_MD}px; }}
QFrame#card_ro {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: {RADIUS_MD}px; }}
/* Küçük büyük harf başlıklar gövde yazı tipinde: Bahnschrift 12 px'te Ö/Ü noktalarını yutuyordu. */
QLabel#cardtitle {{ color: {TEXT_DIM}; {_t('xs')} font-weight: 700; letter-spacing: 1.2px; }}
QLabel#badge {{ background: {OVERLAY}; color: {TEXT_DIM}; border-radius: {RADIUS_SM}px;
    padding: 2px 8px; {_t('xs')} }}
QLabel#badge_ok {{ background: {OK_DK}; color: {OK_LED}; border-radius: {RADIUS_SM}px;
    padding: 2px 8px; {_t('xs')} }}
QLabel#badge_warn {{ background: {WARN_DK}; color: {WARN}; border-radius: {RADIUS_SM}px;
    padding: 2px 8px; {_t('xs')} }}

/* Alarm bandı (görünürlük korunur) */
QFrame#alarmbar {{ background: {ALARM_BAND}; border: none; border-bottom: 2px solid {ALARM}; }}
QFrame#alarmbar QLabel {{ color: {ALARM_TEXT}; font-weight: 600; }}
QFrame#warnbar {{ background: {WARN_DK}; border: none; border-bottom: 2px solid {WARN}; }}
QFrame#warnbar QLabel {{ color: {WARN_TEXT}; font-weight: 600; }}
QPushButton#onband {{ background: transparent; border: 1px solid {ALARM_TEXT}; color: {ALARM_TEXT}; }}
QPushButton#onband:hover {{ background: rgba(255,217,218,28); }}
QPushButton#onband:focus {{ border-color: #ffffff; }}
/* Bant üzerindeki CLEAR FAULT: ters renk, E-STOP'a benzemeden en belirgin eylem */
QFrame#alarmbar QPushButton#danger {{ background: {ALARM_TEXT}; color: {ALARM_DK}; border-color: {ALARM_TEXT}; }}
QFrame#alarmbar QPushButton#danger:hover {{ background: #ffffff; border-color: #ffffff; }}

/* Butonlar: üç kademe. Birincil = dolu camgöbeği, ikincil = yükseltilmiş yüzey + kenar,
   devre dışı = saydam + kesikli kenar (ikincilden açıkça ayrılır). */
QPushButton {{
    background: {OVERLAY}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_CTRL}px;
    padding: 7px 14px; min-height: {HIT_MIN - 18}px; font-weight: 600; color: {TEXT};
}}
QPushButton:hover {{ background: {HOVER}; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT_DK}; }}
QPushButton:focus {{ border-color: {ACCENT_HI}; background: {HOVER}; }}
QPushButton:disabled {{ color: {TEXT_DISABLED}; background: transparent; border: 1px dashed {BORDER_STRONG}; }}
QPushButton:checked {{ background: {ACCENT_DK}; border-color: {ACCENT}; color: {TEXT}; }}

QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: {TEXT_ON_ACCENT}; font-weight: 700; }}
QPushButton#primary:hover {{ background: {ACCENT_HI}; border-color: {ACCENT_HI}; }}
QPushButton#primary:focus {{ background: {ACCENT_HI}; border: 2px solid {TEXT}; }}
QPushButton#primary:pressed {{ background: {ACCENT_PRESSED}; color: {TEXT}; }}
QPushButton#primary:disabled {{ background: transparent; border: 1px dashed {BORDER_STRONG}; color: {TEXT_DISABLED}; }}

QPushButton#danger {{ background: {ALARM_DK}; border-color: {ALARM}; color: {ALARM_TEXT}; }}
QPushButton#danger:hover {{ background: {DANGER_HOVER}; border-color: {ALARM_HI}; }}
QPushButton#danger:focus {{ background: {DANGER_HOVER}; border-color: {ALARM_TEXT}; }}
QPushButton#danger:disabled {{ background: transparent; border: 1px dashed {BORDER_STRONG}; color: {TEXT_DISABLED}; }}

QPushButton#seg, QPushButton#seg_first, QPushButton#seg_last {{
    {_t('sm')} font-weight: 600; padding: 7px 12px; min-height: {HIT_MIN - 16}px;
}}
QPushButton#seg {{ border-radius: 0; border-left-width: 0; }}
QPushButton#seg_first {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
QPushButton#seg_last {{ border-top-left-radius: 0; border-bottom-left-radius: 0; border-left-width: 0; }}
QPushButton#seg:checked, QPushButton#seg_first:checked, QPushButton#seg_last:checked {{
    background: {ACCENT_DK}; color: {ACCENT_HI}; border-color: {ACCENT}; font-weight: 700; }}

QPushButton#jog {{
    font-size: 22px; font-weight: 700; min-width: 52px; max-width: 52px; min-height: 52px; max-height: 52px;
    border-radius: {RADIUS_MD}px; padding: 0; background: {OVERLAY};
}}
QPushButton#jog:hover {{ border-color: {ACCENT}; color: {ACCENT_HI}; }}
QPushButton#jog:pressed {{ background: {ACCENT}; color: {TEXT_ON_ACCENT}; border-color: {ACCENT_HI}; }}
QPushButton#jog[driving="true"] {{ background: {ACCENT}; color: {TEXT_ON_ACCENT}; border-color: {ACCENT_HI}; }}
QPushButton#jog:disabled {{ background: transparent; color: {TEXT_DISABLED}; border: 1px dashed {BORDER_STRONG}; }}

QPushButton#estop {{
    background: {DANGER_SOLID}; color: {TEXT_ON_DANGER}; {_t('estop')} letter-spacing: 1px;
    border: 2px solid {DANGER_SOLID_HI}; border-radius: {RADIUS_MD}px;
    min-width: 132px; min-height: 48px; padding: 4px 14px;
}}
QPushButton#estop:hover {{ background: {DANGER_SOLID_HI}; }}
QPushButton#estop:pressed {{ background: {DANGER_SOLID_DOWN}; }}

QPushButton#stopbtn {{
    background: {WARN_DK}; border: 2px solid {WARN}; color: {WARN_TEXT}; font-size: 16px; font-weight: 700;
    letter-spacing: 1px; min-height: 48px; min-width: 92px; border-radius: {RADIUS_MD}px; padding: 4px 14px;
}}
QPushButton#stopbtn:hover {{ background: #4d3a16; }}
QPushButton#stopbtn:focus {{ border-color: {WARN_TEXT}; }}
QPushButton#stopbtn:disabled {{ border: 2px dashed {BORDER_STRONG}; color: {TEXT_DISABLED}; background: transparent; }}

QToolButton#viewbtn {{ background: {OVERLAY}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_CTRL}px;
    padding: 5px 10px; min-height: {HIT_MIN - 14}px; color: {TEXT_DIM}; {_t('xs')} }}
QToolButton#viewbtn:hover {{ color: {TEXT}; border-color: {ACCENT}; }}
QToolButton#viewbtn:checked {{ background: {ACCENT_DK}; color: {ACCENT_HI}; border-color: {ACCENT}; }}
QToolButton#viewbtn:focus {{ color: {TEXT}; border-color: {ACCENT_HI}; }}
QToolButton#iconbtn {{ background: {OVERLAY}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_CTRL}px;
    padding: 5px; min-width: {HIT_MIN - 8}px; min-height: {HIT_MIN - 8}px; }}
QToolButton#iconbtn:hover {{ background: {HOVER}; border-color: {ACCENT}; }}
QToolButton#iconbtn:focus {{ background: {HOVER}; border-color: {ACCENT_HI}; }}
QToolButton#iconbtn:disabled {{ background: transparent; border: 1px dashed {BORDER_STRONG}; }}
QToolButton#helpbtn {{ background: transparent; border: 1px solid transparent; border-radius: {RADIUS_CTRL}px;
    color: {TEXT_DIM}; padding: 6px 2px; {_t('xs')} }}
QToolButton#helpbtn:hover {{ background: {OVERLAY}; color: {TEXT}; }}
QToolButton#helpbtn:focus {{ color: {TEXT}; border-color: {ACCENT_HI}; }}

/* Girdiler */
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {SUNKEN}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_CTRL}px;
    padding: 6px 8px; min-height: {HIT_MIN - 18}px; selection-background-color: {ACCENT_DK};
}}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: {TEXT_FAINT}; }}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {ACCENT_HI}; }}
QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled, QLineEdit:disabled {{
    color: {TEXT_DIM}; border: 1px dashed {BORDER_STRONG}; background: transparent; }}
QDoubleSpinBox[error="true"], QSpinBox[error="true"], QLineEdit[error="true"] {{ border-color: {ALARM}; }}
QComboBox {{ padding-right: 26px; }}
QComboBox::drop-down {{ border: none; width: 24px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ {_img('down', TEXT_DIM, 'width: 12px; height: 12px;')} }}
QComboBox::down-arrow:disabled {{ {_img('down', TEXT_DISABLED, 'width: 12px; height: 12px;')} }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER_STRONG};
    selection-background-color: {ACCENT_DK}; padding: 4px; outline: 0; }}
QDoubleSpinBox, QSpinBox {{ padding-right: 24px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{
    width: 22px; background: {OVERLAY}; border-left: 1px solid {BORDER}; subcontrol-origin: border; }}
QDoubleSpinBox::up-button, QSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: {RADIUS_CTRL}px; }}
QDoubleSpinBox::down-button, QSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: {RADIUS_CTRL}px; }}
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover,
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {HOVER}; }}
QDoubleSpinBox::up-arrow, QSpinBox::up-arrow {{ {_img('up', TEXT_DIM, 'width: 10px; height: 10px;')} }}
QDoubleSpinBox::down-arrow, QSpinBox::down-arrow {{ {_img('down', TEXT_DIM, 'width: 10px; height: 10px;')} }}
QDoubleSpinBox::up-arrow:disabled, QSpinBox::up-arrow:disabled,
QDoubleSpinBox::up-arrow:off, QSpinBox::up-arrow:off {{ {_img('up', TEXT_DISABLED, 'width: 10px; height: 10px;')} }}
QDoubleSpinBox::down-arrow:disabled, QSpinBox::down-arrow:disabled,
QDoubleSpinBox::down-arrow:off, QSpinBox::down-arrow:off {{ {_img('down', TEXT_DISABLED, 'width: 10px; height: 10px;')} }}

/* Metin alanları */
QPlainTextEdit {{ background: {SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_MD}px;
    font-family: {MONO}; {_t('sm')} color: {TEXT}; padding: 4px; }}
QPlainTextEdit:focus, QTextBrowser:focus {{ border-color: {ACCENT_HI}; }}
QTextBrowser, QTextEdit {{ background: {SUNKEN}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: {RADIUS_MD}px; padding: 8px; selection-background-color: {ACCENT_DK}; }}

/* Liste ve tablo */
QListWidget {{ background: {SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_MD}px; }}
QListWidget::item {{ padding: 7px 8px; border-bottom: 1px solid {BORDER}; }}
QListWidget::item:selected {{ background: {ACCENT_DK}; color: {TEXT}; }}
QListWidget:focus {{ border-color: {ACCENT_HI}; }}

QTableWidget {{ background: {SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_MD}px;
    gridline-color: {BORDER}; selection-background-color: {ACCENT_DK}; selection-color: {TEXT};
    alternate-background-color: {ZEBRA}; }}
QTableWidget:focus {{ border-color: {ACCENT_HI}; }}
QTableWidget::item {{ padding: 4px 6px; }}
QHeaderView::section {{ background: {CARD}; color: {TEXT_DIM}; border: none;
    border-bottom: 1px solid {BORDER_STRONG}; padding: 6px; {_t('xs')} font-weight: 700; }}
QTableCornerButton::section {{ background: {CARD}; border: none; }}
/* Kart içindeki tablo kartın parçası: zemin kartla aynı, satırları zebra ayırır. */
QFrame#card QTableWidget {{ background: {CARD}; border: 1px solid transparent; }}
QFrame#card QTableWidget:focus {{ border-color: {ACCENT_HI}; }}

/* Kaydırıcı: dolu kısım aksan, kalan kısım ray; devre dışıyken sönük */
QSlider {{ min-height: 24px; }}
QSlider::groove:horizontal {{ height: 6px; background: {OVERLAY}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::add-page:horizontal {{ background: {OVERLAY}; border: 1px solid {BORDER}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; height: 14px; margin: -6px 0;
    border-radius: 9px; border: 2px solid {ACCENT}; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT_HI}; }}
QSlider:focus::handle:horizontal {{ border-color: {ACCENT_HI}; background: {ACCENT_HI}; }}
QSlider::sub-page:horizontal:disabled {{ background: {BORDER_STRONG}; }}
QSlider::add-page:horizontal:disabled {{ background: {SURFACE}; }}
QSlider::handle:horizontal:disabled {{ background: {TEXT_DISABLED}; border-color: {BORDER_STRONG}; }}

QTabWidget::pane {{ background: transparent; border: none; top: 0px; }}
/* Kart içindeki sekme/yığın sayfaları kartla aynı zeminde: ayrı koyu blok görünmesin. */
QFrame#card QStackedWidget, QFrame#card QStackedWidget > QWidget,
QFrame#card_ro QStackedWidget, QFrame#card_ro QStackedWidget > QWidget {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 7px 14px; border: none;
    border-bottom: 2px solid transparent; font-weight: 600; margin-right: 4px; }}
QTabBar::tab:selected {{ color: {ACCENT_HI}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:focus {{ color: {TEXT}; border-bottom: 2px solid {ACCENT_HI}; }}

QCheckBox {{ color: {TEXT_DIM}; spacing: 8px; }}
QCheckBox:hover {{ color: {TEXT}; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {BORDER_STRONG};
    border-radius: {RADIUS_SM}px; background: {SUNKEN}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
    {_img('check', TEXT_ON_ACCENT)} }}
QCheckBox::indicator:disabled {{ border-style: dashed; background: transparent; }}
QCheckBox:focus {{ color: {TEXT}; }}
QCheckBox:focus::indicator {{ border-color: {ACCENT_HI}; }}

QProgressBar {{ background: {SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_SM}px;
    height: 8px; text-align: center; color: {TEXT_DIM}; {_t('xs')} }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

QStatusBar {{ background: {SURFACE}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; min-height: 28px; }}
QStatusBar::item {{ border: none; }}
QStatusBar QPushButton {{ padding: 3px 12px; min-height: 16px; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER_STRONG}; padding: 4px; }}
QMenu::item {{ padding: 6px 24px; border-radius: {RADIUS_SM}px; }}
QMenu::item:selected {{ background: {ACCENT_DK}; }}
QToolTip {{ background: {OVERLAY}; color: {TEXT}; border: 1px solid {BORDER_STRONG}; padding: 6px; }}
QSplitter::handle {{ background: transparent; }}
QDialog, QMessageBox {{ background: {CARD}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_STRONG}; border-radius: 4px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {TEXT_FAINT}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_STRONG}; border-radius: 4px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""

# Koyu tema QTextBrowser/QTextDocument için: Fusion paletinin açık "Base" rengi yerine.
DOC_STYLESHEET = f"""
body, p, li, td, th {{ color: {TEXT}; }}
h1, h2, h3 {{ color: {TEXT}; }}
a {{ color: {ACCENT}; }}
code, pre, tt {{ font-family: {MONO}; color: {WARN}; background: {CARD}; }}
blockquote {{ color: {TEXT_DIM}; border-left: 2px solid {BORDER_STRONG}; padding-left: 8px; }}
th {{ color: {TEXT_DIM}; }}
hr {{ color: {BORDER}; }}
"""

# ---------------------------------------------------------------- durum ve seviye eşlemeleri
# FSM durumu -> (Türkçe etiket, renk, ikon adı). Tek kaynak: üst bar, 3B görünüm, kayıt sayfası.
STATE_INFO = {
    "DISCONNECTED": ("Bağlı değil", TEXT_FAINT, "link-off"),
    "BOOT": ("Başlatılıyor", WARN, "clock"),
    "NEEDS_HOME": ("Referans gerekli", WARN, "home"),
    "READY": ("Hazır", OK_LED, "check"),
    "MOVING": ("Hareket · MoveJ", ACCENT, "play"),
    "JOGGING": ("Jog", ACCENT, "motor"),
    "FAULT_COMM": ("Haberleşme hatası", ALARM_HI, "warning"),
    "FAULT_DRV": ("Sürücü/motor hatası", ALARM_HI, "warning"),
    "ESTOP": ("ACİL DURUM", ALARM_HI, "estop"),
}

# Olay/mesaj seviyesi -> (renk, ikon adı, ekranda okunacak ön ek)
LEVEL_INFO = {
    "info": (TEXT_DIM, "info", "Bilgi"),
    "ok": (OK_LED, "check", "Tamam"),
    "warn": (WARN, "warning", "Uyarı"),
    "error": (ALARM_HI, "warning", "Hata"),
}


def state_info(fsm: str):
    """FSM durumu için (etiket, renk, ikon); bilinmeyen durumda ham ad döner."""
    return STATE_INFO.get(fsm, (fsm, TEXT, "info"))


def level_info(level: str):
    """Olay seviyesi için (renk, ikon, ön ek)."""
    return LEVEL_INFO.get(level, LEVEL_INFO["info"])


def dark_palette():
    """Fusion stilinin açık varsayılan paletini koyu temaya çeker (QSS'siz bileşenler için)."""
    from PySide6.QtGui import QColor, QPalette
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(BG))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(SUNKEN))
    pal.setColor(QPalette.AlternateBase, QColor(ZEBRA))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor(OVERLAY))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ToolTipBase, QColor(OVERLAY))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor(ACCENT_DK))
    pal.setColor(QPalette.HighlightedText, QColor(TEXT))
    pal.setColor(QPalette.Link, QColor(ACCENT))
    pal.setColor(QPalette.PlaceholderText, QColor(TEXT_FAINT))
    for group in (QPalette.Disabled,):
        pal.setColor(group, QPalette.Text, QColor(TEXT_DISABLED))
        pal.setColor(group, QPalette.ButtonText, QColor(TEXT_DISABLED))
        pal.setColor(group, QPalette.WindowText, QColor(TEXT_DISABLED))
    return pal
