"""Tasarım sistemi denetimi: kontrast, token kullanımı, dokunma hedefi, odak görünürlüğü.

Bu testler görsel bir şeyin "güzel" olduğunu değil, ölçülebilir erişilebilirlik kurallarının
bozulmadığını denetler. Temaya yeni bir renk eklenince kontrastı burada hesaplanır.
"""
import os
import re

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QPlainTextEdit, QPushButton

from robot_hmi.ui import icons, theme

UI_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot_hmi", "ui")


# --------------------------------------------------------------------- kontrast
def _lin(c: float) -> float:
    c /= 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(fg: str, bg: str) -> float:
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def test_contrast_helper_matches_known_values():
    assert contrast("#ffffff", "#000000") == pytest.approx(21.0, abs=0.01)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.02)


# WCAG 2.1: gövde metni 4.5:1, büyük/kalın metin 3:1.
@pytest.mark.parametrize("fg,bg,least", [
    (theme.TEXT, theme.BG, 4.5),
    (theme.TEXT, theme.CARD, 4.5),
    (theme.TEXT, theme.SURFACE, 4.5),
    (theme.TEXT, theme.SUNKEN, 4.5),
    (theme.TEXT_DIM, theme.CARD, 4.5),
    (theme.TEXT_DIM, theme.BG, 4.5),
    (theme.TEXT_FAINT, theme.CARD, 4.5),
    (theme.TEXT_FAINT, theme.BG, 4.5),
    (theme.ACCENT, theme.CARD, 4.5),
    (theme.OK_LED, theme.CARD, 4.5),
    (theme.WARN, theme.CARD, 4.5),
    (theme.ALARM_HI, theme.CARD, 4.5),
    (theme.ALARM_TEXT, theme.ALARM_DK, 4.5),
    (theme.WARN_TEXT, theme.WARN_DK, 4.5),
    (theme.TEXT, theme.ACCENT_DK, 4.5),
    (theme.TEXT, theme.OVERLAY, 4.5),
    (theme.TEXT, theme.HOVER, 4.5),
    (theme.TEXT, theme.ZEBRA, 4.5),
    (theme.TEXT_DIM, theme.ZEBRA, 4.5),
    (theme.TEXT_FAINT, theme.ZEBRA, 4.5),
    (theme.TEXT_FAINT, theme.OVERLAY, 4.5),
    (theme.TEXT_DIM, theme.OVERLAY, 4.5),
    (theme.ALARM_TEXT, theme.ALARM_BAND, 4.5),     # alarm bandı metni
    (theme.ALARM_DK, theme.ALARM_TEXT, 4.5),       # bant üzerindeki ters CLEAR FAULT
    (theme.TEXT_ON_ACCENT, theme.ACCENT, 4.5),     # birincil buton
    (theme.TEXT_ON_ACCENT, theme.ACCENT_HI, 4.5),
    (theme.ACCENT_HI, theme.ACCENT_DK, 4.5),       # seçili segment
    (theme.TEXT, theme.ACCENT_PRESSED, 4.5),
    ("#ffffff", theme.DANGER_SOLID, 4.5),          # E-STOP yazısı
    ("#ffffff", theme.DANGER_SOLID_DOWN, 4.5),
])
def test_text_contrast_is_at_least_aa(fg, bg, least):
    assert contrast(fg, bg) >= least, f"{fg} / {bg} = {contrast(fg, bg):.2f}:1 (en az {least})"


# WCAG 1.4.11: etkileşimli bileşen sınırı ve durum göstergesi 3:1.
@pytest.mark.parametrize("fg,bg", [
    (theme.BORDER_STRONG, theme.CARD),
    (theme.BORDER_STRONG, theme.BG),
    (theme.ACCENT, theme.BG),
    (theme.ACCENT_HI, theme.CARD),
    (theme.OK_LED, theme.BG),
    (theme.WARN, theme.BG),
    (theme.ALARM, theme.BG),
    (theme.TEXT_DISABLED, theme.CARD),             # devre dışı metin hâlâ seçilebilir
    (theme.TEXT_DISABLED, theme.BG),
])
def test_component_contrast_is_at_least_3to1(fg, bg):
    assert contrast(fg, bg) >= 3.0, f"{fg} / {bg} = {contrast(fg, bg):.2f}:1"


