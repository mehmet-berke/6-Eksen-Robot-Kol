"""Ayarlar > Firmware yükleme kartı: ekransız gerçek pencere, esptool yerine sahte süreç."""
import time

import pytest
from PySide6.QtWidgets import QApplication

from robot_hmi import flasher
from robot_hmi.controller import RobotController
from robot_hmi.kinematics import load_model
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.ui import theme
from robot_hmi.ui.pages.base import Ctx
from tests.test_flasher import FakeProc

class SlowProc(FakeProc):
    """Yükleme süren bir süreç: kilitlenen butonlar ve iptal böyle sınanıyor."""

    def _gen(self):
        while not self.killed:
            time.sleep(0.02)
            yield "Writing at 0x00010000... (50 %)"


OK_LINES = ["Chip is ESP32-D0WD-V3 (revision v3.1)", "Writing at 0x00000000... (20 %)",
            "Writing at 0x00030000... (100 %)", "Hash of data verified.", "Hard resetting via RTS pin..."]


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyleSheet(theme.STYLESHEET)
    return a


@pytest.fixture
def win(app, monkeypatch):
    from robot_hmi.ui.main_window import MainWindow
    monkeypatch.setattr(Ctx, "confirm", lambda self, *a, **k: True)
    st, ev = RobotStateStore(), EventBuffer()
    ctl = RobotController(st, RingBuffer(), LogBuffer(), ev, load_model())
    ctl.start()
    w = MainWindow(st, ctl.ring, ctl.log, ctl, ev)
    w.show()
    yield w
    w.close()
    ctl.shutdown()


def pump(cond, secs=5.0):
    t = time.monotonic()
    while time.monotonic() - t < secs:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def prepare(win, tmp_path, port="COM-TEST"):
    card = win.settings.fw_card
    f = tmp_path / "esp32dev.bin"
    f.write_bytes(b"\xff" * 300_000)
    card._file = flasher.image_from_file(str(f))
    card.cb_port.clear()
    card.cb_port.addItem(port, port)
    card._profile_changed()
    return card


def test_port_yoksa_yukle_kapali(win):
    card = win.settings.fw_card
    card.cb_port.clear()
    card.cb_port.addItem("Seri port bulunamadı", "")
    card._update_buttons()
    assert not card.b_flash.isEnabled()


def test_basarili_yukleme_arayuzde(win, tmp_path, monkeypatch):
    card = prepare(win, tmp_path)
    monkeypatch.setattr(flasher, "_popen", lambda argv: FakeProc(OK_LINES))
    assert card.b_flash.isEnabled()
    card.b_flash.click()
    assert pump(lambda: not card.busy and card.bar.value() == 100)
    assert "tamam" in card.lbl_state.text()
    assert "ESP32-D0WD" in card.out.toPlainText()
    assert not win.store.snapshot().connected          # yükleme bağlantı açmaz


def test_hatali_yukleme_sebebi_gosterir(win, tmp_path, monkeypatch):
    card = prepare(win, tmp_path)
    monkeypatch.setattr(flasher, "_popen",
                        lambda argv: FakeProc(["A fatal error occurred: Failed to connect to ESP32"], code=2))
    card.b_flash.click()
    assert pump(lambda: not card.busy and "BOOT" in card.lbl_state.text())
    assert card.b_flash.isEnabled()                    # yeniden denenebilir


def test_yuklerken_butonlar_kilitli(win, tmp_path, monkeypatch):
    card = prepare(win, tmp_path)
    monkeypatch.setattr(flasher, "_popen", lambda argv: SlowProc([]))
    card.b_flash.click()
    assert pump(lambda: card.busy and not card.cb_profile.isEnabled())
    assert not card.b_flash.isEnabled() and card.b_cancel.isEnabled()
    assert win._busy_link                              # üst bardaki Bağlan da kilitli
    card.b_cancel.click()
    assert pump(lambda: not card.busy)
    assert "iptal" in card.lbl_state.text().lower() and not win._busy_link


def test_mock_baglantisi_yuklemeden_sonra_geri_acilmaz(win, tmp_path, monkeypatch):
    from robot_hmi.transport import MockRobotTransport
    win.ctl.connect(MockRobotTransport())
    card = prepare(win, tmp_path)
    monkeypatch.setattr(flasher, "_popen", lambda argv: FakeProc(OK_LINES))
    card.b_flash.click()
    assert pump(lambda: not card.busy and card.bar.value() == 100)
    assert card._reconnect == ""
    win.ctl.disconnect()


def test_program_calisirken_yukleme_reddedilir(win, tmp_path, monkeypatch):
    card = prepare(win, tmp_path)
    monkeypatch.setattr(type(win.ctl.runner), "active", property(lambda self: True))
    calls = []
    monkeypatch.setattr(flasher, "_popen", lambda argv: calls.append(argv) or FakeProc(OK_LINES))
    card._start()
    assert calls == [] and not card.busy
