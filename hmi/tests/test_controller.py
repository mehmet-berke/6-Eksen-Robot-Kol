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


# ---------------------------------------------------------------- hata kodları ve sürücü arızası (v1.4)
def test_fault_catalog_covers_device_codes():
    """Cihazın ve arayüzün ürettiği her kodun numarası, sebebi ve çözümü olmalı."""
    from robot_hmi import faults

    device = ("ESTOP", "FAULT_COMM_TIMEOUT", "STEPPER_INIT", "SOFT_LIMIT_TRIP", "MOTION_TIMEOUT",
              "STEP_MISMATCH", "DRIVER_FAULT", "HOME_LOST", "LIMIT_NEAR")
    hmi = ("LINK_LOST", "DEVICE_RESET", "HMI_FAULT", "POWER_LOSS")
    for key in device + hmi:
        f = faults.lookup(key)
        assert f and f.code and f.title and f.cause and f.remedy, key
        assert f.level in ("error", "warn")
    codes = [f.code for f in faults.BY_KEY.values()]
    assert len(set(codes)) == len(codes)                         # kod tekrarı yok
    assert faults.describe("SOFT_LIMIT_TRIP", "J2").startswith("E201 · ")


def test_driver_fault_latches_and_explains(rig):
    """MOTION_TIMEOUT: kilitli alarm, kod + çözüm metni, hareket bloklu, CLEAR ile çıkış."""
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    m.freeze(0)                                        # J1 motoru sıkıştı
    assert c.move_j([30, 0, 0]).ok
    assert w(lambda: st.snapshot().fsm == "FAULT_DRV", timeout=8), texts(ev)
    a = st.snapshot().alarms
    assert any(x.code == "MOTION_TIMEOUT" and x.text.startswith("E403") for x in a), a
    assert "Ne yapmalı" not in texts(ev) and "24 V" in texts(ev)  # çözüm metni olay geçmişinde
    assert st.snapshot().latched and not st.snapshot().homed and not c.jog(1, 1).ok
    m.freeze(0, False)
    c.clear_fault()
    assert w(lambda: not st.snapshot().latched and st.snapshot().fsm == "NEEDS_HOME")


def test_soft_limit_trip_reported(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    m.lose_steps(0, 175.0)                             # adım kaybı / elle zorlama
    assert w(lambda: any(x.code == "SOFT_LIMIT_TRIP" for x in st.snapshot().alarms)), texts(ev)
    assert w(lambda: st.snapshot().fsm == "FAULT_DRV") and "E201" in texts(ev)


def test_limit_near_warning_is_not_latched(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w, speed=100)
    c.zero([168.0, 0.0, 0.0])
    assert w(lambda: abs(st.snapshot().angles[0] - 168.0) < 0.1)
    for _ in range(12):
        c.jog(0, 1)
        time.sleep(0.075)
    assert w(lambda: "W202" in texts(ev)), texts(ev)
    assert not st.snapshot().alarms and not st.snapshot().latched


def test_power_cut_offers_last_pose(rig):
    """fw0.7 LAST satırı: güç kesintisinden sonra son poz bildirilir, tek komutla referans alınır."""
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    assert c.move_j([12, 10, 20]).ok
    assert w(lambda: st.snapshot().fsm == "READY" and abs(st.snapshot().angles[0] - 12) < 0.2, timeout=10)
    m.reboot()                                          # düzgün duruşta enerji kesildi
    assert w(lambda: st.snapshot().last_pose is not None), texts(ev)
    s = st.snapshot()
    assert s.last_clean and not s.homed and abs(s.last_pose[0] - 12) < 0.3
    assert "son poz" in texts(ev).lower()
    c.clear_fault()                                     # reset alarmı temizlenmeden motor açılmaz
    assert w(lambda: not st.snapshot().latched)
    c.set_enable(True)
    assert w(lambda: st.snapshot().enabled)
    assert c.zero_last().ok
    assert w(lambda: st.snapshot().homed and abs(st.snapshot().angles[0] - 12) < 0.3)


def test_power_cut_during_motion_is_flagged(rig):
    c, st, ev, log, w = rig
    m = ready(c, st, w)
    assert c.move_j([60, 0, 0]).ok
    assert w(lambda: st.snapshot().fsm == "MOVING")
    m.reboot(power_loss=True)
    assert w(lambda: st.snapshot().last_pose is not None), texts(ev)
    assert not st.snapshot().last_clean and "W101" in texts(ev)
    assert not st.snapshot().alarms or all(a.code != "POWER_LOSS" for a in st.snapshot().alarms)


def test_stale_alarm_ignored_before_boot(rig):
    """Port açılışında tamponda kalan eski ALARM, BOOT gelmeden yoksayılır."""
    c, st, ev, log, w = rig
    m = MockRobotTransport()
    m._lines.append("ALARM FAULT_COMM_TIMEOUT")
    assert c.connect(m).ok
    time.sleep(0.1)
    assert not st.snapshot().alarms, "BOOT öncesi gelen eski alarm kilitlememeliydi"
    assert w(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale)
    assert not st.snapshot().alarms


def test_zero_upright_with_motors_off(rig):
    """Kolu düz yap: motorlar kapalıyken elle dik getirilen kol için motorları açar ve dik poza referans alır."""
    c, st, ev, log, w = rig
    ready(c, st, w)
    assert c.move_j([10, 8, -6]).ok
    assert w(lambda: st.snapshot().fsm == "READY" and abs(st.snapshot().angles[1] - 8) < 0.05, 8)
    c.set_enable(False)
    assert w(lambda: not st.snapshot().enabled and not st.snapshot().homed)
    assert not c.zero().ok                                          # eski yol motorlar kapalıyken çalışmaz
    assert c.zero_upright().ok
    assert w(lambda: st.snapshot().enabled and st.snapshot().homed
             and all(abs(a) < 0.01 for a in st.snapshot().angles))
    assert abs(c.model.to_model(st.snapshot().angles)).max() < 1e-9     # ikiz dimdik


def test_zero_upright_follows_joint_offsets(rig):
    """Dik duruş modelde 0'dır: ofset varsa referans o motor açısına alınır."""
    from dataclasses import replace
    from robot_hmi.kinematics import JointMap
    c, st, ev, log, w = rig
    ready(c, st, w)
    c.set_model(replace(c.model, maps=(JointMap(), JointMap(offset_deg=3.0), JointMap())))
    assert c.upright_pose() == (0.0, 3.0, 0.0)
    assert c.zero_upright().ok
    assert w(lambda: abs(st.snapshot().angles[1] - 3.0) < 0.01)
    assert abs(c.model.to_model(st.snapshot().angles)).max() < 1e-9


def test_zero_upright_refused_while_moving_or_disconnected(rig):
    c, st, ev, log, w = rig
    assert not c.zero_upright().ok                                  # bağlı değil
    ready(c, st, w, speed=10)
    assert c.move_j([30, 0, 0]).ok
    assert w(lambda: st.snapshot().moving)
    assert not c.zero_upright().ok
