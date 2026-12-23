"""Koyu "cam" tema ve tasarım sistemi (macOS havasında, sade).

Kurallar:
- Tek vurgu rengi: ACCENT (mavi). Seçim, odak, birincil eylem ve ilerleme hep bu renktir.
  Kırmızı/turuncu/yeşil yalnızca güvenlik ve durum göstergesidir (alarm, E-STOP, LED), süs değildir.
- Tek yazı tipi: FONT (Segoe UI Variable / SF benzeri sistem yazısı). Okumalar da aynı ailededir;
  Segoe UI rakamları eşit genişlikte olduğu için sayılar oynamaz.
- Cam: kart, üst bar ve kenar çubuğu yarı saydamdır; pencere zemininin yumuşak degradesi
  arkalarından görünür. İnce gölgeyi kartın kendisi çizer (widgets.Card), QGraphicsEffect yoktur.

Bu dosya tek kaynaktır: renk, tipografi, boşluk, yarıçap ve durum eşlemeleri burada tanımlanır.
Sayfa ve bileşen dosyaları renk/punto sayısı yazmaz, buradaki adları ya da QSS nesne adlarını
kullanır (`tests/test_design.py` bunu denetler).

Kontrast: gövde metni ve ikincil metin zeminine karşı en az 4.5:1, etkileşimli bileşen kenarı
en az 3:1 (WCAG 2.1 AA / 1.4.11). Hex yüzey renkleri, yarı saydam yüzeylerin pencere zemini
üzerindeki karşılığıdır; kontrast bunlarla hesaplanır (`tests/test_design.py`).
"""

from __future__ import annotations

import os

# ---------------------------------------------------------------- boşluk ve yarıçap
# 4 tabanlı ölçek. Kart dolgusu SPACE_4/SPACE_3, sayfa SPACE_6/SPACE_4, satır arası SPACE_2.
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_6 = 24
SPACE_8 = 32

RADIUS_SM = 6     # girdi, küçük buton, segment
RADIUS_MD = 10    # buton, jog
RADIUS_LG = 14    # kart
RADIUS_FULL = 999  # hap, nokta, rozet

# Dokunma/tıklama hedefi asgarisi (endüstriyel kullanım, eldivenli el)
HIT_MIN = 32

# Kartın kendi çizdiği yumuşak gölgenin payı (kartın dış kenarında, px)
SHADOW = 6

# ---------------------------------------------------------------- yüzeyler (opak karşılıklar)
BG = "#0c0d11"            # pencere zemini (degradenin koyu ucu)
BG_TOP = "#171a22"        # pencere zemini degradesinin üst ucu
SURFACE = "#16171d"       # üst bar, kenar çubuğu, durum çubuğu
CARD = "#1b1c22"          # kart (cam yüzeyin zemin üzerindeki karşılığı)
OVERLAY = "#2a2c34"       # buton, girdi
HOVER = "#34363f"         # buton/girdi üzerine gelme
SUNKEN = "#111217"        # grafik, konsol, tablo, 3B zemini

# Cam yüzeyler (QSS'te kullanılır; yukarıdaki hex'ler bunların zemin üzerindeki karşılığıdır)
GLASS_BAR = "rgba(24, 25, 32, 0.78)"
GLASS_CARD = "rgba(255, 255, 255, 0.055)"
GLASS_CARD_TOP = "rgba(255, 255, 255, 0.085)"
GLASS_BTN = "rgba(255, 255, 255, 0.10)"
GLASS_BTN_HOVER = "rgba(255, 255, 255, 0.16)"
GLASS_EDGE = "rgba(255, 255, 255, 0.10)"      # cam kenarı
GLASS_SHINE = "rgba(255, 255, 255, 0.16)"     # kartın üst iç parıltısı
SHADOW_RGB = (0, 0, 0)

# Eski adlar (geriye uyumluluk; yeni kodda yüzey adlarını kullan)
BG2 = SUNKEN
CARD_HI = OVERLAY
CARD_HOVER = HOVER

# ---------------------------------------------------------------- kenarlar
BORDER = "#2c2e36"         # ayırıcı (dekoratif)
BORDER_STRONG = "#6e6e78"  # etkileşimli bileşen sınırı (girdi, checkbox, slider) — zemine ≥3:1
BORDER_HI = BORDER_STRONG  # eski ad

