"""Gerçek GL bağlamında 3B görünüm denetimi (test_viewer_gl ayrı süreçte çalıştırır, JSON yazar).

Ana test süreci ekransız (offscreen) Qt kullanır; orada OpenGL yoktur. Bu betik xcb/Windows gibi
gerçek bir platformda çalışır: GPU yolu açılıyor mu, yazılımsal yolla aynı resmi çiziyor mu, hızlı mı.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv[:1])
import numpy as np  # noqa: E402

from robot_hmi.ui import gl3d  # noqa: E402
from robot_hmi.ui.viewer3d import Viewer3D  # noqa: E402

W, H = 640, 400
out = {"available": gl3d.available()}


def pump(secs, until=None):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if until and until():
            return True
        time.sleep(0.01)
    return bool(until and until())


def viewer(ghost=False, ws=False):
    v = Viewer3D()
    v.resize(W, H)
    v.show()
    v.set_active(False)
    v.set_angles([15, 25, 35], True, True, immediate=True)
    v.set_workspace(ws)
    if ghost:
        v.set_ghost([40, -20, 50])
    return v


def arr(img):
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGB32)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
    return a[:, :img.width(), :3].astype(np.int16)


if out["available"]:
    v = viewer(ghost=True, ws=True)
    out["gpu"] = v.gpu
    cv = v._gl
    out["first_frame"] = pump(5, lambda: cv.frames > 0)
    gl_img = arr(cv.grabFramebuffer())
    out["failed"] = cv.failed
    # Aynı sahne yazılımsal yolla
    sw = viewer(ghost=True, ws=True)
    sw._gl_failed()
    pump(0.3)
    sw._sharp_next = False
    sw_img = arr(sw.grab().toImage())
    out["sw_gpu"] = sw.gpu
    # Robotun kapladığı alan: arka plandan belirgin açık pikseller (üstteki görünüm düğmeleri hariç;
    # yazılımsal resim düğmeleri de içerir, GL kare tamponu içermez)
    gl_img, sw_img = gl_img[50:], sw_img[50:]

    def mask(a):
        return a.max(axis=2) > 120
    m1, m2 = mask(gl_img), mask(sw_img)
    out["iou"] = float((m1 & m2).sum() / max(1, (m1 | m2).sum()))
    out["robot_px"] = int(m1.sum())
    out["mean_diff"] = float(np.abs(gl_img - sw_img).mean())
    # Hız: döndürürken kare hızı
    n, t = 40, time.perf_counter()
    for i in range(n):
        v.az = (v.az + 3) % 360
        v._dirty = True
        v._tick()
        cv.repaint()
        app.processEvents()
    out["fps"] = n / (time.perf_counter() - t)
    # Aynı makinede eski (yazılımsal) yol: mutlak fps makineye bağlı, oran değil
    n2, t = 10, time.perf_counter()
    for i in range(n2):
        sw.az = (sw.az + 3) % 360
        sw._dirty = True
        sw._tick()
        sw.repaint()
        app.processEvents()
    out["sw_fps"] = n2 / (time.perf_counter() - t)
    # Çizimdeki hata yazılımsal yola düşmeli, genel hata kancasına (E-STOP) gitmemeli
    hooked = []
    sys.excepthook = lambda *a: hooked.append(a)
    def boom(_cv):
        raise RuntimeError("deneme")
    v._paint_gl = boom
    cv.update()
    out["fell_back"] = pump(3, lambda: not v.gpu)
    pump(0.2)
    out["hooked"] = len(hooked)
    out["after_fallback_ok"] = not v.grab().isNull()
    if os.environ.get("VIEWER_SNAPSHOT_DIR"):
        d = os.environ["VIEWER_SNAPSHOT_DIR"]
        os.makedirs(d, exist_ok=True)
        from PySide6.QtGui import QImage
        cv2 = viewer(ghost=True, ws=True)
        pump(3, lambda: cv2._gl is not None and cv2._gl.frames > 0)
        if cv2._gl is not None:
            cv2._gl.grabFramebuffer().save(os.path.join(d, "gpu_hedef_hacim.png"))

print("GLCHECK " + json.dumps(out))
