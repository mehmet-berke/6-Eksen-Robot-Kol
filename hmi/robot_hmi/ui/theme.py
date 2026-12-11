"""Nötr koyu antrasit endüstriyel tema.

Görsel kural (hmi/CLAUDE.md): parlak kırmızı/sarı/yeşil yalnızca alarm, acil durum ve
dikkat gerektiren donanım durumları için. Normal çalışma nötr gri + çelik mavisi aksan.
"""

# Katmanlı yüzeyler
BG = "#15171a"            # pencere zemini
BG2 = "#191c20"           # grafik / konsol zemini
CARD = "#212529"          # panel kartı
CARD_HI = "#2a2f35"       # buton / girdi
BORDER = "#343a41"
BORDER_HI = "#424953"

TEXT = "#e4e7ea"
TEXT_DIM = "#8b939c"
TEXT_FAINT = "#5c646d"

ACCENT = "#5e9ed6"        # çelik mavisi (nötr aksan)
ACCENT_DK = "#2b445c"

# Yalnızca durum/alarm renkleri
OK_LED = "#54b47e"        # bağlı / hazır (yeşil, sadece durum LED'i)
WARN = "#e6a833"          # dikkat (homing gerek, hız kısık)
ALARM = "#e5484d"         # acil durum / kritik
ALARM_DK = "#5c1f21"
IDLE_LED = "#5c646d"      # pasif

SERIES = ("#6fb0e8", "#d7dbe0", "#b79ce0")   # J1, J2, J3 grafik çizgileri

FONT = '"Segoe UI", "Inter", "Roboto", "Arial", sans-serif'
MONO = '"Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", monospace'

STYLESHEET = f"""
* {{ font-family: {FONT}; font-size: 13px; color: {TEXT}; outline: none; }}
QMainWindow, QWidget#root {{ background: {BG}; }}

/* Üst bar */
QFrame#topbar {{ background: {CARD}; border: none; border-bottom: 1px solid {BORDER}; }}
QFrame#sep {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}

QLabel#dim {{ color: {TEXT_DIM}; }}
QLabel#faint {{ color: {TEXT_FAINT}; font-size: 12px; }}
QLabel#h {{ color: {TEXT_FAINT}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QLabel#readout {{ font-size: 30px; font-weight: 600; font-family: {MONO}; color: {TEXT}; }}
QLabel#jointkey {{ font-size: 17px; font-weight: 700; }}
QLabel#statetext {{ font-size: 14px; font-weight: 700; letter-spacing: .5px; }}

/* Kart / grup kutusu */
QGroupBox {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px;
    margin-top: 16px; padding: 12px 12px 12px 12px;
    font-size: 11px; font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin; subcontrol-position: top left; left: 12px; top: 2px;
    padding: 0 4px; color: {TEXT_FAINT}; letter-spacing: 1px;
}}

/* Butonlar */
QPushButton {{
    background: {CARD_HI}; border: 1px solid {BORDER_HI}; border-radius: 6px;
    padding: 8px 14px; font-weight: 600;
}}
QPushButton:hover {{ background: #323942; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT_DK}; }}
QPushButton:disabled {{ color: {TEXT_FAINT}; background: #1d2126; border-color: #2a2f35; }}
QPushButton:checked {{ background: {ACCENT_DK}; border-color: {ACCENT}; color: {TEXT}; }}

QPushButton#jog {{
    font-size: 15px; font-weight: 700; min-width: 58px; min-height: 52px;
    font-family: {MONO};
}}
QPushButton#jog:pressed {{ background: {ACCENT}; color: #0e1114; border-color: {ACCENT}; }}

QPushButton#estop {{
    background: {ALARM}; color: #fff; font-weight: 800; font-size: 14px; letter-spacing: .5px;
    border: 2px solid #ff7a7d; border-radius: 7px; min-width: 128px; min-height: 44px;
}}
QPushButton#estop:hover {{ background: #ef5a5e; }}
QPushButton#estop:pressed {{ background: {ALARM_DK}; }}

QPushButton#primary {{ background: {ACCENT_DK}; border-color: {ACCENT}; color: {TEXT}; }}
QPushButton#primary:hover {{ background: #355573; }}
QPushButton#primary:disabled {{ background: #1d2126; border-color: #2a2f35; color: {TEXT_FAINT}; }}

/* Girdiler */
QComboBox, QDoubleSpinBox, QLineEdit {{
    background: {BG2}; border: 1px solid {BORDER_HI}; border-radius: 5px; padding: 6px 8px;
    selection-background-color: {ACCENT_DK};
}}
QComboBox:hover, QDoubleSpinBox:hover, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER_HI};
    selection-background-color: {ACCENT_DK}; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 18px; background: {CARD_HI};
    border-left: 1px solid {BORDER}; }}
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{ background: #323942; }}

QPlainTextEdit {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 6px;
    font-family: {MONO}; font-size: 12px; color: #c4cad1; }}
QListWidget {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 6px; }}
QListWidget::item {{ padding: 6px 8px; border-bottom: 1px solid #22262b; }}

/* Çubuklar */
QProgressBar {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 4px; height: 8px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER_HI}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; height: 14px; margin: -6px 0;
    border-radius: 7px; border: 2px solid {ACCENT}; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT}; }}

QTabWidget::pane {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{ background: {CARD_HI}; color: {TEXT_DIM}; padding: 7px 18px; border: 1px solid {BORDER};
    border-bottom: none; border-top-left-radius: 7px; border-top-right-radius: 7px; margin-right: 3px;
    font-weight: 600; }}
QTabBar::tab:selected {{ background: {ACCENT_DK}; color: {TEXT}; border-color: {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QCheckBox {{ color: {TEXT_DIM}; spacing: 7px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {BORDER_HI}; border-radius: 3px;
    background: {BG2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QStatusBar {{ background: {CARD}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; }}
QStatusBar::item {{ border: none; }}
QMenuBar {{ background: {CARD}; color: {TEXT_DIM}; border-bottom: 1px solid {BORDER}; }}
QMenuBar::item {{ padding: 6px 10px; }}
QMenuBar::item:selected {{ background: {CARD_HI}; color: {TEXT}; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER_HI}; }}
QMenu::item {{ padding: 6px 24px; }}
QMenu::item:selected {{ background: {ACCENT_DK}; }}
QToolTip {{ background: {CARD_HI}; color: {TEXT}; border: 1px solid {BORDER_HI}; padding: 4px; }}
QSplitter::handle {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_HI}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {TEXT_FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""
