import json
import os
import random

import numpy as np
import pytest

from robot_hmi.config import JOINTS
from robot_hmi.kinematics import JointMap, KinematicModel, load_model, save_model
from tests.kin3r import KM


def test_fk_zero_pose():
    m = KM()
    r = m.fk([0, 0, 0])
    assert np.allclose(r.base, [0, 0, 0]) and abs(r.shoulder[2] - m.h1) < 1e-6
    assert abs(r.tcp[0]) < 1e-6 and abs(r.tcp[1] - m.lateral) < 1e-6            # TCP hattı yanda (Montaj1.STEP)
    assert abs(r.tcp[2] - (m.h1 + m.l2 + m.l3)) < 1e-6


def test_fk_shoulder_horizontal():
    m = KM()
    r = m.fk([0, 90, 0])
    assert abs(r.elbow[0] - m.l2) < 1e-6 and abs(r.elbow[2] - m.h1) < 1e-6


def test_ik_fk_roundtrip_random():
    m = KM(clearance=-1e9)            # zemin denetimi kapalı: saf matematik
    rng = random.Random(42)
    for _ in range(2000):
        q = [rng.uniform(j.min_deg, j.max_deg) for j in JOINTS]
        tcp = m.tcp(q)
        sol = m.ik(tcp, q_init_motor=q)
        assert sol is not None, f"çözüm yok q={q}"
        assert np.linalg.norm(m.tcp(sol) - tcp) < 0.5


def test_ik_with_offset_and_sign_roundtrip():
    m = KM(a1=20, clearance=-1e9,
                       maps=(JointMap(-1, 5), JointMap(1, -10), JointMap(-1, 3)))
    rng = random.Random(7)
    for _ in range(300):
        q = [rng.uniform(j.min_deg + 15, j.max_deg - 15) for j in JOINTS]
        sol = m.ik(m.tcp(q), q)
        assert sol is not None and np.linalg.norm(m.tcp(sol) - m.tcp(q)) < 0.5


def test_elbow_up_down_labels_are_geometric():
    m = KM(l3=190)                    # gripper öncesi boy: hedef sabit sayılarla seçildi
    target = [200.0, 0.0, 450.0]
    up = m.ik_solve(target, [0, 0, 0], "up")
    down = m.ik_solve(target, [0, 0, 0], "down")
    assert up.solution and down.solution
    for r in (up, down):
        assert np.linalg.norm(m.tcp(r.solution) - target) < 0.5
    # "yukarı" çözümde dirsek, "aşağı" çözümdekinden yüksekte
    assert m.fk(up.solution).elbow[2] > m.fk(down.solution).elbow[2]
    assert up.elbow == "up" and down.elbow == "down"


def test_elbow_unavailable_reports_instead_of_silently_switching():
    m = KM()
    target = [300.0, 0.0, 163.0]                  # yalnızca bir dirsek çözümü limitler içinde
    r_up, r_down = m.ik_solve(target, [0, 0, 0], "up"), m.ik_solve(target, [0, 0, 0], "down")
    assert (r_up.solution is None) != (r_down.solution is None)
    bad = r_up if r_up.solution is None else r_down
    assert "deneyin" in bad.reason


def test_ik_unreachable_and_floor_reasons():
    m = KM()
    far = m.ik_solve([m.max_reach() + m.h1 + 100, 0, 0], [0, 0, 0])
    assert far.solution is None and "Erişim" in far.reason
    low = m.ik_solve([250, 0, 5], [0, 0, 0])
    assert low.solution is None and "Zemin" in low.reason


def test_ik_nearest_solution():
    m = KM()
    q = [30, 40, -50]
    sol = m.ik(m.tcp(q), q_init_motor=q)
    assert sol is not None and np.allclose(sol, q, atol=1e-6)


def test_jointmap_sign_offset_roundtrip():
    m = KM(maps=(JointMap(-1, 10), JointMap(1, -5), JointMap(-1, 0)))
    for deg in ([0, 0, 0], [15, -20, 33]):
        assert np.allclose(m.to_motor(list(m.to_model(deg))), deg, atol=1e-9)