def test_series_colors_are_distinguishable_and_readable():
    """Grafik eğrileri birbirinden ve zeminden ayrılmalı; renk tek ayırt edici olmamalı."""
    for col in theme.SERIES:
        assert contrast(col, theme.SUNKEN) >= 3.0, col
    for i, a in enumerate(theme.SERIES):
        for b in theme.SERIES[i + 1:]:
            assert contrast(a, b) >= 1.2, f"{a} ile {b} birbirine çok yakın"
    assert len(theme.SERIES_DASH) == len(theme.SERIES)   # desen de var: yalnızca renk değil
    assert len(set(theme.SERIES_DASH)) == len(theme.SERIES_DASH)


# ------------------------------------------------------- token'lar ve sert kodlanmış stil
def _ui_sources():
    for root, _, files in os.walk(UI_DIR):
        for f in sorted(files):
            if f.endswith(".py"):
                yield os.path.join(root, f)


def test_no_hardcoded_hex_colors_outside_theme():
    """Renkler tek kaynakta (theme.py) durur; sayfalar token kullanır."""
    bad = []
    for path in _ui_sources():
        if os.path.basename(path) == "theme.py":
            continue
        for n, line in enumerate(open(path, encoding="utf-8"), 1):
            if re.search(r'["\']#[0-9a-fA-F]{3,8}["\']', line):
                bad.append(f"{os.path.relpath(path, UI_DIR)}:{n}: {line.strip()}")
    assert not bad, "temada olmayan sert kodlanmış renk:\n" + "\n".join(bad)


def test_no_inline_stylesheet_strings_with_colors():
    """setStyleSheet ile satır içi renk verilmez; set_css + token ya da QSS rolü kullanılır.

    İzin verilen tek kalıp, temadan gelen bir token'ın f-string ile geçirilmesidir.
    """
    bad = []
    for path in _ui_sources():
        if os.path.basename(path) == "theme.py":
            continue
        for n, line in enumerate(open(path, encoding="utf-8"), 1):
            if "setStyleSheet(" not in line and "set_css(" not in line:
                continue
            if "theme." in line or "{col" in line or "{color" in line or "{bg" in line:
                continue       # token ya da çağıran tarafından verilen token rengi
            if "def set_css" in line or "w.setStyleSheet(css)" in line:
                continue       # set_css'in kendi gövdesi
            if line.strip().endswith('setStyleSheet("")'):
                continue
            bad.append(f"{os.path.relpath(path, UI_DIR)}:{n}: {line.strip()}")
    assert not bad, "token'sız satır içi stil:\n" + "\n".join(bad)


def test_font_sizes_come_from_type_scale():
    """Tipografi altı kademe; en küçük punto 11'in altına inmez (endüstriyel okunabilirlik)."""
    sizes = sorted({px for px, _ in theme.TYPE.values()})
    assert min(sizes) >= theme.FONT_SIZE_MIN >= 11
    assert len(sizes) <= 8, f"çok fazla punto kademesi: {sizes}"
    for px in sizes:
        assert px == int(px)


def test_spacing_scale_is_4px_based():
    for name in ("SPACE_1", "SPACE_2", "SPACE_3", "SPACE_4", "SPACE_6", "SPACE_8"):
        assert getattr(theme, name) % 4 == 0


def test_stylesheet_has_focus_rules_and_no_global_outline_kill():
    """Klavye odağı görünür olmalı: eski '* { outline: none; }' kuralı geri gelmesin."""
    css = theme.STYLESHEET
    assert re.search(r"\*\s*\{[^}]*outline\s*:\s*none", css) is None
    assert css.count(":focus") >= 8
    assert "QPushButton:focus" in css


