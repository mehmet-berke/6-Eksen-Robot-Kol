"""raster.py: robotu düz ve pürüzsüz çizen numpy tarayıcı (Qt gerektirmez)."""
import math

import numpy as np

from robot_hmi.ui import raster
from robot_hmi.ui.scene3d import TriSink

LIGHT = np.array([0.35, -0.45, 0.82]) / np.linalg.norm([0.35, -0.45, 0.82])


def _cam(w=200, h=160, dist=600.0):
    eye = np.array([dist, 0.0, 0.0])                     # +x'ten orijine bakar
    f = np.array([-1.0, 0.0, 0.0]); r = np.array([0.0, -1.0, 0.0]); u = np.array([0.0, 0.0, 1.0])
    return eye, (r, u, f), (h / 2) / math.tan(math.radians(20)), (w, h)


def _quad(x, half, color):
    V = np.array([[x, -half, -half], [x, half, -half], [x, half, half], [x, -half, half]], float)
    F = np.array([[0, 1, 2], [0, 2, 3]])
    return V, F, np.tile(color, (2, 1))


def _render(sink, **k):
    eye, basis, focal, size = _cam()
    V, F, C = sink.arrays()
    return raster.render(V, F, C, sink.normals(), eye, basis, focal, size, LIGHT, **k)


def test_empty_scene_is_transparent():
    img, n = _render(TriSink())
    assert img.shape == (160, 200, 4) and n == 0 and img.max() == 0


def test_nearer_surface_hides_farther_one():
    s = TriSink()
    for x, col in ((0.0, (1.0, 0.0, 0.0)), (100.0, (0.0, 0.0, 1.0))):    # mavi kameraya daha yakın
        V, F, C = _quad(x, 60, col)
        s.add_arrays(V, F, C)
    img, _ = _render(s, cull=False)
    c = img[80, 100]
    assert c[3] == 255 and c[2] > 0 and c[0] == 0                        # ortada yalnız mavi


def test_edges_are_antialiased_and_alpha_applies():
    s = TriSink()
    V, F, C = _quad(0.0, 60, (0.8, 0.8, 0.8))
    c, k = math.cos(0.4), math.sin(0.4)                                   # eğik kenarlar
    V = V @ np.array([[1, 0, 0], [0, c, -k], [0, k, c]]).T
    s.add_arrays(V, F, C)
    a = _render(s, cull=False, ss=2)[0][..., 3]
    assert ((a > 0) & (a < 255)).any()                                    # kenarda yarı kaplı pikseller
    half = _render(s, cull=False, ss=2, alpha=0.25)[0][..., 3]
    assert half.max() <= 64


def _max_step(normals):
    s = TriSink()
    s.cylinder([0, 0, -70], [0, 0, 70], 60, (0.7, 0.7, 0.7), seg=16, caps=False)
    V, F, C = s.arrays()
    eye, basis, focal, size = _cam()
    img, _ = raster.render(V, F, C, s.normals() if normals else None, eye, basis, focal, size, LIGHT)
    row = img[80, :, :3].astype(int).sum(axis=1)
    covered = img[80, :, 3] == 255
    assert covered.sum() > 30
    return np.abs(np.diff(row))[covered[1:] & covered[:-1]].max()


def test_cylinder_is_shaded_smoothly():
    """Yumuşak normallerle eğri yüzeyde komşu pikseller arasında basamak (üçgen izi) olmaz; düz yüz
    normalleriyle aynı silindir basamaklı görünür."""
    smooth, flat = _max_step(True), _max_step(False)
    assert smooth < 40 and flat > 2 * smooth


def test_real_design_renders_quickly():
    import os
    import time
    from robot_hmi.ui.scene3d import load_robot_meshes
    m = load_robot_meshes(os.path.join(os.path.dirname(__file__), "..", "robot_hmi", "assets", "meshes",
                                       "robot_meshes.npz"))
    s = TriSink()
    poses = m.poses(0.3, 0.5, 0.6)
    for link, (V, F, M) in m.parts.items():
        R, t = poses[link]
        s.add_arrays(V @ R.T + t, F, np.full((len(F), 3), 0.7), m.normals[link] @ R.T)
    V, F, C = s.arrays()
    eye = np.array([700.0, -900.0, 600.0])
    f = np.array([0, 0, 250.0]) - eye; f /= np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r); u = np.cross(r, f)
    t0 = time.perf_counter()
    img, n = raster.render(V, F, C, s.normals(), eye, (r, u, f), 600.0, (640, 560), LIGHT, ss=2)
    ms = (time.perf_counter() - t0) * 1000
    print(f"tarayıcı: {ms:.0f} ms, {len(F)} üçgen, {n} görünür")
    assert n > 1000 and (img[..., 3] == 255).sum() > 8_000 and ms < 1500
