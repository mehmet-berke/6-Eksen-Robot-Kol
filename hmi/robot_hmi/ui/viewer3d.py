"""3B dijital ikiz görüntüleyici. Ekran kartı varsa OpenGL ile (gl3d.py, akıcı), yoksa yazılımsal (raster.py).

- Canlı eklem açılarını FK ile kurar ve motorlarla 1:1 çizer; telemetri adımlarını hafifçe yumuşatır.
- Kol, Berke'nin gerçek tasarımından (Montaj1.STEP) çıkarılan parça mesh'leriyle çizilir
  (assets/meshes/robot_meshes.npz, mechanical/step_to_meshes.py); dosya yoksa sade silindir modele döner.
- Varsayılan yol ekran kartı (gl3d.py): mesh'ler bir kez yüklenir, her karede yalnız eklem dönüşümleri gider;
  4x MSAA, aynı gölge formülü. OpenGL kurulamazsa (ekransız test, eski sürücü, ROBOT_HMI_3D=software) aşağıdaki
  yazılımsal yol kullanılır.
- Yazılımsal yolda yüzeyler raster.py ile piksel başına gölgelenir (z-tamponu, yumuşak normaller, kenar yumuşatma): üçgen
  izi ve kenar çizgisi görünmez. Her değişiklik hızlı (1x) çizilir; 400 ms sakin kalınca bir kez keskin (2x2).
- Yeşil hedef önizlemesi de aynı gerçek parçalarla, yarı saydam çizilir.
- Hedef (ghost) önizleme, TCP izi, zemin ızgarası + gölge, TCP ekseni, eksen göstergesi.
- "Hacim" düğmesi: erişilebilir çalışma hacminin kol düzlemindeki kesiti (koyu = tekillik bölgesi,
  orada MoveL ve XYZ jog reddedilir). Hedef noktası erişilemiyorsa kırmızı çarpı ile gösterilir.
- Planlanan yol şeridi (trajectory ribbon) ve çarpışma işaretleri; kuru koşu önizlemesi yolu
  gerçek hızında oynatır (hiçbir komut gönderilmez).
- Kayıttan oynatma kipinde telemetri yumuşatması kapalıdır: örnek neyse o çizilir.
- Yalnızca değişiklik olduğunda yeniden çizer (boşta CPU harcamaz).
- Fare: sol-sürükle yörünge, sağ/orta-sürükle kaydır, tekerlek yakınlaş, çift tık görünümü sıfırla.
"""
from __future__ import annotations

import math
import os
import dataclasses
import time
from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

from ..config import (GRIPPER_BASE_MM, GRIPPER_JAW_MM, GRIPPER_MAX_GAP_MM, J4_FLANGE_FROM_J3_MM, J4_HOUSING_MM,
                      TOOL_LEN_MM)
from ..kinematics import KinematicModel, load_model
from ..workspace import section as workspace_section
from . import theme
from . import raster
from .scene3d import RobotMeshes, TriSink, load_robot_meshes

try:                                    # QtOpenGL yoksa (çok eski PySide6 paketi) yazılımsal yol
    from . import gl3d
except Exception:                       # pragma: no cover
    gl3d = None

C_BASE = (0.25, 0.28, 0.32)
C_LINK1 = (0.78, 0.81, 0.85)
C_LINK2 = (0.70, 0.74, 0.79)
C_JOINT = (0.32, 0.56, 0.80)
C_GRIP = (0.36, 0.38, 0.42)
C_JAW = (0.86, 0.55, 0.22)
C_GHOST = (0.35, 0.80, 0.55)
C_PREVIEW = (0.42, 0.62, 0.86)
C_MOTOR = (0.21, 0.22, 0.25)
MESH_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "meshes", "robot_meshes.npz")
_MESHES: dict = {}


def robot_meshes() -> Optional[RobotMeshes]:
    """Paketle gelen gerçek tasarım mesh'leri (bir kez yüklenir; yoksa None)."""
    if "m" not in _MESHES:
        _MESHES["m"] = load_robot_meshes(MESH_PATH)
    return _MESHES["m"]
PATH_MAX_POINTS = 4000          # şerit sabit boy: uzun yol seyreltilerek alınır
MOTION_PIXELS = 300_000                            # yazılımsal yolda hareket karesinin en çok piksel sayısı
LIGHT = np.array([0.35, -0.45, 0.82]); LIGHT = LIGHT / np.linalg.norm(LIGHT)
AMBIENT = 0.38

# Kamera (azimut, yükseklik °). Azimut +X'ten +Y'ye doğru; göz o yönde durur ve merkeze bakar.
# "Ön" masadaki robotun kullanıcıya bakan yüzü: J2 omzunun delikli kapağı (eklem mili -Y ucu) ekrana bakar,
# +X sağda. "Yan" sağdan (+X), "Üst" yukarıdan (ön ekranın altında). Yalnız kamera; kinematik ve eksenler aynı.
VIEWS = {"3B": (-55.0, 18.0), "Ön": (-90.0, 4.0), "Yan": (0.0, 4.0), "Üst": (-90.0, 85.0)}
VIEW_TWEEN_S = 0.38             # görünüm düğmesiyle kamera kayarak döner (v1.13)
TRAIL_S = 2.0                   # uç izi: son 2 saniyelik yol, yaşlandıkça söner
TRAIL_REDRAW_S = 0.12           # iz sönerken yeniden çizim aralığı


