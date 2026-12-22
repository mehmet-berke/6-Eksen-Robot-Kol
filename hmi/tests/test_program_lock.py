"""Program koşarken kinematik model değişmemeli; 'Programa ekle' yalan söylememeli."""
import time
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from robot_hmi.controller import RobotController
from robot_hmi.kinematics import load_model
from robot_hmi.program import Program, Step
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.ui import theme
from robot_hmi.ui.pages.base import Ctx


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


def click_until(app, btn, until, secs=4.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if btn.isEnabled():
            QTest.mouseClick(btn, Qt.LeftButton)
        if pump(app, 0.3, until):
            return True
    raise AssertionError(f"{btn.text()!r} beklenen durumu üretmedi")


def bring_up(app, w):
    s = w.store.snapshot
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 5, lambda: s().has_tlm and not s().tlm_stale)
    click_until(app, w.control.steps[1].btn, lambda: s().enabled)
    pump(app, 0.1)
    click_until(app, w.control.steps[2].btn, lambda: s().homed)


def _start_loop(app, w):
    p = w.program
    p.program = Program("koş", [Step("MOVE_J", "P1", angles=[2.0, 1.0, 1.0]),
                                Step("MOVE_J", "P2", angles=[0.0, 0.0, 0.0])])
    p._refresh_table()
    assert w.ctl.runner.start(p.program, "loop") is None
    assert pump(app, 2, lambda: w.ctl.runner.active)


def test_model_cannot_change_while_program_runs(app, win):
    w = win
    bring_up(app, w)
    _start_loop(app, w)
    before = w.ctl.model
    try:
        w._goto(w.pages.index(w.settings))
        assert pump(app, 1, lambda: not w.settings._model_btns[-1][0].isEnabled())
        w.settings.f["l3"].setValue(before.l3 + 20)
        w.settings._save()
        w.settings._reset_home()
        w.calib._lengths_apply()
        pump(app, 0.1)
        assert w.ctl.model == before
        w._goto(w.pages.index(w.calib))
        assert pump(app, 1, lambda: not any(b.isEnabled() for b, _ in w.calib._model_btns))
    finally:
        w.ctl.stop()
        assert pump(app, 3, lambda: not w.ctl.runner.active)
    w._goto(w.pages.index(w.settings))
    assert pump(app, 1, lambda: all(b.isEnabled() for b, _ in w.settings._model_btns))


def test_teach_disabled_and_honest_while_program_runs(app, win):
    w = win
    bring_up(app, w)
    _start_loop(app, w)
    try:
        w._goto(w.pages.index(w.control))
        assert pump(app, 1, lambda: not w.control.btn_teach.isEnabled())
        notes = []
        w.ctx.notify = lambda level, text, *a, **k: notes.append((level, text))
        n = len(w.program.program.steps)
        w.program.add_current_pose()
        assert len(w.program.program.steps) == n
        assert notes and notes[-1][0] == "warn" and "eklendi" not in notes[-1][1]
    finally:
        w.ctl.stop()
        assert pump(app, 3, lambda: not w.ctl.runner.active)
