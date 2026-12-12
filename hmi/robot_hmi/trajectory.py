"""Domain: MoveL planlayıcı ve XYZ jog hızı. Saf (numpy), I/O yok.

MoveL: TCP düz çizgide gider. Yol ~1 mm'lik örneklenir, her noktada analitik IK (aynı duruş dalında) çözülür,
hız profili eklem hız/ivme limitlerine göre ileri-geri geçişle bulunur, sonra sabit dt ile örneklenir.
Cihaz noktaları Hermite ile ara değerler (firmware TRAJ/TP/TRUN).
"""
from __future__ import annotations

import math
from typing import NamedTuple, Optional, Sequence

import numpy as np

from .config import (JOG_PERIOD_S, JOG_TTL_MS, JOINTS, LINEAR_MAX_MM_S, TRAJ_DT_MS, TRAJ_MAX_POINTS, XYZ_JOG_MAX_MM_S)
from .kinematics import KinematicModel

VMAX = np.array([j.max_vel for j in JOINTS])
AMAX = np.array([j.max_acc for j in JOINTS])
LO = np.array([j.min_deg for j in JOINTS])
HI = np.array([j.max_deg for j in JOINTS])


class LinearPlan(NamedTuple):
    ok: bool
    reason: str = ""
    points: Optional[np.ndarray] = None      # (n,3) motor açıları, derece
    dt_ms: int = TRAJ_DT_MS
    length: float = 0.0                      # mm

    @property
    def duration(self) -> float:
        return 0.0 if self.points is None else (len(self.points) - 1) * self.dt_ms / 1000.0


def _fail(why: str) -> LinearPlan:
    return LinearPlan(False, why)


def plan_linear(m: KinematicModel, q0: Sequence[float], target_xyz: Sequence[float], speed_pct: int) -> LinearPlan:
    q0 = np.asarray(q0, float)
    p1 = np.asarray(target_xyz, float)
    if p1.shape != (3,) or not np.all(np.isfinite(p1)):
        return _fail("Geçersiz hedef")
    p0 = m.tcp(q0)
    L = float(np.linalg.norm(p1 - p0))
    if L < 0.05:
        return LinearPlan(True, "", np.array([q0]), length=L)
    sing = m.singularity(q0)
    if sing:
        return _fail(sing)
    n = int(min(2000, max(60, math.ceil(L))))
    branch = m.branch(q0)
    near = float(m.to_model(q0)[0])
    sign = np.array([j.sign for j in m.maps])
    off = np.array([j.offset_deg for j in m.maps])

    def solve(s: np.ndarray) -> np.ndarray:
        q = m.ik_branch(p0 + (p1 - p0) * (s / L)[:, None], branch, near)
        return np.degrees(q) * sign + off

    s = np.linspace(0.0, L, n + 1)
    Q = solve(s)
    bad = np.isnan(Q).any(axis=1)
    if bad.any():
        return _fail(f"Düz çizgi erişim dışına çıkıyor ({s[int(np.argmax(bad))]:.0f}. mm)")
    for i, j in enumerate(JOINTS):
        if Q[:, i].min() < j.min_deg - 1e-6 or Q[:, i].max() > j.max_deg + 1e-6:
            return _fail(f"Düz çizgide {j.key} limiti aşılıyor; MoveJ deneyin")
    h0 = m.min_height(q0)
    for q in Q[1:]:
        why = m.singularity(q)
        if why:
            return _fail("Düz çizgi tekillikten geçiyor; MoveJ deneyin")
        h = m.min_height(q)
        if h < m.floor_z + m.clearance and h < h0 - 1e-6:
            return _fail(f"Yol zemine çarpar (en düşük nokta {h:.0f} mm)")
    if np.linalg.norm(m.tcp(Q[-1]) - p1) > 0.5:
        return _fail("Ters kinematik doğrulaması başarısız")

    # hız profili: v² düzleminde ileri-geri geçiş
    k = max(0.1, speed_pct / 100.0)
    ds = L / n
    d1 = np.abs(np.gradient(Q, ds, axis=0)) + 1e-9
    d2 = np.abs(np.gradient(np.gradient(Q, ds, axis=0), ds, axis=0)) + 1e-12
    v2 = np.minimum(np.min(VMAX * k / d1, axis=1), LINEAR_MAX_MM_S * k) ** 2
    v2 = np.minimum(v2, np.min(0.4 * AMAX * k / d2, axis=1))
    acc = np.min(0.5 * AMAX * k / d1, axis=1)
    acc = np.minimum(acc[:-1], acc[1:])
    v2[0] = v2[-1] = 0.0
    for i in range(n):
        v2[i + 1] = min(v2[i + 1], v2[i] + 2 * acc[i] * ds)
    for i in range(n - 1, -1, -1):
        v2[i] = min(v2[i], v2[i + 1] + 2 * acc[i] * ds)
    v = np.sqrt(v2)
    t = np.concatenate([[0.0], np.cumsum(2 * ds / (v[:-1] + v[1:]))])

    stretch = 1.0
    for _ in range(12):
        T = t[-1] * stretch
        dt_ms = TRAJ_DT_MS
        while T * 1000 / dt_ms + 2 > TRAJ_MAX_POINTS:
            dt_ms += 10
            if dt_ms > 100:
                return _fail("Yol bu hızda çok uzun sürüyor; hız çarpanını artırın")
        cnt = max(2, int(math.ceil(T * 1000 / dt_ms)))
        tk = np.linspace(0.0, t[-1], cnt + 1)
        c = np.clip(np.searchsorted(t, tk, side="right") - 1, 0, n - 1)
        tau = tk - t[c]
        a = (v2[c + 1] - v2[c]) / (2 * ds)
        pts = solve(np.clip(s[c] + v[c] * tau + 0.5 * a * tau * tau, 0.0, L))
        pts[0] = q0
        if _within_dynamics(pts, dt_ms, k):
            return LinearPlan(True, "", pts, dt_ms, L)
        stretch *= 1.1
    return _fail("Yol eklem hızlarını aşıyor; MoveJ deneyin")


