"""3B görünümün ekran kartı (OpenGL) yolu.

Matematik testleri her yerde çalışır. Gerçek çizim testi ayrı süreçte, gerçek bir ekran platformunda
koşar (CI'da Linux xvfb + Mesa). ROBOT_HMI_GL_TEST=1 verilirse GL bulunamaması da hata sayılır.
"""
import json
import math
import os
import subprocess
import sys

import numpy as np
import pytest

from robot_hmi.ui import gl3d


def _np(m):
    return np.array(m.data(), float).reshape(4, 4).T                   # QMatrix4x4 sütun sıralı


def test_view_proj_matches_software_projection():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from robot_hmi.ui.viewer3d import Viewer3D
    v = Viewer3D()
    v.resize(500, 300)
    v.az, v.el, v.dist = -40.0, 20.0, 1300.0
    P = np.array([[0, 0, 0], [120, -80, 300], [-200, 150, 500]], float)
    px, _ = v._project(P)
    vp = gl3d.view_proj(v._eye(), v._basis(), v._fov, v.width() / v.height())
    clip = np.c_[P, np.ones(len(P))] @ _np(vp).T
    ndc = clip[:, :2] / clip[:, 3:4]
    gl_px = np.c_[(ndc[:, 0] + 1) / 2 * v.width(), (1 - ndc[:, 1]) / 2 * v.height()]
    assert np.allclose(gl_px, px, atol=0.5)
    z = clip[:, 2] / clip[:, 3]
    assert ((-1 < z) & (z < 1)).all()                                   # yakın/uzak düzlem arasında


def test_interleave_and_mat4():
    V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
    F = np.array([[0, 1, 2]])
    C = np.array([[0.2, 0.4, 0.6]])
    N = np.tile([0.0, 0.0, 1.0], (1, 3, 1))
    a = gl3d.interleave(V, F, C, N)
    assert a.shape == (3, 9) and a.dtype == np.float32
    assert np.allclose(a[:, 3:6], [0, 0, 1]) and np.allclose(a[:, 6:9], C[0])
    R = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]], float)
    m = gl3d.mat4(R, [10, 20, 30])
    assert np.allclose(_np(m) @ [1, 0, 0, 1], [10, 21, 30, 1])


def test_software_override_env(monkeypatch):
    monkeypatch.setenv("ROBOT_HMI_3D", "software")
    saved = dict(gl3d._AVAILABLE)
    gl3d._AVAILABLE.clear()
    try:
        assert gl3d.available() is False
    finally:
        gl3d._AVAILABLE.clear()
        gl3d._AVAILABLE.update(saved)


def _run_check():
    env = dict(os.environ)
    if sys.platform.startswith("linux"):
        if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
            return None
        env["QT_QPA_PLATFORM"] = "xcb"
    else:
        env.pop("QT_QPA_PLATFORM", None)
    env.pop("ROBOT_HMI_3D", None)
    script = os.path.join(os.path.dirname(__file__), "glcheck.py")
    p = subprocess.run([sys.executable, script], env=env, capture_output=True, text=True, timeout=180)
    line = [x for x in p.stdout.splitlines() if x.startswith("GLCHECK ")]
    assert p.returncode == 0 and line, p.stdout[-2000:] + p.stderr[-3000:]
    return json.loads(line[-1][8:])


def test_gpu_render_matches_software_and_is_fast():
    required = os.environ.get("ROBOT_HMI_GL_TEST") == "1"
    if not required and sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        pytest.skip("ekran yok (GL denetimi CI'da xvfb ile koşar)")
    r = _run_check()
    if r is None or not r["available"]:
        if required:
            pytest.fail(f"OpenGL bulunamadı: {r}")
        pytest.skip("OpenGL yok")
    print("GL denetimi:", r)
    assert r["gpu"] and r["first_frame"] and not r["failed"]
    assert not r["sw_gpu"]
    assert r["robot_px"] > 2000                                         # kol çizildi
    assert r["iou"] > 0.85 and r["mean_diff"] < 12, r                  # yazılımsal yolla aynı resim
    # Hız: aynı makinedeki eski yazılımsal yoldan belirgin hızlı (CI'da GL de yazılımla, 2 çekirdek)
    assert r["fps"] > 1.5 * r["sw_fps"], r
    assert r["fell_back"] and r["hooked"] == 0 and r["after_fallback_ok"], r
