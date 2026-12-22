"""JogButton dead-man: ilk tiki reddedilen basış zamanlayıcıyı çalışır bırakmamalı."""
import time

import pytest
from PySide6.QtWidgets import QApplication

from robot_hmi.ui.widgets import JogButton
from robot_hmi.config import JOG_PERIOD_S


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def test_rejected_first_tick_stops_timer(app):
    btn = JogButton("+")
    ticks = []

    def on_tick():
        ticks.append(1)
        btn.force_release()          # ör. XYZ jog ilk adımda reddedildi

    btn.tick.connect(on_tick)
    btn.pressed.emit()
    assert not btn.holding
    assert not btn._timer.isActive()
    _pump(JOG_PERIOD_S * 4)
    assert len(ticks) == 1           # bırakıldıktan sonra yeni JOG gitmemeli


def test_normal_hold_ticks_and_stops_on_release(app):
    btn = JogButton("+")
    ticks = []
    btn.tick.connect(lambda: ticks.append(1))
    btn.pressed.emit()
    assert btn.holding and btn._timer.isActive()
    _pump(JOG_PERIOD_S * 3.5)
    btn.released.emit()
    n = len(ticks)
    assert n >= 2
    assert not btn._timer.isActive()
    _pump(JOG_PERIOD_S * 3)
    assert len(ticks) == n
