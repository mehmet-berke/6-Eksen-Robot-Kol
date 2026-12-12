"""Kayıt sayfası ve kuru koşu önizlemesi: ekransız gerçek arayüz."""
import csv
import os
import time

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from robot_hmi.collision import Box
from robot_hmi.config import JOINTS
from robot_hmi.controller import RobotController
from robot_hmi.kinematics import KinematicModel, load_model
from robot_hmi.program import Step
from robot_hmi.replay import recordings_dir
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.ui import theme
from robot_hmi.ui.pages.base import Ctx

HEAD = ["unix_s", "device_ms", "state", *(f"{j.key}_deg" for j in JOINTS), "enabled", "homed", "speed_pct"]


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
    yield w
    w.program.dirty = False
    w.close()
    ctl.shutdown()


def pump(app, secs=0.1, until=None):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if until and until():
            return True
        time.sleep(0.005)
    return until() if until else True


def make_recording(name="oturum_ui.csv", n=600, hz=50.0):
    d = recordings_dir()
    path = os.path.join(d, name)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEAD)
        for i in range(n):
            t = i / hz
            w.writerow([f"{1_700_000_000 + t:.4f}", int(t * 1000), "MOVING",
                        f"{30 * np.sin(t / 2):.3f}", f"{20 * np.sin(0.7 * t):.3f}",
                        f"{40 * np.cos(t / 3):.3f}", 1, 1, 50])
    return path


def load_into_page(app, w, path):
    page = w.record
    w._goto(w.PAGES.index(("record", "Kayıt")))
    page.rescan()
    i = page.files.findData(path)
    assert i >= 0, "kayıt listede görünmedi"
    page.files.setCurrentIndex(i)
    QTest.mouseClick(page.b_load, Qt.LeftButton)
    assert pump(app, 10, lambda: page.session is not None), "kayıt yüklenmedi"
    return page


def test_record_page_loads_and_plays(app, win):
    w = win
    path = make_recording()
    page = load_into_page(app, w, path)
    s = page.session
    assert s.n == 600 and s.duration == pytest.approx(11.98, abs=0.1)
    assert os.path.basename(path) in page.info.text()
    # grafik dizileri sabit boy: nokta sayısı üst sınırı aşmaz
    from robot_hmi.ui.pages.record import GRAPH_POINTS
    for c in page.curves:
        assert len(c.getData()[0]) <= GRAPH_POINTS
    # oynat: 3B ikiz kayıttan sürülür
    QTest.mouseClick(page.b_play, Qt.LeftButton)
    assert page._playing
    assert pump(app, 2.0, lambda: page.slider.value() > 20), "oynatma ilerlemedi"
    shown = page.viewer._disp.copy()
    i = s.index_at(page._now_t())
    assert np.allclose(shown, s.angles[i], atol=2.0)
    QTest.mouseClick(page.b_play, Qt.LeftButton)
    assert not page._playing
    # sayfadan çıkınca oynatma durur (gizli sayfa CPU ve bellek harcamaz)
    QTest.mouseClick(page.b_play, Qt.LeftButton)
    w._goto(0)
    assert not page._playing


def test_record_page_quantities_and_seek(app, win):
    w = win
    page = load_into_page(app, w, make_recording("oturum_q.csv", n=400))
    texts = []
    for i in range(page.quantity.count()):
        page.quantity.setCurrentIndex(i)
        pump(app, 0.05)
        texts.append(page.peak.text())
    assert len(set(texts)) == page.quantity.count()         # her büyüklük farklı tepe değer verir
    assert "N·m" in page.plot.getAxis("left").labelText or page.quantity.currentIndex() == 3
    page._seek(5.0)
    assert "5.00" in page.pos_lbl.text()
    page._seek(1e6)
    assert page.slider.value() == 1000


def test_record_page_rejects_bad_file(app, win):
    w = win
    d = recordings_dir()
    bad = os.path.join(d, "bozuk.csv")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("a,b\n1,2\n")
    page = w.record
    w._goto(w.PAGES.index(("record", "Kayıt")))
    page.rescan()
    page.files.setCurrentIndex(page.files.findData(bad))
    QTest.mouseClick(page.b_load, Qt.LeftButton)
    assert pump(app, 10, lambda: "okunamadı" in page.info.text())
    assert page.session is None
    assert page.b_load.isEnabled()                          # arayüz kilitlenmez


