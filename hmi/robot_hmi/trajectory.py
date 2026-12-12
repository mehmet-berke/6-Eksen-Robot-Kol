"""Domain: yörünge planlayıcı (MoveL, blendli zincir, eklem uzayı) ve XYZ jog hızı. Saf numpy, I/O yok.

Ortak akış (plan_linear / plan_joint aynı boru hattını kullanır):
  1. Yol geometrisi: Kartezyen düz çizgi ya da köşeleri yuvarlatılmış (blend) çoklu çizgi; eklem
     uzayında aynısı eklem açılarıyla. Köşe yuvarlatma ikinci derece Bezier: ivme süreksizliği olmaz.
  2. Yol eşit s aralığında örneklenir, Kartezyen yolda her noktada analitik IK (aynı duruş dalında).
  3. Limit, tekillik, zemin ve IK artığı denetimi.
  4. Zaman parametrelendirme: eklem hız/ivme limitlerine göre ileri-geri geçiş (yamuk profil), ardından
     **S-curve**: yol parametresi s(t) iki kez hareketli ortalamadan geçer. Filtre s'ye uygulandığı için
     geometri birebir korunur, yalnız zamanlama yumuşar; ivme sürekli olur, jerk sınırlanır (daha az titreşim).
  5. Sabit dt ile örneklenip firmware'e nokta listesi olarak gider (TRAJ/TP/TRUN).
"""
from __future__ import annotations

import math
from typing import NamedTuple, Optional, Sequence

import numpy as np

from .config import (ACC_RISE_S, BLEND_MAX_FRAC, JOG_PERIOD_S, JOG_TTL_MS, JOINTS, LINEAR_MAX_MM_S,
                     TRAJ_DT_MS, TRAJ_MAX_POINTS, XYZ_JOG_MAX_MM_S)
from .kinematics import KinematicModel

VMAX = np.array([j.max_vel for j in JOINTS])
AMAX = np.array([j.max_acc for j in JOINTS])
LO = np.array([j.min_deg for j in JOINTS])
HI = np.array([j.max_deg for j in JOINTS])

PATH_STEP_MM = 1.0          # Kartezyen yol örnekleme adımı
PATH_STEP_DEG = 0.5         # eklem uzayı yol örnekleme adımı
PATH_MAX_SAMPLES = 4000


class LinearPlan(NamedTuple):
    ok: bool
    reason: str = ""
    points: Optional[np.ndarray] = None      # (n,3) motor açıları, derece
    dt_ms: int = TRAJ_DT_MS
    length: float = 0.0                      # mm (kind 'L') veya derece (kind 'J')
    kind: str = "L"                           # 'L' = düz çizgi/Kartezyen, 'J' = eklem uzayı
    wp_s: tuple = ()                           # ara noktaların yol üzerindeki s değerleri

    @property
    def duration(self) -> float:
        return 0.0 if self.points is None else (len(self.points) - 1) * self.dt_ms / 1000.0

    @property
    def unit(self) -> str:
        return "mm" if self.kind == "L" else "°"


def _fail(why: str) -> LinearPlan:
    return LinearPlan(False, why)


# --------------------------------------------------------------------------- yol geometrisi
def _blended_polyline(P: np.ndarray, blends: Sequence[float], step: float) -> tuple:
    """Köşeleri yuvarlatılmış çoklu çizgi. P: (m,d) ara noktalar, blends: her ara nokta için yarıçap.

    Döner: (örnekler (n,d), ara noktaların s değerleri). İlk ve son nokta tam korunur.
    """
    P = np.asarray(P, float)
    segs = np.linalg.norm(np.diff(P, axis=0), axis=1)
    m = len(P)
    r = np.zeros(m)
    for i in range(1, m - 1):
        b = max(0.0, float(blends[i]) if i < len(blends) else 0.0)
        r[i] = min(b, BLEND_MAX_FRAC * segs[i - 1], BLEND_MAX_FRAC * segs[i])
    pieces: list[np.ndarray] = [P[0][None, :]]
    wp_s = [0.0]
    cur = P[0]
    for i in range(1, m):
        if i == m - 1 or r[i] <= 1e-9:                       # köşede tam dur
            pieces.append(_sample_line(cur, P[i], step)[1:])
            wp_s.append(-1.0)                                # s sonra hesaplanır
            cur = P[i]
            continue
        u_in = (P[i] - P[i - 1]) / segs[i - 1]
        u_out = (P[i + 1] - P[i]) / segs[i]
        A, B = P[i] - u_in * r[i], P[i] + u_out * r[i]
        pieces.append(_sample_line(cur, A, step)[1:])
        pieces.append(_sample_bezier(A, P[i], B, step)[1:])
        wp_s.append(-1.0)
        cur = B
    S = np.concatenate(pieces, axis=0)
    # kaba örneklerden ara nokta s değerleri: her ara noktaya en yakın örneğin yol uzunluğu
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(S, axis=0), axis=1))])
    idx = [int(np.argmin(np.linalg.norm(S - p, axis=1))) for p in P]
    return S, tuple(float(s[i]) for i in idx)


