"""Yanal ofset, Jacobian, tekillik, MoveL planı ve XYZ jog (uçtan uca MOCK ile)."""
import time

import numpy as np
import pytest

from robot_hmi import protocol as pr
from robot_hmi.config import JOINTS, LINEAR_MAX_MM_S
from robot_hmi.controller import RobotController
from robot_hmi.kinematics import JointMap, KinematicModel
from robot_hmi.program import Program, Step
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.trajectory import AMAX, HI, LO, VMAX, plan_linear, plan_xyz_jog
from robot_hmi.transport import MockRobotTransport

START = (0.0, 20.0, 60.0)


def line_dev(P, a, b):
    P = np.asarray(P, float)
    u = (b - a) / np.linalg.norm(b - a)
    d = P - a
    return np.linalg.norm(d - np.outer(d @ u, u), axis=1).max()


@pytest.mark.parametrize("lateral", [0.0, 50.0, -35.0])
def test_lateral_offset_fk_ik_and_jacobian(lateral):
    m = KinematicModel(lateral=lateral, a1=2.6, clearance=-1e9,
                       maps=(JointMap(-1, 5), JointMap(1, -4), JointMap(-1, 3)))
    rng = np.random.default_rng(3)
    for _ in range(400):
        q = rng.uniform(LO + 6, HI - 6)
        t = m.tcp(q)
        r = m.ik_solve(t, q)
        assert r.solution is not None and np.linalg.norm(m.tcp(r.solution) - t) < 1e-6
        num = np.array([(m.tcp(q + d) - m.tcp(q - d)) / 2e-4 for d in np.eye(3) * 1e-4]).T
        assert np.abs(num - m.jacobian(q)).max() < 1e-5


def test_lateral_offset_direction_and_inner_hole():
    m = KinematicModel(h1=163, l2=246, lateral=50, l3=190)
    assert np.allclose(m.tcp([0, 90, 0]), [436, 50, 163]) and np.allclose(m.tcp([90, 90, 0]), [-50, 436, 163])
    assert "yanal ofset" in m.ik_solve([10, 0, 400], [0, 0, 0]).reason


def test_singularity_messages():
    m = KinematicModel(lateral=0.0)          # yanal ofsetle TCP taban eksenine hiç gelemez
    assert "Kol düz" in m.singularity([0, 0, 0]) and "Kol düz" in m.singularity([30, 45, 2])
    assert not m.singularity(START)
    q = m.ik_solve([5, 0, 450], [0, 0, 0]).solution
    assert "taban ekseni" in m.singularity(q)


def test_plan_is_straight_and_within_limits():
    m = KinematicModel(lateral=50, l3=190)
    for pct in (10, 25, 100):
        target = m.tcp(START) + [40, 120, -80]
        p = plan_linear(m, START, target, pct)
        assert p.ok, p.reason
        tcp = np.array([m.tcp(q) for q in p.points])
        assert np.linalg.norm(tcp[-1] - target) < 0.01 and line_dev(tcp, tcp[0], target) < 0.01
        dt = p.dt_ms / 1000
        assert np.all(np.abs(np.diff(p.points, axis=0)) / dt <= VMAX * pct / 100 * 1.02)
        assert np.linalg.norm(np.diff(tcp, axis=0), axis=1).max() / dt <= LINEAR_MAX_MM_S * pct / 100 * 1.05
        assert np.all(np.abs(np.diff(p.points, 2, axis=0)) / dt ** 2 <= AMAX * 1.06)


def test_plan_refuses_bad_paths():
    m = KinematicModel()
    assert "tekillik" in plan_linear(m, (0, 0, 0), [200, 0, 400], 50).reason
    tcp = m.tcp(START)
    assert "erişim" in plan_linear(m, START, tcp + [400, 0, 0], 50).reason
    assert "zemin" in plan_linear(m, START, [300, 0, 5], 50).reason
    assert not plan_linear(m, START, tcp * [-1, 1, 1], 50).ok                 # taban ekseninin içinden geçer
    assert not plan_linear(m, START, [float("nan"), 0, 0], 50).ok


def test_xyz_jog_velocity_direction():
    m = KinematicModel(lateral=20)
    for axis in range(3):
        d = np.eye(3)[axis]
        p = plan_xyz_jog(m, START, d, m.tcp(START), 25)
        assert p.ok, p.reason
        v = m.jacobian(START) @ (np.array(p.frac) * VMAX * 0.25)
        assert v @ d > 1 and np.linalg.norm(v - (v @ d) * d) < 1e-6
    assert not plan_xyz_jog(m, (0, 0, 0), np.eye(3)[0], m.tcp((0, 0, 0)), 25).ok


# ---------------------------------------------------------------- uçtan uca
@pytest.fixture
def rig(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev, KinematicModel(lateral=50))
    c.set_speed(100)
    m = MockRobotTransport()
    c.connect(m)
    assert waiter(lambda: st.snapshot().has_tlm)
    c.set_enable(True); assert waiter(lambda: st.snapshot().enabled)
    c.zero(START); assert waiter(lambda: st.snapshot().homed and st.snapshot().fsm == "READY")
    assert waiter(lambda: st.snapshot().device_speed == 100)
    yield c, st, ev, m, waiter
    c.shutdown()