# ---------------------------------------------------------------- metin
TEXT = "#f5f5f7"           # gövde
TEXT_DIM = "#d1d1d6"       # ikincil (CARD üzerinde 10:1)
TEXT_FAINT = "#aeaeb2"     # üçüncül, en küçük punto (CARD üzerinde 7:1)
TEXT_ON_ACCENT = "#ffffff"
TEXT_ON_DANGER = "#ffffff"

# ---------------------------------------------------------------- tek vurgu rengi
ACCENT = "#0a84ff"         # sistem mavisi
ACCENT_HI = "#5eabff"      # odak halkası, koyu zeminde vurgu metni
ACCENT_DK = "#0b3d73"      # seçili zemin
ACCENT_PRESSED = "#0d4f94"
ACCENT_SOLID = "#0a6fd6"   # dolu birincil buton (beyaz yazıyla 4.9:1)
ACCENT_SOLID_HI = "#0862bd"
ACCENT_GLOW = "rgba(10, 132, 255, 0.28)"
ACCENT_TINT = "rgba(10, 132, 255, 0.18)"     # şeffaf vurgu: seçili ve birincil düğmeler cam gibi
ACCENT_TINT_HI = "rgba(10, 132, 255, 0.30)"

# ---------------------------------------------------------------- durum renkleri (süs değil)
OK_LED = "#32d74b"
OK_DK = "#12301a"
WARN = "#ff9f0a"
WARN_DK = "#3d2a0a"
WARN_TEXT = "#ffe2b8"
ALARM = "#ff453a"          # kenarlık ve dolu zemin
ALARM_HI = "#ff6961"       # koyu zemin üzerinde alarm METNİ
ALARM_DK = "#4a1514"
ALARM_TEXT = "#ffd7d4"
DANGER_SOLID = "#d70015"   # E-STOP zemini; beyaz yazıyla 5.4:1
DANGER_SOLID_HI = "#ea1b2c"
DANGER_SOLID_DOWN = "#a8000f"
HAZARD = "#ffc400"          # E-STOP çevresindeki sarı-siyah uyarı şeridi (endüstriyel mantar buton tabanı)
HAZARD_DARK = "#17181c"
IDLE_LED = "#5a5b63"
# Simülasyon (MOCK) işareti: alarm/uyarı/tamam renklerinden ayrı, mor (IEC 60073'te anlamı yok)
SIM = "#bf5af2"            # SİMÜLASYON rozetinin kenarı
SIM_DK = "#2e1440"         # rozet zemini
SIM_TEXT = "#ecd5fb"       # rozet yazısı

# Pencere düğmeleri (macOS tarzı kapat / küçült / büyüt)
WIN_CLOSE = "#ff5f57"
WIN_MIN = "#febc2e"
WIN_MAX = "#28c840"
WIN_IDLE = "#4a4b52"
WIN_GLYPH = "#3b0f0c"

# ---------------------------------------------------------------- veri görselleştirme
# Tek vurgu kuralı: J1 vurgu mavisi, J2 açık gri, J3 orta gri; eğriler ayrıca çizgi
# deseniyle ayrılır (SERIES_DASH), renk tek ayırt edici değildir.
SERIES = ("#0a84ff", "#f2f2f7", "#a1a1aa")   # J3 grisi kart üstünde metin olarak da okunur (AA)
SERIES_DASH = ("solid", "dash", "dot")
# 3B görünüm: ızgara çizgileri ve eksen üçlüsü (QPainter ile çizilir, QSS kapsamı dışında).
# X/Y/Z kırmızı/yeşil/mavi, CAD dünyasındaki ortak uzlaşımdır; yumuşatılmış tonlar.
GRID_AXIS = "#3c3e47"
GRID_LINE = "#25272e"
AXIS_X = "#e07a7a"
AXIS_Y = "#7ad08a"
AXIS_Z = "#7aa8e0"
GRID_ALPHA = 0.18
ZEBRA = "#1f2128"          # tablo zebrası

# ---------------------------------------------------------------- tipografi (tek aile)
FONT = ('"Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", "SF Pro Text", '
        '"Helvetica Neue", "Inter", "Roboto", "Arial", sans-serif')
MONO = FONT                # eski ad: okumalar da aynı ailededir (tek yazı tipi kuralı)

