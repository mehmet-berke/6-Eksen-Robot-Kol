"""Nötr koyu antrasit endüstriyel tema. Kırmızı/sarı/yeşil yalnızca alarm ve acil durum için."""

BG = "#1b1d20"
PANEL = "#24272b"
PANEL_HI = "#2d3136"
BORDER = "#3a3f45"
TEXT = "#d5d9de"
TEXT_DIM = "#8b929a"
ACCENT = "#6f8fb0"        # nötr çelik mavisi
ALARM = "#e53935"         # yalnızca alarm / acil durum
ALARM_DARK = "#8e1c1a"
WARN = "#f2b01e"          # yalnızca uyarı

SERIES = ("#8fb4d9", "#c9ccd1", "#b39ddb")   # grafik çizgileri (kırmızı/sarı/yeşil değil)

STYLESHEET = f"""
* {{ font-family: "Segoe UI", "Inter", "Arial"; font-size: 13px; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QFrame#topbar {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
QGroupBox {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; margin-top: 14px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 6px; color: {TEXT_DIM}; font-weight: 600; }}
QLabel#dim {{ color: {TEXT_DIM}; }}
QLabel#readout {{ font-size: 26px; font-weight: 600; font-family: "Consolas", "Cascadia Mono", monospace; }}
QLabel#badge {{ background: {PANEL_HI}; border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 10px; font-weight: 600; }}
QLabel#badge[alarm="true"] {{ background: {ALARM_DARK}; border-color: {ALARM}; color: white; }}
QPushButton {{ background: {PANEL_HI}; border: 1px solid {BORDER}; border-radius: 5px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT}; color: #101214; }}
QPushButton:disabled {{ color: #5b6168; background: #202327; border-color: #2c3036; }}
QPushButton#jog {{ font-size: 18px; font-weight: 700; min-width: 64px; min-height: 40px; }}
QPushButton#estop {{ background: {ALARM}; color: white; font-weight: 800; font-size: 15px; border: 2px solid #ff8a80;
                     border-radius: 6px; min-width: 120px; min-height: 40px; }}
QPushButton#estop:hover {{ background: #ff5249; }}
QPushButton#estop:pressed {{ background: {ALARM_DARK}; }}
QPushButton:checked {{ background: {ACCENT}; color: #101214; }}
QComboBox, QDoubleSpinBox, QLineEdit {{ background: #17191c; border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 6px; }}
QPlainTextEdit {{ background: #14161a; border: 1px solid {BORDER}; font-family: "Consolas", monospace; font-size: 12px; }}
QListWidget {{ background: #14161a; border: 1px solid {BORDER}; }}
QListWidget::item {{ color: {ALARM}; padding: 4px; }}
QProgressBar {{ background: #14161a; border: 1px solid {BORDER}; border-radius: 3px; height: 10px; }}
QProgressBar::chunk {{ background: {ACCENT}; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; margin: -6px 0; border-radius: 7px; }}
QStatusBar {{ background: {PANEL}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; }}
QMenuBar {{ background: {PANEL}; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {PANEL_HI}; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }}
QToolTip {{ background: {PANEL_HI}; color: {TEXT}; border: 1px solid {BORDER}; }}
"""
