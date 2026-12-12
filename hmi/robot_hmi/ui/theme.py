"""Nötr koyu antrasit endüstriyel tema.

Görsel kural (CLAUDE.md): parlak kırmızı/sarı/yeşil yalnızca alarm, acil durum ve durum göstergeleri için.
Normal çalışma nötr gri + çelik mavisi aksan.
"""

BG = "#101216"            # pencere zemini
BG2 = "#15181d"           # grafik / konsol / 3B zemin
SURFACE = "#181b21"       # üst bar, gezinme
CARD = "#1c2026"          # kart
CARD_HI = "#242930"       # buton / girdi
CARD_HOVER = "#2c323a"
BORDER = "#2a3038"
BORDER_HI = "#38404a"

TEXT = "#e7eaee"
TEXT_DIM = "#9ba4ae"
TEXT_FAINT = "#646d78"

ACCENT = "#5aa2e0"        # çelik mavisi
ACCENT_HI = "#79b6ec"
ACCENT_DK = "#1d3650"

OK_LED = "#3fb37f"
WARN = "#e8a93a"
WARN_DK = "#3d2e12"
ALARM = "#e5484d"
ALARM_HI = "#f06a6e"
ALARM_DK = "#4a1719"
IDLE_LED = "#4d5560"

SERIES = ("#6fb0e8", "#e0c27a", "#b79ce0")   # J1, J2, J3

FONT = '"Segoe UI", "Inter", "Roboto", "Arial", sans-serif'
MONO = '"Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", monospace'

