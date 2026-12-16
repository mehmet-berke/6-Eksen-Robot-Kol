"""S-curve profil, köşe geçişi (blend), erişim/tekillik denetimi ve çalışma hacmi kesiti."""
import time

import numpy as np

from robot_hmi.config import ACC_RISE_S, BLEND_MAX_FRAC
from robot_hmi.kinematics import JointMap, KinematicModel
from robot_hmi.program import Program, Step
from robot_hmi.trajectory import AMAX, HI, LO, VMAX, plan_cartesian, plan_joint, plan_linear
from robot_hmi.workspace import check_program, program_duration, reachable, section

START = (0.0, 20.0, 60.0)


def deriv(pts, dt_ms):
    dt = dt_ms / 1000.0
    v = np.diff(pts, axis=0) / dt
    a = np.diff(v, axis=0) / dt
    j = np.diff(a, axis=0) / dt
    return v, a, j


# ---------------------------------------------------------------- S-curve
def test_scurve_limits_jerk_and_keeps_limits():
    m = KinematicModel()
    p0 = m.tcp(START)
    pl = plan_linear(m, START, p0 + np.array([0.0, 120.0, -40.0]), 100)
    assert pl.ok, pl.reason
    v, a, j = deriv(pl.points, pl.dt_ms)
    assert np.all(np.abs(v) <= VMAX * 1.02) and np.all(np.abs(a) <= AMAX * 1.1)
    # jerk, ivmenin ACC_RISE_S içinde yükselmesine karşılık gelen sınırın altında (yamuk profilde
    # ivme tek örnekte sıçrar: jerk ~ AMAX / dt, yani kat kat büyük olurdu)
    assert np.all(np.abs(j).max(axis=0) <= AMAX / ACC_RISE_S * 1.5), np.abs(j).max(axis=0)
    assert np.abs(j).max() < (AMAX / (pl.dt_ms / 1000.0)).max() * 0.6
    # başlangıç ve bitiş duruyor, ilk nokta tam mevcut poz
    assert np.allclose(pl.points[0], START, atol=1e-9)
    assert np.abs(v[0]).max() < 2.0 and np.abs(v[-1]).max() < 2.0


def test_scurve_keeps_straight_line_and_endpoint():
    m = KinematicModel(lateral=40.0)
    p0 = m.tcp(START)
    p1 = p0 + np.array([30.0, -60.0, 20.0])
    pl = plan_linear(m, START, p1, 60)
    assert pl.ok, pl.reason
    P = np.array([m.tcp(q) for q in pl.points])
    u = (p1 - p0) / np.linalg.norm(p1 - p0)
    d = P - p0
    assert np.linalg.norm(d - np.outer(d @ u, u), axis=1).max() < 1.0      # yol hâlâ düz çizgi
    assert np.linalg.norm(P[-1] - p1) < 0.5                               # hedefe tam varıyor


def test_smooth_movej_profile_is_jerk_limited():
    m = KinematicModel()
    pj = plan_joint(m, START, [[40.0, 35.0, 70.0]], 100)
    assert pj.ok and pj.kind == "J"
    v, a, j = deriv(pj.points, pj.dt_ms)
    assert np.all(np.abs(v) <= VMAX * 1.02) and np.all(np.abs(a) <= AMAX * 1.1)
    assert np.abs(j).max() < (AMAX / (pj.dt_ms / 1000.0)).max() * 0.6
    assert np.allclose(pj.points[-1], [40.0, 35.0, 70.0], atol=0.5)


# ---------------------------------------------------------------- blend
def _corner_speed(m, plan, corner_xyz):
    P = np.array([m.tcp(q) for q in plan.points])
    v = np.linalg.norm(np.diff(P, axis=0), axis=1) / (plan.dt_ms / 1000.0)
    i = int(np.argmin(np.linalg.norm(P - corner_xyz, axis=1)))
    return float(v[max(0, i - 2):i + 2].min()), float(np.linalg.norm(P[i] - corner_xyz))