def _sample_line(a: np.ndarray, b: np.ndarray, step: float) -> np.ndarray:
    n = max(1, int(math.ceil(float(np.linalg.norm(b - a)) / step)))
    t = np.linspace(0.0, 1.0, n + 1)[:, None]
    return a + (b - a) * t


def _sample_bezier(a: np.ndarray, c: np.ndarray, b: np.ndarray, step: float) -> np.ndarray:
    approx = float(np.linalg.norm(c - a) + np.linalg.norm(b - c))
    n = max(2, int(math.ceil(approx / step)))
    t = np.linspace(0.0, 1.0, n + 1)[:, None]
    return (1 - t) ** 2 * a + 2 * (1 - t) * t * c + t ** 2 * b


def _uniform(S: np.ndarray, step: float) -> tuple:
    """Yolu eşit s aralığına yeniden örnekler. Döner: (örnekler (n+1,d), s (n+1,), ds)."""
    d = np.linalg.norm(np.diff(S, axis=0), axis=1)
    s0 = np.concatenate([[0.0], np.cumsum(d)])
    L = float(s0[-1])
    if L < 1e-9:
        return S[:1], np.zeros(1), 0.0
    n = int(min(PATH_MAX_SAMPLES, max(40, math.ceil(L / step))))
    s = np.linspace(0.0, L, n + 1)
    out = np.stack([np.interp(s, s0, S[:, i]) for i in range(S.shape[1])], axis=1)
    return out, s, L / n


# --------------------------------------------------------------------------- zaman parametrelendirme
def _time_grid(Q: np.ndarray, ds: float, k: float, vcap: Optional[float]) -> tuple:
    """Yamuk hız profili (v², ileri-geri geçiş). Döner: (t (n+1,), s_of_t fonksiyonu için v, v2, acc)."""
    n = len(Q) - 1
    d1 = np.abs(np.gradient(Q, ds, axis=0)) + 1e-9
    d2 = np.abs(np.gradient(np.gradient(Q, ds, axis=0), ds, axis=0)) + 1e-12
    v2 = np.min(VMAX * k / d1, axis=1) ** 2
    if vcap is not None:
        v2 = np.minimum(v2, (vcap * k) ** 2)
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
    return t, v, v2, acc


def _s_of_t(t: np.ndarray, s: np.ndarray, v: np.ndarray, v2: np.ndarray, ds: float,
            tk: np.ndarray) -> np.ndarray:
    n = len(s) - 1
    c = np.clip(np.searchsorted(t, tk, side="right") - 1, 0, n - 1)
    tau = tk - t[c]
    a = (v2[c + 1] - v2[c]) / (2 * ds)
    return np.clip(s[c] + v[c] * tau + 0.5 * a * tau * tau, s[0], s[-1])


def _smooth(x: np.ndarray, w: int) -> np.ndarray:
    """Sıfır fazlı hareketli ortalama (kenarlar sabit uzatılır)."""
    if w < 1:
        return x
    ker = np.ones(2 * w + 1) / (2 * w + 1)
    xp = np.concatenate([np.full(w, x[0]), x, np.full(w, x[-1])])
    return np.convolve(xp, ker, mode="valid")


