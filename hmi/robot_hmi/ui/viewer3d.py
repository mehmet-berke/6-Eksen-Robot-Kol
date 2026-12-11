"""Yazılımsal 3B dijital ikiz görüntüleyici (QPainter). OpenGL gerektirmez.

- Canlı eklem açılarını okur, FK ile kolu kurar ve motorlarla 1:1 çizer.
- Akıcılık için 60 FPS; telemetri 50 Hz adımlarını hafifçe yumuşatır.
- Hedef (ghost) önizleme, TCP ucu izi (trajectory), zemin ızgarası, TCP ekseni.
- Fare: sol-sürükle yörünge, sağ/orta-sürükle kaydır, tekerlek yakınlaş.
- assets/meshes/ içinde STL varsa parametrik iskeleti onlarla kaplar (gelecekte).
"""
from __future__ import annotations
import math
import numpy as np
from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..kinematics import KinematicModel, load_model
from . import theme
from .scene3d import TriSink

# Renkler (0..1), nötr çelik tonları
C_BASE = (0.26, 0.29, 0.33)
C_LINK1 = (0.52, 0.57, 0.63)
C_LINK2 = (0.46, 0.51, 0.57)
C_JOINT = (0.37, 0.62, 0.84)       # çelik mavisi aksan
C_GHOST = (0.55, 0.78, 0.55)
LIGHT = np.array([0.35, 0.45, 0.82]); LIGHT = LIGHT / np.linalg.norm(LIGHT)
AMBIENT = 0.34