def test_program_preview_runs_without_sending_commands(app, win):
    w = win
    w.program.program.steps = [Step(type="MOVE_J", name="P1", angles=[20, 30, -40]),
                               Step(type="MOVE_J", name="P2", angles=[-20, 10, -80])]
    w.program._refresh_table()
    w._goto(1)
    tx_before = len(w.ctl._tx)
    QTest.mouseClick(w.program.b_preview, Qt.LeftButton)
    assert w.program.viewer.preview_active
    assert w.program.viewer._path is not None and len(w.program.viewer._path) > 2
    assert pump(app, 1.0, lambda: w.program.viewer.preview_progress() > 0.0)
    assert len(w.ctl._tx) == tx_before, "önizleme komut gönderdi"
    assert not w.store.snapshot().connected
    # kapatma
    QTest.mouseClick(w.program.b_preview, Qt.LeftButton)
    assert not w.program.viewer.preview_active and w.program.viewer._path is None


def test_preview_marks_collision_points(app, win):
    w = win
    m = KinematicModel(obstacles=(Box("raf", (100, -300, 150), (400, 300, 400)),))
    w._apply_model(m)
    w.program.program.steps = [Step(type="MOVE_J", name="P1", angles=[0, 60, -30])]
    w.program._refresh_table()
    w._goto(1)
    QTest.mouseClick(w.program.b_preview, Qt.LeftButton)
    assert w.program.viewer._path_hits is not None and len(w.program.viewer._path_hits)
    hist = [e.text for e in w.events.history()]
    assert any("çarpışma" in t.lower() for t in hist)
    QTest.mouseClick(w.program.b_preview, Qt.LeftButton)
    w._apply_model(load_model())


def test_preview_closes_when_page_hidden(app, win):
    w = win
    w.program.program.steps = [Step(type="MOVE_J", name="P", angles=[10, 10, -10])]
    w.program._refresh_table()
    w._goto(1)
    QTest.mouseClick(w.program.b_preview, Qt.LeftButton)
    assert w.program.viewer.preview_active
    w._goto(2)
    assert not w.program.viewer.preview_active


def test_live_telemetry_does_not_drive_twin_during_preview(app, win):
    """Önizleme açıkken telemetri ikizi sürmez (kuru koşu bozulmaz)."""
    w = win
    v = w.program.viewer
    w.program.program.steps = [Step(type="MOVE_J", name="P", angles=[40, 20, -60])]
    w.program._refresh_table()
    w._goto(1)
    QTest.mouseClick(w.program.b_preview, Qt.LeftButton)
    for _ in range(40):                                    # yavaş makinede önizleme geç başlar
        pump(app, 0.1)
        if v.preview_progress() > 0.05:
            break
    v.set_angles([0, 0, 0], True, True)
    pump(app, 0.3)
    assert not np.allclose(v._disp, [0, 0, 0], atol=0.01)
    QTest.mouseClick(w.program.b_preview, Qt.LeftButton)


def test_control_page_shows_planned_path(app, win):
    w = win
    w._goto(0)
    c = w.control
    for sp, val in zip(c.spins, (30.0, 20.0, -50.0)):
        sp.setValue(val)
    c._update_preview()
    assert c.viewer._path is not None and len(c.viewer._path) > 2
    for sp in c.spins:
        sp.setValue(0.0)
    c._update_preview()
    assert c.viewer._path is None                            # hedef mevcut pozla aynı: şerit yok


def test_graph_arrays_stay_fixed_size_on_reload(app, win):
    """Aynı kaydı yeniden yüklemek grafik dizilerini büyütmez (bellek sızıntısı koruması)."""
    w = win
    path = make_recording("oturum_tekrar.csv", n=800)
    page = load_into_page(app, w, path)
    sizes = [len(c.getData()[0]) for c in page.curves]
    for _ in range(3):
        QTest.mouseClick(page.b_load, Qt.LeftButton)
        assert pump(app, 10, lambda: page.session is not None)
    assert [len(c.getData()[0]) for c in page.curves] == sizes