def test_blend_does_not_stop_at_corner_and_is_faster():
    m = KinematicModel(l3=190)                         # köşe START etrafında sabit sayılarla seçildi
    p0 = m.tcp(START)
    c = p0 + np.array([0.0, 90.0, 0.0])
    t2 = c + np.array([0.0, 0.0, -90.0])
    sharp = plan_cartesian(m, START, [c, t2], 100, [0.0, 0.0])
    soft = plan_cartesian(m, START, [c, t2], 100, [25.0, 0.0])
    assert sharp.ok and soft.ok, (sharp.reason, soft.reason)
    v_sharp, dev_sharp = _corner_speed(m, sharp, c)
    v_soft, dev_soft = _corner_speed(m, soft, c)
    assert v_sharp < 5.0 and v_soft > 2 * v_sharp                 # keskin köşede duruyor, blendli köşede dönüyor
    assert dev_sharp < 1.0 and dev_soft <= 25.0            # sapma blend yarıçapını aşmıyor
    assert soft.duration < sharp.duration * 0.9
    assert np.allclose(soft.points[-1], sharp.points[-1], atol=0.5)        # son nokta aynı


def test_blend_is_clamped_to_segment_and_respects_limits():
    m = KinematicModel()
    p0 = m.tcp(START)
    c = p0 + np.array([0.0, 60.0, 0.0])
    t2 = c + np.array([0.0, 0.0, -60.0])
    pl = plan_cartesian(m, START, [c, t2], 100, [10_000.0, 0.0])           # saçma blend
    assert pl.ok, pl.reason
    _, dev = _corner_speed(m, pl, c)
    assert dev <= 60.0 * BLEND_MAX_FRAC + 1.0
    assert np.all(pl.points >= LO - 1e-6) and np.all(pl.points <= HI + 1e-6)


def test_joint_blend_rounds_corner():
    m = KinematicModel()
    a, b = [40.0, 20.0, 60.0], [40.0, 50.0, 60.0]
    sharp = plan_joint(m, START, [a, b], 100, [0.0, 0.0])
    soft = plan_joint(m, START, [a, b], 100, [12.0, 0.0])
    assert sharp.ok and soft.ok
    assert soft.duration < sharp.duration
    d = np.abs(soft.points - np.array(a)).max(axis=1).min()                # köşeden kesiliyor
    assert 1.0 < d <= 12.0 + 1e-6


# ---------------------------------------------------------------- çalışma hacmi
def test_section_matches_ik_reachability():
    m = KinematicModel(lateral=30.0, a1=8.0, maps=(JointMap(-1, 4), JointMap(1, 0), JointMap(-1, -3)))
    sec = section(m, step=10.0)
    assert sec.reach.any() and sec.safe.sum() <= sec.reach.sum()
    rng = np.random.default_rng(7)
    checked = 0
    for _ in range(600):
        i = rng.integers(len(sec.r))
        k = rng.integers(len(sec.z))
        r, z = float(sec.r[i]), float(sec.z[k])
        # kesit noktası kol düzleminde: dünya koordinatına yanal ofsetle taşı (q1 = 0)
        xyz = [r, m.lateral, z]
        ok, _ = reachable(m, xyz, m.home)
        if sec.reach[i, k] != ok:                     # ızgara kenarında yarım hücre farkı olabilir
            continue
        checked += 1
    assert checked > 450
    assert sec.area > 0 and len(sec.runs()) > 10 and len(sec.runs(safe_only=True)) > 10


def test_section_respects_floor_and_reach():
    m = KinematicModel(clearance=60.0)
    sec = section(m, step=8.0)
    R, Z = np.meshgrid(sec.r, sec.z, indexing="ij")
    assert not sec.reach[Z < m.floor_z + m.clearance - sec.step].any()         # zemin payı altı yok
    d = np.hypot(R - m.a1, Z - m.h1)
    assert not sec.reach[d > m.l2 + m.l3 + sec.step].any()                     # erişim dışı yok
    assert not sec.reach[d < abs(m.l2 - m.l3) - sec.step].any()                # iç delik
    assert sec.reach.sum() < section(KinematicModel(clearance=0.0), step=8.0).reach.sum()