class Viewer3D(QWidget):
    def __init__(self, model: Optional[KinematicModel] = None, show_buttons: bool = True):
        super().__init__()
        self.model = model or load_model()
        self.meshes: Optional[RobotMeshes] = robot_meshes()     # None: sade silindir model
        self.setMinimumSize(320, 260)
        self._disp = np.zeros(3)
        self._target = np.zeros(3)
        self._ghost: Optional[np.ndarray] = None
        self._ws = False                                  # çalışma hacmi kesiti görünür mü
        self._ws_section = None
        self._point: Optional[tuple] = None               # (xyz, erişilebilir mi)
        self._path: Optional[np.ndarray] = None            # planlanan yol (N,3 mm): şerit
        self._path_hits: Optional[np.ndarray] = None       # yol üzerinde çarpışan noktalar (M,3 mm)
        self._preview: Optional[dict] = None               # kuru koşu oynatması
        self._objects: list = []                           # [(köşeler (8,3) mm, erişilebilir mi)]: alınacak nesneler
        self._carry: Optional[np.ndarray] = None            # önizlemede gripper'daki nesnenin kayması (mm)
        self._trail: list[np.ndarray] = []
        self._j4 = 0.0                                     # bilek açısı (°): bilinmiyorsa 0 çizilir
        self._j5 = 0.0                                     # bilek modülü J5 / J6 (°): bilinmiyorsa 0
        self._j6 = 0.0
        self._grip = 50.0                                  # gripper açıklığı %: bilinmiyorsa yarı açık
        self._wps: Optional[dict] = None                   # programın numaralı noktaları ve aradaki yol
        self._connected = False
        self._homed = False
        self._dirty = True
        self.az, self.el = VIEWS["3B"]
        self._cam = None                                   # kamera geçişi (görünüm düğmesi)
        self.dist = 1250.0
        self.center = np.array([0.0, 0.0, 250.0])
        self._last = None
        self._fov = math.radians(40)
        self._sharp_next = False                           # sıradaki kare keskin (2x2) mi
        self._sw_next = 0.0                                # yazılımsal yol: sıradaki karenin en erken zamanı
        self._refine = QTimer(self)                         # değişiklik durunca bir kez keskin yeniden çizim
        self._refine.setSingleShot(True)
        self._refine.setInterval(400)
        self._refine.timeout.connect(self._paint_sharp)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)          # Windows'ta kaba zamanlayıcı 16 ms'yi 31 ms'ye çekebiliyor
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        if show_buttons:
            bar = QWidget(self)
            lay = QHBoxLayout(bar)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            for name in VIEWS:
                b = QToolButton()
                b.setText(name)
                b.setObjectName("viewbtn")
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, n=name: self.set_view(n, animate=True))
                lay.addWidget(b)
            self.b_ws = QToolButton()
            self.b_ws.setText("Hacim")
            self.b_ws.setObjectName("viewbtn")
            self.b_ws.setCheckable(True)
            self.b_ws.setFocusPolicy(Qt.NoFocus)
            self.b_ws.setCursor(Qt.PointingHandCursor)
            self.b_ws.setToolTip("Erişilebilir çalışma hacminin kol düzlemindeki kesiti")
            self.b_ws.toggled.connect(self.set_workspace)
            lay.addWidget(self.b_ws)
            bar.move(10, 10)
            bar.adjustSize()
            self._bar = bar
        else:
            self._bar = None
        self._gl = None                                    # GLCanvas: ekran kartıyla çizim
        if gl3d is not None and gl3d.available():
            self._gl = gl3d.GLCanvas(self)
            self._gl.setGeometry(self.rect())
            self._gl.lower()
            if self._bar is not None:
                self._bar.raise_()

    @property
    def gpu(self) -> bool:
        """Ekran kartıyla mı çiziliyor (False: yazılımsal yol)."""
        return self._gl is not None

    def _gl_failed(self):
        """Gölgelendirici/bağlam kurulamadı: yazılımsal yola dön."""
        cv, self._gl = self._gl, None
        if cv is not None:
            cv.hide()
            cv.deleteLater()
        self._dirty = True
        self.update()

    def _request(self):
        (self._gl if self._gl is not None else self).update()

    # ---- dışarıdan ----
    def set_model(self, model: KinematicModel):
        self.model = model
        self._trail.clear()
        self._ws_section = None
        self._dirty = True

    def set_workspace(self, on: bool):
        """Çalışma hacmi kesitini göster/gizle (kesit model değişince yeniden hesaplanır)."""
        if on and self._ws_section is None:
            self._ws_section = workspace_section(self.model)
        self._ws = bool(on)
        self._dirty = True

    def set_target_point(self, xyz, ok: Optional[bool] = True):
        """Kartezyen hedefi işaretle: ok=False ise erişim dışı (kırmızı çarpı). None: işareti kaldır."""
        p = None if xyz is None else (np.asarray(xyz, float), bool(ok))
        same = (p is None and self._point is None) or (
            p is not None and self._point is not None
            and np.array_equal(p[0], self._point[0]) and p[1] == self._point[1])
        if not same:
            self._point = p
            self._dirty = True

    def set_angles(self, deg, connected: bool, homed: bool = True, immediate: bool = False):
        """immediate=True: yumuşatma yok (kayıttan oynatma; örnek neyse o çizilir)."""
        if self._preview is not None:
            return
        t = np.asarray(deg, float)
        if not np.array_equal(t, self._target) or connected != self._connected or homed != self._homed:
            self._target = t
            self._connected, self._homed = connected, homed
            if not connected:
                self._trail.clear()
            self._dirty = True
        if immediate and not np.array_equal(self._disp, t):
            self._disp = t.copy()
            self._dirty = True

    def set_tool(self, j4_deg: Optional[float], grip_pct: Optional[float],
                 j5_deg: Optional[float] = None, j6_deg: Optional[float] = None):
        """J4/J5/J6 bilek açıları (°) ve gripper açıklığı (%). None: bilinmiyor (0° / yarı açık çizilir)."""
        if self._preview is not None and self._preview.get("tracks") is not None:
            return                                         # önizleme kendi gripper/J4 izini oynatıyor
        j4, j5, j6 = (0.0 if a is None else float(a) for a in (j4_deg, j5_deg, j6_deg))
        g = 50.0 if grip_pct is None else max(0.0, min(100.0, float(grip_pct)))
        if (j4, j5, j6, g) != (self._j4, self._j5, self._j6, self._grip):
            self._j4, self._j5, self._j6, self._grip = j4, j5, j6, g
            self._dirty = True

    def set_objects(self, objects):
        """Alınacak nesneleri kutu olarak çiz: [(nesne, erişilebilir mi)]; nesne `corners()` (8,3) verir.
        Erişilemeyen nesne kırmızı çizilir. Boş liste: kaldır."""
        new = [(np.asarray(o.corners(), float), bool(ok)) for o, ok in objects]
        same = len(new) == len(self._objects) and all(
            a[1] == b[1] and np.array_equal(a[0], b[0]) for a, b in zip(new, self._objects))
        if not same:
            self._objects = new
            self._dirty = True

    @property
    def wrist_deg(self) -> tuple:
        return (self._j4, self._j5, self._j6)

    def _wrist_on(self) -> bool:
        return bool(self.model.wrist.enabled)

    def _vm(self) -> KinematicModel:
        """Çizimde kullanılan model: bilek açıları bu görünümünkü (canlıda telemetri, önizlemede iz). Paylaşılan
        modelin bilek durumu farklıysa (kayıt, önizleme) bir kopya; paylaşılan model hiç değiştirilmez."""
        m = self.model
        w = self.wrist_deg
        if tuple(m.wrist_deg) == w:
            return m
        c = getattr(self, "_vm_cache", None)
        if c is None or c[0] is not m or c[1] != w:
            c = (m, w, dataclasses.replace(m, wrist_deg=w))
            self._vm_cache = c
        return c[2]

    def set_ghost(self, deg):
        g = None if deg is None else np.asarray(deg, float)
        if (g is None) != (self._ghost is None) or (g is not None and not np.array_equal(g, self._ghost)):
            self._ghost = g
            self._dirty = True

    def set_path(self, xyz: Optional[np.ndarray], hits: Optional[np.ndarray] = None):
        """Planlanan yolu şerit olarak göster (mm). None: şeridi kaldır."""
        p = None
        if xyz is not None and len(xyz):
            p = np.asarray(xyz, float).reshape(-1, 3)
            if len(p) > PATH_MAX_POINTS:
                p = p[::math.ceil(len(p) / PATH_MAX_POINTS)]
        self._path = p
        h = None if hits is None or not len(hits) else np.asarray(hits, float).reshape(-1, 3)
        if h is not None and len(h) > 200:
            h = h[::math.ceil(len(h) / 200)]
        self._path_hits = h
        self._dirty = True

    def start_preview(self, points_deg, dt_ms: int = 50, tcp=None, hits=None, loop: bool = True,
                      rate: float = 1.0, tracks: Optional[dict] = None):
        """Kuru koşu: yolu verilen adım süresiyle oynat. Telemetri bu sırada ikizi sürmez.

        tracks (isteğe bağlı, her biri N uzunlukta): 'grip' açıklık %, 'j4' bilek °, 'attached' nesne
        gripper'da mı (True iken ilk nesne uçla birlikte taşınır)."""
        pts = np.asarray(points_deg, float).reshape(-1, 3)
        if len(pts) < 2:
            return False
        tcp_arr = np.asarray(tcp, float) if tcp is not None else self._vm().fk_many(pts)[1]
        self.set_path(tcp_arr, hits)
        tr = None
        if tracks:
            tr = {k: np.asarray(v) for k, v in tracks.items() if v is not None and len(v) == len(pts)}
            if "attached" in tr:
                att = np.flatnonzero(tr["attached"])
                tr["grab_tcp"] = tcp_arr[att[0]] if len(att) else None
            tr["tcp"] = tcp_arr
        self._preview = dict(points=pts, dt=max(1, int(dt_ms)) / 1000.0, t0=None, loop=bool(loop),
                             rate=max(0.1, float(rate)), i=0, tracks=tr)
        self._carry = None
        self._ghost = None
        self._trail.clear()
        self._dirty = True
        return True

    def stop_preview(self, clear_path: bool = False):
        self._preview = None
        self._carry = None
        if clear_path:
            self.set_path(None)
        self._dirty = True

    @property
    def preview_active(self) -> bool:
        return self._preview is not None

    def preview_progress(self) -> float:
        p = self._preview
        return 0.0 if not p else p["i"] / max(1, len(p["points"]) - 1)

    def set_waypoints(self, points, labels, segments, kinds=None):
        """Programdaki tüm hareket noktaları (N,3 mm), numaralı ve sıraya göre renkli. segments[k]: önceki
        noktadan k'ya giden yol (M,3 mm; MoveJ eğri, MoveL düz) ya da None. Boş liste: kaldır."""
        if points is None or not len(points):
            if self._wps is not None:
                self._wps = None
                self._dirty = True
            return
        pts = np.asarray(points, float).reshape(-1, 3)
        segs = [None if g is None else np.asarray(g, float).reshape(-1, 3) for g in segments]
        active = self._wps.get("active") if self._wps else None
        self._wps = dict(points=pts, labels=list(labels), segs=segs,
                         kinds=list(kinds) if kinds is not None else [""] * len(pts), active=active)
        self._dirty = True

    def set_active_waypoint(self, label: Optional[str]):
        """Çalışan adımın noktasını vurgula (etiketiyle, ör. '3'); None: vurgu yok."""
        if self._wps is not None and self._wps.get("active") != label:
            self._wps["active"] = label
            self._dirty = True

    @property
    def waypoints(self) -> Optional[dict]:
        return self._wps

    def clear_trail(self):
        self._trail.clear()
        self._dirty = True

    def set_view(self, name: str, animate: bool = False):
        az, el = VIEWS[name]
        goal = (az, el, 1250.0, np.array([0.0, 0.0, 250.0]))
        if animate and self.isVisible() and self._timer.isActive():
            # açı farkı en kısa yoldan: -170°'den 170°'ye 20° döner, 340° değil
            daz = (az - self.az + 180.0) % 360.0 - 180.0
            self._cam = (time.monotonic(), (self.az, self.el, self.dist, self.center.copy()),
                         (self.az + daz, el, goal[2], goal[3]))
            return
        self._cam = None
        self.az, self.el, self.dist, self.center = az, el, goal[2], goal[3]
        self._dirty = True

    @property
    def view_animating(self) -> bool:
        return self._cam is not None

    def _tick_camera(self):
        t0, (az0, el0, d0, c0), (az1, el1, d1, c1) = self._cam
        k = min(1.0, (time.monotonic() - t0) / VIEW_TWEEN_S)
        e = 1.0 - (1.0 - k) ** 3                       # OutCubic
        self.az = (az0 + (az1 - az0) * e) % 360.0 if k < 1.0 else az1
        self.el = el0 + (el1 - el0) * e
        self.dist = d0 + (d1 - d0) * e
        self.center = c0 + (c1 - c0) * e
        if k >= 1.0:
            self._cam = None
        self._dirty = True

    def reset_view(self):
        self.set_view("3B")

    def _paint_sharp(self):
        if self._gl is not None:
            return                                         # MSAA zaten keskin
        self._sharp_next = True
        self.update()

    def set_active(self, on: bool):
        (self._timer.start if on else self._timer.stop)()

    # ---- animasyon ----
    def _tick(self):
        if self._cam is not None:
            self._tick_camera()
        if self._trail:
            now = time.monotonic()
            n_old = sum(1 for p in self._trail if now - p[3] > TRAIL_S)
            if n_old:
                del self._trail[:n_old]
            # iz söner: kol dururken saniyede ~8 kez yeniden çizmek yeter (her karede tam 3B çizim
            # yazılımsal yolda işlemciyi doldurup jog tiklerini geciktiriyordu)
            if n_old or now - getattr(self, "_trail_drawn", 0.0) >= TRAIL_REDRAW_S:
                self._trail_drawn = now
                self._dirty = True
        if self._preview is not None:
            self._tick_preview()
            return
        d = self._target - self._disp
        if np.any(np.abs(d) > 0.01):
            self._disp = self._disp + d * 0.55
            self._dirty = True
        elif np.any(d != 0):
            self._disp = self._target.copy()
            self._dirty = True
        if self._dirty:
            if self._gl is None and time.monotonic() < self._sw_next:
                return                                     # önceki kare kadar bekle: olay döngüsü (jog tiki) aç kalsın
            if self._connected:
                t = self._vm().fk(self._disp).tcp
                # yalnız uç gerçekten kımıldayınca nokta eklenir (iz sönünce duran uca yeniden nokta konmaz)
                last = getattr(self, "_trail_last", None)
                if last is None or np.linalg.norm(t - last) > 2.0:
                    self._trail_last = t
                    self._trail.append(np.append(t, time.monotonic()))     # x, y, z, zaman
                    if len(self._trail) > 240:
                        self._trail.pop(0)
            self._dirty = False
            self._request()

    def _tick_preview(self):
        p = self._preview
        now = time.monotonic()
        if p["t0"] is None:
            p["t0"] = now
        n = len(p["points"])
        k = int((now - p["t0"]) * p["rate"] / p["dt"])
        if k >= n:
            if not p["loop"]:
                self._preview = None
                self._carry = None
                self._dirty = True
                self._request()
                return
            p["t0"] = now
            k = 0
        if k == p["i"] and not self._dirty:
            return                                   # aynı örnek: yeniden çizmeye değmez
        p["i"] = k
        tr = p.get("tracks")
        if tr is not None:
            if "grip" in tr:
                self._grip = float(max(0.0, min(100.0, tr["grip"][k])))
            if "j4" in tr:
                self._j4 = float(tr["j4"][k])
            grab = tr.get("grab_tcp")
            self._carry = (tr["tcp"][k] - grab) if (grab is not None and bool(tr["attached"][k])) else None
        self._disp = p["points"][k].copy()
        self._target = self._disp.copy()
        self._connected, self._homed = True, True
        self._dirty = False
        self._request()

    # ---- fare ----
    def mousePressEvent(self, e):
        self._last = e.position()

    def mouseDoubleClickEvent(self, e):
        self.reset_view()

    def mouseMoveEvent(self, e):
        if self._last is None:
            return
        p = e.position()
        dx, dy = p.x() - self._last.x(), p.y() - self._last.y()
        self._last = p
        if e.buttons() & Qt.LeftButton:
            self.az = (self.az + dx * 0.4) % 360
            self.el = max(-10, min(89, self.el + dy * 0.4))
        elif e.buttons() & (Qt.RightButton | Qt.MiddleButton):
            r, u, _ = self._basis()
            self.center = self.center - r * dx * self.dist * 0.0012 + u * dy * self.dist * 0.0012
        self._dirty = True
        self._request()                                    # fare hareketi zamanlayıcıyı beklemeden çizilsin

    def mouseReleaseEvent(self, e):
        self._last = None

    def wheelEvent(self, e):
        self.dist = max(300, min(3000, self.dist * (0.9 if e.angleDelta().y() > 0 else 1.11)))
        self._dirty = True
        self._request()

    def resizeEvent(self, e):
        self._dirty = True
        if self._gl is not None:
            self._gl.setGeometry(self.rect())
        super().resizeEvent(e)

    # ---- kamera ----
    def _eye(self):
        a, el = math.radians(self.az), math.radians(self.el)
        d = np.array([math.cos(el) * math.cos(a), math.cos(el) * math.sin(a), math.sin(el)])
        return self.center + d * self.dist

    def _basis(self):
        eye = self._eye()
        f = self.center - eye
        f = f / np.linalg.norm(f)
        r = np.cross(f, [0, 0, 1.0])
        if np.linalg.norm(r) < 1e-6:
            r = np.array([1.0, 0, 0])
        r = r / np.linalg.norm(r)
        u = np.cross(r, f)
        return r, u, f

    def _project(self, P):
        eye = self._eye()
        r, u, f = self._basis()
        rel = np.atleast_2d(P) - eye
        cz, cx, cy = rel @ f, rel @ r, rel @ u
        h, w = self.height(), self.width()
        focal = (h / 2) / math.tan(self._fov / 2)
        safe = np.where(np.abs(cz) < 1e-3, 1e-3, cz)
        return np.stack([w / 2 + focal * cx / safe, h / 2 - focal * cy / safe], 1), cz

    # ---- robot geometrisi ----
    def _build(self, deg, cols, seg=22):
        if self.meshes is not None:                                   # hayalet (yeşil) de gerçek parçalarla
            return self._build_mesh(deg, cols)
        s = TriSink()
        fk = self._vm().fk(deg)
        O, S, E, T, u = fk.base, fk.shoulder, fk.elbow, fk.tcp, fk.u
        w = np.array([0, 0, 1.0])
        m = np.cross(u, w)
        m = m / max(1e-9, np.linalg.norm(m))
        base_c, l1, l2, jc = cols
        s.cylinder(O, O + w * 18, 70, base_c, seg=seg + 10)               # taban plakası
        s.cylinder(O + w * 18, O + w * 70, 46, jc, seg=seg + 6)           # J1 aktüatörü
        s.cylinder(O + w * 70, S - w * 20, 30, l1, seg=seg)               # kolon (J1 ile döner)
        lat = -m * self.model.lateral                                     # kol düzleminin yanal kaçıklığı (v = -m)
        lo, hi = min(-46.0, -self.model.lateral - 26), max(30.0, -self.model.lateral + 26)
        s.cylinder(S + m * lo, S + m * hi, 38, jc, seg=seg)               # J2 aktüatörü
        s.cylinder(S + lat, E, 22, l1, seg=seg)                                 # üst kol
        s.cylinder(E - m * 34, E + m * 24, 30, jc, seg=seg)               # J3 aktüatörü
        f6 = self._vm().fk6(list(deg[:3]) + list(self.wrist_deg))
        ext = (f6.j4 - E) / max(1e-6, np.linalg.norm(f6.j4 - E))         # ön kol ekseni
        F = E + ext * J4_FLANGE_FROM_J3_MM                                # J4 mil ucu (flanş): tasarım ölçüsü, l3'ten
        hd, hl = J4_HOUSING_MM                                            # bağımsız (eski ayarda l3 190 kısaltıyordu)
        h0 = F - ext * min(hl, max(0.0, float((F - E) @ ext)))
        s.cylinder(E, h0, 17, l2, seg=seg)                                # ön kol
        s.cylinder(h0, F, hd / 2, jc, seg=seg)                            # J4 yuvası (MG996R)
        if self._wrist_on():                                              # bilek modülü: sade silindirler
            s.cylinder(F, f6.j5, 21, l2, seg=seg)                         # J4 -> J5 (Ø42 boru)
            y5 = (f6.j6 - f6.j5) / max(1e-6, np.linalg.norm(f6.j6 - f6.j5))
            s.cylinder(f6.j5 - y5 * 30, f6.j6 + y5 * 10, 32.5, jc, seg=seg)   # J5 eklemi ve J6 gövdesi
            s.cylinder(f6.j6, f6.flange, 21, l2, seg=seg)                 # J6 -> flanş
            self._build_gripper(s, f6.flange, f6.R, cols)
        else:
            self._build_gripper(s, F, self._j4_frame(ext, m), cols)
        return s, fk

    def _mesh_pose(self, deg):
        """Gerçek tasarımın parça dönüşümleri, gripper'ın oturduğu yüz ve takım çerçevesi (sütunlar: çene yönü,
        y, takım ekseni). Bilek modülü açıksa gripper uç flanşında, kapalıysa J4 korna yüzünde."""
        fk = self._vm().fk(deg)
        wrist = self._wrist_on() and self.meshes.has_wrist
        q = list(self.model.to_model(deg[:3])) + ([math.radians(a) for a in self.wrist_deg] if wrist else [])
        poses = self.meshes.poses(*q)
        if not wrist:
            for k in RobotMeshes.WRIST_LINKS:
                poses.pop(k, None)
        R3, t3 = poses["link3"]
        if wrist:
            o, x, y, z = self.meshes.wrist
            h5, j6, fl = self.meshes.wrist_dims
            R6, t6 = poses["link6"]
            flange = R6 @ (o + j6 * y + fl * z) + t6
            tool = R6 @ np.stack([x, y, z], axis=1)
        else:
            flange = R3 @ self.meshes.flange + t3
            ext = R3 @ np.array([0.0, 0.0, 1.0])
            tool = self._j4_frame(ext, np.cross(fk.u, np.array([0.0, 0.0, 1.0])))
        return fk, poses, flange, tool

    @staticmethod
    def _mesh_palette(link, cols):
        base_c, l1, l2, jc = cols
        ghost = len(set(cols)) == 1
        body = {"base": base_c, "link1": l1, "link2": l1, "link3": l2, "wrist0": l2, "link4": l2, "link5": l2,
                "link6": l2}
        return np.array([body[link], jc, jc if ghost else C_MOTOR], float)

    def _build_mesh(self, deg, cols):
        """Gerçek tasarım: dört parça mesh'i eklem açılarıyla döndürülür; gripper J4 korna yüzüne sade çizilir."""
        s = TriSink()
        fk, poses, flange, tool = self._mesh_pose(deg)
        for link, (V, F, M) in self.meshes.parts.items():
            if link not in poses:
                continue
            R, t = poses[link]
            N = self.meshes.normals.get(link)
            s.add_arrays(V @ R.T + t, F, self._mesh_palette(link, cols)[M], None if N is None else N @ R.T)
        self._build_gripper(s, flange, tool, cols)
        return s, fk

    def _j4_frame(self, ext, m):
        """Bileksiz kol: J4 açısıyla ön kol ekseni etrafında dönen takım çerçevesi (J4 = 0°: çeneler m yönünde,
        kol düzlemine dik)."""
        a = math.radians(self._j4)
        y0 = np.cross(ext, m)
        xj = math.cos(a) * m + math.sin(a) * y0                         # çene açılma yönü
        return np.stack([xj, np.cross(ext, xj), ext], axis=1)

    def _build_gripper(self, s: TriSink, F, R, cols):
        """Sade gripper: taban kutusu + açıklığa göre kayan iki çene. R: takım çerçevesi (sütunlar: çene açılma
        yönü, y, takım ekseni); bilekli kolda J6 ile döner, J6 = 0°: çeneler J4 servo x'i (kol düzlemine dik)."""
        xj, ext = R[:, 0], R[:, 2]
        bw, bt, bl = GRIPPER_BASE_MM
        jt, jw, jl = GRIPPER_JAW_MM
        grip_c, jaw_c = (cols[1], cols[3]) if len(set(cols)) == 1 else (C_GRIP, C_JAW)
        s.box(F + ext * bl / 2, (bw, bt, bl), grip_c, R)
        half = (GRIPPER_MAX_GAP_MM * self._grip / 100.0 + jt) / 2
        for sgn in (-1.0, 1.0):
            s.box(F + ext * (bl + jl / 2) + xj * sgn * half, (jt, jw, jl), jaw_c, R)

    # ---- çizim ----
    def paintEvent(self, _):
        if self._gl is not None:
            return                                          # ekran kartı tuvali (GLCanvas) çiziyor
        t0 = time.monotonic()
        qp = QPainter(self)
        self._paint(qp, None)
        qp.end()
        t1 = time.monotonic()
        self._sw_next = t1 + min(0.25, t1 - t0)            # yazılımsal çizim zamanın en çok yarısını alır

    def _paint_gl(self, cv):
        """GLCanvas.paintGL: aynı sahne, katı gövdeler ekran kartında."""
        qp = QPainter(cv)
        try:
            self._paint(qp, cv)
        finally:
            qp.end()

    def _paint(self, qp, cv):
        qp.setRenderHint(QPainter.Antialiasing)
        g = QRadialGradient(self.width() * 0.5, self.height() * 0.35, max(self.width(), self.height()) * 0.8)
        g.setColorAt(0, QColor(theme.CARD))
        g.setColorAt(1, QColor(theme.BG2))
        qp.fillRect(self.rect(), g)
        self._draw_grid(qp)
        fk_now = self._vm().fk(self._disp)
        if self._ws:
            if cv is not None:
                qp.beginNativePainting()
                f = cv.begin3d(self._vp(), self._eye(), LIGHT, AMBIENT)
                self._gl_workspace(cv, f, fk_now)
                cv.end3d(f)
                qp.endNativePainting()
            else:
                self._draw_workspace(qp)
        self._draw_shadow(qp, fk_now)
        if cv is not None:
            qp.beginNativePainting()
            f = cv.begin3d(self._vp(), self._eye(), LIGHT, AMBIENT)
            if self._ghost is not None:
                cv.draw_solid(f, self._gl_items(cv, self._ghost, (C_GHOST,) * 4, "ghost"), 60 / 255, C_GHOST)
            items = self._gl_items(cv, self._disp, (C_BASE, C_LINK1, C_LINK2, C_JOINT), "robot")
            cv.draw_solid(f, items, 1.0 if (self._connected and self._homed) else 200 / 255)
            cv.end3d(f)
            qp.endNativePainting()
            self._draw_overlays(qp, fk_now)
            return
        # Her değişiklik hızlı (1x) çizilir, arayüzü bekletmez; 400 ms yeni değişiklik gelmezse bir kez keskin.
        ss = 2 if self._sharp_next else 1
        if self._sharp_next:
            self._sharp_next = False
        else:
            self._refine.start()
        if self._ghost is not None:
            gs, _ = self._build(self._ghost, (C_GHOST,) * 4, seg=14)
            self._draw_solid(qp, gs, alpha=60 / 255, ss=1)
        rs, fk = self._build(self._disp, (C_BASE, C_LINK1, C_LINK2, C_JOINT))
        self._draw_solid(qp, rs, alpha=1.0 if (self._connected and self._homed) else 200 / 255, ss=ss)
        self._draw_overlays(qp, fk)

    def _draw_overlays(self, qp, fk):
        self._draw_objects(qp)
        self._draw_path(qp)
        self._draw_trail(qp)
        self._draw_waypoints(qp)
        self._draw_point(qp)
        self._draw_triad(qp, fk)
        self._draw_gizmo(qp)
        self._draw_hud(qp, fk)

    # ---- ekran kartı yolu ----
    def _vp(self):
        return gl3d.view_proj(self._eye(), self._basis(), self._fov, self.width() / max(1, self.height()))

    def _gl_items(self, cv, deg, cols, key):
        """Bir duruş için [(Mesh, dünya dönüşümü)]: parça mesh'leri bir kez yüklenir, gripper her karede."""
        dyn = cv.dynamic(key)
        if self.meshes is None:                                   # sade silindir model: her karede
            s, _ = self._build(deg, cols)
            V, F, C = s.arrays()
            dyn.set(gl3d.interleave(V, F, C, s.normals()))
            return [(dyn, gl3d.mat4())]
        if not cv.links:
            for link, (V, F, M) in self.meshes.parts.items():
                pal = self._mesh_palette(link, (C_BASE, C_LINK1, C_LINK2, C_JOINT))
                cv.links[link] = gl3d.Mesh(gl3d.interleave(V, F, pal[M], self.meshes.normals.get(link)))
        _, poses, flange, tool = self._mesh_pose(deg)
        s = TriSink()
        self._build_gripper(s, flange, tool, cols)
        V, F, C = s.arrays()
        dyn.set(gl3d.interleave(V, F, C, s.normals()))
        items = [(cv.links[link], gl3d.mat4(*poses[link])) for link in self.meshes.parts if link in poses]
        return items + [(dyn, gl3d.mat4())]

    def _gl_workspace(self, cv, f, fk):
        """Çalışma hacmi kesiti: kol düzleminde (r, yanal, z) bir kez üçgenlenir, J1 ile döndürülür."""
        sec = self._ws_section
        if sec is None:
            return
        if cv.ws is None or cv.ws[0] is not sec:
            half = sec.step / 2
            lat = float(self.model.lateral)
            meshes = []
            for runs in (sec.runs(), sec.runs(safe_only=True)):
                q = []
                for r, z0, z1 in runs:
                    a, b, c, d = ((r - half, lat, z0), (r + half, lat, z0), (r + half, lat, z1), (r - half, lat, z1))
                    q += [a, b, c, a, c, d]
                arr = np.zeros((len(q), 9), np.float32)
                if q:
                    arr[:, :3] = q
                    arr[:, 5] = 1.0
                meshes.append(gl3d.Mesh(arr))
            if cv.ws is not None:
                for old in cv.ws[1:]:
                    old.destroy()
            cv.ws = (sec, *meshes)
        u = fk.u
        R = np.stack([u, np.array([-u[1], u[0], 0.0]), np.array([0.0, 0.0, 1.0])], axis=1)
        model = gl3d.mat4(R)
        cv.draw_flat(f, cv.ws[1], model, (70 / 255, 130 / 255, 190 / 255, 46 / 255))
        cv.draw_flat(f, cv.ws[2], model, (90 / 255, 165 / 255, 225 / 255, 46 / 255))

    def _draw_solid(self, qp, sink, alpha, ss=2):
        """Üçgenleri z-tamponlu, piksel başına gölgeli çizer (raster.py) ve görüntüyü pencereye basar."""
        V, F, C = sink.arrays()
        if len(F) == 0:
            return
        # Hareket karesi (ss=1) büyük pencerede düşük çözünürlükte taranıp büyütülür: süre piksel sayısıyla
        # artar ve uzun kare jog tiklerini geciktirir. Keskin kare (ss=2) her zaman tam çözünürlükte.
        k = 1.0 if ss > 1 else min(1.0, math.sqrt(MOTION_PIXELS / max(1, self.width() * self.height())))
        w, hh = max(1, round(self.width() * k)), max(1, round(self.height() * k))
        h = (hh / 2) / math.tan(self._fov / 2)
        img, _ = raster.render(V, F, C, sink.normals(), self._eye(), self._basis(), h,
                               (w, hh), LIGHT, AMBIENT, ss=ss, alpha=alpha)
        buf = np.ascontiguousarray(img)
        qi = QImage(buf.data, buf.shape[1], buf.shape[0], buf.shape[1] * 4, QImage.Format.Format_RGBA8888_Premultiplied)
        if k < 1.0:
            qp.save()
            qp.setRenderHint(QPainter.SmoothPixmapTransform)
            qp.drawImage(QRectF(0, 0, self.width(), self.height()), qi)
            qp.restore()
        else:
            qp.drawImage(0, 0, qi)

    def _draw_grid(self, qp):
        n, step = 6, 80.0
        lines = []
        for i in range(-n, n + 1):
            lines.append([[-n * step, i * step, 0], [n * step, i * step, 0]])
            lines.append([[i * step, -n * step, 0], [i * step, n * step, 0]])
        pts = np.array(lines, float).reshape(-1, 3)
        scr, cz = self._project(pts)
        for k in range(0, len(scr), 2):
            if cz[k] > 1 and cz[k + 1] > 1:
                axis = abs(pts[k][0] - pts[k + 1][0]) > 1 and pts[k][1] == 0 or \
                    abs(pts[k][1] - pts[k + 1][1]) > 1 and pts[k][0] == 0
                qp.setPen(QPen(QColor(theme.GRID_AXIS) if axis else QColor(theme.GRID_LINE), 1))
                qp.drawLine(QPointF(*scr[k]), QPointF(*scr[k + 1]))

    def _draw_workspace(self, qp):
        """Erişilebilir hacmin kesiti: kolun şu anki düzleminde, r-z aralıkları olarak."""
        sec = self._ws_section
        if sec is None:
            return
        fk = self._vm().fk(self._disp)
        u = fk.u
        v = np.array([-u[1], u[0], 0.0])
        w = np.array([0.0, 0.0, 1.0])
        base = v * self.model.lateral
        half = sec.step / 2
        for runs, col in ((sec.runs(), QColor(70, 130, 190, 46)), (sec.runs(safe_only=True), QColor(90, 165, 225, 46))):
            qp.setPen(Qt.NoPen)
            qp.setBrush(col)
            P = []
            for r, z0, z1 in runs:
                P += [base + u * (r - half) + w * z0, base + u * (r + half) + w * z0,
                      base + u * (r + half) + w * z1, base + u * (r - half) + w * z1]
            if not P:
                continue
            scr, cz = self._project(np.array(P))
            for k in range(0, len(scr), 4):
                if np.all(cz[k:k + 4] > 1):
                    qp.drawPolygon(QPolygonF([QPointF(*scr[k + i]) for i in range(4)]))

    _BOX_FACES = ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
    _BOX_EDGES = ((0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7))

    def _draw_objects(self, qp):
        """Alınacak nesneler: yarı saydam kutu + kenarlar (erişilemiyorsa kırmızı). Önizlemede tutulan
        nesne uçla birlikte taşınır."""
        for n, (P, ok) in enumerate(self._objects):
            if n == 0 and self._carry is not None:
                P = P + self._carry
            scr, cz = self._project(P)
            if np.any(cz <= 1):
                continue
            base = QColor(theme.ALARM) if not ok else QColor(theme.ACCENT)
            fill = QColor(base)
            fill.setAlpha(55)
            qp.setPen(Qt.NoPen)
            qp.setBrush(fill)
            for face in sorted(self._BOX_FACES, key=lambda f: -float(np.mean(cz[list(f)]))):
                qp.drawPolygon(QPolygonF([QPointF(*scr[i]) for i in face]))
            edge = QColor(base)
            edge.setAlpha(220)
            qp.setPen(QPen(edge, 1.6))
            for a, b in self._BOX_EDGES:
                qp.drawLine(QPointF(*scr[a]), QPointF(*scr[b]))

    def _draw_path(self, qp):
        """Planlanan yol şeridi; çarpışan noktalar kırmızı."""
        if self._path is None or len(self._path) < 2:
            return
        scr, cz = self._project(self._path)
        col = QColor(107, 158, 219, 170)
        qp.setPen(QPen(col, 2.0, Qt.SolidLine, Qt.RoundCap))
        qp.setBrush(Qt.NoBrush)
        path = None
        for k in range(len(scr) - 1):
            if cz[k] > 1 and cz[k + 1] > 1:
                if path is None:
                    path = QPainterPath(QPointF(*scr[k]))
                path.lineTo(QPointF(*scr[k + 1]))
            else:
                if path is not None:
                    qp.drawPath(path)
                path = None
        if path is not None:
            qp.drawPath(path)
        if self._path_hits is not None and len(self._path_hits):
            hs, hz = self._project(self._path_hits)
            qp.setPen(QPen(QColor(theme.ALARM_HI), 1.6))
            qp.setBrush(QColor(theme.ALARM_HI))
            for k in range(len(hs)):
                if hz[k] > 1:
                    qp.drawEllipse(QPointF(*hs[k]), 3.0, 3.0)

    def _draw_point(self, qp):
        if self._point is None:
            return
        xyz, ok = self._point
        scr, cz = self._project(xyz[None, :])
        if cz[0] <= 1:
            return
        c = QColor(theme.OK_LED if ok else theme.ALARM)
        p = QPointF(*scr[0])
        qp.setPen(QPen(c, 2.0))
        qp.setBrush(Qt.NoBrush)
        if ok:
            qp.drawEllipse(p, 6, 6)
        else:
            for dx, dy in ((-6, -6), (-6, 6)):
                qp.drawLine(QPointF(p.x() + dx, p.y() + dy), QPointF(p.x() - dx, p.y() - dy))
            qp.drawEllipse(p, 8, 8)

    def _draw_shadow(self, qp, fk):
        pts = np.array([fk.base, fk.shoulder, fk.elbow, fk.tcp], float)
        pts[:, 2] = 0.0
        scr, cz = self._project(pts)
        if np.any(cz <= 1):
            return
        path = QPainterPath(QPointF(*scr[0]))
        for p in scr[1:]:
            path.lineTo(QPointF(*p))
        qp.setPen(QPen(QColor(0, 0, 0, 90), 26, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        qp.setBrush(Qt.NoBrush)
        qp.drawPath(path)

    def _draw_trail(self, qp):
        """Ucun son TRAIL_S saniyelik yolu: yeni kısım parlak ve kalın, eski kısım incelip söner."""
        if len(self._trail) < 2:
            return
        arr = np.array(self._trail)
        scr, cz = self._project(arr[:, :3])
        age = np.clip((time.monotonic() - arr[:, 3]) / TRAIL_S, 0.0, 1.0)
        n = len(scr)
        for k in range(n - 1):
            if cz[k] > 1 and cz[k + 1] > 1:
                life = 1.0 - float(age[k + 1])
                if life <= 0.0:
                    continue
                c = QColor(theme.ACCENT)
                c.setAlpha(int(230 * life))
                qp.setPen(QPen(c, 1.0 + 2.2 * life, Qt.SolidLine, Qt.RoundCap))
                qp.drawLine(QPointF(*scr[k]), QPointF(*scr[k + 1]))
        if cz[-1] > 1 and age[-1] < 0.5:
            head = QColor(theme.ACCENT_HI)
            head.setAlphaF(0.5 * (1.0 - float(age[-1]) * 2))
            qp.setPen(Qt.NoPen)
            qp.setBrush(head)
            qp.drawEllipse(QPointF(*scr[-1]), 6.0, 6.0)

    def _wp_color(self, k: int, n: int) -> QColor:
        """Sıra gradyanı: ilk nokta açık, son nokta koyu mavi (renk körü için numara da var)."""
        a, b = QColor(theme.TEXT_DIM), QColor(theme.ACCENT)
        t = k / max(1, n - 1)
        return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                      int(a.blue() + (b.blue() - a.blue()) * t))

    def _draw_waypoints(self, qp):
        """Programın tam yolu: noktalar numaralı daire, aradaki yol MoveJ'de kesikli eğri, MoveL'de düz çizgi;
        çalışan adım turuncu halkayla."""
        w = self._wps
        if w is None:
            return
        pts, n = w["points"], len(w["points"])
        for k, g in enumerate(w["segs"]):
            if g is None or len(g) < 2:
                continue
            scr, cz = self._project(g)
            c = self._wp_color(k, n)
            c.setAlpha(200)
            dash = Qt.DashLine if w["kinds"][k] == "MOVE_J" else Qt.SolidLine
            qp.setPen(QPen(c, 2.0, dash, Qt.RoundCap, Qt.RoundJoin))
            qp.setBrush(Qt.NoBrush)
            path = None
            for i in range(len(scr)):
                if cz[i] <= 1:
                    if path is not None:
                        qp.drawPath(path)
                    path = None
                    continue
                if path is None:
                    path = QPainterPath(QPointF(*scr[i]))
                else:
                    path.lineTo(QPointF(*scr[i]))
            if path is not None:
                qp.drawPath(path)
        scr, cz = self._project(pts)
        qp.setFont(QFont("Segoe UI", 8, QFont.Bold))
        r = 9.0
        for k in range(n):
            if cz[k] <= 1:
                continue
            p = QPointF(*scr[k])
            lbl = w["labels"][k]
            if w.get("active") == lbl:
                qp.setPen(QPen(QColor(theme.WARN), 2.5))
                qp.setBrush(Qt.NoBrush)
                qp.drawEllipse(p, r + 4, r + 4)
            c = self._wp_color(k, n)
            qp.setPen(QPen(QColor(theme.SUNKEN), 1.2))
            qp.setBrush(c)
            qp.drawEllipse(p, r, r)
            qp.setPen(QColor(theme.SUNKEN) if k < n / 2 else QColor(theme.TEXT_ON_ACCENT))
            qp.drawText(QRectF(p.x() - r, p.y() - r, 2 * r, 2 * r), Qt.AlignCenter, lbl)

    def _draw_triad(self, qp, fk):
        T = fk.tcp
        ex = T - fk.elbow
        ex = ex / max(1e-6, np.linalg.norm(ex))
        ey = np.cross([0, 0, 1.0], ex)
        if np.linalg.norm(ey) < 1e-6:
            ey = np.array([0, 1.0, 0])
        ey = ey / np.linalg.norm(ey)
        ez = np.cross(ex, ey)
        for d, col in ((ex, theme.AXIS_X), (ey, theme.AXIS_Y), (ez, theme.AXIS_Z)):
            scr, cz = self._project(np.array([T, T + d * 55]))
            if cz[0] > 1 and cz[1] > 1:
                qp.setPen(QPen(QColor(col), 2.2))
                qp.drawLine(QPointF(*scr[0]), QPointF(*scr[1]))

    def _draw_gizmo(self, qp):
        r, u, _ = self._basis()
        o = QPointF(34, self.height() - 52)
        qp.setFont(QFont("Segoe UI", 8, QFont.Bold))
        for vec, col, name in (((1, 0, 0), theme.AXIS_X, "X"), ((0, 1, 0), theme.AXIS_Y, "Y"), ((0, 0, 1), theme.AXIS_Z, "Z")):
            v = np.array(vec, float)
            p = QPointF(o.x() + 20 * float(v @ r), o.y() - 20 * float(v @ u))
            qp.setPen(QPen(QColor(col), 2))
            qp.drawLine(o, p)
            qp.drawText(QPointF(p.x() + 2, p.y() - 2), name)

    def _draw_hud(self, qp, fk):
        T = fk.tcp
        qp.setFont(QFont("Consolas", 9))
        qp.setPen(QColor(theme.TEXT_DIM))
        txt = f"TCP  X {T[0]:+6.0f}   Y {T[1]:+6.0f}   Z {T[2]:+6.0f} mm   ·   erişim {fk.reach:.0f} mm"
        qp.drawText(QRectF(70, self.height() - 26, self.width() - 80, 20), Qt.AlignLeft | Qt.AlignVCenter, txt)
        msg = None
        if self._preview is not None:
            msg = f"KURU KOŞU ÖNİZLEMESİ · %{100 * self.preview_progress():.0f} · komut gönderilmiyor"
        elif not self._connected:
            msg = "BAĞLI DEĞİL · son bilinen poz"
        elif not self._homed:
            msg = "REFERANS YOK · gösterilen poz doğrulanmadı"
        elif self.model.singularity(self._disp):
            msg = "TEKİLLİK · düz çizgi ve XYZ jog kapalı"
        if msg:
            qp.setFont(QFont("Segoe UI", 9, QFont.Bold))
            qp.setPen(QColor(theme.WARN if self._connected else theme.TEXT_FAINT))
            qp.drawText(QRectF(0, 12, self.width() - 12, 20), Qt.AlignRight | Qt.AlignVCenter, msg)
        if self._ghost is not None:
            g = self._vm().fk(self._ghost).tcp
            qp.setFont(QFont("Consolas", 9))
            qp.setPen(QColor(theme.OK_LED))
            qp.drawText(QRectF(0, 32, self.width() - 12, 20), Qt.AlignRight | Qt.AlignVCenter,
                        f"hedef  X {g[0]:+.0f}  Y {g[1]:+.0f}  Z {g[2]:+.0f}")
