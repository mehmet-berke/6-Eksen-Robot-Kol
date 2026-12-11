import time
from robot_hmi import protocol as pr
from robot_hmi.config import JOINTS
from robot_hmi.controller import RobotController, TxQueue
from robot_hmi.safety import SafetyValidator
from robot_hmi.store import RobotStateStore, RingBuffer, LogBuffer, RobotSnapshot
from robot_hmi.transport import MockRobotTransport, TransportError


class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t
    def run(self, m, secs, hb=True):
        end = self.t + secs
        while self.t < end:
            self.t += 0.01
            if hb: m.write("HB")


def mock():
    c = Clock(); m = MockRobotTransport(clock=c); m.open(); m.write("TLM 20"); return c, m


def last_t(m):
    ts = [l for l in m.read_lines() if l.startswith("T,")]
    return pr.parse_line(ts[-1]).tlm


def test_parse_and_priority():
    t = pr.parse_line("T,100,READY,1.50,-2.00,3.25,1,1").tlm
    assert t.angles == (1.5, -2.0, 3.25) and t.enabled and t.homed
    assert pr.parse_line("T,bozuk,paket").kind == "RAW"
    assert pr.priority_of("ESTOP") == pr.P0 and pr.priority_of("HB") == pr.P1
    assert pr.priority_of("JOG 1 1 150") == pr.P2 and pr.priority_of("MOVEJ 1 2 3") == pr.P3


def test_txqueue_priority_and_drop_oldest_jog():
    q = TxQueue(limit=4)
    q.put(pr.P3, "MOVEJ"); q.put(pr.P2, "JOG a"); q.put(pr.P2, "JOG b"); q.put(pr.P1, "HB")
    q.put(pr.P2, "JOG c")                       # dolu: en eski JOG düşer
    assert q.dropped == 1
    assert [q.get() for _ in range(4)] == ["HB", "JOG b", "JOG c", "MOVEJ"]
    q.put(pr.P3, "X"); q.flush(); assert q.get() is None


def test_homing_jog_move():
    c, m = mock()
    m.write("EN 1"); m.write("ZERO")
    m.write("MOVEJ 30 -20 40")
    c.run(m, 4.0)
    t = last_t(m)
    assert t.state == "READY" and abs(t.angles[0] - 30) < 0.1 and abs(t.angles[1] + 20) < 0.1


def test_jog_ttl_stops():
    c, m = mock()
    m.write("EN 1"); m.write("JOG 1 1 150")
    c.run(m, 0.5); a = last_t(m).angles[0]
    c.run(m, 0.5); b = last_t(m).angles[0]
    assert 0 < a < 6 and abs(b - a) < 1.0        # ttl bitince durur (yavaşlama payı)


def test_soft_limit_and_not_homed():
    c, m = mock()
    m.write("EN 1"); m.read_lines()
    m.write("MOVEJ 10 0 0"); assert "ERR NOT_HOMED" in m.read_lines()
    m.write("ZERO"); m.write("MOVEJ 999 0 0"); assert "ERR SOFT_LIMIT" in m.read_lines()


def test_heartbeat_timeout_and_latch():
    c, m = mock()
    m.write("EN 1"); m.write("ZERO"); c.run(m, 0.3)
    m.drop_heartbeat = True; c.run(m, 1.0)
    out = m.read_lines()
    assert "ALARM FAULT_COMM_TIMEOUT" in out
    m.write("MOVEJ 1 1 1"); assert "ERR LATCHED" in m.read_lines()
    m.drop_heartbeat = False; m.write("CLEAR"); m.write("MOVEJ 1 1 1")
    assert "OK MOVEJ" in m.read_lines()


def test_estop_latched_until_clear():
    c, m = mock()
    m.write("EN 1"); m.write("ZERO"); m.write("ESTOP"); c.run(m, 0.1)
    assert last_t(m).state == "ESTOP"
    m.write("JOG 1 1 150"); assert "ERR LATCHED" in m.read_lines()
    m.write("CLEAR"); c.run(m, 0.1); assert last_t(m).state == "READY"


def test_cable_pull_raises():
    c, m = mock(); m.pull_cable()
    try: m.read_lines(); assert False
    except TransportError: pass


def test_safety_validator():
    v = SafetyValidator()
    ok = RobotSnapshot(connected=True, fsm="READY", enabled=True, homed=True)
    assert v.check_jog(ok, 0, 1).ok
    assert not v.check_jog(RobotSnapshot(), 0, 1).ok                       # bağlı değil
    assert not v.check_jog(RobotSnapshot(connected=True, fsm="ESTOP", enabled=True), 0, 1).ok
    lim = RobotSnapshot(connected=True, fsm="READY", enabled=True, homed=True, angles=(170.0, 0, 0))
    assert not v.check_jog(lim, 0, 1).ok and v.check_jog(lim, 0, -1).ok     # limitte yalnız geri
    assert not v.check_move(ok, (999, 0, 0)).ok and v.check_move(ok, (10, 10, 10)).ok
    assert not v.check_move(RobotSnapshot(connected=True, fsm="READY", enabled=True), (1, 1, 1)).ok


def test_ring_buffer_fixed_size():
    r = RingBuffer(capacity=5)
    for i in range(12): r.append(i, (i, i, i))
    a = r.latest()
    assert len(a) == 5 and a[0, 0] == 7 and a[-1, 0] == 11


def test_controller_end_to_end_real_time():
    store, ring, log = RobotStateStore(), RingBuffer(), LogBuffer()
    ctl = RobotController(store, ring, log)
    assert ctl.connect(MockRobotTransport()).ok
    ctl.set_enable(True); ctl.zero()
    time.sleep(0.5)
    s = store.snapshot()
    assert s.connected and s.enabled and s.homed and s.tlm_hz >= 0
    ctl.estop(); time.sleep(0.3)
    s = store.snapshot()
    assert s.fsm == "ESTOP" and any(a.code == "ESTOP" for a in s.alarms)
    assert not ctl.jog(0, 1).ok                                            # latched: UI tarafı da bloklar
    ctl.clear_fault(); time.sleep(0.4)
    s = store.snapshot()
    assert s.fsm == "READY" and not s.alarms
    ctl.shutdown()
