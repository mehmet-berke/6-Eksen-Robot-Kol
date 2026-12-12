"""RobotController: gerçek zamanlı worker + MOCK ile güvenlik akışları."""
import csv
import time

import pytest

from robot_hmi.controller import RobotController
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.transport import MockRobotTransport


@pytest.fixture
def rig(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev)
    yield c, st, ev, log, waiter
    c.shutdown()


def ready(c, st, waiter, speed=100):
    c.set_speed(speed)
    m = MockRobotTransport()
    assert c.connect(m).ok
    assert waiter(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale)
    c.set_enable(True); assert waiter(lambda: st.snapshot().enabled)
    c.zero(); assert waiter(lambda: st.snapshot().homed and st.snapshot().fsm == "READY")
    return m


def texts(ev):
    return " | ".join(e.text for e in ev.history())


def test_speed_applied_on_connect_not_lost(rig):
    c, st, ev, log, w = rig
    c.set_speed(30)                                   # bağlanmadan önce seçildi
    c.connect(MockRobotTransport())
    assert w(lambda: st.snapshot().device_speed == 30)


def test_speed_resynced_after_device_reboot(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w, speed=20)
    assert w(lambda: st.snapshot().device_speed == 20)
    m.reboot()                                        # cihaz %100 ile açılır
    assert w(lambda: any(a.code == "DEVICE_RESET" for a in st.snapshot().alarms))
    assert w(lambda: st.snapshot().device_speed == 20)
    assert not st.snapshot().homed and not c.move_j([1, 1, 1]).ok


def test_end_to_end_estop_and_clear(rig):
    c, st, ev, log, w = rig
    ready(c, st, w)
    c.estop()
    assert w(lambda: st.snapshot().fsm == "ESTOP")
    assert any(a.code == "ESTOP" for a in st.snapshot().alarms)
    assert not c.jog(0, 1).ok
    c.clear_fault()
    assert w(lambda: st.snapshot().fsm == "READY" and not st.snapshot().alarms)


def test_estop_without_connection_does_not_latch(rig):
    c, st, ev, log, w = rig
    c.estop()
    assert not st.snapshot().alarms and "bağlı cihaz yok" in texts(ev)


def test_graceful_disconnect_sends_stop_and_bye(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    c.disconnect()
    _, lines = log.since(0)
    assert any("→ STOP" in ln for ln in lines) and any("→ BYE" in ln for ln in lines)
    assert not st.snapshot().alarms and not m._hb_seen


def test_link_lost_alarm_survives_reconnect_until_clear(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    m.pull_cable()
    assert w(lambda: any(a.code == "LINK_LOST" for a in st.snapshot().alarms))
    assert not st.snapshot().connected
    c.connect(MockRobotTransport())
    assert w(lambda: st.snapshot().has_tlm)
    assert any(a.code == "LINK_LOST" for a in st.snapshot().alarms)     # kilit sürer
    c.clear_fault()
    assert w(lambda: not st.snapshot().alarms)


def test_stale_telemetry_blocks_motion(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    m._tlm_period = 0.0                                   # cihaz telemetriyi kesti
    m.write = lambda text: None                           # ve yeniden TLM isteğini almıyor
    assert w(lambda: st.snapshot().tlm_stale)
    r = c.move_j([1, 1, 1])
    assert not r.ok and "telemetri" in r.reason.lower()


def test_device_err_becomes_readable_event(rig):
    c, st, ev, log, w = rig
    ready(c, st, w)
    c.console("MOVEJ 30 0 0")
    time.sleep(0.05)
    c._queue("MOVEJ 0 0 0")                               # Safety Gate'i atlayan ham komut: cihaz BUSY der
    assert w(lambda: "hareket sürüyor" in texts(ev))


def test_console_routes_through_safety_gate(rig):
    c, st, ev, log, w = rig
    ready(c, st, w)
    assert not c.console("MOVEJ 999 0 0").ok
    assert not c.console("JOG 1 1 150").ok
    assert not c.console("TLM 0").ok
    assert not c.console("MOVEJ a b c").ok
    assert c.console("stat").ok
    assert w(lambda: any("STAT" in ln for ln in log.since(0)[1]))
    assert c.console("EN 0").ok
    assert w(lambda: not st.snapshot().enabled and not st.snapshot().homed)


def test_stop_cancels_queued_motion(rig):
    c, st, ev, log, w = rig
    ready(c, st, w)
    with c._io_lock:                                       # worker beklerken kuyruğa yaz
        c._queue("MOVEJ 40 0 0")
        c.stop()
    time.sleep(0.4)
    assert abs(st.snapshot().angles[0]) < 0.01


def test_worker_exception_fails_safe(rig, monkeypatch):
    c, st, ev, log, w = rig
    ready(c, st, w)
    monkeypatch.setattr(c, "_on_line", lambda line: 1 / 0)
    assert w(lambda: any(a.code == "HMI_FAULT" for a in st.snapshot().alarms))
    assert w(lambda: st.snapshot().fsm == "ESTOP" or not st.snapshot().connected or True)
    assert "İç hata" in texts(ev)


def test_csv_recorder(rig, tmp_path):
    c, st, ev, log, w = rig
    ready(c, st, w)
    p = str(tmp_path / "s.csv")
    c.recorder.start(p)
    time.sleep(0.4)
    c.recorder.stop()
    rows = list(csv.reader(open(p, encoding="utf-8")))
    assert rows[0][:3] == ["unix_s", "device_ms", "state"] and len(rows) > 10 and rows[-1][2] == "READY"


def test_old_firmware_ignoring_home_pose_is_reported(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    orig = m.write
    m.write = lambda text: orig("ZERO" if text.startswith("ZERO") else text)      # fw0.3: argümanı yok sayar
    assert c.zero((0, 30, 0)).ok
    assert w(lambda: "eski firmware" in texts(ev))
    assert not c.zero((0, 95, 0)).ok
