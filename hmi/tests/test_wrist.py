"""Bilek modülü v3.1 (J5 eğilme, J6 dönme; fw0.16 / HMI 1.13.0): kinematik, 3B ikiz, firmware, MOCK, controller.

Geometri (robot-kol/bilek-modulu/v3.1, J4 servo çerçevesi): J5 ekseni J4 servo üstünden 41 mm yukarıda J4
eksenini keser; J6 ekseni J5 ekseni boyunca 66.25 mm kaçık ve J5'i keser; flanş 80.75; gripper 77 mm.
J4 ile J6 kesişmez: bilek küresel değil (bkz. kinematics modül başı). Bkz. CLAUDE.md "Bilek modülü".
"""
import math
import os
import re
import time

import numpy as np
import pytest

from robot_hmi import config, protocol as pr
from robot_hmi.calibration import l3_from_folded, l3_from_upright, lateral_from_upright
from robot_hmi.controller import RobotController
from robot_hmi.kinematics import WRIST_LIMITS, KinematicModel, WristGeometry
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.trajectory import plan_linear
from robot_hmi.transport import MockRobotTransport
from robot_hmi.workspace import section

from .fwsim import FW, FirmwareSimTransport, build
from .test_endtoend import _replies
from .test_j4 import _runner

J56 = ("-DGRIPPER_TYPE=1", "-DJ4_SERVO=1", "-DJ56_SERVO=1")
LO = np.array([j.min_deg for j in config.JOINTS] + [lo for lo, _ in WRIST_LIMITS])
HI = np.array([j.max_deg for j in config.JOINTS] + [hi for _, hi in WRIST_LIMITS])


def rand_q(rng, margin=5.0):
    return rng.uniform(LO + margin, HI - margin)


# ------------------------------------------------------------------ kinematik
def test_design_numbers_and_zero_pose():
    m = KinematicModel()
    g = m.wrist
    assert (g.h5, g.j6_offset, g.flange, g.tool) == (41.0, 66.25, 80.75, 77.0)
    assert m.l3 == pytest.approx(251.1) and g.enabled
    f = m.fk6([0] * 6)
    L = g.flange - g.h5 + g.tool
    assert np.allclose(f.tcp, [66.25, m.lateral, m.h1 + m.l2 + m.l3 + g.h5 + L])     # J6 kaçıklığı ileri (+X)
    assert np.allclose(m.fk([0, 0, 0]).tcp, f.tcp)
    assert np.allclose(f.R[:, 2], [0, 0, 1]) and np.allclose(f.R[:, 0], [0, -1, 0])  # J6 = 0: çeneler kola dik


def test_axes_intersect_but_wrist_is_not_spherical():
    """J4–J5 ve J5–J6 kesişir, J4 ile J6 66.25 mm kaçık: Pieper ayrıştırması yok, TCP q6'dan bağımsız."""
    m = KinematicModel()
    rng = np.random.default_rng(3)
    for _ in range(50):
        q = rand_q(rng)
        f = m.fk6(q)
        d3 = (f.j4 - f.elbow) / np.linalg.norm(f.j4 - f.elbow)
        assert np.linalg.norm(np.cross(f.j5 - f.j4, d3)) < 1e-9                      # J5 noktası J4 ekseninde
        y5 = (f.j6 - f.j5) / np.linalg.norm(f.j6 - f.j5)
        assert abs(y5 @ d3) < 1e-9 and abs(y5 @ f.R[:, 2]) < 1e-9                   # J5 ekseni ikisine de dik
        assert np.linalg.norm(f.j6 - f.j5) == pytest.approx(66.25)
        assert np.linalg.norm(np.cross(f.flange - f.j6, f.R[:, 2])) < 1e-9          # J6 ekseni J5'i keser
        q2 = list(q)
        q2[5] = -q[5]
        assert np.allclose(m.fk6(q2).tcp, f.tcp)                                    # J6 yalnız döndürür


