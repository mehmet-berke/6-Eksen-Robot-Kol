"""Domain: 3R kol için ileri/ters kinematik. Saf (numpy) fonksiyonlar, UI/donanım bağımlılığı yok.

Model (RRR eklemli kol — Prototip 1; J4 bilek servosu ön kol ekseninde döner (roll), TCP o eksen
üstünde olduğundan konumu değiştirmez: kinematik 3R kalır, J4 yalnız takım yönünü çevirir):
  Dünya: Z yukarı, X ileri, Y sol, taban z=0.
  q1  : taban dönüşü, +Z ekseni etrafında.
  Omuz noktası S = Rz(q1)·(a1, 0, h1)      (h1 taban yüksekliği, a1 yatay ofset)
  q2  : omuz eğimi, dikeyden (+Z) ileriye (+radyal) doğru ölçülür.
  E   : dirsek = S + L2·d2 + e·v,  d2 = sin(q2)·u + cos(q2)·w   (e = yanal ofset)
  q3  : dirsek eğimi, üst kola göreli. Ön kol mutlak eğimi = q2+q3.
  TCP : T = E + L3·d3,       d3 = sin(q2+q3)·u + cos(q2+q3)·w
  (u = radyal yön = (cos q1, sin q1, 0), v = yanal yön = (-sin q1, cos q1, 0), w = (0,0,1))

Tekillik: det J = -L2·L3·sin(q3)·r  (r = TCP'nin taban eksenine radyal uzaklığı).
  q3 ≈ 0  : kol düz, uç kol boyunca hareket edemez.   r ≈ 0 : uç taban ekseninde, yana hareket edemez.

Motor açıları (telemetri, derece) ile model açıları:  q_model = sign · (deg - offset)
Dirsek "yukarı": dirsek, omuz→TCP doğrusunun üstünde (hedef yönünden bakınca).
"""
from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass, field
from typing import List, NamedTuple, Optional, Sequence

import numpy as np

from .config import JOINTS

SING_ELBOW_DEG = 5.0        # |q3| bundan küçükse kol düz sayılır
SING_RADIUS_MM = 20.0       # TCP taban eksenine bundan yakınsa omuz tekilliği


class FKResult(NamedTuple):
    base: np.ndarray      # O, taban (0,0,0)
    shoulder: np.ndarray  # S
    elbow: np.ndarray     # E
    tcp: np.ndarray       # T
    q1: float             # taban açısı (rad)
    u: np.ndarray         # radyal birim vektör
    reach: float          # taban ekseninden TCP yatay uzaklığı


class IKResult(NamedTuple):
    solution: Optional[List[float]]     # motor açıları (derece)
    reason: str = ""                    # çözüm yoksa sebep
    elbow: str = ""                     # 'up' | 'down'


@dataclass
class JointMap:
    sign: float = 1.0
    offset_deg: float = 0.0     # deg_model = sign*(deg_motor - offset)


def _default_maps():
    return (JointMap(), JointMap(), JointMap())