def test_section_is_fast_enough_for_ui():
    m = KinematicModel()
    t0 = time.perf_counter()
    section(m)
    assert time.perf_counter() - t0 < 0.5


def test_reachable_reports_reason():
    m = KinematicModel()
    ok, why = reachable(m, [2000.0, 0.0, 300.0], m.home)
    assert not ok and "Erişim dışı" in why
    ok, why = reachable(m, [300.0, 0.0, 200.0], m.home)
    assert ok and why == ""


# ---------------------------------------------------------------- program denetimi
def _p(*steps):
    return Program("t", list(steps))


def test_check_program_clean():
    m = KinematicModel()
    p = _p(Step("MOVE_J", "P1", [10.0, 20.0, 60.0]), Step("WAIT", "w", seconds=0.5),
           Step("MOVE_L", "P2", [10.0, 25.0, 55.0], blend=8.0), Step("MOVE_L", "P3", [10.0, 30.0, 50.0]))
    assert check_program(m, p.steps, START) == []
    assert program_duration(m, p.steps, START, 100) > 0.5


def test_check_program_finds_unreachable_line_and_singularity():
    m = KinematicModel()
    far = _p(Step("MOVE_L", "P1", [0.0, 89.0, 1.0]))        # kol neredeyse düz: tekillik/erişim sınırı
    issues = check_program(m, far.steps, START)
    assert issues and issues[0].level == "error"
    sing = _p(Step("MOVE_J", "P1", [0.0, 10.0, 1.0]))
    issues = check_program(m, sing.steps, START)
    assert any(it.level == "warn" and "tekillik" in it.text.lower() for it in issues)


def test_check_program_finds_bad_blend_and_invalid_step():
    m = KinematicModel()
    bad = Step("MOVE_J", "P1", [0.0, 20.0, 60.0])
    bad.angles = [0.0, 200.0, 60.0]                         # limit dışı (doğrulama yakalamalı)
    issues = check_program(m, [bad], START)
    assert issues and issues[0].level == "error" and "limit" in issues[0].text
    floor = _p(Step("MOVE_J", "P1", [0.0, 89.0, 89.0]))     # uç zemine iner
    assert any(it.level == "error" for it in check_program(KinematicModel(clearance=120.0), floor.steps, START))


# ---------------------------------------------------------------- MOCK ile uçtan uca blendli program
def test_blended_program_runs_as_single_trajectory_on_mock(waiter):
    from robot_hmi.controller import RobotController
    from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
    from robot_hmi.transport import MockRobotTransport
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev, model=KinematicModel())
    c.set_speed(100)
    c.connect(MockRobotTransport())
    assert waiter(lambda: st.snapshot().has_tlm)
    c.set_enable(True)
    assert waiter(lambda: st.snapshot().enabled)
    c.zero(START)
    assert waiter(lambda: st.snapshot().homed)
    p = _p(Step("MOVE_L", "P1", [6.0, 24.0, 58.0], blend=10.0),
           Step("MOVE_L", "P2", [12.0, 28.0, 54.0], blend=10.0),
           Step("MOVE_L", "P3", [18.0, 24.0, 58.0]))
    assert c.runner.start(p) is None
    assert waiter(lambda: not c.runner.active, timeout=40), " | ".join(e.text for e in ev.history())
    assert c.runner.cycles == 1
    assert max(abs(a - b) for a, b in zip(st.snapshot().angles, p.steps[-1].angles)) < 0.5
    loads = [e for e in log.since(0)[1] if "Yörünge" in e or "MoveL" in e]
    assert len(loads) == 1, loads                 # üç adım tek yörünge olarak yüklendi
    c.shutdown()
