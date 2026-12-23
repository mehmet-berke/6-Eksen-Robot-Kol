"""Domain: erişilebilir çalışma hacmi ve nokta/program denetimi. Saf numpy, UI ve I/O bağımlılığı yok.

Çalışma hacmi, kol düzlemindeki (r, z) kesiti olarak hesaplanır: r = TCP'nin taban eksenine radyal
uzaklığı (işaretli; negatif = kol arkaya uzanmış), z = yükseklik. Hacim bu kesitin taban ekseni
etrafında J1 limitleri kadar döndürülmesiyle oluşur, bu yüzden kesit hacmi tam tanımlar.

Bir (r, z) noktası şu koşullarda erişilebilir sayılır:
  * omuzdan uzaklık |l2 - l3| .. l2 + l3 arasında (ters kinematik çözülüyor),
  * en az bir dirsek duruşu (yukarı/aşağı) eklem limitleri içinde,
  * o duruşta dirsek ve uç zemin + güvenlik payının üstünde.
Tekilliğe yakın bölge ayrıca işaretlenir: orada MoveL ve XYZ jog reddedilir, MoveJ serbesttir.
"""
from __future__ import annotations

import math
from typing import NamedTuple, Optional, Sequence

import numpy as np

from .config import GRIPPER_STEP_S, JOINTS
from .kinematics import SING_ELBOW_DEG, SING_RADIUS_MM, KinematicModel
from .program import MOVE_TYPES
from .trajectory import plan_cartesian, plan_joint

LO = np.array([j.min_deg for j in JOINTS])
HI = np.array([j.max_deg for j in JOINTS])


class Section(NamedTuple):
    """Kol düzlemi kesiti: r (mm) ve z (mm) ızgarası üzerinde maskeler."""
    r: np.ndarray                 # (nr,) ızgara merkezleri
    z: np.ndarray                 # (nz,)
    reach: np.ndarray             # (nr,nz) bool: erişilebilir
    safe: np.ndarray              # (nr,nz) bool: erişilebilir ve tekillikten uzak (MoveL/XYZ jog serbest)
    step: float

    def runs(self, safe_only: bool = False) -> list:
        """Çizim için: her r sütununda ardışık erişilebilir z aralıkları [(r, z_alt, z_üst), ...]."""
        mask = self.safe if safe_only else self.reach
        out = []
        for i, rv in enumerate(self.r):
            col = mask[i]
            k = 0
            while k < len(col):
                if not col[k]:
                    k += 1
                    continue
                j = k
                while j + 1 < len(col) and col[j + 1]:
                    j += 1
                out.append((float(rv), float(self.z[k] - self.step / 2), float(self.z[j] + self.step / 2)))
                k = j + 1
        return out

    @property
    def area(self) -> float:
        """Kesit alanı, mm² (kaba ölçü: hacmin büyüklüğünü karşılaştırmak için)."""
        return float(self.reach.sum()) * self.step ** 2


def _poses(m: KinematicModel, r: np.ndarray, z: np.ndarray) -> tuple:
    """(r, z) ızgarası için iki dirsek duruşunun motor açıları. Döner: liste[(deg (n,3), geçerli (n,))]."""
    L3, _, phi = m._eff()                    # bilek sabit: eşdeğer 3R (kinematics modül başı)
    rr = r - m.a1
    zt = z - m.h1
    d2 = rr * rr + zt * zt
    c3 = (d2 - m.l2 ** 2 - L3 ** 2) / (2 * m.l2 * L3)
    ok = np.abs(c3) <= 1.0
    c3c = np.clip(c3, -1.0, 1.0)
    sign = np.array([mp.sign for mp in m.maps])
    off = np.array([mp.offset_deg for mp in m.maps])
    out = []
    for es in (1.0, -1.0):
        q3 = es * np.arccos(c3c)
        q2 = np.arctan2(rr, zt) - np.arctan2(L3 * np.sin(q3), m.l2 + L3 * np.cos(q3))
        Q = np.stack([np.zeros_like(q2), q2, q3 - phi], axis=1)
        deg = np.degrees(Q) * sign + off
        deg[:, 1] = (deg[:, 1] + 180) % 360 - 180
        deg[:, 2] = (deg[:, 2] + 180) % 360 - 180
        lim = ok & np.all(deg >= LO - 1e-6, axis=1) & np.all(deg <= HI + 1e-6, axis=1)
        out.append((deg, lim, q3))
    return out


def section(m: KinematicModel, step: float = 8.0, margin: float = 40.0) -> Section:
    """Kol düzlemi kesitini hesapla. step: ızgara aralığı (mm), margin: kol erişiminin dışına pay."""
    reach = m.l2 + m.l3_eff + margin
    r = np.arange(-reach, reach + step, step) + step / 2
    z = np.arange(min(m.floor_z, 0.0) - step, m.h1 + reach + step, step) + step / 2
    R, Z = np.meshgrid(r, z, indexing="ij")
    rf, zf = R.ravel(), Z.ravel()
    good = np.zeros(rf.shape, bool)
    safe = np.zeros(rf.shape, bool)
    for deg, lim, q3 in _poses(m, rf, zf):
        # yanal ofset varsa radyal uzaklık r'den küçük olamaz; TCP yüksekliği doğrudan z
        E, T, radial = m.fk_many(deg)
        hmin = np.minimum(E[:, 2], T[:, 2])
        okpose = lim & (hmin >= m.floor_z + m.clearance - 1e-6)
        good |= okpose
        nonsing = (np.abs(np.sin(q3)) >= math.sin(math.radians(SING_ELBOW_DEG))) & (np.abs(rf) >= SING_RADIUS_MM)
        safe |= okpose & nonsing
    return Section(r, z, good.reshape(R.shape), safe.reshape(R.shape), step)


