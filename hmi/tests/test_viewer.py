import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest

from robot_hmi.ui.scene3d import TriSink, load_stl


def test_trisink_primitives():
    s = TriSink()
    s.cylinder([0, 0, 0], [0, 0, 100], 10, (0.5, 0.5, 0.5), seg=12)
    s.box([0, 0, 0], [20, 20, 20], (0.4, 0.4, 0.4))
    V, F, C = s.arrays()
    assert len(V) > 0 and F.shape[1] == 3 and len(F) == len(C)
    assert np.isfinite(V).all()


def test_stl_roundtrip(tmp_path):
    import struct
    tri = [([0, 0, 1], [0, 0, 0], [1, 0, 0], [0, 1, 0])]
    p = tmp_path / "t.stl"
    with open(p, "wb") as f:
        f.write(b"\0" * 80); f.write(struct.pack("<I", 1))
        f.write(struct.pack("<12f", *tri[0][0], *tri[0][1], *tri[0][2], *tri[0][3]))
        f.write(b"\0\0")
    V, F = load_stl(str(p))
    assert V.shape == (3, 3) and F.shape == (1, 3)


def test_viewer_renders_offscreen():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from robot_hmi.ui.viewer3d import Viewer3D
    v = Viewer3D(); v.resize(400, 320)
    v._disp = np.array([20.0, 30.0, -40.0]); v._target = v._disp.copy(); v._connected = True
    v.show()
    img = v.grab()                       # paintEvent crash etmemeli
    assert not img.isNull() and img.width() == 400


# ------------------------------------------------------------------ gerçek tasarım mesh'leri (Montaj1.STEP)
MESH = os.path.join(os.path.dirname(__file__), "..", "robot_hmi", "assets", "meshes", "robot_meshes.npz")


def _mesh():
    from robot_hmi.ui.scene3d import load_robot_meshes
    m = load_robot_meshes(MESH)
    assert m is not None
    return m


def test_robot_meshes_small_and_valid():
    m = _mesh()
    assert set(m.parts) == {"base", "link1", "link2", "link3"}
    assert 1500 < m.triangles < 4000                    # QPainter her karede çizer: küçük kalmalı
    assert os.path.getsize(MESH) < 100_000
    for v, f, mat in m.parts.values():
        assert np.isfinite(v).all() and f.min() >= 0 and f.max() < len(v) and set(np.unique(mat)) <= {0, 1, 2}
    zmin = min(v[:, 2].min() for v, _, _ in m.parts.values())
    assert -1.0 < zmin < 1.0                             # taban alt yüzü z = 0


def test_robot_meshes_match_kinematics():
    """Mesh eklemleri ve J4 korna yüzü kinematik modelle aynı yerde: gripper kolun ucuna oturur, TCP gripper ucunda."""
    from robot_hmi.config import J4_FLANGE_FROM_J3_MM, TOOL_LEN_MM
    from robot_hmi.kinematics import KinematicModel
    k, m = KinematicModel(), _mesh()
    assert m.shoulder[2] == pytest.approx(k.h1, abs=0.2) and abs(m.shoulder[0]) < 0.5
    assert np.linalg.norm(m.elbow - m.shoulder) == pytest.approx(k.l2, abs=0.2)
    assert m.flange[2] - m.elbow[2] == pytest.approx(J4_FLANGE_FROM_J3_MM, abs=0.5)
    assert m.flange[1] == pytest.approx(k.lateral, abs=0.5)        # TCP hattının yanal kaçıklığı
    rng = np.random.default_rng(7)
    for deg in [[0, 0, 0]] + [list(rng.uniform(-60, 60, 3)) for _ in range(20)]:
        q = k.to_model(deg)
        R3, t3 = m.poses(*q)["link3"]
        tip = R3 @ m.flange + t3 + R3 @ np.array([0, 0, TOOL_LEN_MM])
        assert np.linalg.norm(tip - k.tcp(deg)) < 4.0, deg


def test_robot_meshes_missing_or_broken_file(tmp_path):
    from robot_hmi.ui.scene3d import load_robot_meshes
    assert load_robot_meshes(str(tmp_path / "yok.npz")) is None
    bad = tmp_path / "bad.npz"
    np.savez(bad, base_v=np.zeros((3, 3)), base_f=np.array([[0, 1, 9]]), base_m=np.zeros(1))
    assert load_robot_meshes(str(bad)) is None


def _viewer(app, meshes=True, deg=(0, 0, 0), size=(420, 560)):
    from robot_hmi.ui import viewer3d
    v = viewer3d.Viewer3D()
    if not meshes:
        v.meshes = None
    v.resize(*size)
    v._disp = np.array(deg, float); v._target = v._disp.copy(); v._connected = True; v._homed = True
    v.show()
    return v


def test_viewer_draws_real_design_and_fast_enough():
    import time
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    v = _viewer(app)
    assert v.meshes is not None
    from robot_hmi.ui import viewer3d as v3
    s, fk = v._build(v._disp, (v3.C_BASE, v3.C_LINK1, v3.C_LINK2, v3.C_JOINT))
    assert len(s.arrays()[1]) > v.meshes.triangles               # mesh + sade gripper
    ghost, _ = v._build(v._disp, (v3.C_GHOST,) * 4, seg=14)      # hayalet sade modelle (ucuz)
    assert len(ghost.arrays()[1]) < 1000
    v.grab()
    t = time.perf_counter()
    for _ in range(5):
        img = v.grab()
    ms = (time.perf_counter() - t) / 5 * 1000
    print(f"3B çizim: {ms:.0f} ms/kare, {v.meshes.triangles} üçgen")
    assert not img.isNull() and ms < 400


def test_viewer_falls_back_to_simple_model():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    v = _viewer(app, meshes=False, deg=(10, 40, 30))
    assert not v.grab().isNull()


def test_viewer_snapshots():
    """CI'da VIEWER_SNAPSHOT_DIR verilirse 3B görünümü birkaç duruşta PNG'ye kaydeder (PR'a görsel kanıt)."""
    out = os.environ.get("VIEWER_SNAPSHOT_DIR")
    if not out:
        pytest.skip("VIEWER_SNAPSHOT_DIR yok")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    os.makedirs(out, exist_ok=True)
    for name, deg, mesh, view in (("dik_gercek", (0, 0, 0), True, (-55.0, 12.0)),
                                  ("dik_sade", (0, 0, 0), False, (-55.0, 12.0)),
                                  ("bukuk_gercek", (25, 45, 60), True, (-40.0, 18.0)),
                                  ("yan_gercek", (0, 30, 70), True, (-90.0, 4.0))):
        v = _viewer(app, meshes=mesh, deg=deg)
        v.az, v.el = view
        v.set_tool(30.0, 60.0)
        assert v.grab().save(os.path.join(out, name + ".png"))