def _scurve(sk: np.ndarray, w: int, L: float) -> np.ndarray:
    """s(t)'yi S-curve'e çevirir: başa/sona durma payı eklenip iki kez yumuşatılır."""
    if w < 1:
        return sk
    ext = np.concatenate([np.zeros(w), sk, np.full(w, L)])
    ext = _smooth(_smooth(ext, w), w)
    ext[0], ext[-1] = 0.0, L
    return np.clip(ext, 0.0, L)


def _finish(solve, s: np.ndarray, ds: float, k: float, vcap: Optional[float], q0: np.ndarray,
            kind: str, wp_s: tuple) -> LinearPlan:
    """Zaman profilini kur, dt ızgarasına örnekle, dinamikleri doğrula."""
    Q = solve(s)
    L = float(s[-1])
    t, v, v2, acc = _time_grid(Q, ds, k, vcap)
    stretch = 1.0
    for _ in range(14):
        T = t[-1] * stretch
        dt_ms = TRAJ_DT_MS
        w = max(1, int(round(ACC_RISE_S / (dt_ms / 1000.0))))
        while (T + 2 * ACC_RISE_S) * 1000 / dt_ms + 2 * w + 3 > TRAJ_MAX_POINTS:
            dt_ms += 10
            w = max(1, int(round(ACC_RISE_S / (dt_ms / 1000.0))))
            if dt_ms > 100:
                return _fail("Yol bu hızda çok uzun sürüyor; hız çarpanını artırın")
        cnt = max(2, int(math.ceil(T * 1000 / dt_ms)))
        tk = np.linspace(0.0, t[-1], cnt + 1)
        sk = _scurve(_s_of_t(t, s, v, v2, ds, tk), w, L)
        pts = solve(sk)
        pts[0], pts[-1] = q0, solve(s[-1:])[0]
        if _within_dynamics(pts, dt_ms, k):
            return LinearPlan(True, "", pts, dt_ms, L, kind, wp_s)
        stretch *= 1.12
    return _fail("Yol eklem hızlarını aşıyor; MoveJ deneyin")


def _within_dynamics(pts: np.ndarray, dt_ms: int, k: float) -> bool:
    dt = dt_ms / 1000.0
    step = np.diff(pts, axis=0)
    full = np.concatenate([np.zeros((1, 3)), step, np.zeros((1, 3))])
    return bool(np.all(np.abs(step) / dt <= VMAX * k * 1.01)
                and np.all(np.abs(np.diff(full, axis=0)) / dt ** 2 <= AMAX * max(k, 0.25) * 1.05))


# --------------------------------------------------------------------------- Kartezyen yol (MoveL)
def _check_cartesian(m: KinematicModel, Q: np.ndarray, P: np.ndarray, q0: np.ndarray) -> str:
    for i, j in enumerate(JOINTS):
        if Q[:, i].min() < j.min_deg - 1e-6 or Q[:, i].max() > j.max_deg + 1e-6:
            return f"Düz çizgide {j.key} limiti aşılıyor; MoveJ deneyin"
    if m.singular_mask(Q[1:]).any():
        return "Düz çizgi tekillikten geçiyor; MoveJ deneyin"
    h0 = m.min_height(q0)
    h = m.min_height_many(Q[1:])
    if np.any((h < m.floor_z + m.clearance) & (h < h0 - 1e-6)):
        return f"Yol zemine çarpar (en düşük nokta {h.min():.0f} mm)"
    if float(np.linalg.norm(m.tcp(Q[-1]) - P[-1])) > 0.5:
        return "Ters kinematik doğrulaması başarısız"
    return ""