def record(c, st, until, timeout=12.0):
    out, end = [], time.monotonic() + timeout
    while time.monotonic() < end:
        s = st.snapshot()
        out.append(c.model.tcp(s.angles))
        if until(s):
            return out
        time.sleep(0.01)
    raise AssertionError("zaman aşımı")


def test_move_l_end_to_end_is_straight(rig):
    c, st, ev, m, w = rig
    a = c.model.tcp(st.snapshot().angles)
    b = a + [30, 60, -40]
    assert c.move_l(b).ok
    assert not c.move_j([0, 20, 50]).ok and not c.jog(0, 1).ok                # yüklenirken başka hareket yok
    # Nokta yükleme + başlatma yüklü CI makinesinde 3 sn'yi aşabiliyor (Windows runner).
    assert w(lambda: st.snapshot().fsm == "MOVING", timeout=10)
    P = record(c, st, lambda s: s.fsm == "READY")
    assert np.linalg.norm(P[-1] - b) < 0.2 and line_dev(P, a, b) < 0.3


def test_stop_during_move_l_stays_on_line_and_keeps_reference(rig):
    c, st, ev, m, w = rig
    a = c.model.tcp(st.snapshot().angles)
    b = a + [0, 150, 0]
    assert c.move_l(b).ok and w(lambda: st.snapshot().fsm == "MOVING", timeout=10)
    time.sleep(0.8)
    c.stop()
    P = record(c, st, lambda s: s.fsm == "READY")
    assert line_dev(P, a, b) < 0.3 and np.linalg.norm(P[-1] - b) > 20 and st.snapshot().homed


def test_stop_while_loading_cancels(rig):
    c, st, ev, m, w = rig
    a = st.snapshot().angles
    assert c.move_l(c.model.tcp(a) + [0, 150, 0]).ok
    c.stop()
    time.sleep(0.5)
    assert st.snapshot().angles == a and not st.snapshot().loading and c.move_j(a).ok


def test_xyz_jog_moves_straight_and_stops(rig):
    c, st, ev, m, w = rig
    a = c.model.tcp(st.snapshot().angles)
    P = []
    for _ in range(20):
        assert c.jog_xyz(1, +1).ok
        for _ in range(7):
            time.sleep(0.01); P.append(c.model.tcp(st.snapshot().angles))
    c.jog_release()
    P += record(c, st, lambda s: s.fsm == "READY")
    end = P[-1]
    assert end[1] - a[1] > 40 and line_dev(P, a, a + np.array([0, 100, 0])) < 2.0
    time.sleep(0.2)
    assert np.linalg.norm(c.model.tcp(st.snapshot().angles) - end) < 0.1


def test_old_firmware_is_reported_once(rig):
    c, st, ev, m, w = rig
    orig = m.write
    m.write = lambda t: orig("XX" if t.split()[0] in ("TRAJ", "JOGV") else t)
    assert c.move_l(c.model.tcp(START) + [10, 0, 0]).ok
    assert w(lambda: any("fw0.6" in e.text for e in ev.history())) and not st.snapshot().loading
    assert "fw0.6" in c.jog_xyz(0, 1).reason and c.move_j([0, 20, 55]).ok


def test_program_with_move_l(rig, tmp_path):
    c, st, ev, m, w = rig
    tgt = c.model.ik_solve(c.model.tcp(START) + [0, 50, -20], START).solution
    p = Program("L", [Step("MOVE_L", "A", tgt), Step("MOVE_J", "B", list(START))])
    f = str(tmp_path / "l.json"); p.save(f)
    assert Program.load(f).steps[0].type == "MOVE_L"
    assert c.runner.start(p) is None
    assert w(lambda: not c.runner.active, timeout=15) and c.runner.cycles == 1
    up = c.model.ik_solve(c.model.tcp(tgt), START, "down")                     # farklı dirsek duruşu: reddedilir
    if up.solution:
        c.runner.start(Program("X", [Step("MOVE_L", "A", up.solution)]))
        assert w(lambda: not c.runner.active) and any("dirsek duruşu" in e.text for e in ev.history())


def test_mock_rejects_bad_trajectories():
    t = [0.0]
    m = MockRobotTransport(clock=lambda: t[0]); m.open()
    m.write("TRAJ 3 50"); assert "ERR NOT_HOMED" in m.read_lines()
    m.write("EN 1"); m.write("ZERO"); m.write("TRAJ 3 50"); m.write("TP 1 0 0 0")
    assert "ERR TRAJ_DATA" in m.read_lines()
    m.write("TRAJ 2 50"); m.write("TP 0 0 0 0"); m.write("TP 1 20 0 0"); m.write("TRUN")
    assert "ERR TRAJ_SPEED" in m.read_lines()
    assert pr.priority_of("JOGV 1 0 0 150") == pr.P2 and JOINTS[0].max_vel == 30
