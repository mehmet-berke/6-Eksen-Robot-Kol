"""Protokol, TX kuyruğu, firmware'i taklit eden MOCK ve SafetyValidator."""
from robot_hmi import protocol as pr
from robot_hmi.config import JOINTS
from robot_hmi.controller import TxQueue
from robot_hmi.kinematics import KinematicModel
from robot_hmi.safety import SafetyValidator
from robot_hmi.store import Alarm, RingBuffer, RobotSnapshot
from robot_hmi.transport import MockRobotTransport, TransportError


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def run(self, m, secs, hb=True):
        end = self.t + secs
        while self.t < end:
            self.t += 0.01
            if hb and round(self.t * 100) % 10 == 0:
                m.write("HB")


def mock():
    c = Clock()
    m = MockRobotTransport(clock=c)
    m.open()
    m.write("TLM 20")
    return c, m


def last_t(m):
    ts = [ln for ln in m.read_lines() if ln.startswith("T,")]
    return pr.parse_line(ts[-1]).tlm


def homed(speed=100):
    c, m = mock()
    m.write("EN 1"); m.write("ZERO"); m.write(f"SPEED {speed}")
    m.read_lines()
    return c, m


# ---------------------------------------------------------------- protokol
def test_parse_and_priority():
    t = pr.parse_line("T,100,READY,1.50,-2.00,3.25,1,1,40").tlm
    assert t.angles == (1.5, -2.0, 3.25) and t.enabled and t.homed and t.speed == 40
    assert pr.parse_line("T,100,READY,1,2,3,1,0").tlm.speed is None          # fw0.2 uyumu
    for bad in ("T,bozuk,paket", "T,1,READY,nan,0,0,1,1", "T,1,READY,1,2,3,7,1"):
        assert pr.parse_line(bad).kind == "RAW"
    assert pr.parse_line("WARN HOME_LOST ESTOP").kind == "WARN"
    assert pr.priority_of("ESTOP") == pr.P0 and pr.priority_of("HB") == pr.P1
    assert pr.priority_of("JOG 1 1 150") == pr.P2 and pr.priority_of("MOVEJ 1 2 3") == pr.P3


def test_move_j_rejects_non_finite():
    import math
    import pytest
    with pytest.raises(ValueError):
        pr.move_j([0, math.nan, 0])
    assert pr.explain_err("BUSY").startswith("hareket")


def test_txqueue_priority_and_drop_oldest_jog():
    q = TxQueue(limit=4)
    q.put(pr.P3, "MOVEJ 1 1 1"); q.put(pr.P2, "JOG 1 a"); q.put(pr.P2, "JOG 1 b"); q.put(pr.P1, "HB")
    q.put(pr.P2, "JOG 1 c")                       # dolu: en eski JOG düşer
    assert q.dropped == 1
    assert [q.get() for _ in range(4)] == ["HB", "JOG 1 b", "JOG 1 c", "MOVEJ 1 1 1"]
    q.put(pr.P3, "X"); q.flush(); assert q.get() is None


def test_txqueue_full_of_non_jog_keeps_estop():
    q = TxQueue(limit=2)
    q.put(pr.P3, "A"); q.put(pr.P3, "B")
    assert not q.put(pr.P3, "C") and q.put(pr.P0, "ESTOP")
    assert q.get() == "ESTOP"


def test_txqueue_drop_motion_before_stop():
    q = TxQueue()
    for c in ("JOG 1 1 150", "SPEED 50", "MOVEJ 1 2 3", "HB"):
        q.put(pr.priority_of(c), c)
    assert q.drop_motion() == 2
    assert sorted([q.get(), q.get()]) == ["HB", "SPEED 50"] and q.get() is None


def test_ring_buffer_fixed_size():
    r = RingBuffer(capacity=5)
    for i in range(12):
        r.append(i, (i, i, i))
    a = r.latest()
    assert len(a) == 5 and a[0, 0] == 7 and a[-1, 0] == 11
    r.clear(); assert len(r.latest()) == 0