def test_config_json_roundtrip_and_validation():
    m = KM(h1=160, l2=240, l3=185, floor_z=-5, clearance=10)
    m2 = KinematicModel.from_dict(json.loads(m.to_json()))
    assert (m2.h1, m2.l2, m2.l3, m2.floor_z, m2.clearance) == (160, 240, 185, -5, 10)
    for bad in ({"l2": -1}, {"h1": "nan"}, {"maps": [{"sign": 2}, {}, {}]}, {"maps": [{}]}, {"home": [0, 95, 0]}, {"home": [0]}):
        with pytest.raises(ValueError):
            KinematicModel.from_dict(bad)


def test_save_load_user_config_and_fallback(tmp_path):
    p = str(tmp_path / "robot_config.json")
    save_model(KinematicModel(l3=175), p)
    assert load_model(p).l3 == 175
    assert not [f for f in os.listdir(tmp_path) if f.endswith(".tmp")]        # atomik: artık dosya yok
    with open(p, "w") as f:
        f.write('{"l2": -5}')
    assert load_model(p).l2 == KinematicModel().l2                            # bozuk dosya: varsayılan


def test_old_user_config_gets_design_lengths(tmp_path, monkeypatch):
    """1.11.0 öncesi kaydedilen ayarda kalan eski varsayılan boylar Montaj1.STEP değerine çevrilir (l3 190 ön kolu
    3B'de kısa çiziyordu); elle girilmiş boylar ve design_rev 2 dosyası olduğu gibi kalır."""
    from robot_hmi import kinematics
    ref = KinematicModel()
    p = tmp_path / "robot_config.json"
    monkeypatch.setattr(kinematics, "user_config_path", lambda: str(p))
    p.write_text(json.dumps({"h1": 163.0, "a1": 0.0, "l2": 246.0, "l3": 190.0, "maps": [{}, {}, {}],
                             "floor_z": 0.0, "clearance": 20.0}))
    m = load_model()
    assert (m.h1, m.l2, m.l3, m.lateral) == (ref.h1, ref.l2, ref.l3, ref.lateral)
    saved = json.loads(p.read_text())
    assert saved["design_rev"] == kinematics.DESIGN_REV and saved["l3"] == ref.l3        # bir kez yazıldı
    p.write_text(json.dumps({"l3": 300.0, "lateral": 12.0, "maps": [{}, {}, {}]}))
    m = load_model()                     # elle girilmiş J3 -> TCP: 1.12.0'da J3 -> J4 servo üstü (82.4 mm kısa)
    assert m.l3 == pytest.approx(300.0 - 82.4) and m.lateral == 12.0
    p.write_text(json.dumps({"l3": 190.0, "lateral": 0.0, "design_rev": 2, "maps": [{}, {}, {}]}))
    m = load_model()
    assert m.l3 == pytest.approx(190.0 - 82.4) and m.lateral == 0.0
    p.write_text(json.dumps({"l3": 333.5, "lateral": 40.9, "design_rev": 2, "maps": [{}, {}, {}]}))
    m = load_model()                     # 1.11 tasarım değeri -> 1.12 tasarım değeri; bilek varsayılan açık
    assert m.l3 == pytest.approx(ref.l3) and m.wrist.enabled
    p.write_text(json.dumps({"l3": 200.0, "design_rev": 3, "maps": [{}, {}, {}]}))
    assert load_model().l3 == 200.0      # 3. sürüm dosyası olduğu gibi


def test_bundled_config_is_design():
    from robot_hmi.kinematics import BUNDLED_CONFIG
    m = load_model(BUNDLED_CONFIG)
    ref = KinematicModel()
    assert (m.h1, m.a1, m.l2, m.l3, m.lateral) == (ref.h1, ref.a1, ref.l2, ref.l3, ref.lateral)
    assert json.load(open(BUNDLED_CONFIG, encoding="utf-8"))["design_rev"] == 3
    assert m.wrist == ref.wrist
