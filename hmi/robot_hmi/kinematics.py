"""Domain: 3R kol için ileri/ters kinematik. Saf (numpy) fonksiyonlar, UI/donanım bağımlılığı yok.

Model (RRR eklemli kol, bilek yok — Prototip 1):
  Dünya: Z yukarı, X ileri, Y sol, taban z=0.
  q1  : taban dönüşü, +Z ekseni etrafında.
  Omuz noktası S = Rz(q1)·(a1, 0, h1)      (h1 taban yüksekliği, a1 yatay ofset)
  q2  : omuz eğimi, dikeyden (+Z) ileriye (+radyal) doğru ölçülür.
  E   : dirsek = S + L2·d2,  d2 = sin(q2)·u + cos(q2)·w
  q3  : dirsek eğimi, üst kola göreli. Ön kol mutlak eğimi = q2+q3.
  TCP : T = E + L3·d3,       d3 = sin(q2+q3)·u + cos(q2+q3)·w
  (u = radyal yön = (cos q1, sin q1, 0), w = (0,0,1))

Motor açıları (telemetri, derece) ile model açıları şu eşleştirmeyle ilişkilidir:
  q_model = sign · (deg - offset)   (JointMap, robot_config.json'dan; ZERO pozuna göre ayarlanır)
Varsayılan eşleştirme birebirdir (sign=+1, offset=0); gerçek ZERO duruşu bilinince güncellenir.
"""
from __future__ import annotations
import json
import math
import os
from dataclasses import dataclass, asdict
from typing import NamedTuple, Optional, Sequence

import numpy as np

from .config import JOINTS


class FKResult(NamedTuple):
    base: np.ndarray      # O, taban (0,0,0)
    shoulder: np.ndarray  # S
    elbow: np.ndarray     # E
    tcp: np.ndarray       # T
    q1: float             # taban açısı (rad)
    u: np.ndarray         # radyal birim vektör
    reach: float          # taban ekseninden TCP yatay uzaklığı


@dataclass
class JointMap:
    sign: float = 1.0
    offset_deg: float = 0.0     # deg_model = sign*(deg_motor - offset)


@dataclass
class KinematicModel:
    h1: float = 163.0           # taban tabanından omuz (J2) eksenine, mm  (STEP, öneri)
    a1: float = 0.0             # omuz ekseninin taban ekseninden yatay ofseti, mm (öneri)
    l2: float = 246.0           # J2 -> J3 (üst kol), mm  (STEP)
    l3: float = 190.0           # J3 -> TCP (ön kol), mm  (öneri, tasarımla güncelle)
    maps: tuple = (JointMap(), JointMap(), JointMap())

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
        E = S + self.l2 * d2
        d3 = math.sin(q2 + q3) * u + math.cos(q2 + q3) * w
        T = E + self.l3 * d3
        reach = math.hypot(T[0], T[1])
        return FKResult(O, S, E, T, q1, u, reach)

    def tcp(self, deg_motor: Sequence[float]) -> np.ndarray:
        return self.fk(deg_motor).tcp

    # ---- ters kinematik (analitik, konum) ----
    def ik(self, target_xyz: Sequence[float], q_init_motor: Sequence[float],
           elbow: str = "nearest") -> Optional[list[float]]:
        """XYZ hedefi için motor açıları (derece) döndürür; erişilemez/limit dışıysa None.

        elbow: 'up', 'down' veya 'nearest' (mevcut açıya en yakın geçerli çözüm).
        """
        x, y, z = float(target_xyz[0]), float(target_xyz[1]), float(target_xyz[2])
        sols: list[list[float]] = []
        base_options = []
        if abs(x) < 1e-6 and abs(y) < 1e-6:
            base_options.append(self.to_model(q_init_motor)[0])   # eksen üstü: mevcut tabanı koru
        else:
            a = math.atan2(y, x)
            base_options += [a, a + math.pi]       # ileri ve "arkaya uzanma"
        for q1 in base_options:
            u = np.array([math.cos(q1), math.sin(q1), 0.0])
            r = x * math.cos(q1) + y * math.sin(q1) - self.a1   # omuzdan radyal
            zt = z - self.h1
            d2 = r * r + zt * zt
            L2, L3 = self.l2, self.l3
            c3 = (d2 - L2 * L2 - L3 * L3) / (2 * L2 * L3)
            if c3 < -1.0 - 1e-9 or c3 > 1.0 + 1e-9:
                continue
            c3 = max(-1.0, min(1.0, c3))
            for q3 in ({math.acos(c3), -math.acos(c3)}):
                phi = math.atan2(r, zt)
                psi = math.atan2(L3 * math.sin(q3), L2 + L3 * math.cos(q3))
                q2 = phi - psi
                deg = self.to_motor([q1, q2, q3])
                deg = [(d + 180) % 360 - 180 for d in deg]        # [-180,180)
                if self._within_limits(deg):
                    sols.append(deg)
        if not sols:
            return None
        if elbow in ("up", "down"):
            # q3 işaretine göre: model q3>0 -> "down" kabul (konvansiyon dokümante)
            want_pos = (elbow == "down")
            filt = [s for s in sols if (self.to_model(s)[2] >= 0) == want_pos]
            sols = filt or sols
        q0 = np.array(q_init_motor, dtype=float)
        sols.sort(key=lambda s: float(np.sum((np.array(s) - q0) ** 2)))
        return sols[0]

    def _within_limits(self, deg: Sequence[float]) -> bool:
        for d, j in zip(deg, JOINTS):
            if not (j.min_deg - 1e-6 <= d <= j.max_deg + 1e-6):
                return False
        return True

    def max_reach(self) -> float:
        return self.l2 + self.l3

    # ---- kalıcılık ----
    def to_json(self) -> str:
        d = dict(h1=self.h1, a1=self.a1, l2=self.l2, l3=self.l3,
                 maps=[asdict(m) for m in self.maps])
        return json.dumps(d, indent=2)

    @classmethod
    def from_dict(cls, d: dict) -> "KinematicModel":
        maps = tuple(JointMap(**m) for m in d.get("maps", [{}, {}, {}]))
        return cls(h1=d.get("h1", 163.0), a1=d.get("a1", 0.0),
                   l2=d.get("l2", 246.0), l3=d.get("l3", 190.0), maps=maps)


def load_model(path: Optional[str] = None) -> KinematicModel:
    """robot_config.json varsa oradan, yoksa varsayılan (STEP ölçüleri) ile yükler."""
    path = path or os.path.join(os.path.dirname(__file__), "assets", "robot_config.json")
    try:
        with open(path, encoding="utf-8") as f:
            return KinematicModel.from_dict(json.load(f))
    except (OSError, ValueError, KeyError):
        return KinematicModel()