# ---------------------------------------------------------------- MOCK (firmware fw0.3 davranışı)
def test_homing_and_movej_simultaneous():
    c, m = homed()
    m.write("MOVEJ 30 -20 40")
    c.run(m, 4.0)
    t = last_t(m)
    assert t.state == "READY" and all(abs(a - b) < 0.05 for a, b in zip(t.angles, (30, -20, 40)))
    assert t.speed == 100


def test_jog_ttl_stops():
    c, m = mock()
    m.write("EN 1"); m.write("JOG 1 1 150")
    c.run(m, 0.5); a = last_t(m).angles[0]
    c.run(m, 0.5); b = last_t(m).angles[0]
    assert 0 < a < 6 and abs(b - a) < 0.2


def test_jog_stops_exactly_at_soft_limit():
    c, m = homed()
    m.write("MOVEJ 160 0 0"); c.run(m, 7.0)
    peak = 0.0
    for _ in range(60):                           # 4.5 sn boyunca jog tut
        m.write("JOG 1 1 150"); c.run(m, 0.075)
        peak = max(peak, m.positions[0])
    assert peak <= JOINTS[0].max_deg + 1e-6 and abs(m.positions[0] - JOINTS[0].max_deg) < 0.05


def test_busy_rules():
    c, m = homed()
    m.write("MOVEJ 30 0 0"); c.run(m, 0.2); m.read_lines()
    m.write("MOVEJ 0 0 0"); m.write("JOG 1 1 150"); m.write("ZERO")
    assert m.read_lines().count("ERR BUSY") == 3


def test_zero_requires_enable():
    c, m = mock(); m.read_lines()
    m.write("ZERO"); assert "ERR DISABLED" in m.read_lines()


def test_zero_with_pose():
    c, m = mock()
    m.write("EN 1"); m.write("ZERO 10 45 -30"); c.run(m, 0.1)
    t = last_t(m)
    assert t.homed and t.angles == (10.0, 45.0, -30.0)
    m.write("ZERO 0 95 0"); m.write("ZERO 1 2")
    out = m.read_lines()
    assert "ERR SOFT_LIMIT" in out and "ERR ARGS" in out
    assert pr.zero() == "ZERO" and pr.zero((1, 2, 3)) == "ZERO 1.000 2.000 3.000"


def test_disable_and_estop_lose_reference():
    c, m = homed()
    m.write("EN 0"); c.run(m, 0.1)
    out = m.read_lines()
    tl = [pr.parse_line(ln).tlm for ln in out if ln.startswith("T,")]
    assert "WARN HOME_LOST DISABLED" in out and not tl[-1].homed
    c, m = homed()
    m.write("MOVEJ 60 0 0"); c.run(m, 0.5); m.write("ESTOP"); c.run(m, 0.1)
    out = m.read_lines()
    assert "ALARM ESTOP CMD" in out and "WARN HOME_LOST ESTOP" in out


def test_estop_at_standstill_keeps_reference():
    c, m = homed()
    m.write("ESTOP"); c.run(m, 0.1)
    assert last_t(m).homed
    m.write("JOG 1 1 150"); assert "ERR LATCHED" in m.read_lines()
    m.write("EN 0"); assert "OK EN" in m.read_lines()             # güç kesmek alarmda da serbest
    m.write("CLEAR"); c.run(m, 0.1); assert last_t(m).state == "NEEDS_HOME"


def test_bad_args_rejected():
    c, m = homed()
    for cmd in ("MOVEJ nan 0 0", "MOVEJ 1O 0 0", "SPEED x"):
        m.write(cmd)
    assert m.read_lines().count("ERR ARGS") == 3


def test_soft_limit_and_not_homed():
    c, m = mock()
    m.write("EN 1"); m.read_lines()
    m.write("MOVEJ 10 0 0"); assert "ERR NOT_HOMED" in m.read_lines()
    m.write("ZERO"); m.write("MOVEJ 999 0 0"); assert "ERR SOFT_LIMIT" in m.read_lines()


