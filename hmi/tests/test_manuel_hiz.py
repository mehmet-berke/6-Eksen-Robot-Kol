"""Manuel modda azaltılmış hız (fark analizi #6): kol ucu en çok 250 mm/s."""
import re

import numpy as np
import pytest

from robot_hmi import speedcap
from robot_hmi.config import (J4_MAX_VEL_DEG_S, LINEAR_MAX_MM_S, MANUAL_TCP_MAX_MM_S, TRAJ_DT_MS,
                              XYZ_JOG_MAX_MM_S)
from robot_hmi.controller import AUTO, MANUAL, RobotController
from robot_hmi.kinematics import KinematicModel
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.transport import MockRobotTransport

M = KinematicModel()


def test_cartesian_motions_already_below_limit():
    assert LINEAR_MAX_MM_S <= MANUAL_TCP_MAX_MM_S
    assert XYZ_JOG_MAX_MM_S * 1.4 <= MANUAL_TCP_MAX_MM_S          # düzeltme terimi dahil (0.4 × hız)


def test_jog_frac_depends_on_pose():
    upright, reach = [0, 0, 0], [0, 90, 0]
    assert speedcap.jog_frac(M, upright, 0, 100) == 1.0              # kol toplu: tam hız
    f = speedcap.jog_frac(M, reach, 0, 100)
    assert 0.5 < f < 1.0                                             # uzanmış: J1 kısılır
    tip = speedcap.joint_lever(M, reach, 0) * speedcap.VMAX[0] * f
    assert tip == pytest.approx(MANUAL_TCP_MAX_MM_S, rel=1e-6)
    assert speedcap.jog_frac(M, reach, 0, 25) == 1.0                 # açılış hızında sınır bağlamaz


def test_movej_peak_and_capped_pct():
    peak = speedcap.movej_peak(M, [0, 0, 0], [170, 90, 0], 100)
    assert peak > MANUAL_TCP_MAX_MM_S
    assert speedcap.movej_peak(M, [0, 0, 0], [170, 90, 0], 50) == pytest.approx(peak / 2, rel=1e-6)
    pct = speedcap.capped_pct(100, peak)
    assert speedcap.movej_peak(M, [0, 0, 0], [170, 90, 0], pct) <= MANUAL_TCP_MAX_MM_S
    assert speedcap.movej_peak(M, [0, 0, 0], [0, 0, 0], 100) == 0.0


def test_servo_speed_cap():
    bent = [0, 90, 0, 0, 90, 0]
    sp = speedcap.servo_speed(M, bent, 4, 100)
    assert sp is not None and sp < J4_MAX_VEL_DEG_S
    assert speedcap.wrist_lever(M, bent, 4) * sp <= MANUAL_TCP_MAX_MM_S
    assert speedcap.servo_speed(M, bent, 4, 100, requested=10.0) == 10.0      # zaten yavaş istenmiş
    assert speedcap.servo_speed(M, [0, 0, 0, 0, 0, 0], 6, 100) is None        # uç J6 ekseninde


def _ready(waiter, pose=None):
    st, ev = RobotStateStore(), EventBuffer()
    c = RobotController(st, RingBuffer(), LogBuffer(), ev)
    c.set_speed(100)
    assert c.connect(MockRobotTransport(gripper=True, j4=True)).ok
    assert waiter(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale)
    c.set_enable(True)
    assert waiter(lambda: st.snapshot().enabled)
    c.zero(pose)
    assert waiter(lambda: st.snapshot().homed and st.snapshot().fsm == "READY")
    return c, st, ev



def test_controller_jog_is_scaled_in_manual_only(waiter, monkeypatch):
    c, st, ev = _ready(waiter, [0, 90, 0])
    sent = []
    orig = c._tx.put
    monkeypatch.setattr(c._tx, "put", lambda prio, text: (sent.append(text), orig(prio, text))[1])
    try:
        assert c.jog(0, 1).ok
        jog = [t for t in sent if t.startswith("JOG 1 ")][-1]
        v = float(jog.split()[2])
        assert 0.5 < v < 1.0 and "Manuel hız sınırı" in c.speed_note
        c.jog_release()
        assert waiter(lambda: st.snapshot().fsm == "READY", 5)
        assert c.set_op_mode(AUTO).ok
        assert not c.speed_capped
    finally:
        c.shutdown()


def test_controller_movej_slowed_to_trajectory(waiter, monkeypatch):
    c, st, ev = _ready(waiter)
    sent = []
    orig = c._tx.put
    monkeypatch.setattr(c._tx, "put", lambda prio, text: (sent.append(text), orig(prio, text))[1])
    try:
        assert c.move_j([60, 0, 0]).ok                    # kol dik: J1 uca az etki eder, düz MoveJ
        assert any(t.startswith("MOVEJ") for t in sent)
        assert waiter(lambda: st.snapshot().fsm == "READY" and abs(st.snapshot().angles[0] - 60) < 0.5, 10)
        sent.clear()
        assert c.move_j([60, 80, 0]).ok                   # öne uzanırken J2 + J1 değil: yine düz olabilir
        assert waiter(lambda: st.snapshot().fsm == "READY" and abs(st.snapshot().angles[1] - 80) < 0.5, 15)
        sent.clear()
        assert c.move_j([-100, 80, 0]).ok                 # uzanmış kolda büyük J1 dönüşü: kısılır
        assert not any(t.startswith("MOVEJ") for t in sent)
        assert any(t.startswith("TRAJ") for t in sent)
        assert "MoveJ" in c.speed_note and any("Manuel hız sınırı" in e.text for e in ev.history())
        assert waiter(lambda: st.snapshot().fsm in ("MOVING", "READY") and not st.snapshot().loading, 5)
        plan_pct = int(re.search(r"%(\d+)", c.speed_note).group(1))
        assert plan_pct < 100
    finally:
        c.shutdown()


def test_slowed_plan_respects_limit():
    from robot_hmi.safety import SafetyValidator
    from robot_hmi.store import RobotSnapshot
    from dataclasses import replace
    v = SafetyValidator(M)
    s = RobotSnapshot()
    s = replace(s, connected=True, enabled=True, homed=True, fsm="READY", has_tlm=True, tlm_stale=False,
                angles=(0.0, 80.0, 0.0), speed_pct=100)
    plan = v.check_move_j_smooth(s, [-100, 80, 0])
    assert plan.ok and speedcap.plan_peak(M, plan.points, plan.dt_ms) > MANUAL_TCP_MAX_MM_S
    st, ev = RobotStateStore(), EventBuffer()
    c = RobotController(st, RingBuffer(), LogBuffer(), ev, M)
    slow = c._slow_joint_plan(s, lambda snap: v.check_move_j_smooth(snap, [-100, 80, 0]), "MoveJ")
    assert slow.ok and speedcap.plan_peak(M, slow.points, slow.dt_ms) <= MANUAL_TCP_MAX_MM_S
    c.set_op_mode(AUTO)
    fast = c._slow_joint_plan(s, lambda snap: v.check_move_j_smooth(snap, [-100, 80, 0]), "MoveJ")
    assert speedcap.plan_peak(M, fast.points, fast.dt_ms) > MANUAL_TCP_MAX_MM_S          # Otomatik: sınır yok