def _within_dynamics(pts: np.ndarray, dt_ms: int, k: float) -> bool:
    dt = dt_ms / 1000.0
    step = np.diff(pts, axis=0)
    full = np.concatenate([np.zeros((1, 3)), step, np.zeros((1, 3))])
    return bool(np.all(np.abs(step) / dt <= VMAX * k * 1.01)
                and np.all(np.abs(np.diff(full, axis=0)) / dt ** 2 <= AMAX * max(k, 0.25) * 1.05))


class JogPlan(NamedTuple):
    ok: bool
    reason: str = ""
    frac: tuple = (0.0, 0.0, 0.0)            # eklem hızları, hız çarpanlı azaminin oranı (-1..1)


def plan_xyz_jog(m: KinematicModel, q: Sequence[float], direction: np.ndarray, line_origin: np.ndarray,
                 speed_pct: int) -> JogPlan:
    """TCP'yi 'direction' birim yönünde süren eklem hızları; çizgiden sapmayı geri besler."""
    q = np.asarray(q, float)
    why = m.singularity(q)
    if why:
        return JogPlan(False, why)
    k = max(0.1, speed_pct / 100.0)
    speed = XYZ_JOG_MAX_MM_S * k
    p = m.tcp(q)
    along = line_origin + direction * float((p - line_origin) @ direction)
    corr = 2.0 * (along - p)
    c = float(np.linalg.norm(corr))
    if c > 0.4 * speed:
        corr *= 0.4 * speed / c
    qd = np.linalg.solve(m.jacobian(q), speed * direction + corr)        # derece/s
    frac = qd / (VMAX * k)
    peak = float(np.max(np.abs(frac)))
    if peak > 1.0:
        frac, qd = frac / peak, qd / peak
        if peak > 8.0:
            return JogPlan(False, "Tekilliğe çok yakın: bu yönde gidilemiyor, eklem jog kullanın")
    ahead = q + qd * (JOG_TTL_MS / 1000.0 + JOG_PERIOD_S + np.abs(qd) / (2 * AMAX))
    for i, j in enumerate(JOINTS):
        if (ahead[i] > HI[i] and qd[i] > 0) or (ahead[i] < LO[i] and qd[i] < 0):
            return JogPlan(False, f"{j.key} limitine ulaşıldı")
    if m.hits_floor(ahead) and m.min_height(ahead) < m.min_height(q) - 1e-6:
        return JogPlan(False, "Zemine yaklaşıyor (çarpışma koruması)")
    why = m.singularity(ahead)
    if why:
        return JogPlan(False, why)
    return JogPlan(True, "", tuple(float(f) for f in frac))