def test_heartbeat_timeout_latch_and_bye():
    c, m = homed()
    c.run(m, 0.3)
    m.drop_heartbeat = True; c.run(m, 1.0)
    assert "ALARM FAULT_COMM_TIMEOUT" in m.read_lines()
    m.write("MOVEJ 1 1 1"); assert "ERR LATCHED" in m.read_lines()
    m.drop_heartbeat = False; m.write("CLEAR"); m.write("MOVEJ 1 1 1")
    assert "OK MOVEJ" in m.read_lines()
    c, m = homed()
    c.run(m, 0.3); m.write("BYE"); c.run(m, 2.0, hb=False)
    assert "ALARM FAULT_COMM_TIMEOUT" not in m.read_lines()


def test_cable_pull_and_reboot():
    c, m = mock(); m.pull_cable()
    try:
        m.read_lines(); assert False
    except TransportError:
        pass
    c, m = homed(); m.reboot()
    assert any(ln.startswith("BOOT") for ln in m.read_lines())


# ---------------------------------------------------------------- SafetyValidator
READY = dict(connected=True, fsm="READY", enabled=True, homed=True, tlm_stale=False, has_tlm=True)


def test_safety_validator_basics():
    v = SafetyValidator()
    ok = RobotSnapshot(**READY)
    assert v.check_jog(ok, 0, 1).ok
    assert not v.check_jog(RobotSnapshot(), 0, 1).ok
    assert not v.check_jog(RobotSnapshot(**{**READY, "fsm": "ESTOP"}), 0, 1).ok
    assert not v.check_jog(RobotSnapshot(**{**READY, "alarms": (Alarm("LINK_LOST", "x", 0),)}), 0, 1).ok
    lim = RobotSnapshot(**{**READY, "angles": (170.0, 0, 0)})
    assert not v.check_jog(lim, 0, 1).ok and v.check_jog(lim, 0, -1).ok
    assert not v.check_move(ok, (999, 0, 0)).ok and v.check_move(ok, (10, 10, 10)).ok
    assert not v.check_move(ok, (10, 10)).ok and not v.check_move(ok, (float("nan"), 0, 0)).ok
    assert not v.check_move(RobotSnapshot(**{**READY, "homed": False}), (1, 1, 1)).ok


def test_safety_blocks_stale_telemetry_and_motion():
    v = SafetyValidator()
    stale = RobotSnapshot(**{**READY, "tlm_stale": True})
    assert "telemetri" in v.check_move(stale, (1, 1, 1)).reason
    moving = RobotSnapshot(**{**READY, "fsm": "MOVING"})
    assert not v.check_move(moving, (1, 1, 1)).ok and not v.check_jog(moving, 0, 1).ok
    assert not v.check_zero(moving).ok and v.check_zero(RobotSnapshot(**READY)).ok
    assert v.check_enable(RobotSnapshot(**{**READY, "fsm": "ESTOP"}), False).ok      # güç kes
    assert not v.check_enable(RobotSnapshot(**{**READY, "fsm": "ESTOP"}), True).ok


def test_floor_collision_path_and_jog():
    m = KinematicModel()
    v = SafetyValidator(m)
    s = RobotSnapshot(**READY)
    assert m.min_height([0, 90, 90]) < 0                          # eski sürüm bunu kabul ediyordu
    r = v.check_move(s, (0, 90, 90))
    assert not r.ok and "zemin" in r.reason.lower()
    assert v.check_move(s, (0, 60, 30)).ok
    near = RobotSnapshot(**{**READY, "angles": (0.0, 90.0, 62.0)})
    assert m.hits_floor([0, 90, 70])
    assert not v.check_jog(near, 2, +1).ok                         # zemine doğru: engel
    assert v.check_jog(near, 2, -1).ok                             # uzaklaşma: serbest
    low = RobotSnapshot(**{**READY, "angles": (0.0, 90.0, 85.0)})
    assert v.check_move(low, (0, 45, 45)).ok                       # zemine yakın pozdan kurtulma