def test_fixed_wrist_3r_matches_6_axis_fk_and_jacobian():
    m = KinematicModel()
    rng = np.random.default_rng(11)
    for _ in range(100):
        q = rand_q(rng)
        m.wrist_deg = tuple(q[3:])
        assert np.allclose(m.fk(q[:3]).tcp, m.fk6(q).tcp, atol=1e-9)
        E, T, _ = m.fk_many(np.array([q[:3]]))
        assert np.allclose(T[0], m.fk6(q).tcp, atol=1e-9)
        J = m.jacobian(q[:3])
        eps = 1e-5
        num = np.stack([(m.tcp(q[:3] + eps * np.eye(3)[k]) - m.tcp(q[:3] - eps * np.eye(3)[k])) / (2 * eps)
                        for k in range(3)], axis=1)
        assert np.allclose(J, num, atol=1e-4)


def test_ik_with_any_fixed_wrist_roundtrips():
    m = KinematicModel(clearance=-1e9)
    rng = np.random.default_rng(5)
    n = 0
    for _ in range(300):
        q = rand_q(rng, 8)
        m.wrist_deg = tuple(q[3:])
        t = m.tcp(q[:3])
        r = m.ik_solve(t, q[:3])
        if r.solution is None:
            continue
        assert np.linalg.norm(m.tcp(r.solution) - t) < 1e-6
        P = m.ik_branch(np.array([t]), m.branch(q[:3]), float(m.to_model(q[:3])[0]))
        assert np.allclose(np.degrees(P[0]), q[:3], atol=1e-6)                       # dal korunur
        n += 1
    assert n > 250


def test_ik_pose_recovers_position_and_orientation():
    m = KinematicModel()
    rng = np.random.default_rng(2)
    n = 0
    for _ in range(150):
        q = rand_q(rng, 8)
        f = m.fk6(q)
        if min(f.elbow[2], f.j5[2], f.flange[2], f.tcp[2]) < 60:
            continue
        r = m.ik_pose(f.tcp, f.R[:, 2], [0.0] * 6, x_axis=f.R[:, 0])
        assert r.solution is not None, (q, r.reason)
        g = m.fk6(r.solution)
        assert np.linalg.norm(g.tcp - f.tcp) < 1e-3 and np.allclose(g.R, f.R, atol=1e-5)
        assert all(lo - 1e-6 <= v <= hi + 1e-6 for v, lo, hi in zip(r.solution, LO, HI))
        near = m.ik_pose(f.tcp, f.R[:, 2], q, x_axis=f.R[:, 0]).solution          # başlangıca en yakın çözüm
        g = m.fk6(near)
        assert np.linalg.norm(g.tcp - f.tcp) < 1e-3 and np.allclose(g.R, f.R, atol=1e-5)
        assert np.abs(np.asarray(near) - q).max() < 1e-3       # kendisi
        n += 1
    assert n > 60
    assert m.ik_pose([2000, 0, 0], [0, 0, -1], [0] * 6).solution is None
    assert "kapalı" in KinematicModel(wrist=WristGeometry(enabled=False)).ik_pose([300, 0, 300], [0, 0, -1],
                                                                                [0] * 6).reason


def test_ik_pose_grasp_from_above():
    """Bitirme fikri 3 için örnek: masadaki bir nesneyi tepeden (takım ekseni aşağı) almak."""
    m = KinematicModel()
    r = m.ik_pose([350, 0, 120], [0, 0, -1], [0, 40, 60, 0, 0, 0], x_axis=[0, 1, 0])
    assert r.solution is not None, r.reason
    f = m.fk6(r.solution)
    assert np.allclose(f.tcp, [350, 0, 120], atol=1e-3) and f.R[2, 2] == pytest.approx(-1)