STYLESHEET = f"""
* {{ font-family: {FONT}; font-size: 13px; color: {TEXT}; outline: none; }}
QMainWindow, QWidget#root, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget#page {{ background: {BG}; }}
QWidget#page {{ background: {BG}; }}

/* Üst bar ve gezinme */
QFrame#topbar {{ background: {SURFACE}; border: none; border-bottom: 1px solid {BORDER}; }}
QFrame#navrail {{ background: {SURFACE}; border: none; border-right: 1px solid {BORDER}; }}
QFrame#sep {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}
QLabel#brand {{ font-size: 15px; font-weight: 700; letter-spacing: .3px; }}
QLabel#brandsub {{ color: {TEXT_FAINT}; font-size: 11px; }}

QToolButton#nav {{
    background: transparent; border: none; border-radius: 10px; color: {TEXT_DIM};
    padding: 8px 2px 6px 2px; font-size: 11px; font-weight: 600;
}}
QToolButton#nav:hover {{ background: {CARD_HI}; color: {TEXT}; }}
QToolButton#nav:checked {{ background: {ACCENT_DK}; color: {TEXT}; }}

QLabel#dim {{ color: {TEXT_DIM}; }}
QLabel#ledsmall {{ color: {TEXT_DIM}; font-size: 12px; }}
QLabel#faint {{ color: {TEXT_FAINT}; font-size: 12px; }}
QLabel#h {{ color: {TEXT_FAINT}; font-size: 10px; font-weight: 700; letter-spacing: 1.2px; }}
QLabel#pagetitle {{ font-size: 20px; font-weight: 700; }}
QLabel#readout {{ font-size: 21px; font-weight: 600; font-family: {MONO}; }}
QLabel#readout_sm {{ font-size: 15px; font-weight: 600; font-family: {MONO}; }}
QLabel#jointkey {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}
QLabel#mono {{ font-family: {MONO}; color: {TEXT_DIM}; }}

/* Kart */
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#cardtitle {{ color: {TEXT_DIM}; font-size: 11px; font-weight: 700; letter-spacing: 1.1px; }}

/* Alarm bandı */
QFrame#alarmbar {{ background: {ALARM_DK}; border: none; border-bottom: 1px solid {ALARM}; }}
QFrame#alarmbar QLabel {{ color: #ffd9da; font-weight: 600; }}
QFrame#warnbar {{ background: {WARN_DK}; border: none; border-bottom: 1px solid {WARN}; }}
QFrame#warnbar QLabel {{ color: #ffe7bf; font-weight: 600; }}

/* Butonlar */
QPushButton {{
    background: {CARD_HI}; border: 1px solid {BORDER_HI}; border-radius: 7px;
    padding: 7px 14px; font-weight: 600;
}}
QPushButton:hover {{ background: {CARD_HOVER}; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT_DK}; }}
QPushButton:disabled {{ color: {TEXT_FAINT}; background: {CARD}; border-color: {BORDER}; }}
QPushButton:checked {{ background: {ACCENT_DK}; border-color: {ACCENT}; color: {TEXT}; }}

QPushButton#primary {{ background: {ACCENT_DK}; border-color: {ACCENT}; }}
QPushButton#primary:hover {{ background: #26476a; border-color: {ACCENT_HI}; }}
QPushButton#primary:disabled {{ background: {CARD}; border-color: {BORDER}; color: {TEXT_FAINT}; }}

QPushButton#danger {{ background: {ALARM_DK}; border-color: {ALARM}; color: #ffd9da; }}
QPushButton#danger:hover {{ background: #5c1d20; border-color: {ALARM_HI}; }}

QPushButton#seg {{ border-radius: 0; padding: 5px 10px; font-size: 12px; border-left-width: 0; }}
QPushButton#seg_first {{ border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 5px 10px; font-size: 12px; }}
QPushButton#seg_last {{ border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 5px 10px; font-size: 12px; border-left-width: 0; }}

QPushButton#jog {{
    font-size: 20px; font-weight: 700; min-width: 50px; max-width: 50px; min-height: 50px; max-height: 50px;
    border-radius: 10px; font-family: {MONO};
}}
QPushButton#jog:pressed {{ background: {ACCENT}; color: #0b0e12; border-color: {ACCENT_HI}; }}

QPushButton#estop {{
    background: {ALARM}; color: #ffffff; font-weight: 800; font-size: 15px; letter-spacing: 1px;
    border: 2px solid {ALARM_HI}; border-radius: 9px; min-width: 128px; min-height: 46px; padding: 4px 14px;
}}
QPushButton#estop:hover {{ background: {ALARM_HI}; }}
QPushButton#estop:pressed {{ background: #a82f33; }}

QPushButton#stopbtn {{
    background: {CARD_HI}; border: 1px solid {WARN}; color: #ffe1a8; font-weight: 800; letter-spacing: .6px;
    min-height: 46px; min-width: 84px; border-radius: 9px;
}}
QPushButton#stopbtn:hover {{ background: {WARN_DK}; }}
QPushButton#stopbtn:disabled {{ border-color: {BORDER}; color: {TEXT_FAINT}; background: {CARD}; }}

QToolButton#viewbtn {{ background: rgba(28,32,38,210); border: 1px solid {BORDER_HI}; border-radius: 6px;
    padding: 3px 8px; color: {TEXT_DIM}; font-size: 11px; font-weight: 600; }}
QToolButton#viewbtn:hover {{ color: {TEXT}; border-color: {ACCENT}; }}

/* Girdiler */
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {BG2}; border: 1px solid {BORDER_HI}; border-radius: 6px; padding: 6px 8px;
    selection-background-color: {ACCENT_DK};
}}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: {TEXT_FAINT}; }}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled {{ color: {TEXT_FAINT}; border-color: {BORDER}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER_HI};
    selection-background-color: {ACCENT_DK}; padding: 4px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{
    width: 18px; background: {CARD_HI}; border-left: 1px solid {BORDER}; }}

QPlainTextEdit {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 8px;
    font-family: {MONO}; font-size: 12px; color: #c4cad1; padding: 4px; }}
QListWidget {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 8px; }}
QListWidget::item {{ padding: 7px 8px; border-bottom: 1px solid {CARD}; }}

QTableWidget {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 8px; gridline-color: {CARD};
    selection-background-color: {ACCENT_DK}; selection-color: {TEXT}; alternate-background-color: #171a1f; }}
QTableWidget::item {{ padding: 4px 6px; }}
QHeaderView::section {{ background: {CARD}; color: {TEXT_FAINT}; border: none; border-bottom: 1px solid {BORDER};
    padding: 6px; font-size: 11px; font-weight: 700; }}
QTableCornerButton::section {{ background: {CARD}; border: none; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER_HI}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 16px; height: 16px; margin: -7px 0;
    border-radius: 8px; border: 3px solid {ACCENT}; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT_HI}; }}

QTabWidget::pane {{ background: transparent; border: none; top: 0px; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 7px 14px; border: none;
    border-bottom: 2px solid transparent; font-weight: 600; margin-right: 4px; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QCheckBox {{ color: {TEXT_DIM}; spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {BORDER_HI}; border-radius: 4px; background: {BG2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QStatusBar {{ background: {SURFACE}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; min-height: 26px; }}
QStatusBar::item {{ border: none; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER_HI}; padding: 4px; }}
QMenu::item {{ padding: 6px 24px; border-radius: 4px; }}
QMenu::item:selected {{ background: {ACCENT_DK}; }}
QToolTip {{ background: {CARD_HI}; color: {TEXT}; border: 1px solid {BORDER_HI}; padding: 5px; }}
QSplitter::handle {{ background: transparent; }}
QDialog, QMessageBox {{ background: {CARD}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_HI}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {TEXT_FAINT}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_HI}; border-radius: 5px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
"""

# FSM durum -> (Türkçe etiket, renk)
STATE_INFO = {
    "DISCONNECTED": ("Bağlı değil", TEXT_FAINT),
    "BOOT": ("Başlatılıyor", WARN),
    "NEEDS_HOME": ("Referans gerekli", WARN),
    "READY": ("Hazır", OK_LED),
    "MOVING": ("Hareket · MoveJ", ACCENT),
    "JOGGING": ("Jog", ACCENT),
    "FAULT_COMM": ("Haberleşme hatası", ALARM),
    "FAULT_DRV": ("Sürücü/motor hatası", ALARM),
    "ESTOP": ("ACİL DURUM", ALARM),
}