# (punto, kalınlık). Kalınlık yalnızca 400/600/700 (E-STOP 800 ile tek istisna).
TYPE = {
    "xs": (12, 600),        # tablo başlığı, bölüm etiketi
    "sm": (13, 400),        # ikincil metin
    "md": (14, 400),        # gövde (taban)
    "lg": (16, 600),        # kart başlığı, eklem anahtarı
    "xl": (24, 700),        # sayfa başlığı
    "readout": (24, 600),   # okuma
    "readout_sm": (17, 600),
    "estop": (16, 800),
}
FONT_SIZE_MIN = 12


def _t(key: str) -> str:
    size, weight = TYPE[key]
    return f"font-size: {size}px; font-weight: {weight};"


# Açılır kutu / sayı kutusu okları (SVG, renkleri TEXT_DIM ve TEXT_FAINT; test_design denetler).
# Qt stil sayfası yolu ileri eğik çizgiyle ister; PyInstaller assets klasörünü pakete koyar.
_ARROW_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "ui")
_ARROW = {k: os.path.join(_ARROW_DIR, f).replace("\\", "/") for k, f in (
    ("down", "ok-asagi.svg"), ("up", "ok-yukari.svg"),
    ("down_off", "ok-asagi-pasif.svg"), ("up_off", "ok-yukari-pasif.svg"))}