def test_singularity_and_straight_arm_follow_the_wrist():
    """Bilekle J3 -> TCP doğrusu ön kola göre ~9° bükük: kol 'düz' (tekil) q3 = -phi'de olur, 0'da değil."""
    m = KinematicModel()
    phi = math.degrees(m.phi_eff)
    assert 8 < phi < 11
    assert m.singularity([30, 40, 0]) == ""
    assert "Kol düz" in m.singularity([30, 40, -phi])
    m.wrist_deg = (90.0, 0.0, 0.0)                     # J4 90°: kaçıklık yana döner, ön kol doğrultusu düz
    assert abs(m.phi_eff) < 1e-9 and m.lateral_eff == pytest.approx(m.lateral + 66.25)


def test_bare_model_is_old_3r():
    m = KinematicModel(wrist=WristGeometry(enabled=False))
    assert np.allclose(m.tool_vector(), [0, 0, 251.1 + 5.4 + 77.0])
    m.wrist_deg = (45.0, 60.0, 30.0)
    assert np.allclose(m.tool_vector(), [0, 0, 333.5])                              # J5/J6 yok sayılır


def test_linear_plan_with_tilted_wrist_stays_on_line():
    m = KinematicModel()
    m.wrist_deg = (20.0, -40.0, 0.0)
    q0 = (10.0, 30.0, 60.0)
    p0 = m.tcp(q0)
    goal = p0 + np.array([40.0, -30.0, 25.0])
    plan = plan_linear(m, q0, goal, 50)
    assert plan.ok, plan.reason
    T = m.fk_many(plan.points)[1]
    d = (goal - p0) / np.linalg.norm(goal - p0)
    off = (T - p0) - np.outer((T - p0) @ d, d)
    assert np.abs(off).max() < 0.5 and np.linalg.norm(T[-1] - goal) < 0.5


def test_workspace_section_uses_wrist():
    m = KinematicModel()
    m.wrist_deg = (0.0, 45.0, 0.0)
    sec = section(m, step=16.0)
    assert sec.reach.any()
    rng = np.random.default_rng(1)
    hits = 0
    for _ in range(200):
        q = rand_q(rng)[:3]
        q[0] = 0.0
        f = m.fk(q)
        if min(f.elbow[2], f.tcp[2]) < m.floor_z + m.clearance + 20:
            continue
        r = float(f.tcp @ f.u)
        i, k = np.argmin(np.abs(sec.r - r)), np.argmin(np.abs(sec.z - f.tcp[2]))
        hits += bool(sec.reach[max(0, i - 1):i + 2, max(0, k - 1):k + 2].any())
    assert hits > 100
    assert m.max_reach() == pytest.approx(m.l2 + m.l3_eff)


def test_calibration_lengths_account_for_wrist():
    m = KinematicModel(l3=240.0, lateral=35.0, a1=5.0)
    m.wrist_deg = (0.0, 0.0, 0.0)
    up = m.tcp([0, 0, 0])
    assert l3_from_upright(up[2], m) == pytest.approx(240.0)
    assert lateral_from_upright(up[1], m) == pytest.approx(35.0)
    folded = m.tcp([0, 0, 90])
    assert l3_from_folded(math.hypot(folded[0], folded[1]), m) == pytest.approx(240.0)


def test_config_roundtrip_and_validation():
    m = KinematicModel(wrist=WristGeometry(flange=85.75))                         # v4 (rulmanlı)
    d = m.to_dict()
    assert d["wrist"]["flange"] == 85.75 and "wrist_deg" not in d
    assert KinematicModel.from_dict(d).wrist == m.wrist
    for bad in ({"h5": -1}, {"flange": 20.0}, {"tool": float("nan")}, "x"):
        with pytest.raises(ValueError):
            KinematicModel.from_dict(dict(d, wrist=bad if isinstance(bad, str) else dict(d["wrist"], **bad)))
    assert config.WRIST_FLANGE_V4_MM == 85.75