def test_hit_target_minimum_is_in_stylesheet():
    """Düğme yükseklikleri HIT_MIN token'ından türetilir, elle yazılmaz."""
    assert theme.HIT_MIN >= 32
    assert "HIT_MIN" in open(os.path.join(UI_DIR, "theme.py"), encoding="utf-8").read()
    assert re.search(r"min-height:\s*\d+px", theme.STYLESHEET)


def test_every_icon_name_renders_and_is_unique():
    """İkon adları sessizce boş dönmesin; aynı anlamı taşıyan iki eylem aynı glifi paylaşmasın."""
    app = QApplication.instance() or QApplication([])
    seen = {}
    for name in icons.NAMES:
        pm = icons.pixmap(name, theme.TEXT, 18)
        assert not pm.isNull(), name
        key = pm.toImage().constBits().tobytes()
        assert key not in seen or icons._ALIAS.get(name) == seen[key], f"{name} ile {seen.get(key)} aynı çizim"
        seen[key] = name
    assert "preview" in icons.NAMES and "play" in icons.NAMES
    assert app is not None


def test_icons_come_from_qtawesome_and_every_name_is_mapped():
    """requirements.txt QtAwesome'ı kurar; ikon adı eksik ya da yazım hatalıysa sessizce SVG'ye düşmesin."""
    app = QApplication.instance() or QApplication([])
    assert icons.backend() == "qtawesome"
    assert set(icons.QTA) == set(icons.NAMES)
    for name in icons.NAMES:
        assert icons._render_qta(name, theme.TEXT, 18, 1.0) is not None, name
    assert app is not None


def test_state_and_level_tables_cover_every_value():
    from robot_hmi import faults
    for fsm in ("NEEDS_HOME", "READY", "MOVING", "MOVEJ", "JOGGING", "FAULT_COMM", "FAULT_DRV", "ESTOP"):
        text, col, icon = theme.state_info(fsm)
        assert text and col.startswith("#") and icon in icons.NAMES
    for lvl in ("info", "ok", "warn", "error"):
        col, icon, text = theme.level_info(lvl)
        assert text and col.startswith("#") and icon in icons.NAMES
    assert faults.remedy("ESTOP") and faults.remedy("SOFT_LIMIT_TRIP")   # katalog tek kaynak


# ------------------------------------------------------------------ odak ve E-STOP
def test_space_triggers_estop_even_when_a_button_has_focus():
    """Odaklı bir buton Space'i yakalayıp E-STOP'u gölgeleyemez (uygulama düzeyi filtre önce görür)."""
    app = QApplication.instance() or QApplication([])
    from robot_hmi.ui.main_window import GlobalKeyFilter
    hits = []
    filt = GlobalKeyFilter(lambda: hits.append(1))
    btn = QPushButton("odaklı")
    btn.show()
    btn.setFocus()
    app.processEvents()
    ev = QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier)
    assert filt.eventFilter(btn, ev) is True      # olay yutulur, butona gitmez
    assert hits == [1]
    btn.close()


@pytest.mark.parametrize("cls", [QLineEdit, QPlainTextEdit])
def test_space_is_not_stolen_from_text_inputs(cls):
    app = QApplication.instance() or QApplication([])
    from robot_hmi.ui.main_window import GlobalKeyFilter
    hits = []
    filt = GlobalKeyFilter(lambda: hits.append(1))
    w = cls()
    w.show()
    w.setFocus()
    app.processEvents()
    ev = QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier)
    assert filt.eventFilter(w, ev) is False
    assert hits == []
    w.close()


def test_spinbox_space_is_not_stolen():
    """Sayı alanında Space E-STOP'u tetiklemez (metin girişi kuralı)."""
    app = QApplication.instance() or QApplication([])
    from PySide6.QtWidgets import QDoubleSpinBox
    from robot_hmi.ui.main_window import GlobalKeyFilter
    hits = []
    filt = GlobalKeyFilter(lambda: hits.append(1))
    w = QDoubleSpinBox()
    assert isinstance(w, QAbstractSpinBox)
    w.show()
    w.setFocus()
    app.processEvents()
    assert filt.eventFilter(w, QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier)) is False
    assert hits == []
    w.close()
