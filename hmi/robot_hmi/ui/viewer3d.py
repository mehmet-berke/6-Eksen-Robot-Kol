"""Yazılımsal 3B dijital ikiz görüntüleyici (QPainter). OpenGL gerektirmez.

- Canlı eklem açılarını FK ile kurar ve motorlarla 1:1 çizer; telemetri adımlarını hafifçe yumuşatır.
- Hedef (ghost) önizleme, TCP izi, zemin ızgarası + gölge, TCP ekseni, eksen göstergesi.
- Yalnızca değişiklik olduğunda yeniden çizer (boşta CPU harcamaz).
- Fare: sol-sürükle yörünge, sağ/orta-sürükle kaydır, tekerlek yakınlaş, çift tık görünümü sıfırla.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

from ..kinematics import KinematicModel, load_model
from . import theme
from .scene3d import TriSink

C_BASE = (0.25, 0.28, 0.32)
C_LINK1 = (0.78, 0.81, 0.85)
C_LINK2 = (0.70, 0.74, 0.79)
C_JOINT = (0.32, 0.56, 0.80)
C_GHOST = (0.35, 0.80, 0.55)
LIGHT = np.array([0.35, -0.45, 0.82]); LIGHT = LIGHT / np.linalg.norm(LIGHT)
AMBIENT = 0.38

VIEWS = {"3B": (-55.0, 18.0), "Ön": (0.0, 4.0), "Yan": (-90.0, 4.0), "Üst": (-90.0, 85.0)}


class Viewer3D(QWidget):
    def __init__(self, model: Optional[KinematicModel] = None, show_buttons: bool = True):
        super().__init__()
        self.model = model or load_model()
        self.setMinimumSize(320, 260)
        self._disp = np.zeros(3)
        self._target = np.zeros(3)
        self._ghost: Optional[np.ndarray] = None
        self._trail: list[np.ndarray] = []
        self._connected = False
        self._homed = False
        self._dirty = True
        self.az, self.el = VIEWS["3B"]
        self.dist = 1250.0
        self.center = np.array([0.0, 0.0, 250.0])
        self._last = None
        self._fov = math.radians(40)
        self._timer = QTimer(self)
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
                b.clicked.connect(lambda _=False, n=name: self.set_view(n))
                lay.addWidget(b)
            bar.move(10, 10)
            bar.adjustSize()

    # ---- dışarıdan ----
    def set_model(self, model: KinematicModel):
        self.model = model
        self._trail.clear()
        self._dirty = True

    def set_angles(self, deg, connected: bool, homed: bool = True):
        t = np.asarray(deg, float)
        if not np.array_equal(t, self._target) or connected != self._connected or homed != self._homed:
            self._target = t
            self._connected, self._homed = connected, homed
            if not connected:
                self._trail.clear()
            self._dirty = True

    def set_ghost(self, deg):
        g = None if deg is None else np.asarray(deg, float)
        if (g is None) != (self._ghost is None) or (g is not None and not np.array_equal(g, self._ghost)):
            self._ghost = g
            self._dirty = True

    def clear_trail(self):
        self._trail.clear()
        self._dirty = True

    def set_view(self, name: str):
        self.az, self.el = VIEWS[name]
        self.dist = 1250.0
        self.center = np.array([0.0, 0.0, 250.0])
        self._dirty = True

    def reset_view(self):
        self.set_view("3B")

    def set_active(self, on: bool):
        (self._timer.start if on else self._timer.stop)()

    # ---- animasyon ----
    def _tick(self):
        d = self._target - self._disp
        if np.any(np.abs(d) > 0.01):
            self._disp = self._disp + d * 0.55
            self._dirty = True
        elif np.any(d != 0):
            self._disp = self._target.copy()
            self._dirty = True
        if self._dirty:
            if self._connected:
                t = self.model.fk(self._disp).tcp
                if not self._trail or np.linalg.norm(t - self._trail[-1]) > 2.0:
                    self._trail.append(t)
                    if len(self._trail) > 160:
                        self._trail.pop(0)
            self._dirty = False
            self.update()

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

    def mouseReleaseEvent(self, e):
        self._last = None

    def wheelEvent(self, e):
        self.dist = max(300, min(3000, self.dist * (0.9 if e.angleDelta().y() > 0 else 1.11)))
        self._dirty = True

    def resizeEvent(self, e):
        self._dirty = True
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
        s = TriSink()
        fk = self.model.fk(deg)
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
        s.cylinder(E, T, 17, l2, seg=seg)                                 # ön kol
        ext = (T - E) / max(1e-6, np.linalg.norm(T - E))
        s.cylinder(T, T + ext * 24, 11, jc, seg=16)                       # uç / flanş
        return s, fk

    # ---- çizim ----
    def paintEvent(self, _):
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        g = QRadialGradient(self.width() * 0.5, self.height() * 0.35, max(self.width(), self.height()) * 0.8)
        g.setColorAt(0, QColor("#1b1f25"))
        g.setColorAt(1, QColor(theme.BG2))
        qp.fillRect(self.rect(), g)
        self._draw_grid(qp)
        fk_now = self.model.fk(self._disp)
        self._draw_shadow(qp, fk_now)
        if self._ghost is not None:
            gs, _ = self._build(self._ghost, (C_GHOST,) * 4, seg=14)
            self._draw_tris(qp, gs, alpha=60, cull=True, outline=False)
        rs, fk = self._build(self._disp, (C_BASE, C_LINK1, C_LINK2, C_JOINT))
        self._draw_tris(qp, rs, alpha=255 if (self._connected and self._homed) else 200, cull=True)
        self._draw_trail(qp)
        self._draw_triad(qp, fk)
        self._draw_gizmo(qp)
        self._draw_hud(qp, fk)

    def _draw_tris(self, qp, sink, alpha, cull, outline=True):
        V, F, C = sink.arrays()
        if len(F) == 0:
            return
        scr, cz = self._project(V)
        v0, v1, v2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        nrm = np.cross(v1 - v0, v2 - v0)
        nl = np.linalg.norm(nrm, axis=1, keepdims=True)
        nl[nl == 0] = 1
        nrm = nrm / nl
        cen = (v0 + v1 + v2) / 3
        depth = (cz[F[:, 0]] + cz[F[:, 1]] + cz[F[:, 2]]) / 3
        view = self._eye() - cen
        view = view / np.linalg.norm(view, axis=1, keepdims=True)
        facing = np.sum(nrm * view, axis=1)
        vis = depth > 1.0
        if cull:
            vis &= facing > -0.02
        idx = np.where(vis)[0]
        idx = idx[np.argsort(-depth[idx])]
        diff = np.clip(np.sum(nrm * LIGHT, axis=1), 0, 1)
        spec = np.clip(facing, 0, 1) ** 24 * 0.25
        shade = np.clip(AMBIENT + (1 - AMBIENT) * diff + spec, 0, 1.15)
        cols = np.clip(C * shade[:, None], 0, 1) * 255
        for i in idx:
            a, b, c = F[i]
            col = QColor(int(cols[i, 0]), int(cols[i, 1]), int(cols[i, 2]), alpha)
            qp.setBrush(col)
            qp.setPen(QPen(col, 0.8) if outline else Qt.NoPen)       # komşu üçgenler arası çizgiyi kapatır
            qp.drawPolygon(QPolygonF([QPointF(*scr[a]), QPointF(*scr[b]), QPointF(*scr[c])]))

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
                qp.setPen(QPen(QColor(62, 70, 80) if axis else QColor(40, 45, 52), 1))
                qp.drawLine(QPointF(*scr[k]), QPointF(*scr[k + 1]))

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
        if len(self._trail) < 2:
            return
        scr, cz = self._project(np.array(self._trail))
        n = len(scr)
        for k in range(n - 1):
            if cz[k] > 1 and cz[k + 1] > 1:
                c = QColor(theme.ACCENT)
                c.setAlpha(int(40 + 200 * k / n))
                qp.setPen(QPen(c, 2))
                qp.drawLine(QPointF(*scr[k]), QPointF(*scr[k + 1]))

    def _draw_triad(self, qp, fk):
        T = fk.tcp
        ex = T - fk.elbow
        ex = ex / max(1e-6, np.linalg.norm(ex))
        ey = np.cross([0, 0, 1.0], ex)
        if np.linalg.norm(ey) < 1e-6:
            ey = np.array([0, 1.0, 0])
        ey = ey / np.linalg.norm(ey)
        ez = np.cross(ex, ey)
        for d, col in ((ex, "#e07a7a"), (ey, "#7ad08a"), (ez, "#7aa8e0")):
            scr, cz = self._project(np.array([T, T + d * 55]))
            if cz[0] > 1 and cz[1] > 1:
                qp.setPen(QPen(QColor(col), 2.2))
                qp.drawLine(QPointF(*scr[0]), QPointF(*scr[1]))

    def _draw_gizmo(self, qp):
        r, u, _ = self._basis()
        o = QPointF(34, self.height() - 52)
        qp.setFont(QFont("Segoe UI", 8, QFont.Bold))
        for vec, col, name in (((1, 0, 0), "#e07a7a", "X"), ((0, 1, 0), "#7ad08a", "Y"), ((0, 0, 1), "#7aa8e0", "Z")):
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
        if not self._connected:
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
            g = self.model.fk(self._ghost).tcp
            qp.setFont(QFont("Consolas", 9))
            qp.setPen(QColor("#7fd6a0"))
            qp.drawText(QRectF(0, 32, self.width() - 12, 20), Qt.AlignRight | Qt.AlignVCenter,
                        f"hedef  X {g[0]:+.0f}  Y {g[1]:+.0f}  Z {g[2]:+.0f}")