# ------------------------------------------------------------------ 3B ikiz
def test_wrist_meshes_follow_kinematics():
    from robot_hmi.ui.scene3d import RobotMeshes
    from robot_hmi.ui.viewer3d import robot_meshes
    k, mesh = KinematicModel(), robot_meshes()
    assert mesh is not None and mesh.has_wrist
    for link in RobotMeshes.WRIST_LINKS:
        V, F, M = mesh.parts[link]
        assert len(F) > 100 and np.isfinite(V).all()
    o, x, y, z = mesh.wrist
    assert tuple(mesh.wrist_dims) == (41.0, 66.25, 80.75)
    rng = np.random.default_rng(4)
    for _ in range(30):
        q = rand_q(rng)
        poses = mesh.poses(*k.to_model(q[:3]), *np.radians(q[3:]))
        R6, t6 = poses["link6"]
        flange = R6 @ (o + 66.25 * y + 80.75 * z) + t6
        f = k.fk6(q)
        assert np.linalg.norm(flange - f.flange) < 4.0                              # montaj ölçüsü ±0.7°
        assert abs((R6 @ z) @ f.R[:, 2]) > 0.999
        R4, t4 = poses["link4"]
        assert np.linalg.norm((R4 @ o + t4) - f.j4) < 4.0


def test_viewer_draws_wrist_and_hides_it_when_disabled():
    from PySide6.QtWidgets import QApplication
    from robot_hmi.ui.viewer3d import Viewer3D
    app = QApplication.instance() or QApplication([])  # noqa: F841
    v = Viewer3D(KinematicModel(), show_buttons=False)
    v.resize(400, 400)
    v.set_tool(10.0, 50.0, -30.0, 45.0)
    _, poses, flange, tool = v._mesh_pose(np.zeros(3))
    assert "link6" in poses and np.allclose(flange, v.model.fk6([0, 0, 0, 10, -30, 45]).flange, atol=4)
    assert np.allclose(v._vm().fk([0, 0, 0]).tcp, v.model.fk6([0, 0, 0, 10, -30, 45]).tcp)   # TCP ekseni ucta
    assert v.model.wrist_deg == (0.0, 0.0, 0.0)                                   # paylaşılan model değişmez
    v.set_model(KinematicModel(wrist=WristGeometry(enabled=False)))
    _, poses, _, _ = v._mesh_pose(np.zeros(3))
    assert "link4" not in poses and "wrist0" not in poses
    v.meshes = None                                       # sade silindir yolu da bileği çizer
    v.set_model(KinematicModel())
    s, _ = v._build(np.zeros(3), ((0.5, 0.5, 0.5), (0.6, 0.6, 0.6), (0.7, 0.7, 0.7), (0.3, 0.3, 0.3)))
    assert s.arrays()[0].size


# ------------------------------------------------------------------ firmware (masaüstü simülasyon)
@pytest.fixture(scope="module")
def exe56(tmp_path_factory):
    return build(tmp_path_factory.mktemp("fw_j56"), *J56)


def _tlm(r):
    return [ln.partition(" ")[2] for ln in r.lines[:-1] if ln.partition(" ")[2].startswith("T,")]


def test_hmi_wrist_constants_match_firmware_config():
    src = open(os.path.join(FW, "src", "config.h"), encoding="utf-8").read()

    def define(name):
        return float(re.search(r"#define " + name + r" (-?[\d.]+)", src).group(1))

    assert define("J5_PIN") == 17 and define("J6_PIN") == 4
    assert (define("J5_MIN_DEG"), define("J5_MAX_DEG")) == (config.J5_MIN_DEG, config.J5_MAX_DEG)
    assert (define("J6_MIN_DEG"), define("J6_MAX_DEG")) == (config.J6_MIN_DEG, config.J6_MAX_DEG)
    assert re.search(r"#ifndef J56_SERVO\s*\n#define J56_SERVO 0", src), "varsayılan firmware J5/J6'sız"
    ini = open(os.path.join(FW, "platformio.ini"), encoding="utf-8").read()
    m = re.search(r"^\[env:esp32dev-6eksen\]\s*\nbuild_flags = (.+)$", ini, re.M)
    assert m and all(f[2:] in m.group(1) for f in J56)
    g = re.search(r"^\[env:esp32dev-gripper\]\s*\nbuild_flags = (.+)$", ini, re.M)
    assert "J56_SERVO" not in g.group(1)                                             # eski profil değişmedi


