"""Nötr koyu antrasit endüstriyel tema ve tasarım sistemi.

Görsel kural (CLAUDE.md): parlak kırmızı/sarı/yeşil yalnızca alarm, acil durum ve durum
göstergeleri için. Normal çalışma nötr gri + çelik mavisi aksan.

Bu dosya tek kaynaktır: renk, tipografi, boşluk, yarıçap ve durum eşlemeleri burada tanımlanır.
Sayfa ve bileşen dosyaları renk/punto sayısı yazmaz, buradaki adları ya da QSS nesne adlarını
kullanır (`tests/test_design.py` bunu denetler).

Kontrast: gövde metni ve ikincil metin zeminine karşı en az 4.5:1, etkileşimli bileşen kenarı
en az 3:1 (WCAG 2.1 AA / 1.4.11). Değerler `tests/test_design.py` içinde hesaplanarak denetlenir.
"""

from __future__ import annotations

# ---------------------------------------------------------------- boşluk ve yarıçap
# 4 tabanlı ölçek. Kart dolgusu SPACE_4/SPACE_3, sayfa SPACE_6/SPACE_4, satır arası SPACE_2.
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_6 = 24
SPACE_8 = 32

RADIUS_SM = 4     # girdi, küçük buton, segment
RADIUS_MD = 8     # kart, buton, jog
RADIUS_FULL = 999  # hap, nokta, rozet

# Dokunma/tıklama hedefi asgarisi (endüstriyel kullanım, eldivenli el)
HIT_MIN = 32

# ---------------------------------------------------------------- yüzeyler
BG = "#0e1013"            # pencere zemini
SURFACE = "#15181d"       # üst bar, gezinme çubuğu
CARD = "#1b1f25"          # kart (yükseltilmiş yüzey)
OVERLAY = "#232830"       # buton, girdi
HOVER = "#2c323b"         # buton/girdi üzerine gelme
SUNKEN = "#101317"        # grafik, konsol, tablo, 3B zemini

# Eski adlar (geriye uyumluluk; yeni kodda yüzey adlarını kullan)
BG2 = SUNKEN
CARD_HI = OVERLAY
CARD_HOVER = HOVER

# ---------------------------------------------------------------- kenarlar
BORDER = "#2a3038"         # ayırıcı, kart kenarı (dekoratif)
BORDER_STRONG = "#646f7e"  # etkileşimli bileşen sınırı (girdi, checkbox, slider) — zemine 3.2:1
BORDER_HI = BORDER_STRONG  # eski ad

# ---------------------------------------------------------------- metin
TEXT = "#e7eaee"           # gövde
TEXT_DIM = "#9ba4ae"       # ikincil (CARD üzerinde 6.6:1)
TEXT_FAINT = "#808a96"     # üçüncül, en küçük punto (CARD üzerinde 4.7:1)
TEXT_ON_ACCENT = "#0b0e12"
TEXT_ON_DANGER = "#ffffff"

# ---------------------------------------------------------------- aksan
ACCENT = "#5aa2e0"         # çelik mavisi
ACCENT_HI = "#79b6ec"      # odak halkası, üzerine gelme
ACCENT_DK = "#1d3650"      # seçili zemin
ACCENT_PRESSED = "#26476a"

# ---------------------------------------------------------------- anlam renkleri
OK_LED = "#3fb37f"
OK_DK = "#15301f"
WARN = "#e8a93a"
WARN_DK = "#3d2e12"
WARN_TEXT = "#ffe7bf"
ALARM = "#e5484d"          # kenarlık ve dolu zemin
ALARM_HI = "#f06a6e"       # koyu zemin üzerinde alarm METNİ (5.5:1)
ALARM_DK = "#4a1719"
ALARM_TEXT = "#ffd9da"
DANGER_SOLID = "#d03a3f"   # E-STOP zemini; beyaz yazıyla 4.8:1
DANGER_SOLID_HI = "#e5484d"
DANGER_SOLID_DOWN = "#a82f33"
IDLE_LED = "#4d5560"

# ---------------------------------------------------------------- veri görselleştirme
# J1 mavi, J2 kehribar, J3 turkuaz: mavi-mor çifti renk körlüğünde ayrılmadığı için
# 3. seri turkuaza taşındı. Eğriler ayrıca çizgi deseniyle de ayrılır (SERIES_DASH).
SERIES = ("#6fb0e8", "#e0c27a", "#49a8a3")
SERIES_DASH = ("solid", "dash", "dot")
# 3B görünüm: ızgara çizgileri ve eksen üçlüsü (QPainter ile çizilir, QSS kapsamı dışında)
GRID_AXIS = "#3e4650"
GRID_LINE = "#282d34"
AXIS_X = "#e07a7a"
AXIS_Y = "#7ad08a"
AXIS_Z = "#7aa8e0"
GRID_ALPHA = 0.18
ZEBRA = "#232931"          # tablo zebrası, SUNKEN'e 1.29:1

