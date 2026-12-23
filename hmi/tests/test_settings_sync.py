"""Ayarlar sayfası, başka yerde değişen modeli göstermeli; 'Kaydet ve uygula' onu ezmemeli."""
import time
from dataclasses import replace

import pytest
from PySide6.QtWidgets import QApplication

from robot_hmi.controller import RobotController
from robot_hmi.kinematics import load_model, save_model
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.ui import theme
from robot_hmi.ui.pages.base import Ctx


# Ayarlar alanları 1 ondalık gösterir; önceki testler modele küsuratlı değer yazmış olabilir.
TOL = 0.051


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
    w.resize(1280, 760)
    w.show()
    original = ctl.model
    yield w
    w.program.dirty = False
    w.close()
    ctl.shutdown()
    save_model(original)              # sonraki testler değişmiş l3 / ofsetle başlamasın


def pump(app, secs=0.05):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def test_calibration_write_not_overwritten_by_settings_save(app, win):
    w = win
    old = w.ctl.model
    m = replace(old, l3=old.l3 + 12.5, lateral=old.lateral - 3.0)
    w.calib.model_changed.emit(m)            # Kalibrasyon 'Ayara yaz ve uygula' ile aynı yol
    pump(app)
    assert w.settings.f["l3"].value() == pytest.approx(m.l3, abs=TOL)
    assert w.settings.f["lateral"].value() == pytest.approx(m.lateral, abs=TOL)
    w.settings._save()
    pump(app)
    assert w.ctl.model.l3 == pytest.approx(m.l3, abs=TOL)
    assert w.ctl.model.lateral == pytest.approx(m.lateral, abs=TOL)
    assert load_model().l3 == pytest.approx(m.l3, abs=TOL)


def test_unsaved_edit_kept_when_other_field_changes(app, win):
    w = win
    w.settings.f["h1"].setValue(w.ctl.model.h1 + 7)          # kaydedilmemiş elle düzenleme
    assert w.settings.kin_dirty
    edited_h1 = w.settings.f["h1"].value()
    m = replace(w.ctl.model, l3=w.ctl.model.l3 + 4)
    w.calib.model_changed.emit(m)
    pump(app)
    assert w.settings.f["h1"].value() == pytest.approx(edited_h1, abs=TOL)   # kullanıcının düzenlemesi kaldı
    assert w.settings.f["l3"].value() == pytest.approx(m.l3, abs=TOL)       # modelin değişikliği geldi
