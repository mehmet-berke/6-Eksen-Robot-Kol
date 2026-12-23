"""Nesneyi otomatik alma (bitirme fikir 3): grasp.py planlayıcısı. Saf numpy, arayüzsüz."""
import math

import numpy as np
import pytest

from robot_hmi.collision import Box
from robot_hmi.config import GRIPPER_MAX_GAP_MM
from robot_hmi.grasp import (GraspSettings, PickObject, gripper_base_corners, jaw_axis, max_descent, pick_preview,
                             plan_pick, summary, tilt_deg, tool_axis)
from robot_hmi.kinematics import KinematicModel
from robot_hmi.program import Program
from robot_hmi.workspace import check_program


@pytest.fixture
def m():
    """Bileksiz kol (J4 + gripper, J4 ucu taşımaz): bu dosyanın sabit sayıları bunun için. Bilekli kol en altta."""
    from robot_hmi.kinematics import WristGeometry
    return KinematicModel(wrist=WristGeometry(enabled=False))


@pytest.fixture
def q0(m):
    return list(m.home)


def test_plan_reaches_grasp_point_and_builds_program(m, q0):
    o = PickObject(350, 0, 0, 30, 30, 50)
    p = plan_pick(m, o, q0)
    assert p.ok, p.reason
    assert np.allclose(m.tcp(p.grasp), p.grasp_xyz, atol=0.5)
    assert np.allclose(m.tcp(p.approach), p.approach_xyz, atol=0.5)
    assert np.allclose(m.tcp(p.lift), p.lift_xyz, atol=0.5)
    assert o.top - 20 - 1e-6 <= p.grasp_xyz[2] < o.top - 10                  # çeneler en çok 20 mm iner
    assert max_descent(m, p.grasp, p.j4_deg) >= o.top - p.grasp_xyz[2]        # gripper tabanı üst yüze değmez
    assert p.approach_xyz[2] == pytest.approx(o.top + 60)
    assert p.lift_xyz[2] == pytest.approx(p.grasp_xyz[2] + 80)
    assert [s.type for s in p.steps] == ["GRIPPER", "J4", "MOVE_J", "MOVE_L", "GRIPPER", "MOVE_L"]
    for s in p.steps:
        s.validate()
    assert not [i for i in check_program(m, p.steps, q0) if i.level == "error"]
    prog = Program.from_json(p.program().to_json())                         # kaydedilip açılabilir
    assert [s.type for s in prog.steps] == [s.type for s in p.steps]
    assert "Tutma noktası" in summary(p)


def test_gripper_opening_follows_object_width(m, q0):
    p = plan_pick(m, PickObject(350, 0, 0, 24, 36, 50), q0)
    assert p.ok
    assert p.grip_axis == "genişlik" and p.grip_mm == 24
    assert p.open_pct == pytest.approx(100 * (24 + 8) / GRIPPER_MAX_GAP_MM, abs=0.1)
    assert p.close_pct == pytest.approx(100 * (24 - 1) / GRIPPER_MAX_GAP_MM, abs=0.1)
    assert p.steps[0].grip == p.open_pct and p.steps[4].grip == p.close_pct
    q = plan_pick(m, PickObject(350, 0, 0, 36, 20, 50), q0)                   # dar kenar derinlikte
    assert q.grip_axis == "derinlik" and q.grip_mm == 20


def test_too_wide_object_is_refused(m, q0):
    p = plan_pick(m, PickObject(350, 0, 0, 60, 60, 50), q0)
    assert not p.ok and "sığmıyor" in p.reason


def test_out_of_reach_is_flagged(m, q0):
    p = plan_pick(m, PickObject(900, 0, 0, 30, 30, 50), q0)
    assert not p.ok and not p.reachable
    assert "erişilemiyor" in p.reason.lower()
    assert p.grasp_xyz is not None                                          # 3B'de kırmızı çarpı için


def test_floor_clearance_raises_grasp_or_refuses(m, q0):
    p = plan_pick(m, PickObject(400, 0, 0, 30, 30, 30), q0)                   # üst yüz 30, çene 20 inerse 10
    assert p.ok
    assert p.grasp_xyz[2] >= m.floor_z + m.clearance
    assert any("Zemin payı" in w for w in p.warnings)
    flat = plan_pick(m, PickObject(400, 0, 0, 30, 30, 10), q0)               # üst yüz zemin payının altında
    assert not flat.ok and "zemin" in flat.reason.lower()