def test_firmware_j5_j6_pwm_telemetry_and_cal(exe56):
    run = _runner(exe56)
    r = run("0 TLM 100\n5 !LEDC 2\n6 !LEDC 3\n10 J5 45\n20 J6 -30 90\n30 !LEDC 2\n40 J5CAL 1500 -45 45\n"
            "50 J5OFF\n60 J5CAL 1550 -45 45\n70 J5 50\n80 J6 0\n90 JOG 5 1\n100 JOG 6 -1 100\n1000 \n")
    assert r.has("BOOT robot-kol fw0.17 gripper-servo j4-servo j56-servo NEEDS_HOME")
    leds = [tuple(int(x) for x in m.split()[2:4]) for m in r.msgs() if m.startswith("SIM LEDC")]
    assert leds[:2] == [(-1, 0), (-1, 0)]                                            # açılışta serbest
    assert leds[2] == (17, int((1500 + 45 * 2000 / 180) * 65536 * 50 / 1e6 + 0.5))
    errs = [m for m in r.msgs() if m.startswith("ERR")]
    assert errs == ["ERR J5_ACTIVE", "ERR SOFT_LIMIT", "ERR J5_RELEASED"]
    assert r.has("OK J5CAL") and r.has("OK J5OFF") and r.has("OK J6")
    t = _tlm(r)
    assert all(len(x.split(",")) == 17 for x in t)
    last = pr.parse_line(t[-1]).tlm
    assert last.j5 is None and last.j5_state == "R" and last.j6_state == "H" and last.j6 < -5   # jog TTL'de durdu


def test_firmware_without_j56_rejects_j5(exe56, tmp_path_factory):
    plain = build(tmp_path_factory.mktemp("fw_j56_plain"))
    r = _runner(plain)("0 TLM 100\n10 J5 10\n20 J6OFF\n30 JOG 6 1\n250 \n")
    assert [m for m in r.msgs() if m.startswith("ERR")] == ["ERR NO_J5", "ERR NO_J6", "ERR JOINT"]
    assert all(len(x.split(",")) == 9 for x in _tlm(r))


def test_estop_and_stop_hold_wrist(exe56):
    r = _runner(exe56)("0 TLM 50\n10 J5 0\n20 J5 80 20\n500 STOP\n900 ESTOP\n950 J6 10\n1000 J5OFF\n1200 \n")
    t = [pr.parse_line(x).tlm for x in _tlm(r)]
    held = [x.j5 for x in t if 520 <= x.t_ms <= 880]
    assert held and max(held) - min(held) < 1e-6 and 5 < held[0] < 15
    assert r.has("ERR LATCHED") and r.has("OK J5OFF")                                # kilitliyken bırakılır


WRIST_SCRIPT = [
    "J5 30", "J5 91", "J6", "J6 10 0.5", "JOG 5 1", "J5CAL 1550 -45 45", "J5OFF", "JOG 5 1", "J5CAL 1550 -45 45",
    "J6CAL 1100 -45 45", "J6CAL 1500 0 5", "J6 50", "J6 -45 20", "JOG 6 0", "JOG 6 -1", "STOP", "ESTOP", "J5 0",
    "JOG 6 1", "J6OFF", "J6CAL 1500 -90 90", "CLEAR", "J5 0", "J4 0", "GRIP 50", "EN 0", "STAT",
]