@dataclass
class KinematicModel:
    h1: float = 162.8           # taban alt yüzünden omuz (J2) eksenine, mm  (Montaj1.STEP)
    a1: float = 0.0             # omuz ekseninin taban ekseninden yatay ofseti, mm (öneri)
    l2: float = 248.2           # J2 -> J3 eksenleri arası (üst kol), mm  (Montaj1.STEP)
    lateral: float = 40.9       # TCP hattının taban ekseninden yanal kaçıklığı, mm (+ = q1=0 iken +Y); Montaj1.STEP:
                                # ön kol üst kolun yanında (+53.8), J4 mili ön kol ekseninden 9.8 mm içeride → 40.9
    l3: float = 333.5           # J3 -> TCP, mm: J4 mil ucu 256.5 (Montaj1.STEP) + gripper 77 (çene uçları)
    floor_z: float = 0.0        # zemin yüksekliği, mm (taban alt yüzü = 0)
    clearance: float = 20.0     # TCP/dirsek ile zemin arasında bırakılacak en az pay, mm
    maps: tuple = field(default_factory=_default_maps)
    home: tuple = (0.0, 0.0, 0.0)           # home pozu, motor açıları (derece; 0 = dik duruş)
    obstacles: tuple = ()                   # yasak bölge kutuları (collision.Box); varsayılan yok

    # ---- motor<->model dönüşümü ----
    def to_model(self, deg_motor: Sequence[float]) -> np.ndarray:
        return np.array([math.radians(m.sign * (d - m.offset_deg))
                         for d, m in zip(deg_motor, self.maps)])

    def to_motor(self, q_model: Sequence[float]) -> list[float]:
        return [math.degrees(q) * m.sign + m.offset_deg
                for q, m in zip(q_model, self.maps)]

    # ---- ileri kinematik ----
    def fk(self, deg_motor: Sequence[float]) -> FKResult:
        q1, q2, q3 = self.to_model(deg_motor)
        u = np.array([math.cos(q1), math.sin(q1), 0.0])
        w = np.array([0.0, 0.0, 1.0])
        O = np.zeros(3)
        S = u * self.a1 + w * self.h1
        d2 = math.sin(q2) * u + math.cos(q2) * w
        E = S + self.l2 * d2 + self.lateral * np.array([-u[1], u[0], 0.0])
        d3 = math.sin(q2 + q3) * u + math.cos(q2 + q3) * w
        T = E + self.l3 * d3
        return FKResult(O, S, E, T, q1, u, math.hypot(T[0], T[1]))

    def tcp(self, deg_motor: Sequence[float]) -> np.ndarray:
        return self.fk(deg_motor).tcp

    # ---- vektörel FK (yörünge ve çalışma hacmi denetimleri için) ----
    def fk_many(self, deg_motor: np.ndarray) -> tuple:
        """(n,3) motor açısı -> (dirsek (n,3), TCP (n,3), radyal uzaklık (n,)). fk() ile aynı model."""
        D = np.asarray(deg_motor, float).reshape(-1, len(self.maps))
        sign = np.array([m.sign for m in self.maps])
        off = np.array([m.offset_deg for m in self.maps])
        Q = np.radians((D - off) * sign)
        q1, q2, q3 = Q[:, 0], Q[:, 1], Q[:, 2]
        c1, s1 = np.cos(q1), np.sin(q1)
        u = np.stack([c1, s1, np.zeros_like(c1)], axis=1)
        v = np.stack([-s1, c1, np.zeros_like(c1)], axis=1)
        w = np.array([0.0, 0.0, 1.0])
        S = u * self.a1 + w * self.h1
        E = S + self.l2 * (np.sin(q2)[:, None] * u + np.cos(q2)[:, None] * w) + self.lateral * v
        T = E + self.l3 * (np.sin(q2 + q3)[:, None] * u + np.cos(q2 + q3)[:, None] * w)
        return E, T, np.einsum("ij,ij->i", T, u)

    def min_height_many(self, deg_motor: np.ndarray) -> np.ndarray:
        E, T, _ = self.fk_many(deg_motor)
        return np.minimum(E[:, 2], T[:, 2])

    def singular_mask(self, deg_motor: np.ndarray) -> np.ndarray:
        """Tekilliğe yakın satırlar True (kol düz veya uç taban ekseninde)."""
        D = np.asarray(deg_motor, float).reshape(-1, len(self.maps))
        q3 = np.radians((D[:, 2] - self.maps[2].offset_deg) * self.maps[2].sign)
        _, _, radial = self.fk_many(D)
        return (np.abs(np.sin(q3)) < math.sin(math.radians(SING_ELBOW_DEG))) | (np.abs(radial) < SING_RADIUS_MM)

    def min_height(self, deg_motor: Sequence[float]) -> float:
        f = self.fk(deg_motor)
        return float(min(f.elbow[2], f.tcp[2]))

    def hits_floor(self, deg_motor: Sequence[float]) -> bool:
        return self.min_height(deg_motor) < self.floor_z + self.clearance

    def elbow_config(self, deg_motor: Sequence[float]) -> str:
        """'up' veya 'down': dirsek omuz→TCP doğrusunun üstünde mi (hedef yönünden bakınca)?"""
        f = self.fk(deg_motor)
        side = -1.0 if float(f.tcp @ f.u) < -1e-6 else 1.0          # arkaya uzanan kolda yön terstir
        r = lambda p: side * float(p @ f.u)                         # noqa: E731
        cross = (r(f.tcp) - r(f.shoulder)) * (f.elbow[2] - f.shoulder[2]) \
            - (f.tcp[2] - f.shoulder[2]) * (r(f.elbow) - r(f.shoulder))
        return "up" if cross >= 0 else "down"

    # ---- Jacobian ve tekillik ----
    def jacobian(self, deg_motor: Sequence[float]) -> np.ndarray:
        """3x3: TCP hızı (mm) / motor açısı (derece)."""
        q1, q2, q3 = self.to_model(deg_motor)
        f = self.fk(deg_motor)
        u, v, w = f.u, np.array([-f.u[1], f.u[0], 0.0]), np.array([0.0, 0.0, 1.0])
        e2 = math.cos(q2) * u - math.sin(q2) * w
        e3 = math.cos(q2 + q3) * u - math.sin(q2 + q3) * w
        radial = float(f.tcp @ u)
        J = np.stack([radial * v - self.lateral * u, self.l2 * e2 + self.l3 * e3, self.l3 * e3], axis=1)
        return J * np.array([m.sign for m in self.maps]) * (math.pi / 180.0)

    def singularity(self, deg_motor: Sequence[float]) -> str:
        """Tekilliğe yakınsa açıklaması, değilse ''."""
        q3 = float(self.to_model(deg_motor)[2])
        if abs(math.sin(q3)) < math.sin(math.radians(SING_ELBOW_DEG)):
            return "Kol düz (tekillik): önce dirseği (J3) en az 5° bükün"
        f = self.fk(deg_motor)
        if abs(float(f.tcp @ f.u)) < SING_RADIUS_MM:
            return "Uç taban ekseninin üstünde (tekillik): önce kolu yana uzatın"
        return ""

    # ---- tek dal, vektörel ters kinematik (yörünge için) ----
    def branch(self, deg_motor: Sequence[float]) -> tuple:
        """Mevcut duruşun dalı: (radyal yön ±1, dirsek ±1)."""
        f = self.fk(deg_motor)
        return (1.0 if float(f.tcp @ f.u) >= 0 else -1.0,
                1.0 if float(self.to_model(deg_motor)[2]) >= 0 else -1.0)

    def ik_branch(self, pts: np.ndarray, branch: tuple, q1_near: float) -> np.ndarray:
        """pts (n,3) -> model açıları (n,3, rad), sabit dalda ve sürekli. Erişilemeyen satırlar NaN."""
        side, es = branch
        P = np.asarray(pts, float)
        with np.errstate(invalid="ignore"):
            radial = side * np.sqrt(P[:, 0] ** 2 + P[:, 1] ** 2 - self.lateral ** 2)
            r, zt = radial - self.a1, P[:, 2] - self.h1
            c3 = (r * r + zt * zt - self.l2 ** 2 - self.l3 ** 2) / (2 * self.l2 * self.l3)
            c3 = np.where(np.abs(c3) <= 1 + 1e-9, np.clip(c3, -1, 1), np.nan)
            q3 = es * np.arccos(c3)
            q1 = np.arctan2(P[:, 1], P[:, 0]) - np.arctan2(self.lateral, radial)
        q2 = np.arctan2(r, zt) - np.arctan2(self.l3 * np.sin(q3), self.l2 + self.l3 * np.cos(q3))
        ok = ~np.isnan(q1)
        if ok.all():
            q1 = np.unwrap(q1)
            q1 += 2 * math.pi * round((q1_near - q1[0]) / (2 * math.pi))
        return np.stack([q1, (q2 + math.pi) % (2 * math.pi) - math.pi, q3], axis=1)

    # ---- ters kinematik (analitik, konum) ----
    def ik_solve(self, target_xyz: Sequence[float], q_init_motor: Sequence[float],
                 elbow: str = "nearest") -> IKResult:
        """XYZ hedefi için motor açıları. elbow: 'up', 'down' veya 'nearest' (mevcut açıya en yakın)."""
        x, y, z = (float(v) for v in target_xyz[:3])
        if not all(math.isfinite(v) for v in (x, y, z)):
            return IKResult(None, "Geçersiz hedef")
        rho2 = x * x + y * y - self.lateral ** 2
        if rho2 < -1e-9:
            return IKResult(None, f"Taban eksenine çok yakın (yanal ofset {abs(self.lateral):.0f} mm)")
        radial = math.sqrt(max(0.0, rho2))
        if abs(x) < 1e-6 and abs(y) < 1e-6:
            base_options = [(float(self.to_model(q_init_motor)[0]), 0.0)]     # eksen üstü: tabanı koru
        else:                                      # ileri ve "arkaya uzanma"
            a = math.atan2(y, x)
            base_options = [(a - math.atan2(self.lateral, rr), rr) for rr in (radial, -radial)]
        reachable = False
        sols: list[list[float]] = []
        for q1, rr in base_options:
            r = rr - self.a1
            zt = z - self.h1
            d2 = r * r + zt * zt
            L2, L3 = self.l2, self.l3
            c3 = (d2 - L2 * L2 - L3 * L3) / (2 * L2 * L3)
            if c3 < -1.0 - 1e-9 or c3 > 1.0 + 1e-9:
                continue
            reachable = True
            c3 = max(-1.0, min(1.0, c3))
            for q3 in {math.acos(c3), -math.acos(c3)}:
                psi = math.atan2(L3 * math.sin(q3), L2 + L3 * math.cos(q3))
                q2 = math.atan2(r, zt) - psi
                deg = [(d + 180) % 360 - 180 for d in self.to_motor([q1, q2, q3])]
                if self._within_limits(deg):
                    sols.append(deg)
        if not reachable:
            dist = math.hypot(radial - abs(self.a1), z - self.h1)
            return IKResult(None, f"Erişim dışı: omuzdan {dist:.0f} mm, kol {abs(self.l2 - self.l3):.0f}–"
                                  f"{self.l2 + self.l3:.0f} mm arası erişir")
        if not sols:
            return IKResult(None, "Hedefe yalnızca eklem limitleri dışındaki bir duruşla ulaşılabiliyor")
        safe = [s for s in sols if not self.hits_floor(s)]
        if not safe:
            return IKResult(None, f"Zemine çok yakın (en az {self.floor_z + self.clearance:.0f} mm yükseklik)")
        tagged = [(s, self.elbow_config(s)) for s in safe]
        if elbow in ("up", "down"):
            want = [t for t in tagged if t[1] == elbow]
            if not want:
                other = "Aşağı" if elbow == "up" else "Yukarı"
                return IKResult(None, f"Bu hedefe seçilen dirsek duruşuyla ulaşılamıyor; '{other}' deneyin")
            tagged = want
        q0 = np.asarray(q_init_motor, dtype=float)
        tagged.sort(key=lambda t: float(np.sum((np.asarray(t[0]) - q0) ** 2)))
        return IKResult(tagged[0][0], "", tagged[0][1])

    def ik(self, target_xyz, q_init_motor, elbow: str = "nearest") -> Optional[list[float]]:
        return self.ik_solve(target_xyz, q_init_motor, elbow).solution

    def _within_limits(self, deg: Sequence[float]) -> bool:
        return all(j.min_deg - 1e-6 <= d <= j.max_deg + 1e-6 for d, j in zip(deg, JOINTS))

    def max_reach(self) -> float:
        return self.l2 + self.l3

    # ---- kalıcılık ----
    def to_dict(self) -> dict:
        d = dict(h1=self.h1, a1=self.a1, l2=self.l2, l3=self.l3, lateral=self.lateral, floor_z=self.floor_z,
                 clearance=self.clearance, maps=[asdict(m) for m in self.maps],
                 home=list(self.home), design_rev=DESIGN_REV)
        if self.obstacles:
            d["obstacles"] = [b.to_dict() for b in self.obstacles]
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, d: dict) -> "KinematicModel":
        """Şema doğrulamalı yükleme; hatalı değerde ValueError."""
        def num(key, default, lo, hi):
            v = float(d.get(key, default))
            if not (math.isfinite(v) and lo <= v <= hi):
                raise ValueError(f"{key} = {v} geçersiz ({lo}..{hi})")
            return v
        raw_maps = d.get("maps", [{}, {}, {}])
        if len(raw_maps) != len(JOINTS):
            raise ValueError("maps 3 eklem içermeli")
        maps = []
        for m in raw_maps:
            sign = float(m.get("sign", 1.0))
            off = float(m.get("offset_deg", 0.0))
            if sign not in (1.0, -1.0) or not math.isfinite(off) or abs(off) > 360:
                raise ValueError("maps: sign ±1, offset_deg -360..360 olmalı")
            maps.append(JointMap(sign, off))
        home = tuple(float(a) for a in d.get("home", (0.0, 0.0, 0.0)))
        if len(home) != len(JOINTS) or not all(j.min_deg <= a <= j.max_deg for j, a in zip(JOINTS, home)):
            raise ValueError("home 3 açı içermeli ve eklem limitlerinde olmalı")
        from .collision import boxes_from_config
        obstacles = boxes_from_config(d.get("obstacles", ()))
        return cls(obstacles=obstacles,
                   h1=num("h1", 162.8, 1, 2000), a1=num("a1", 0.0, -1000, 1000),
                   l2=num("l2", 248.2, 1, 2000), l3=num("l3", 333.5, 1, 2000),
                   lateral=num("lateral", 40.9, -300, 300),
                   floor_z=num("floor_z", 0.0, -2000, 2000), clearance=num("clearance", 20.0, 0, 500),
                   maps=tuple(maps), home=home)