STYLESHEET = f"""
* {{ font-family: {FONT}; font-size: {TYPE['md'][0]}px; color: {TEXT}; }}
QMainWindow {{ background: {BG}; }}
QWidget#root {{ background: qlineargradient(x1:0, y1:0, x2:0.35, y2:1, stop:0 {BG_TOP}, stop:1 {BG});
    border: 1px solid {GLASS_EDGE}; }}
QStackedWidget#pages, QScrollArea, QScrollArea > QWidget > QWidget#page, QWidget#page {{ background: transparent; }}

/* Üst bar (başlık çubuğu) ve gezinme: cam */
QFrame#topbar {{ background: {GLASS_BAR}; border: none; border-bottom: 1px solid {GLASS_EDGE}; }}
QFrame#navrail {{ background: {GLASS_BAR}; border: none; border-right: 1px solid {GLASS_EDGE}; }}
QFrame#sep {{ background: {GLASS_EDGE}; max-width: 1px; min-width: 1px; }}
QFrame#hsep {{ background: {GLASS_EDGE}; max-height: 1px; min-height: 1px; }}
QLabel#brand {{ {_t('lg')} }}
QLabel#brandsub {{ color: {TEXT_FAINT}; {_t('sm')} }}

QToolButton#winbtn {{ border: none; background: transparent; padding: 0; }}

QToolButton#nav {{
    background: transparent; border: none; border-radius: {RADIUS_MD}px;
    color: {TEXT_DIM}; padding: 8px 2px 6px 2px; {_t('xs')}
}}
QToolButton#nav:hover {{ background: {GLASS_BTN}; color: {TEXT}; }}
QToolButton#nav:checked {{ background: {ACCENT_TINT}; color: {TEXT}; }}
QToolButton#nav:focus {{ background: {GLASS_BTN}; color: {TEXT}; border: 1px solid {ACCENT_HI}; }}

/* Metin rolleri */
QLabel#dim {{ color: {TEXT_DIM}; }}
QLabel#ledsmall {{ color: {TEXT_DIM}; {_t('sm')} }}
QLabel#faint {{ color: {TEXT_FAINT}; {_t('sm')} }}
QLabel#subtitle {{ color: {TEXT_DIM}; {_t('md')} }}
QLabel#h {{ color: {TEXT_DIM}; {_t('xs')} }}
QLabel#pagetitle {{ {_t('xl')} }}
QLabel#readout {{ {_t('readout')} }}
QLabel#readout_sm {{ {_t('readout_sm')} }}
QLabel#readout_warn {{ {_t('readout')} color: {WARN}; }}
QLabel#readout_dim {{ {_t('readout')} color: {TEXT_DIM}; }}
QLabel#unit {{ color: {TEXT_FAINT}; {_t('sm')} }}
QLabel#jointkey {{ {_t('lg')} font-weight: 700; color: {TEXT}; }}
QLabel#mono {{ color: {TEXT_DIM}; }}
QLabel#warntext {{ color: {WARN}; }}
QLabel#alarmtext {{ color: {ALARM_HI}; }}
QLabel#oktext {{ color: {OK_LED}; }}
QLabel#empty {{ color: {TEXT_FAINT}; {_t('md')} }}
QLabel#toasttext {{ color: {TEXT}; {_t('sm')} background: transparent; }}
QLabel#fielderror {{ color: {ALARM_HI}; {_t('sm')} }}

/* Kart: cam yüzey (gölgeyi widgets.Card çizer; margin gölgenin payıdır) */
QFrame#card, QFrame#card_ro {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {GLASS_CARD_TOP}, stop:0.35 {GLASS_CARD}, stop:1 {GLASS_CARD});
    border: 1px solid {GLASS_EDGE}; border-top-color: {GLASS_SHINE};
    border-radius: {RADIUS_LG}px; margin: {SHADOW}px;
}}
QLabel#cardtitle {{ color: {TEXT}; {_t('lg')} }}
QLabel#badge {{ background: {GLASS_BTN}; color: {TEXT_DIM}; border-radius: {RADIUS_SM}px;
    padding: 2px 8px; {_t('xs')} }}
QLabel#badge_ok {{ background: {OK_DK}; color: {OK_LED}; border-radius: {RADIUS_SM}px;
    padding: 2px 8px; {_t('xs')} }}
QLabel#badge_warn {{ background: {WARN_DK}; color: {WARN}; border-radius: {RADIUS_SM}px;
    padding: 2px 8px; {_t('xs')} }}

/* Ayarlar kategorileri (sol menü) */
QPushButton#catbtn {{ background: transparent; border: 1px solid transparent; border-radius: {RADIUS_MD}px;
    color: {TEXT_DIM}; text-align: left; padding: 8px 12px; {_t('md')} font-weight: 600; }}
QPushButton#catbtn:hover {{ background: {GLASS_BTN}; color: {TEXT}; }}
QPushButton#catbtn:checked {{ background: {ACCENT_TINT}; border-color: {ACCENT_HI}; color: {TEXT}; }}
QPushButton#catbtn:focus {{ border-color: {ACCENT_HI}; }}

/* Çalışma modu ve simülasyon rozetleri (üst bar) */
QPushButton#mode_manual {{ background: {WARN_DK}; border: 1px solid {WARN}; color: {WARN_TEXT};
    {_t('sm')} font-weight: 700; letter-spacing: .6px; padding: 0px 10px; min-height: 20px; }}
QPushButton#mode_manual:hover {{ border-color: {WARN_TEXT}; }}
QPushButton#mode_auto {{ background: {ACCENT_DK}; border: 1px solid {ACCENT_HI}; color: {TEXT};
    {_t('sm')} font-weight: 700; letter-spacing: .6px; padding: 0px 10px; min-height: 20px; }}
QPushButton#mode_auto:hover {{ border-color: {TEXT}; }}
QPushButton#role_op {{ background: {GLASS_BTN}; border: 1px solid {GLASS_EDGE}; color: {TEXT_DIM};
    {_t('sm')} font-weight: 700; letter-spacing: .6px; padding: 0px 8px; min-height: 20px; }}
QPushButton#role_op:hover {{ border-color: {TEXT}; color: {TEXT}; }}
QPushButton#role_eng {{ background: {SIM_DK}; border: 1px solid {SIM}; color: {SIM_TEXT};
    {_t('sm')} font-weight: 700; letter-spacing: .6px; padding: 0px 8px; min-height: 20px; }}
QPushButton#role_eng:hover {{ border-color: {TEXT}; }}
QLabel#sim_badge {{ background: {SIM_DK}; color: {SIM_TEXT}; border: 1px solid {SIM}; border-radius: {RADIUS_SM}px;
    padding: 1px 8px; {_t('xs')} font-weight: 700; letter-spacing: .6px; }}
QLabel#real_badge {{ background: {GLASS_BTN}; color: {TEXT}; border-radius: {RADIUS_SM}px;
    padding: 1px 8px; {_t('xs')} font-weight: 700; letter-spacing: .6px; }}

/* Alarm bandı (görünürlük korunur) */
QFrame#alarmbar {{ background: {ALARM_DK}; border: none; border-bottom: 1px solid {ALARM}; }}
QFrame#alarmbar QLabel {{ color: {ALARM_TEXT}; font-weight: 600; }}
QFrame#warnbar {{ background: {WARN_DK}; border: none; border-bottom: 1px solid {WARN}; }}
QFrame#warnbar QLabel {{ color: {WARN_TEXT}; font-weight: 600; }}
QPushButton#onband {{ background: transparent; border: 1px solid {ALARM_TEXT}; color: {ALARM_TEXT}; }}
QPushButton#onband:hover {{ background: rgba(255,215,212,28); }}
QPushButton#onband:focus {{ border-color: #ffffff; }}

/* Butonlar */
QPushButton {{
    background: {GLASS_BTN}; border: 1px solid {GLASS_EDGE}; border-top-color: {GLASS_SHINE};
    border-radius: {RADIUS_MD}px; padding: 6px 14px; min-height: {HIT_MIN - 14}px; font-weight: 600;
}}
QPushButton:hover {{ background: {GLASS_BTN_HOVER}; border-color: {BORDER_STRONG}; }}
QPushButton:pressed {{ background: {ACCENT_TINT_HI}; }}
QPushButton:focus {{ border: 1px solid {ACCENT_HI}; background: {GLASS_BTN_HOVER}; }}
QPushButton:disabled {{ color: {TEXT_FAINT}; background: rgba(255,255,255,0.04); border-color: {GLASS_EDGE}; }}
QPushButton:checked {{ background: {ACCENT_TINT}; border-color: {ACCENT}; color: {TEXT}; }}

QPushButton#primary {{ background: {ACCENT_TINT}; border: 1px solid {ACCENT}; color: {TEXT}; }}
QPushButton#primary:hover {{ background: {ACCENT_TINT_HI}; border-color: {ACCENT_HI}; }}
QPushButton#primary:focus {{ background: {ACCENT_TINT_HI}; border-color: {TEXT}; }}
QPushButton#primary:disabled {{ background: rgba(255,255,255,0.04); border-color: {GLASS_EDGE}; color: {TEXT_FAINT}; }}

QPushButton#danger {{ background: {ALARM_DK}; border-color: {ALARM}; color: {ALARM_TEXT}; }}
QPushButton#danger:hover {{ background: #5c1d1b; border-color: {ALARM_HI}; }}
QPushButton#danger:focus {{ background: #5c1d1b; border-color: {ALARM_TEXT}; }}

/* Reset (CLEAR FAULT): IEC 60073 mavisi, kırmızı yalnız acil durum için */
QPushButton#reset {{ background: {ACCENT_SOLID}; border: 1px solid {ACCENT_HI}; color: {TEXT_ON_ACCENT}; }}
QPushButton#reset:hover {{ background: {ACCENT_SOLID_HI}; border-color: {TEXT}; }}
QPushButton#reset:focus {{ background: {ACCENT_SOLID_HI}; border-color: {TEXT}; }}
QPushButton#reset:disabled {{ background: rgba(255,255,255,0.04); border-color: {GLASS_EDGE}; color: {TEXT_FAINT}; }}

QPushButton#seg, QPushButton#seg_first, QPushButton#seg_last {{
    {_t('sm')} font-weight: 600; padding: 6px 12px; min-height: {HIT_MIN - 14}px;
}}
QPushButton#seg {{ border-radius: 0; border-left-width: 0; }}
QPushButton#seg_first {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
QPushButton#seg_last {{ border-top-left-radius: 0; border-bottom-left-radius: 0; border-left-width: 0; }}
QPushButton#seg:checked, QPushButton#seg_first:checked, QPushButton#seg_last:checked {{
    background: {ACCENT_TINT}; border-color: {ACCENT}; color: {TEXT}; }}

QPushButton#jog {{
    {_t('xl')} min-width: 50px; max-width: 50px; min-height: 50px; max-height: 50px;
    padding: 0px; border-radius: {RADIUS_MD}px;
}}
QPushButton#jog[compact="true"] {{ min-width: 44px; max-width: 44px; min-height: 40px; max-height: 40px; }}
QPushButton#jog:pressed {{ background: {ACCENT}; color: {TEXT_ON_ACCENT}; border-color: {ACCENT_HI}; }}
QPushButton#jog[driving="true"] {{ background: {ACCENT}; color: {TEXT_ON_ACCENT}; border-color: {ACCENT_HI}; }}

QPushButton#estop {{
    background: {DANGER_SOLID}; color: {TEXT_ON_DANGER}; {_t('estop')} letter-spacing: 1px;
    border: 2px solid {DANGER_SOLID_HI}; border-radius: 12px;
    min-width: 140px; min-height: 48px; padding: 4px 18px;
}}
QPushButton#estop:hover {{ background: {DANGER_SOLID_HI}; }}
QPushButton#estop:pressed {{ background: {DANGER_SOLID_DOWN}; }}

QPushButton#stopbtn {{
    background: {GLASS_BTN}; border: 1px solid {WARN}; color: {WARN_TEXT}; font-weight: 800;
    letter-spacing: .6px; min-height: 44px; min-width: 84px; border-radius: 12px;
}}
QPushButton#stopbtn:hover {{ background: {WARN_DK}; }}
QPushButton#stopbtn:focus {{ background: {WARN_DK}; border-color: {WARN_TEXT}; }}
QPushButton#stopbtn:disabled {{ border-color: {GLASS_EDGE}; color: {TEXT_FAINT}; background: rgba(255,255,255,0.04); }}

QToolButton#viewbtn {{ background: {GLASS_BTN}; border: 1px solid {GLASS_EDGE}; border-radius: {RADIUS_SM}px;
    padding: 4px 9px; color: {TEXT_DIM}; {_t('xs')} }}
QToolButton#viewbtn:hover {{ color: {TEXT}; border-color: {BORDER_STRONG}; }}
QToolButton#viewbtn:checked {{ background: {ACCENT_TINT}; color: {TEXT}; border-color: {ACCENT}; }}
QToolButton#viewbtn:focus {{ color: {TEXT}; border-color: {ACCENT_HI}; }}
QToolButton#iconbtn {{ background: {GLASS_BTN}; border: 1px solid {GLASS_EDGE}; border-radius: {RADIUS_SM}px;
    padding: 5px; min-width: {HIT_MIN - 6}px; min-height: {HIT_MIN - 6}px; }}
QToolButton#iconbtn:hover {{ background: {GLASS_BTN_HOVER}; border-color: {BORDER_STRONG}; }}
QToolButton#iconbtn:focus {{ background: {GLASS_BTN_HOVER}; border-color: {ACCENT_HI}; }}

/* Girdiler */
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: rgba(0, 0, 0, 0.28); border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS_SM}px;
    padding: 5px 8px; min-height: {HIT_MIN - 14}px; selection-background-color: {ACCENT_DK};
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
    width: 18px; background: {GLASS_BTN}; border-left: 1px solid {GLASS_EDGE}; }}
/* Oklar: alt denetim (drop-down / up-button) stillenince Qt oku kendisi çizmez */
QComboBox::down-arrow {{ image: url("{_ARROW['down']}"); width: 10px; height: 7px; }}
QComboBox::down-arrow:disabled {{ image: url("{_ARROW['down_off']}"); }}
QDoubleSpinBox::up-arrow, QSpinBox::up-arrow {{ image: url("{_ARROW['up']}"); width: 9px; height: 6px; }}
QDoubleSpinBox::down-arrow, QSpinBox::down-arrow {{ image: url("{_ARROW['down']}"); width: 9px; height: 6px; }}
QDoubleSpinBox::up-arrow:disabled, QSpinBox::up-arrow:disabled {{ image: url("{_ARROW['up_off']}"); }}
QDoubleSpinBox::down-arrow:disabled, QSpinBox::down-arrow:disabled {{ image: url("{_ARROW['down_off']}"); }}

/* Metin alanları */
QPlainTextEdit {{ background: {SUNKEN}; border: 1px solid {GLASS_EDGE}; border-radius: {RADIUS_MD}px;
    {_t('sm')} color: {TEXT}; padding: 4px; }}
QPlainTextEdit:focus, QTextBrowser:focus {{ border-color: {ACCENT_HI}; }}
QTextBrowser, QTextEdit {{ background: {SUNKEN}; color: {TEXT}; border: 1px solid {GLASS_EDGE};
    border-radius: {RADIUS_MD}px; padding: 8px; selection-background-color: {ACCENT_DK}; }}

/* Liste ve tablo */
QListWidget {{ background: rgba(0, 0, 0, 0.22); border: 1px solid {GLASS_EDGE}; border-radius: {RADIUS_MD}px; }}
QListWidget::item {{ padding: 7px 8px; border-bottom: 1px solid {BORDER}; }}
QListWidget::item:selected {{ background: {ACCENT_TINT}; color: {TEXT}; }}
QTableWidget::item:selected {{ background: {ACCENT_TINT}; color: {TEXT}; }}
QListWidget:focus {{ border-color: {ACCENT_HI}; }}

QTableWidget {{ background: {SUNKEN}; border: 1px solid {GLASS_EDGE}; border-radius: {RADIUS_MD}px;
    gridline-color: {BORDER}; selection-background-color: {ACCENT_TINT}; selection-color: {TEXT};
    alternate-background-color: {ZEBRA}; }}
QTableWidget:focus {{ border-color: {ACCENT_HI}; }}
QTableWidget::item {{ padding: 4px 6px; }}
QHeaderView::section {{ background: transparent; color: {TEXT_DIM}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 6px; {_t('xs')} }}
QTableCornerButton::section {{ background: transparent; border: none; }}
/* Kart içindeki tablo kartın parçası: zemin kartla aynı, satırları zebra ayırır. */
QFrame#card QTableWidget {{ background: transparent; border: 1px solid transparent;
    alternate-background-color: rgba(255, 255, 255, 0.035); }}
QFrame#card QTableWidget:focus {{ border-color: {ACCENT_HI}; }}

/* Diğer kontroller */
QSlider {{ outline: none; }}      /* Fusion odak çerçevesi yerine tutamaç halkası (aşağıda) */
QSlider::groove:horizontal {{ height: 4px; background: {BORDER_STRONG}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::sub-page:horizontal:disabled {{ background: {BORDER_STRONG}; }}
QSlider::handle:horizontal:disabled {{ background: {TEXT_FAINT}; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 18px; height: 18px; margin: -7px 0;
    border-radius: 9px; border: 1px solid {BORDER_STRONG}; }}
QSlider::handle:horizontal:hover {{ border-color: {ACCENT_HI}; }}
QSlider::handle:horizontal:focus {{ border: 2px solid {ACCENT_HI}; }}

QTabWidget::pane {{ background: transparent; border: none; top: 0px; }}
/* Kart içindeki sekme/yığın sayfaları kartla aynı zeminde: ayrı koyu blok görünmesin. */
QFrame#card QStackedWidget, QFrame#card QStackedWidget > QWidget,
QFrame#card_ro QStackedWidget, QFrame#card_ro QStackedWidget > QWidget {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 6px 14px; border: 1px solid transparent;
    border-radius: {RADIUS_SM}px; font-weight: 600; margin-right: 4px; }}
QTabBar::tab:selected {{ color: {TEXT}; background: {GLASS_BTN_HOVER}; border-color: {GLASS_EDGE}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:focus {{ color: {TEXT}; border-color: {ACCENT_HI}; }}

QCheckBox {{ color: {TEXT_DIM}; spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {BORDER_STRONG};
    border-radius: 5px; background: rgba(0, 0, 0, 0.28); }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox:focus {{ color: {TEXT}; }}
QCheckBox:focus::indicator {{ border-color: {ACCENT_HI}; }}

QProgressBar {{ background: rgba(0, 0, 0, 0.3); border: 1px solid {GLASS_EDGE}; border-radius: {RADIUS_SM}px;
    height: 8px; text-align: center; color: {TEXT_DIM}; {_t('xs')} }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}

QStatusBar {{ background: {GLASS_BAR}; color: {TEXT_DIM}; border-top: 1px solid {GLASS_EDGE}; min-height: 28px; }}
QStatusBar QLabel {{ color: {TEXT_DIM}; }}
QStatusBar::item {{ border: none; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER_STRONG}; padding: 4px; border-radius: {RADIUS_SM}px; }}
QMenu::item {{ padding: 6px 24px; border-radius: {RADIUS_SM}px; }}
QMenu::item:selected {{ background: {ACCENT_DK}; }}
QToolTip {{ background: {OVERLAY}; color: {TEXT}; border: 1px solid {BORDER_STRONG}; padding: 6px; }}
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
a {{ color: {ACCENT_HI}; }}
code, pre, tt {{ color: {TEXT}; background: {OVERLAY}; }}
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