def reachable(m: KinematicModel, xyz: Sequence[float], q_init: Optional[Sequence[float]] = None) -> tuple:
    """(erişilebilir mi, sebep). Tam denetim: ters kinematik, eklem limitleri, zemin."""
    r = m.ik_solve(xyz, q_init if q_init is not None else m.home)
    return (r.solution is not None), r.reason


class Issue(NamedTuple):
    index: int                    # adım sırası (0'dan)
    level: str                    # 'error' | 'warn'
    text: str


def check_program(m: KinematicModel, steps: Sequence, start_angles: Sequence[float],
                  speed_pct: int = 100) -> list:
    """Programı baştan sona kuru kuruya planla; sorunlu adımları döndür (boş liste = temiz).

    Her MOVE adımı için: limit, zemin, (MOVE_L'de) düz çizgi erişimi ve tekillik; blendli zincirler
    tek yörünge olarak planlanır, böylece yuvarlatılmış köşe limit/zemin aşarsa burada görünür.
    """
    issues: list = []
    cur = list(start_angles)
    i = 0
    n = len(steps)
    while i < n:
        st = steps[i]
        try:
            st.validate()
        except ValueError as e:
            issues.append(Issue(i, "error", str(e)))
            if st.type in MOVE_TYPES and st.angles:
                cur = list(st.angles)
            i += 1
            continue
        if st.type not in MOVE_TYPES:
            i += 1
            continue
        end = i
        while end + 1 < n and steps[end].blend > 0 and steps[end + 1].type == steps[end].type:
            end += 1
        chain = list(steps[i:end + 1])
        blends = [s.blend for s in chain[:-1]] + [0.0]
        targets = [list(s.angles) for s in chain]
        if st.type == "MOVE_L":
            plan = plan_cartesian(m, cur, [m.tcp(t) for t in targets], speed_pct, blends)
            if plan.ok and plan.points is not None and len(plan.points) > 1 \
                    and max(abs(a - b) for a, b in zip(plan.points[-1], targets[-1])) > 1.0:
                plan = plan._replace(ok=False, reason="Düz çizgi hedefe farklı bir dirsek duruşuyla varıyor")
        else:
            plan = plan_joint(m, cur, targets, speed_pct, blends)
        if not plan.ok:
            label = f"{chain[0].name or st.type}" + (f" → {chain[-1].name}" if end > i else "")
            issues.append(Issue(i, "error", f"{label}: {plan.reason}"))
        if st.type == "MOVE_J":
            for k, t in enumerate(targets):
                why = m.singularity(t)
                if why:
                    issues.append(Issue(i + k, "warn", f"{chain[k].name or 'nokta'}: {why} "
                                                       f"(MoveJ sorun değil, MoveL/XYZ jog reddedilir)"))
        cur = targets[-1]
        i = end + 1
    return issues


def program_duration(m: KinematicModel, steps: Sequence, start_angles: Sequence[float],
                     speed_pct: int) -> float:
    """Programın tahmini süresi (sn): MOVE_L/zincir planından, MOVE_J için yamuk profil tahmini."""
    from .program import estimate_move_time, j4_step_time
    total = 0.0
    cur = list(start_angles)
    j4 = None                                          # J4 başta bilinmiyor: ilk J4 adımı en kötü durum
    i, n = 0, len(steps)
    while i < n:
        st = steps[i]
        if st.type == "WAIT":
            total += st.seconds
            i += 1
            continue
        if st.type == "GRIPPER":
            total += GRIPPER_STEP_S                    # en kötü durum: tam strok + oturma payı
            i += 1
            continue
        if st.type == "J4":
            total += j4_step_time(j4, st.j4, speed_pct)
            j4 = st.j4
            i += 1
            continue
        if st.type not in MOVE_TYPES or not st.angles:
            i += 1
            continue
        end = i
        while end + 1 < n and steps[end].blend > 0 and steps[end + 1].type == steps[end].type:
            end += 1
        chain = list(steps[i:end + 1])
        targets = [list(s.angles) for s in chain]
        blends = [s.blend for s in chain[:-1]] + [0.0]
        if end > i or st.type == "MOVE_L":
            plan = (plan_cartesian(m, cur, [m.tcp(t) for t in targets], speed_pct, blends)
                    if st.type == "MOVE_L" else plan_joint(m, cur, targets, speed_pct, blends))
            total += plan.duration if plan.ok else 0.0
        else:
            total += estimate_move_time(cur, targets[0], speed_pct)
        cur = targets[-1]
        i = end + 1
    return total