def plan_cartesian(m: KinematicModel, q0: Sequence[float], targets: Sequence[Sequence[float]],
                   speed_pct: int, blends: Optional[Sequence[float]] = None) -> LinearPlan:
    """TCP'yi sırayla 'targets' noktalarından geçirir; blend verilen köşelerde durmadan döner."""
    q0 = np.asarray(q0, float)
    T = np.asarray(targets, float).reshape(-1, 3)
    if T.shape[0] < 1 or not np.all(np.isfinite(T)):
        return _fail("Geçersiz hedef")
    p0 = m.tcp(q0)
    P = np.concatenate([[p0], T], axis=0)
    keep = [0] + [i for i in range(1, len(P)) if np.linalg.norm(P[i] - P[i - 1]) >= 0.05]
    if len(keep) < 2:
        return LinearPlan(True, "", np.array([q0]), length=0.0, kind="L")
    bl = [0.0] + list(blends or [])
    P, bl = P[keep], [bl[i] if i < len(bl) else 0.0 for i in keep]
    sing = m.singularity(q0)
    if sing:
        return _fail(sing)
    raw, wp_s = _blended_polyline(P, bl, PATH_STEP_MM)
    pts, s, ds = _uniform(raw, PATH_STEP_MM)
    branch = m.branch(q0)
    near = float(m.to_model(q0)[0])
    sign = np.array([j.sign for j in m.maps])
    off = np.array([j.offset_deg for j in m.maps])

    def path(sv) -> np.ndarray:
        sv = np.atleast_1d(np.asarray(sv, float))
        return np.stack([np.interp(sv, s, pts[:, i]) for i in range(3)], axis=1)

    def solve(sv) -> np.ndarray:
        q = m.ik_branch(path(sv), branch, near)
        return np.degrees(q) * sign + off

    Q = solve(s)
    bad = np.isnan(Q).any(axis=1)
    if bad.any():
        return _fail(f"Düz çizgi erişim dışına çıkıyor ({s[int(np.argmax(bad))]:.0f}. mm)")
    why = _check_cartesian(m, Q, path(s), q0)
    if why:
        return _fail(why)
    return _finish(solve, s, ds, max(0.1, speed_pct / 100.0), LINEAR_MAX_MM_S, q0, "L", wp_s)


def plan_linear(m: KinematicModel, q0: Sequence[float], target_xyz: Sequence[float],
                speed_pct: int) -> LinearPlan:
    """Tek hedefe düz çizgi (eski API)."""
    return plan_cartesian(m, q0, [target_xyz], speed_pct)


# --------------------------------------------------------------------------- eklem uzayı yolu
def plan_joint(m: KinematicModel, q0: Sequence[float], targets: Sequence[Sequence[float]],
               speed_pct: int, blends: Optional[Sequence[float]] = None) -> LinearPlan:
    """Eklem uzayında S-curve yörünge; ara noktalar blend ile yuvarlatılır (MoveJ yerine)."""
    q0 = np.asarray(q0, float)
    T = np.asarray(targets, float).reshape(-1, len(JOINTS))
    if not np.all(np.isfinite(T)):
        return _fail("Geçersiz hedef")
    P = np.concatenate([[q0], T], axis=0)
    keep = [0] + [i for i in range(1, len(P)) if np.max(np.abs(P[i] - P[i - 1])) >= 0.01]
    if len(keep) < 2:
        return LinearPlan(True, "", np.array([q0]), length=0.0, kind="J")
    bl = [0.0] + list(blends or [])
    P, bl = P[keep], [bl[i] if i < len(bl) else 0.0 for i in keep]
    if np.any(P < LO - 1e-6) or np.any(P > HI + 1e-6):
        return _fail("Hedef eklem limiti dışında")
    raw, wp_s = _blended_polyline(P, bl, PATH_STEP_DEG)
    pts, s, ds = _uniform(raw, PATH_STEP_DEG)

    def solve(sv) -> np.ndarray:
        sv = np.atleast_1d(np.asarray(sv, float))
        return np.stack([np.interp(sv, s, pts[:, i]) for i in range(len(JOINTS))], axis=1)

    Q = solve(s)
    if np.any(Q < LO - 1e-6) or np.any(Q > HI + 1e-6):
        return _fail("Yuvarlatılmış köşe eklem limitini aşıyor; blend değerini küçültün")
    h0 = m.min_height(q0)
    h = m.min_height_many(Q[1:])
    if np.any((h < m.floor_z + m.clearance) & (h < h0 - 1e-6)):
        return _fail(f"Yol zemine çarpar (en düşük nokta {h.min():.0f} mm)")
    return _finish(solve, s, ds, max(0.1, speed_pct / 100.0), None, q0, "J", wp_s)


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
