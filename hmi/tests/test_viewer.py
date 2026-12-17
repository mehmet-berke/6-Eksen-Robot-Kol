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
    N = s.normals()
    assert N.shape == (len(F), 3, 3)
    assert np.allclose(np.linalg.norm(N, axis=2), 1.0)
    side = N[:24]                                         # silindir yanı: radyal (z bileşeni yok), köşede farklı
    assert np.allclose(side[..., 2], 0.0) and not np.allclose(side[:, 0], side[:, 1])
    box = N[-12:]                                         # kutu: düz yüz normali, üç köşe aynı
    assert np.allclose(box[:, 0], box[:, 1]) and np.allclose(box[:, 1], box[:, 2])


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
    assert 15_000 < m.triangles < 30_000                # CAD üçgenlemesi seyreltmeden (yüzeyler köşeli olmasın)
    assert os.path.getsize(MESH) < 450_000               # tam mesh + hareket karelerinin hafif kopyası
    for v, f, mat in m.parts.values():
        assert np.isfinite(v).all() and f.min() >= 0 and f.max() < len(v) and set(np.unique(mat)) <= {0, 1, 2}
    assert set(m.normals) == set(m.parts)                 # köşe normalleri: pürüzsüz gölge
    for link, (v, f, _) in m.parts.items():
        n = m.normals[link]
        assert n.shape == (len(f), 3, 3) and np.allclose(np.linalg.norm(n, axis=2), 1.0, atol=0.02)
        fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        ok = np.linalg.norm(fn, axis=1) > 1e-6
        fn = fn[ok] / np.linalg.norm(fn[ok], axis=1, keepdims=True)
        assert (np.einsum("mk,mck->mc", fn, n[ok]) > 0.6).mean() > 0.99    # yüzle aynı yöne bakar
    zmin = min(v[:, 2].min() for v, _, _ in m.parts.values())
    assert -1.0 < zmin < 1.0                             # taban alt yüzü z = 0


def test_robot_meshes_light_copy():
    """Hareket karelerinin hafif kopyası: aynı parçalar, daha az üçgen, aynı yerde, geçerli normallerle."""
    m = _mesh()
    assert set(m.light) == set(m.parts) and set(m.light_normals) == set(m.parts)
    light = sum(len(f) for _, f, _ in m.light.values())
    assert 0.3 * m.triangles < light < 0.7 * m.triangles
    for link, (v, f, mat) in m.light.items():
        V, _, M = m.parts[link]
        assert np.isfinite(v).all() and f.min() >= 0 and f.max() < len(v)
        assert set(np.unique(mat)) == set(np.unique(M))                  # renk grupları korunur
        assert np.allclose(v.min(0), V.min(0), atol=5.0) and np.allclose(v.max(0), V.max(0), atol=5.0)
        assert m.light_normals[link].shape == (len(f), 3, 3)


def test_robot_meshes_without_light_copy(tmp_path):
    """Hafif kopyası olmayan eski dosya da açılır; hareket kareleri tam mesh'le çizilir."""
    from robot_hmi.ui.scene3d import load_robot_meshes
    with np.load(MESH) as z:
        old = {k: z[k] for k in z.files if not any(k.endswith(s) for s in ("_lv", "_lf", "_lm", "_ln"))}
    np.savez(tmp_path / "eski.npz", **old)
    m = load_robot_meshes(str(tmp_path / "eski.npz"))
    assert m is not None and m.light == {} and m.triangles == _mesh().triangles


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
    ghost, _ = v._build(v._disp, (v3.C_GHOST,) * 4, seg=14)      # yeşil hedef de gerçek parçalarla
    assert len(ghost.arrays()[1]) > v.meshes.triangles
    assert np.allclose(ghost.arrays()[2], v3.C_GHOST)            # baştan sona yeşil (gripper dahil)
    v.grab()
    t = time.perf_counter()
    for _ in range(3):
        v._sharp_next = True                                       # sakin: keskin (2x2) çizim
        img = v.grab()
    sharp = (time.perf_counter() - t) / 3 * 1000
    t = time.perf_counter()
    for _ in range(5):                                             # değişiklik kareleri: hızlı çizim
        img = v.grab()
    moving = (time.perf_counter() - t) / 5 * 1000
    print(f"3B çizim: keskin {sharp:.0f} ms, hareket {moving:.0f} ms/kare, {v.meshes.triangles} üçgen")
    assert not img.isNull() and sharp < 700 and moving < 300


