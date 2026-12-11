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
