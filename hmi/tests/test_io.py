"""Dijital girişler ve İzleme > I/O kartı (fark analizi #11, fw0.18)."""
import re

import pytest

from robot_hmi import protocol as pr
from robot_hmi.config import IO_INPUTS
from robot_hmi.controller import RobotController
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.transport import MockRobotTransport

from .fwsim import FW
from .test_firmware_sim import _runner
from .test_ui import app, pump, win  # noqa: F401 (fikstürler)


def test_io_pins_match_firmware():
    with open(f"{FW}/src/config.h", encoding="utf-8") as f:
        src = f.read()
    m = re.search(r"#define IO_IN_PINS \{([^}]*)\}", src)
    pins = tuple(int(p) for p in m.group(1).split(","))
    assert pins == tuple(p for p, _ in IO_INPUTS)
    assert 34 not in pins and all(p in (34, 35, 36, 39) for p in pins)   # yalnız-giriş pinleri, E-STOP'la çakışmaz


def test_parse_io_and_version():
    assert pr.parse_io("di=5 n=3 estop=-1") == (5, 3, None)
    assert pr.parse_io("di=1 n=3 estop=1") == (1, 3, 1)
    assert pr.parse_io("di=9 n=3 estop=-1") is None                     # bit sayıdan büyük
    assert pr.parse_io("bozuk") is None and pr.parse_io("di=x n=3") is None
    assert pr.fw_version("robot-kol fw0.18 gripper-servo") == (0, 18)
    assert pr.fw_version("mock fw0.9") == (0, 9) and pr.fw_version("") == (0, 0)
    assert pr.parse_line("IO di=2 n=3 estop=-1").kind == "IO"


@pytest.fixture(scope="module")
def sim(tmp_path_factory):
    return _runner(tmp_path_factory)


@pytest.fixture(scope="module")
def sim_hw(tmp_path_factory):
    return _runner(tmp_path_factory, "-DHW_ESTOP_ENABLED=true")


def test_firmware_reports_inputs(sim, sim_hw):
    r = sim("0 IO\n10 !PIN 35 1\n20 !PIN 39 1\n30 IO\n100 \n")
    io = [m for m in r.msgs() if m.startswith("IO ")]
    assert io == ["IO di=0 n=3 estop=-1", "IO di=5 n=3 estop=-1"]
    assert r.has("BOOT robot-kol fw0.18")
    r = sim_hw("0 !PIN 34 0\n10 IO\n20 !PIN 34 1\n30 IO\n100 \n")
    io = [m for m in r.msgs() if m.startswith("IO ")]
    assert io[0].endswith("estop=0") and io[1].endswith("estop=1")


def test_controller_polls_inputs_quietly(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev)
    t = MockRobotTransport(gripper=True, j56=True)
    try:
        assert c.connect(t).ok
        assert waiter(lambda: st.snapshot().has_io and st.snapshot().di == 0, 3)
        t.di = 0b011
        assert waiter(lambda: st.snapshot().di == 3 and st.snapshot().di_count == 3, 2)
        assert not any("IO" in ln for ln in log.since(0)[1])               # 5 Hz sorgu konsolu doldurmaz
    finally:
        c.shutdown()


def test_monitor_io_card(app, win):
    w = win
    page = w.monitor
    s = w.store.snapshot
    w._goto(w.index_of("monitor"))
    pump(app, 0.2)
    assert "Bağlı değil" in page.io_note.text()
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 3, lambda: s().has_io and s().di is not None)
    w.ctl.transport.di = 0b100
    assert pump(app, 2, lambda: "DI3 · GPIO39: 1 HIGH" in page.io_leds[2].accessibleName())
    assert "0 LOW" in page.io_leds[0].accessibleName()
    assert "profil kapalı" in page.io_estop.accessibleName()
    assert "pull-up" in page.io_note.text()
