"""v1.12 animasyonları: akan eklem çubuğu, basma dalgası, ilerleme çubuğu/halkası, kayan anahtar.

Süs efektleri güvenliği etkilememeli: E-STOP/STOP/jog'a efekt takılmaz, olaylar yutulmaz, gerçek
değer (sayısal okuma ve `value`) animasyonsuz ve gecikmesizdir.
"""
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from robot_hmi import flasher
from robot_hmi.ui import addons, fx, theme
from robot_hmi.ui.widgets import LimitBar
from tests.test_firmware_ui import OK_LINES, SlowProc, prepare
from tests.test_flasher import FakeProc
from tests.test_ui import app, win  # noqa: F401 (pytest fikstürleri)


def wait(cond, secs=3.0):
    t = time.monotonic()
    while time.monotonic() - t < secs:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def test_libraries_are_installed_and_used(app):
    """requirements.txt ikisini de kurar: sessizce yerleşik yedeğe düşülmesin."""
    assert addons.available() == {"qfluentwidgets": True, "superqt": True}
    import qfluentwidgets
    from superqt import QToggleSwitch
    assert isinstance(addons.ProgressBar(), qfluentwidgets.ProgressBar)
    assert isinstance(addons.ProgressRing(), qfluentwidgets.ProgressRing)
    assert isinstance(addons.ToggleSwitch("x"), QToggleSwitch)


# ---------------------------------------------------------------- eklem çubuğu
def test_limit_bar_glides_but_value_is_immediate(app):
    host = QWidget()
    bar = LimitBar(-90, 90)
    bar.setParent(host)
    bar.resize(300, 14)
    host.show()
    bar.set(0.0)
    assert bar.shown() == (0.0, None)
    bar.set(60.0, target=80.0)
    assert bar.value == 60.0 and bar.target == 80.0        # gerçek değer hemen
    assert bar.shown()[0] == 0.0                           # çizim atlamaz: kayarak gidecek
    assert bar._anim.state() == bar._anim.State.Running
    assert wait(lambda: abs(bar.shown()[0] - 60.0) < 1e-6, LimitBar.GLIDE_MS / 1000 + 1.0)
    assert bar.shown()[1] == pytest.approx(80.0)
    host.close()


def test_limit_bar_snaps_when_hidden_or_disconnected(app):
    bar = LimitBar(-90, 90)                                # gösterilmiyor: animasyon yok
    bar.set(10.0)
    bar.set(45.0, warn=True)
    assert bar.shown() == (45.0, None) and bar._sw == 1.0
    bar.set(None)
    assert bar.shown() == (None, None)


def test_limit_bar_warn_color_fades(app):
    host = QWidget()
    bar = LimitBar(-90, 90)
    bar.setParent(host)
    host.show()
    bar.set(10.0)
    bar.set(85.0, warn=True)
    assert wait(lambda: bar._sw >= 0.999)
    bar.settle()
    assert bar._fill().name() == theme.WARN.lower()
    host.close()


# ---------------------------------------------------------------- basma dalgası
def _ripples(btn):
    return btn.findChildren(fx._Ripple, fx.RIPPLE_NAME, Qt.FindDirectChildrenOnly)