BUNDLED_CONFIG = os.path.join(os.path.dirname(__file__), "assets", "robot_config.json")

# Tasarım sürümü: 2 = Montaj1.STEP ölçüleri (HMI 1.11.0). Eski sürümlerin kaydettiği kullanıcı ayarında
# eski paket varsayılanı duran boylar ölçüm değil, yenilenmemiş varsayılandır; yüklerken tasarım değerine
# çevrilir (ör. l3 190 ön kolu 3B'de kısa çiziyordu). Kullanıcının elle/kalibrasyonla girdiği değerlere dokunulmaz.
DESIGN_REV = 2
_OLD_DESIGN_DEFAULTS = {"h1": (163.0,), "l2": (246.0,), "l3": (190.0,), "lateral": (0.0,)}


def migrate_design(d: dict) -> tuple:
    """(yeni sözlük, değişti mi). design_rev < DESIGN_REV ise eski varsayılan boyları yeniler."""
    try:
        rev = int(d.get("design_rev", 1))
    except (TypeError, ValueError):
        rev = 1
    if rev >= DESIGN_REV:
        return d, False
    out = dict(d)
    ref = KinematicModel()
    for key, olds in _OLD_DESIGN_DEFAULTS.items():
        try:
            if key in out and any(abs(float(out[key]) - o) < 1e-6 for o in olds):
                out[key] = getattr(ref, key)
        except (TypeError, ValueError):
            pass
    out["design_rev"] = DESIGN_REV
    return out, True


def user_config_path() -> str:
    from .config import data_dir
    return os.path.join(data_dir(), "robot_config.json")


def load_model(path: Optional[str] = None) -> KinematicModel:
    """Öncelik: verilen yol > kullanıcı ayarı (%APPDATA%) > paketle gelen > varsayılan."""
    paths = [path] if path else [user_config_path(), BUNDLED_CONFIG]
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                d, changed = migrate_design(json.load(f))
            model = KinematicModel.from_dict(d)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
        if changed and p == user_config_path():
            try:
                save_model(model, p)
            except OSError:
                pass
        return model
    return KinematicModel()


def atomic_write_text(path: str, text: str) -> None:
    """.tmp -> fsync -> replace (yarım yazılmış dosya bırakmaz)."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_model(model: KinematicModel, path: Optional[str] = None) -> str:
    path = path or user_config_path()
    atomic_write_text(path, model.to_json())
    return path