@pytest.mark.parametrize("yaw", [0, 30, 60, 90, -45])
def test_j4_aligns_jaws_with_gripped_edge(m, q0, yaw):
    o = PickObject(300, 120, 0, 25, 35, 50, yaw)
    p = plan_pick(m, o, q0)
    assert p.ok, p.reason
    g = o.axes()[0]                                                         # genişlik daha dar
    ja = jaw_axis(m, p.grasp, p.j4_deg)
    ext = tool_axis(m, p.grasp)
    best = np.linalg.norm(g - ext * float(g @ ext))                         # eğik takımda ulaşılabilecek en iyisi
    assert abs(float(ja @ g)) == pytest.approx(best, abs=1e-3)
    assert abs(float(ja @ g)) > math.cos(math.radians(35))
    assert -90 <= p.j4_deg <= 90


def test_without_j4_picks_best_aligned_edge(q0):
    from robot_hmi.kinematics import WristGeometry
    m = KinematicModel(wrist=WristGeometry(enabled=False))     # bileksiz kol (J4 + gripper), sabit sayılar
    p = plan_pick(m, PickObject(350, 0, 0, 30, 30, 50), q0, use_j4=False)
    assert p.ok
    assert "J4" not in [s.type for s in p.steps]
    assert p.grip_axis == "derinlik"                       # J4 = 0'da çeneler kol düzlemine dik (y yönü) kapanır
    assert not p.warnings


def test_j4_limit_respected(m, q0):
    p = plan_pick(m, PickObject(350, 0, 0, 30, 34, 50), q0, j4_limits=(-30.0, 30.0))
    assert not p.ok and "J4" in p.reason


def test_most_vertical_tool_is_chosen(m, q0):
    o = PickObject(320, -80, 0, 30, 30, 50)
    p = plan_pick(m, o, q0)
    assert p.ok
    for elbow in ("up", "down"):
        r = m.ik_solve(p.grasp_xyz, q0, elbow)
        if r.solution is not None:
            assert tilt_deg(m, p.grasp) <= tilt_deg(m, r.solution) + 1e-6
    assert p.tilt_deg == pytest.approx(tilt_deg(m, p.grasp))


def test_approach_collision_with_object_is_reported(m):
    """Kol, yaklaşırken nesnenin içinden süpürerek geçemez (alçak, yana uzanmış duruştan başlarken)."""
    o = PickObject(350, 0, 0, 30, 30, 50)
    assert plan_pick(m, o, list(m.home)).ok
    p = plan_pick(m, o, [-60.0, 80.0, 120.0])
    assert not p.ok and p.reason.startswith("Yaklaşırken") and "Nesne" in p.reason


def test_steep_tool_refused_when_base_would_hit_top(m, q0):
    """3R kolda takım çok eğikse gripper tabanı üst yüze değer: plan reddedilir, sebebi söylenir."""
    p = plan_pick(m, PickObject(260, 40, 0, 30, 30, 300), q0)
    assert not p.ok and p.reachable and "eğik" in p.reason
    assert p.tilt_deg > 45


def test_descent_shortened_on_tilted_tool(m, q0):
    p = plan_pick(m, PickObject(350, 0, 0, 30, 30, 50), q0)
    assert p.ok and p.tilt_deg > 10
    corners = gripper_base_corners(m, p.grasp, p.j4_deg)
    assert corners[:, 2].min() >= p.obj.top + 1.9                           # 2 mm pay (yaklaşık)
    assert any("yalnız" in w for w in p.warnings)


def test_existing_keepout_boxes_still_apply(m, q0):
    o = PickObject(350, 0, 0, 30, 30, 50)
    wall = Box("duvar", (150, -300, 0), (200, 300, 600), 10)
    m2 = KinematicModel(obstacles=(wall,))
    assert plan_pick(m, o, q0).ok
    p = plan_pick(m2, o, q0)
    assert not p.ok and "duvar" in p.reason


def test_invalid_input():
    m = KinematicModel()
    assert "Geçersiz" in plan_pick(m, PickObject(float("nan"), 0, 0, 30, 30, 50), m.home).reason
    assert "Genişlik" in plan_pick(m, PickObject(300, 0, 0, 0.5, 30, 50), m.home).reason