# ---------------------------------------------------------------- tipografi
FONT = '"Segoe UI", "Inter", "Roboto", "Arial", sans-serif'
MONO = '"Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", monospace'

# (punto, kalınlık). Kalınlık yalnızca 400/600/700 (E-STOP 800 ile tek istisna).
# Mono YALNIZCA ölçüm/okuma ve konsolda kullanılır.
TYPE = {
    "xs": (11, 600),        # tablo başlığı, bölüm etiketi
    "sm": (12, 400),        # ikincil metin
    "md": (13, 400),        # gövde (taban)
    "lg": (15, 600),        # marka, eklem anahtarı
    "xl": (18, 700),        # sayfa başlığı
    "readout": (22, 600),   # mono okuma
    "readout_sm": (15, 600),
    "estop": (16, 800),
}
FONT_SIZE_MIN = 11


def _t(key: str) -> str:
    size, weight = TYPE[key]
    return f"font-size: {size}px; font-weight: {weight};"


STYLESHEET = f"""
* {{ font-family: {FONT}; font-size: {TYPE['md'][0]}px; color: {TEXT}; }}
QMainWindow, QWidget#root, QStackedWidget#pages, QScrollArea, QScrollArea > QWidget > QWidget#page {{ background: {BG}; }}
QWidget#page {{ background: {BG}; }}

/* Üst bar ve gezinme */
QFrame#topbar {{ background: {SURFACE}; border: none; border-bottom: 1px solid {BORDER}; }}
QFrame#navrail {{ background: {SURFACE}; border: none; border-right: 1px solid {BORDER}; }}
QFrame#sep {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}
QFrame#hsep {{ background: {BORDER}; max-height: 1px; min-height: 1px; }}
QLabel#brand {{ {_t('lg')} letter-spacing: .3px; }}
QLabel#brandsub {{ color: {TEXT_FAINT}; {_t('xs')} font-weight: 400; }}

QToolButton#nav {{
    background: transparent; border: none; border-left: 3px solid transparent;
    border-top-right-radius: {RADIUS_MD}px; border-bottom-right-radius: {RADIUS_MD}px;
    color: {TEXT_DIM}; padding: 8px 2px 6px 0px; {_t('xs')}
}}
QToolButton#nav:hover {{ background: {OVERLAY}; color: {TEXT}; }}
QToolButton#nav:checked {{ background: {ACCENT_DK}; color: {TEXT}; border-left: 3px solid {ACCENT}; }}
QToolButton#nav:focus {{ background: {OVERLAY}; color: {TEXT}; border-left: 3px solid {ACCENT_HI}; }}

/* Metin rolleri */
QLabel#dim {{ color: {TEXT_DIM}; }}
QLabel#ledsmall {{ color: {TEXT_DIM}; {_t('sm')} }}
QLabel#faint {{ color: {TEXT_FAINT}; {_t('sm')} }}
QLabel#h {{ color: {TEXT_FAINT}; {_t('xs')} font-weight: 700; letter-spacing: 1.1px; }}
QLabel#pagetitle {{ {_t('xl')} }}
QLabel#readout {{ {_t('readout')} font-family: {MONO}; }}
QLabel#readout_sm {{ {_t('readout_sm')} font-family: {MONO}; }}
QLabel#readout_warn {{ {_t('readout')} font-family: {MONO}; color: {WARN}; }}
QLabel#readout_dim {{ {_t('readout')} font-family: {MONO}; color: {TEXT_DIM}; }}
QLabel#unit {{ color: {TEXT_FAINT}; {_t('sm')} }}
QLabel#jointkey {{ {_t('lg')} font-weight: 700; color: {TEXT}; }}
QLabel#mono {{ font-family: {MONO}; color: {TEXT_DIM}; }}
QLabel#warntext {{ color: {WARN}; }}
QLabel#alarmtext {{ color: {ALARM_HI}; }}
QLabel#oktext {{ color: {OK_LED}; }}
QLabel#empty {{ color: {TEXT_FAINT}; {_t('md')} }}
QLabel#fielderror {{ color: {ALARM_HI}; {_t('sm')} }}

/* Kart */
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: {RADIUS_MD}px; }}
QFrame#card_ro {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: {RADIUS_MD}px; }}
QLabel#cardtitle {{ color: {TEXT_DIM}; {_t('xs')} font-weight: 700; letter-spacing: 1.0px; }}
QLabel#badge {{ background: {OVERLAY}; color: {TEXT_DIM}; border-radius: {RADIUS_SM}px;
    padding: 2px 7px; {_t('xs')} }}
QLabel#badge_ok {{ background: {OK_DK}; color: {OK_LED}; border-radius: {RADIUS_SM}px;
    padding: 2px 7px; {_t('xs')} }}
QLabel#badge_warn {{ background: {WARN_DK}; color: {WARN}; border-radius: {RADIUS_SM}px;
    padding: 2px 7px; {_t('xs')} }}

/* Alarm bandı (görünürlük korunur) */
QFrame#alarmbar {{ background: {ALARM_DK}; border: none; border-bottom: 1px solid {ALARM}; }}
QFrame#alarmbar QLabel {{ color: {ALARM_TEXT}; font-weight: 600; }}
QFrame#warnbar {{ background: {WARN_DK}; border: none; border-bottom: 1px solid {WARN}; }}
QFrame#warnbar QLabel {{ color: {WARN_TEXT}; font-weight: 600; }}
QPushButton#onband {{ background: transparent; border: 1px solid {ALARM_TEXT}; color: {ALARM_TEXT}; }}
QPushButton#onband:hover {{ background: rgba(255,217,218,28); }}
QPushButton#onband:focus {{ border-color: #ffffff; }}

/* Butonlar */
QPushButton {{
    background: {OVERLAY}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_MD}px;
    padding: 7px 14px; min-height: {HIT_MIN - 16}px; font-weight: 600;
}}
QPushButton:hover {{ background: {HOVER}; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT_DK}; }}
QPushButton:focus {{ border-color: {ACCENT_HI}; background: {HOVER}; }}
QPushButton:disabled {{ color: {TEXT_FAINT}; background: {CARD}; border-color: {BORDER}; }}
QPushButton:checked {{ background: {ACCENT_DK}; border-color: {ACCENT}; color: {TEXT}; }}

QPushButton#primary {{ background: {ACCENT_DK}; border-color: {ACCENT}; }}
QPushButton#primary:hover {{ background: {ACCENT_PRESSED}; border-color: {ACCENT_HI}; }}
QPushButton#primary:focus {{ background: {ACCENT_PRESSED}; border-color: {ACCENT_HI}; }}
QPushButton#primary:disabled {{ background: {CARD}; border-color: {BORDER}; color: {TEXT_FAINT}; }}

QPushButton#danger {{ background: {ALARM_DK}; border-color: {ALARM}; color: {ALARM_TEXT}; }}
QPushButton#danger:hover {{ background: #5c1d20; border-color: {ALARM_HI}; }}
QPushButton#danger:focus {{ background: #5c1d20; border-color: {ALARM_TEXT}; }}

QPushButton#seg, QPushButton#seg_first, QPushButton#seg_last {{
    {_t('sm')} font-weight: 600; padding: 7px 12px; min-height: {HIT_MIN - 14}px;
}}
QPushButton#seg {{ border-radius: 0; border-left-width: 0; }}
QPushButton#seg_first {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
QPushButton#seg_last {{ border-top-left-radius: 0; border-bottom-left-radius: 0; border-left-width: 0; }}

QPushButton#jog {{
    {_t('xl')} min-width: 50px; max-width: 50px; min-height: 50px; max-height: 50px;
    border-radius: {RADIUS_MD}px;
}}
QPushButton#jog:pressed {{ background: {ACCENT}; color: {TEXT_ON_ACCENT}; border-color: {ACCENT_HI}; }}
QPushButton#jog[driving="true"] {{ background: {ACCENT}; color: {TEXT_ON_ACCENT}; border-color: {ACCENT_HI}; }}

QPushButton#estop {{
    background: {DANGER_SOLID}; color: {TEXT_ON_DANGER}; {_t('estop')} letter-spacing: 1px;
    border: 2px solid {DANGER_SOLID_HI}; border-radius: 9px;
    min-width: 128px; min-height: 46px; padding: 4px 14px;
}}
QPushButton#estop:hover {{ background: {DANGER_SOLID_HI}; }}
QPushButton#estop:pressed {{ background: {DANGER_SOLID_DOWN}; }}

QPushButton#stopbtn {{
    background: {OVERLAY}; border: 1px solid {WARN}; color: {WARN_TEXT}; font-weight: 800;
    letter-spacing: .6px; min-height: 46px; min-width: 84px; border-radius: 9px;
}}
QPushButton#stopbtn:hover {{ background: {WARN_DK}; }}
QPushButton#stopbtn:focus {{ background: {WARN_DK}; border-color: {WARN_TEXT}; }}
QPushButton#stopbtn:disabled {{ border-color: {BORDER}; color: {TEXT_FAINT}; background: {CARD}; }}

QToolButton#viewbtn {{ background: {CARD}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_SM}px;
    padding: 4px 8px; color: {TEXT_DIM}; {_t('xs')} }}
QToolButton#viewbtn:hover {{ color: {TEXT}; border-color: {ACCENT}; }}
QToolButton#viewbtn:checked {{ background: {ACCENT_DK}; color: {TEXT}; border-color: {ACCENT}; }}
QToolButton#viewbtn:focus {{ color: {TEXT}; border-color: {ACCENT_HI}; }}
QToolButton#iconbtn {{ background: {OVERLAY}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_SM}px;
    padding: 5px; min-width: {HIT_MIN - 6}px; min-height: {HIT_MIN - 6}px; }}
QToolButton#iconbtn:hover {{ background: {HOVER}; border-color: {ACCENT}; }}
QToolButton#iconbtn:focus {{ background: {HOVER}; border-color: {ACCENT_HI}; }}

/* Girdiler */
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {SUNKEN}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_SM}px;
    padding: 6px 8px; min-height: {HIT_MIN - 16}px; selection-background-color: {ACCENT_DK};
}}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: {TEXT_FAINT}; }}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {ACCENT_HI}; }}
QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled, QLineEdit:disabled {{
    color: {TEXT_FAINT}; border-color: {BORDER}; }}
QDoubleSpinBox[error="true"], QSpinBox[error="true"], QLineEdit[error="true"] {{ border-color: {ALARM}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER_STRONG};
    selection-background-color: {ACCENT_DK}; padding: 4px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{
    width: 18px; background: {OVERLAY}; border-left: 1px solid {BORDER}; }}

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
    border-bottom: 1px solid {BORDER}; padding: 6px; {_t('xs')} font-weight: 700; }}
QTableCornerButton::section {{ background: {CARD}; border: none; }}
/* Kart içindeki tablo kartın parçası: zemin kartla aynı, satırları zebra ayırır. */
QFrame#card QTableWidget {{ background: {CARD}; border: 1px solid transparent; }}
QFrame#card QTableWidget:focus {{ border-color: {ACCENT_HI}; }}

/* Diğer kontroller */
QSlider::groove:horizontal {{ height: 4px; background: {BORDER_STRONG}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 16px; height: 16px; margin: -7px 0;
    border-radius: {RADIUS_MD}px; border: 3px solid {ACCENT}; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT_HI}; }}
QSlider:focus::handle:horizontal {{ border-color: {ACCENT_HI}; background: {ACCENT_HI}; }}

QTabWidget::pane {{ background: transparent; border: none; top: 0px; }}
/* Kart içindeki sekme/yığın sayfaları kartla aynı zeminde: ayrı koyu blok görünmesin. */
QFrame#card QStackedWidget, QFrame#card QStackedWidget > QWidget,
QFrame#card_ro QStackedWidget, QFrame#card_ro QStackedWidget > QWidget {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 7px 14px; border: none;
    border-bottom: 2px solid transparent; font-weight: 600; margin-right: 4px; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:focus {{ color: {TEXT}; border-bottom: 2px solid {ACCENT_HI}; }}

QCheckBox {{ color: {TEXT_DIM}; spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {BORDER_STRONG};
    border-radius: {RADIUS_SM}px; background: {SUNKEN}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox:focus {{ color: {TEXT}; }}
QCheckBox:focus::indicator {{ border-color: {ACCENT_HI}; }}

QProgressBar {{ background: {SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_SM}px;
    height: 8px; text-align: center; color: {TEXT_DIM}; {_t('xs')} }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

QStatusBar {{ background: {SURFACE}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; min-height: 26px; }}
QStatusBar::item {{ border: none; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER_STRONG}; padding: 4px; }}
QMenu::item {{ padding: 6px 24px; border-radius: {RADIUS_SM}px; }}
QMenu::item:selected {{ background: {ACCENT_DK}; }}
QToolTip {{ background: {OVERLAY}; color: {TEXT}; border: 1px solid {BORDER_STRONG}; padding: 5px; }}
QSplitter::handle {{ background: transparent; }}
QDialog, QMessageBox {{ background: {CARD}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_STRONG}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {TEXT_FAINT}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_STRONG}; border-radius: 5px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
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
        pal.setColor(group, QPalette.Text, QColor(TEXT_FAINT))
        pal.setColor(group, QPalette.ButtonText, QColor(TEXT_FAINT))
        pal.setColor(group, QPalette.WindowText, QColor(TEXT_FAINT))
    return pal