def test_viewer_motion_frames_are_light_and_adaptive():
    """Hareket karesi hafif mesh'le ve süre bütçesine göre küçültülmüş çözünürlükte çizilir; sakin kare tam."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from robot_hmi.ui import viewer3d as v3
    v = _viewer(app, size=(900, 650))
    cols = (v3.C_BASE, v3.C_LINK1, v3.C_LINK2, v3.C_JOINT)
    full, _ = v._build(v._disp, cols)
    light, _ = v._build(v._disp, cols, light=True)
    assert len(light.arrays()[1]) < 0.75 * len(full.arrays()[1])
    # ölçek: yavaş kare küçültür (alt sınır MIN_SCALE), hızlı kare tam çözünürlüğe döner
    v._cost_ms = None
    v._adapt_scale(400.0, 1.0)
    assert v._scale == v3.MIN_SCALE
    for _ in range(6):
        v._adapt_scale(5.0, v._scale)
    assert v._scale == 1.0
    v._cost_ms = None
    v._adapt_scale(112.0, 1.0)                                     # 4 kat yavaş: yarı çözünürlük
    assert v._scale == pytest.approx(0.5, abs=0.06)
    # keskin karede 2x2 yalnız tahmini süre bütçedeyse
    v._cost_ms = 50.0
    assert v._sharp_ss() == 2
    v._cost_ms = 400.0
    assert v._sharp_ss() == 1
    # gerçek çizim: hareket karesi küçük görüntüyü pencereye büyütür, sakin kare tam boy
    sizes = []
    orig = v3.raster.render

    def spy(*a, **k):
        sizes.append((a[7], len(a[1]), k.get("ss")))
        return orig(*a, **k)
    v3.raster.render = spy
    try:
        v._cost_ms, v._scale = None, 0.5
        assert not v.grab().isNull()
        v._sharp_next = True
        assert not v.grab().isNull()
    finally:
        v3.raster.render = orig
    (msz, mtri, mss), (ssz, stri, sss) = sizes[0], sizes[-1]
    assert msz == (450, 325) and mss == 1                         # hareket: yarı boy, hafif mesh
    assert ssz == (900, 650) and stri > mtri                       # sakin: tam boy, tam mesh
    assert v.last_frame_ms > 0


def test_viewer_rotation_is_smooth():
    """Döndürme sırasında kare süresi: ölçek uyarlandıktan sonra ortalama kare bütçenin yakınında kalır."""
    import time
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from robot_hmi.ui import viewer3d as v3
    v = _viewer(app, size=(1170, 780))
    v.dist = 700.0                                                 # yakın görünüm: en ağır durum
    times = []
    for i in range(25):
        v.az = (v.az + 4) % 360
        t = time.perf_counter()
        v.grab()
        times.append((time.perf_counter() - t) * 1000)
    late = float(np.mean(times[8:]))
    print(f"döndürme: {late:.0f} ms/kare, ölçek {v._scale:.2f}, kol çizimi {v.last_frame_ms:.0f} ms")
    assert v._scale < 1.0 and late < 150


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
                                  ("hedef_yesil", (10, 30, 40), True, (-40.0, 18.0)),
                                  ("dik_sade", (0, 0, 0), False, (-55.0, 12.0)),
                                  ("bukuk_gercek", (25, 45, 60), True, (-40.0, 18.0)),
                                  ("yan_gercek", (0, 30, 70), True, (-90.0, 4.0))):
        v = _viewer(app, meshes=mesh, deg=deg)
        v.az, v.el = view
        v.set_tool(30.0, 60.0)
        if name == "hedef_yesil":
            v.set_ghost([-20.0, 50.0, 60.0])
        v._sharp_next = True
        assert v.grab().save(os.path.join(out, name + ".png"))