def test_preview_tracks_gripper_j4_and_carry(m, q0):
    p = plan_pick(m, PickObject(350, 0, 0, 30, 30, 50), q0)
    pv = pick_preview(m, p, q0, 100, grip_now=0.0, j4_now=0.0)
    n = len(pv.points)
    assert n > 20 and all(len(a) == n for a in (pv.tcp, pv.grip, pv.j4, pv.attached))
    assert pv.grip[0] > 0 and pv.grip.max() == pytest.approx(p.open_pct)    # önce açılır
    assert pv.grip[-1] == pytest.approx(p.close_pct)                        # sonda tutuyor
    assert pv.j4[-1] == pytest.approx(p.j4_deg)
    assert not pv.attached[0] and pv.attached[-1]                            # kaldırırken nesne gripper'da
    k = int(np.argmax(pv.attached))
    assert np.allclose(pv.tcp[k], p.grasp_xyz, atol=1.0)                     # tutma noktasında kapandı
    assert np.allclose(pv.tcp[-1], p.lift_xyz, atol=1.0)
    assert not pv.hits


def test_kinematics_from_one_place(q0):
    """Plan yalnız verilen modeli kullanır: boylar değişince plan da değişir (sabit tekrar yazılmaz)."""
    from robot_hmi.kinematics import WristGeometry
    bare = WristGeometry(enabled=False)
    o = PickObject(350, 0, 0, 30, 30, 50)
    a = plan_pick(KinematicModel(wrist=bare), o, q0)
    b = plan_pick(KinematicModel(wrist=bare, l3=217.6), o, q0)           # 1.11'deki l3 300 (J3 -> TCP)
    assert a.ok and b.ok and not np.allclose(a.grasp, b.grasp)
    assert np.allclose(KinematicModel(wrist=bare, l3=217.6).tcp(b.grasp), b.grasp_xyz, atol=0.5)


def test_tool_axis_uses_model_hook_when_present(m, q0):
    """Yeni bilek (J5) gelince model kendi takım eksenini verebilir; planlayıcı onu kullanır."""
    class Wristed(KinematicModel):
        def tool_axis(self, deg):
            return (0.0, 0.0, -1.0)                                           # takım hep dik aşağı
    w = Wristed()
    assert np.allclose(tool_axis(w, q0), (0, 0, -1))
    p = plan_pick(w, PickObject(350, 0, 0, 30, 30, 50), q0)
    assert p.ok and p.tilt_deg == pytest.approx(0.0) and not p.warnings


def test_settings_change_heights(m, q0):
    st = GraspSettings(approach_mm=100, lift_mm=40, grip_depth_mm=10)
    p = plan_pick(m, PickObject(350, 0, 0, 30, 30, 50), q0, st)
    assert p.ok
    assert p.approach_xyz[2] == pytest.approx(150) and p.grasp_xyz[2] == pytest.approx(40)
    assert p.lift_xyz[2] == pytest.approx(80)


def test_wrist_model_plans_j4_and_arm_together(q0):
    """Bilek modülünde J4 uç noktasını taşır (J6 ekseni 66 mm kaçık): plan, J4 adımından sonraki uç ile tutarlı."""
    m = KinematicModel()
    o = PickObject(330, 40, 0, 26, 36, 50)
    p = plan_pick(m, o, q0)
    assert p.ok, p.reason
    mm = KinematicModel()
    mm.wrist_deg = (p.j4_deg, 0.0, 0.0)
    assert np.allclose(mm.tcp(p.grasp), p.grasp_xyz, atol=0.05)                 # planlanan J4'le TCP tutma noktasında
    assert np.allclose(mm.tcp(p.approach), p.approach_xyz, atol=0.05)
    assert m.wrist_deg == (0.0, 0.0, 0.0)                                       # canlı model değişmedi
    pv = pick_preview(m, p, q0)
    assert np.allclose(pv.tcp[np.argmin(pv.tcp[:, 2])], p.grasp_xyz, atol=0.5)


def test_wrist_model_requires_j5_j6_zero(q0):
    m = KinematicModel()
    m.wrist_deg = (0.0, 30.0, 0.0)
    p = plan_pick(m, PickObject(330, 0, 0, 30, 30, 50), q0)
    assert not p.ok and "J5" in p.reason