def test_mock_with_j56_matches_firmware(exe56):
    real = _replies(FirmwareSimTransport(exe56), WRIST_SCRIPT)
    mock = _replies(MockRobotTransport(gripper=True, j56=True), WRIST_SCRIPT)
    assert mock == real, "\n".join(f"{i:2d} mock={m!r} fw={r!r}"
                                  for i, (m, r) in enumerate(zip(mock + [""] * len(real),
                                                                 real + [""] * len(mock))) if m != r)


def test_mock_without_j56_matches_gripper_firmware():
    m = MockRobotTransport(gripper=True, j4=True)
    m.open()
    for c in ("J5 10", "J6OFF", "J5CAL 1500 -90 90", "JOG 5 1"):
        m.write(c)
    assert [ln for ln in m.read_lines() if ln.startswith("ERR")] == ["ERR NO_J5", "ERR NO_J6", "ERR NO_J5",
                                                                    "ERR JOINT"]


def test_protocol_telemetry_with_wrist_fields():
    t = pr.parse_line("T,1,READY,1,2,3,1,1,100,50,H,10.0,H,-20.5,M,0.0,R").tlm
    assert (t.j4, t.j5, t.j5_state, t.j6, t.j6_state) == (10.0, -20.5, "M", None, "R")
    assert pr.parse_line("T,1,READY,1,2,3,1,1,100,50,H,10.0,H,-20.5,X,0.0,R").kind == "RAW"
    assert pr.parse_line("T,1,READY,1,2,3,1,1,100,50,H,10.0,H").tlm.j5_state is None
    assert pr.wrist(5, 12.34) == "J5 12.3" and pr.wrist(6, -1, 90) == "J6 -1.0 90"
    assert pr.wrist_cal(6, 1500, -45, 45) == "J6CAL 1500 -45 45" and pr.wrist_off(5) == "J5OFF"
    with pytest.raises(ValueError):
        pr.wrist(7, 0)


# ------------------------------------------------------------------ controller (MOCK)
@pytest.fixture
def rig(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev, model=KinematicModel())
    c.set_speed(100)
    m = MockRobotTransport(gripper=True, j56=True)
    assert c.connect(m).ok
    assert waiter(lambda: st.snapshot().has_tlm and st.snapshot().has_j56)
    yield c, st, waiter
    c.shutdown()


def test_controller_moves_wrist_and_updates_model(rig):
    c, st, w = rig
    assert not c.wrist_jog(5, 1).ok                                                  # serbestken jog yok
    assert c.wrist_move(5, 30).ok and c.wrist_move(6, -20).ok and c.j4_move(15).ok
    assert w(lambda: st.snapshot().j5 == 30 and st.snapshot().j6 == -20 and st.snapshot().j4 == 15)
    assert w(lambda: c.model.wrist_deg == (15.0, 30.0, -20.0))
    assert not c.wrist_move(5, 95).ok
    assert c.set_wrist_cal(5, 1500, -40, 40).ok and not c.wrist_move(5, 45).ok
    assert c.console("J6 5").ok and w(lambda: st.snapshot().j6 == 5)
    assert c.wrist_release(5).ok and w(lambda: st.snapshot().j5_state == "R")
    assert w(lambda: c.model.wrist_deg[1] == 0.0)                                    # serbest: 3B ile aynı 0°


def test_controller_refuses_wrist_pose_into_floor(rig):
    c, st, w = rig
    assert c.set_enable(True).ok and w(lambda: st.snapshot().enabled)
    assert c.zero().ok and w(lambda: st.snapshot().homed)
    c.model.floor_z = 690.0                                  # zemin yüksekte: dik koldan uç yana eğilemez (J5 90°: z 703)
    r = c.wrist_move(5, 90)
    assert not r.ok and "zemin" in r.reason
    c.model.floor_z = 0.0
    assert c.wrist_move(5, 90).ok
