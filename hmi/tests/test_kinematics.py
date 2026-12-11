import math, random
import numpy as np
from robot_hmi.kinematics import KinematicModel, JointMap
from robot_hmi.config import JOINTS


def test_fk_zero_pose():
    m = KinematicModel()
    r = m.fk([0, 0, 0])
    # q=0: omuz dik yukarı, kol tamamen dikey -> TCP tam tepede
    assert np.allclose(r.base, [0, 0, 0])
    assert abs(r.shoulder[2] - m.h1) < 1e-6
    assert abs(r.tcp[0]) < 1e-6 and abs(r.tcp[1]) < 1e-6
    assert abs(r.tcp[2] - (m.h1 + m.l2 + m.l3)) < 1e-6


def test_fk_shoulder_horizontal():
    m = KinematicModel()
    # q2=90 -> üst kol ileri yatay (+X)
    r = m.fk([0, 90, 0])
    assert abs(r.elbow[0] - m.l2) < 1e-6 and abs(r.elbow[2] - m.h1) < 1e-6


def test_ik_fk_roundtrip_random():
    m = KinematicModel()
    rng = random.Random(42)
    tested = ok = 0
    for _ in range(2000):
        q = [rng.uniform(j.min_deg, j.max_deg) for j in JOINTS]
        tcp = m.tcp(q)
        tested += 1
        sol = m.ik(tcp, q_init_motor=q)
        assert sol is not None, f"çözüm yok q={q}"
        err = np.linalg.norm(m.tcp(sol) - tcp)
        assert err < 0.5, f"IK residual {err:.3f} mm > 0.5"
        ok += 1
    assert ok == tested


def test_ik_unreachable():
    m = KinematicModel()
    far = m.max_reach() + m.h1 + 100
    assert m.ik([far, 0, 0], [0, 0, 0]) is None


def test_ik_nearest_solution():
    m = KinematicModel()
    tcp = m.tcp([30, 40, -50])
    sol = m.ik(tcp, q_init_motor=[30, 40, -50])
    assert sol is not None
    assert np.linalg.norm(m.tcp(sol) - tcp) < 0.5


def test_jointmap_sign_offset_roundtrip():
    m = KinematicModel(maps=(JointMap(sign=-1, offset_deg=10),
                             JointMap(sign=1, offset_deg=-5),
                             JointMap(sign=-1, offset_deg=0)))
    for deg in ([0, 0, 0], [15, -20, 33]):
        back = m.to_motor(list(m.to_model(deg)))
        assert np.allclose(back, deg, atol=1e-9)


def test_config_json_roundtrip():
    import json
    m = KinematicModel(h1=160, l2=240, l3=185)
    m2 = KinematicModel.from_dict(json.loads(m.to_json()))
    assert (m2.h1, m2.l2, m2.l3) == (160, 240, 185)