def test_press_ripple_appears_and_cleans_up(app):
    fx.install(app)
    btn = QPushButton("Bas")
    btn.resize(120, 40)
    btn.show()
    QApplication.processEvents()
    QTest.mousePress(btn, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    QTest.mouseRelease(btn, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    assert len(_ripples(btn)) == 1
    rp = _ripples(btn)[0]
    assert rp.testAttribute(Qt.WA_TransparentForMouseEvents)   # tıklamayı yutmaz
    assert wait(lambda: not _ripples(btn), fx.RIPPLE_MS / 1000 + 1.5)
    btn.close()


@pytest.mark.parametrize("name", sorted(fx.SKIP))
def test_no_ripple_on_safety_buttons(app, name):
    fx.install(app)
    btn = QPushButton("x")
    btn.setObjectName(name)
    btn.resize(120, 40)
    btn.show()
    QApplication.processEvents()
    QTest.mousePress(btn, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    QTest.mouseRelease(btn, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    assert not _ripples(btn) and btn.graphicsEffect() is None
    btn.close()


def test_ripple_does_not_swallow_clicks(app):
    fx.install(app)
    btn = QPushButton("Bas")
    btn.resize(120, 40)
    btn.show()
    hits = []
    btn.clicked.connect(lambda: hits.append(1))
    for _ in range(3):                                     # dalga sürerken art arda basış
        QTest.mouseClick(btn, Qt.LeftButton, Qt.NoModifier, QPoint(60, 20))
    assert hits == [1, 1, 1]
    btn.close()


def test_estop_still_works_with_effects(win, app):
    win.ctl.e_stop = lambda *a, **k: None
    est = win.findChild(QPushButton, "estop")
    assert est is not None
    QTest.mouseClick(est, Qt.LeftButton)
    assert not _ripples(est) and est.graphicsEffect() is None


# ---------------------------------------------------------------- gripper halkası, anahtarlar
def test_gripper_ring_follows_opening(win, app):
    ring = win.control.grip_ring
    win.control._set_ring(None, "")
    assert not ring.isEnabled() and ring.value() == 0
    win.control._set_ring(64.6, "M")
    assert ring.isEnabled() and ring.value() == 65 and not ring.holding
    win.control._set_ring(30.0, "H")
    assert ring.holding and ring.barColor().name() == theme.OK_LED.lower()


def test_ring_and_bar_fill_by_animation(app):
    for w in (addons.ProgressRing(), addons.ProgressBar()):
        w.setRange(0, 100)
        w.setValue(80)
        assert w.value() == 80 and w.shown_value() < 80          # yay/dolgu akarak gelir
        assert wait(lambda: abs(w.shown_value() - 80) < 0.5, 2.0)


def test_switches_keep_checkbox_api(win):
    for sw in (win.settings.chk_smooth, win.settings.chk_auto, win.settings.chk_exit, win.control.chk_ghost):
        assert isinstance(sw, addons.ToggleSwitch) and sw.isCheckable()
        seen = []
        sw.toggled.connect(seen.append)
        was = sw.isChecked()
        sw.setChecked(not was)
        sw.setChecked(was)
        assert seen == [not was, was]
        assert sw.focusPolicy() == Qt.StrongFocus          # klavyeyle ulaşılır (odak halkası çizer)


# ---------------------------------------------------------------- firmware ilerlemesi
def test_firmware_bar_waits_then_fills(win, tmp_path, monkeypatch):
    card = prepare(win, tmp_path)
    monkeypatch.setattr(flasher, "_popen", lambda argv: SlowProc([]))
    card.b_flash.click()
    assert not card.bar_wait.isHidden() and card.bar.isHidden()       # çipe bağlanırken akan çubuk
    assert wait(lambda: not card.bar.isHidden() and card.bar.value() == 50, 5.0)
    assert card.bar_wait.isHidden() and card.lbl_pct.text() == "%50"
    card.b_cancel.click()
    assert wait(lambda: not card.busy, 5.0)
    assert card.bar.isError()                                          # iptal/başarısız: kırmızı


def test_firmware_bar_error_clears_on_retry(win, tmp_path, monkeypatch):
    card = prepare(win, tmp_path)
    monkeypatch.setattr(flasher, "_popen",
                        lambda argv: FakeProc(["A fatal error occurred: Failed to connect to ESP32"], code=2))
    card.b_flash.click()
    assert wait(lambda: not card.busy, 5.0)
    assert card.bar.isError() and card.bar.barColor().name() == theme.ALARM.lower()
    monkeypatch.setattr(flasher, "_popen", lambda argv: FakeProc(OK_LINES))
    card.b_flash.click()
    assert wait(lambda: not card.busy and card.bar.value() == 100, 5.0)
    assert not card.bar.isError() and card.lbl_pct.text() == "%100"