class Viewer3D(QWidget):
    picked = Signal()

    def __init__(self, model: KinematicModel | None = None):
        super().__init__()
        self.model = model or load_model()
        self.setMinimumSize(360, 300)
        self.setMouseTracking(False)
        self._disp = np.zeros(3)          # gösterilen açılar (derece)
        self._target = np.zeros(3)        # hedeflenen (telemetri) açılar
        self._ghost: np.ndarray | None = None
        self._trail: list[np.ndarray] = []
        self._connected = False
        # kamera
        self.az = -55.0
        self.el = 18.0
        self.dist = 1180.0
        self.center = np.array([0.0, 0.0, 235.0])
        self._last = None
        self._fov = math.radians(42)
        self._timer = QTimer(self); self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick); self._timer.start()

    # ---- dışarıdan ----
    def set_angles(self, deg, connected: bool):
        self._target = np.asarray(deg, float)
        self._connected = connected
        if not connected:
            self._trail.clear()

    def set_ghost(self, deg):
        self._ghost = None if deg is None else np.asarray(deg, float)

    def reset_view(self):
        self.az, self.el, self.dist = -55.0, 18.0, 1180.0
        self.center = np.array([0.0, 0.0, 235.0])
        self.update()

    # ---- animasyon ----
    def _tick(self):
        d = self._target - self._disp
        if np.any(np.abs(d) > 0.02):
            self._disp = self._disp + d * 0.6          # hafif yumuşatma (~1 kare)
        else:
            self._disp = self._target.copy()
        if self._connected:
            t = self.model.fk(self._disp).tcp
            if not self._trail or np.linalg.norm(t - self._trail[-1]) > 2.0:
                self._trail.append(t)
                if len(self._trail) > 140:
                    self._trail.pop(0)
        self.update()

    # ---- fare ----
    def mousePressEvent(self, e):
        self._last = e.position()

    def mouseMoveEvent(self, e):
        if self._last is None:
            return
        p = e.position(); dx = p.x() - self._last.x(); dy = p.y() - self._last.y()
        self._last = p
        if e.buttons() & Qt.LeftButton:
            self.az = (self.az + dx * 0.4) % 360
            self.el = max(-85, min(85, self.el - dy * 0.4))
        elif e.buttons() & (Qt.RightButton | Qt.MiddleButton):
            r, u, _ = self._basis()
            self.center = self.center - r * dx * self.dist * 0.0012 + u * dy * self.dist * 0.0012
        self.update()

    def mouseReleaseEvent(self, e):
        self._last = None

    def wheelEvent(self, e):
        self.dist = max(260, min(2600, self.dist * (0.88 if e.angleDelta().y() > 0 else 1.14)))
        self.update()

    # ---- kamera ----
    def _eye(self):
        a = math.radians(self.az); el = math.radians(self.el)
        d = np.array([math.cos(el) * math.cos(a), math.cos(el) * math.sin(a), math.sin(el)])
        return self.center + d * self.dist

    def _basis(self):
        eye = self._eye()
        f = self.center - eye; f = f / np.linalg.norm(f)
        r = np.cross(f, [0, 0, 1.0]); r = r / np.linalg.norm(r)
        u = np.cross(r, f)
        return r, u, f

    def _project(self, P):
        """Dünya noktaları (N,3) -> ekran (N,2), kamera derinliği (N,)."""
        eye = self._eye(); r, u, f = self._basis()
        rel = P - eye
        cz = rel @ f
        cx = rel @ r
        cy = rel @ u
        h = self.height(); w = self.width()
        focal = (h / 2) / math.tan(self._fov / 2)
        safe = np.where(np.abs(cz) < 1e-3, 1e-3, cz)
        sx = w / 2 + focal * cx / safe
        sy = h / 2 - focal * cy / safe
        return np.stack([sx, sy], 1), cz

    # ---- robot geometrisi ----
    def _build(self, deg, cols):
        s = TriSink()
        fk = self.model.fk(deg)
        O, S, E, T, u = fk.base, fk.shoulder, fk.elbow, fk.tcp, fk.u
        w = np.array([0, 0, 1.0])
        m = np.cross(u, w);
        if np.linalg.norm(m) < 1e-6:
            m = np.array([0, -1.0, 0])
        m = m / np.linalg.norm(m)
        base_c, l1, l2, jc = cols
        s.cylinder(O, O + w * 26, 62, base_c, seg=30)            # taban plakası
        s.cylinder(O + w * 20, S - w * 6, 22, base_c, seg=22)    # taban kolonu (J1 ile döner)
        s.cylinder(S - m * 24, S + m * 24, 27, jc, seg=22)       # J2 ekseni gövdesi
        s.cylinder(S, E, 18, l1, seg=20)                          # üst kol
        s.cylinder(E - m * 20, E + m * 20, 22, jc, seg=20)       # J3 ekseni gövdesi
        s.cylinder(E, T, 14, l2, seg=18)                          # ön kol
        s.cylinder(T, T + (T - E) / max(1e-6, np.linalg.norm(T - E)) * 26, 9, jc, seg=16)  # uç
        return s, fk

    # ---- çizim ----
    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.fillRect(self.rect(), QColor(theme.BG2))
        self._draw_grid(qp)

        if self._ghost is not None:
            gs, _ = self._build(self._ghost, (C_GHOST, C_GHOST, C_GHOST, C_GHOST))
            self._draw_tris(qp, gs, alpha=70, cull=False)

        rs, fk = self._build(self._disp, (C_BASE, C_LINK1, C_LINK2, C_JOINT))
        self._draw_tris(qp, rs, alpha=255, cull=True)

        self._draw_trail(qp)
        self._draw_triad(qp, fk)
        self._draw_hud(qp, fk)

    def _draw_tris(self, qp, sink, alpha, cull):
        V, F, C = sink.arrays()
        if len(F) == 0:
            return
        scr, cz = self._project(V)
        tri = F
        v0, v1, v2 = V[tri[:, 0]], V[tri[:, 1]], V[tri[:, 2]]
        nrm = np.cross(v1 - v0, v2 - v0)
        nl = np.linalg.norm(nrm, axis=1, keepdims=True); nl[nl == 0] = 1
        nrm = nrm / nl
        cen = (v0 + v1 + v2) / 3
        depth = (cz[tri[:, 0]] + cz[tri[:, 1]] + cz[tri[:, 2]]) / 3
        eye = self._eye()
        view = eye - cen; view = view / np.linalg.norm(view, axis=1, keepdims=True)
        facing = np.sum(nrm * view, axis=1)
        vis = depth > 1.0
        if cull:
            vis &= facing > -0.05
        idx = np.where(vis)[0]
        idx = idx[np.argsort(-depth[idx])]            # uzaktan yakına (ressam algoritması)
        shade = AMBIENT + (1 - AMBIENT) * np.clip(np.abs(np.sum(nrm * LIGHT, axis=1)), 0, 1)
        sp = scr
        for i in idx:
            a, b, c = tri[i]
            col = C[i] * shade[i]
            qc = QColor(int(col[0] * 255), int(col[1] * 255), int(col[2] * 255), alpha)
            poly = QPolygonF([QPointF(*sp[a]), QPointF(*sp[b]), QPointF(*sp[c])])
            qp.setPen(Qt.NoPen); qp.setBrush(qc)
            qp.drawPolygon(poly)

    def _draw_grid(self, qp):
        n, step = 6, 80.0
        lines = []
        for i in range(-n, n + 1):
            lines.append([[-n * step, i * step, 0], [n * step, i * step, 0]])
            lines.append([[i * step, -n * step, 0], [i * step, n * step, 0]])
        pts = np.array(lines).reshape(-1, 3)
        scr, cz = self._project(pts)
        qp.setPen(QPen(QColor(52, 58, 66), 1))
        for k in range(0, len(scr), 2):
            if cz[k] > 1 and cz[k + 1] > 1:
                qp.drawLine(QPointF(*scr[k]), QPointF(*scr[k + 1]))

    def _draw_trail(self, qp):
        if len(self._trail) < 2:
            return
        pts = np.array(self._trail)
        scr, cz = self._project(pts)
        qp.setPen(QPen(QColor(theme.ACCENT), 2))
        for k in range(len(scr) - 1):
            if cz[k] > 1 and cz[k + 1] > 1:
                qp.drawLine(QPointF(*scr[k]), QPointF(*scr[k + 1]))

    def _draw_triad(self, qp, fk):
        T = fk.tcp
        ex = (T - fk.elbow); ex = ex / max(1e-6, np.linalg.norm(ex))
        ez = np.array([0, 0, 1.0]); ey = np.cross(ez, ex);
        if np.linalg.norm(ey) < 1e-6: ey = np.array([0, 1.0, 0])
        ey = ey / np.linalg.norm(ey); ez = np.cross(ex, ey)
        axes = [(ex, "#d98a8a"), (ey, "#8ad98a"), (ez, "#8aa8d9")]
        for d, col in axes:
            seg = np.array([T, T + d * 55])
            scr, cz = self._project(seg)
            if cz[0] > 1 and cz[1] > 1:
                qp.setPen(QPen(QColor(col), 2))
                qp.drawLine(QPointF(*scr[0]), QPointF(*scr[1]))

    def _draw_hud(self, qp, fk):
        T = fk.tcp
        qp.setPen(QColor(theme.TEXT_DIM))
        qp.drawText(10, self.height() - 12,
                    f"TCP  X {T[0]:+.0f}  Y {T[1]:+.0f}  Z {T[2]:+.0f} mm   ·   "
                    f"erişim {fk.reach:.0f} mm")
        if not self._connected:
            qp.setPen(QColor(theme.TEXT_FAINT))
            qp.drawText(10, 18, "bağlı değil — son/sıfır poz")
