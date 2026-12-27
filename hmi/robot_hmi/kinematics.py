"""Domain: 6 eksen kol için ileri/ters kinematik. Saf (numpy) fonksiyonlar, UI/donanım bağımlılığı yok.

Model: J1–J3 (step motorlu kol) + bilek modülü v3.1 (J4 roll, J5 eğilme, J6 roll; MG996R).
Bilek (`WristGeometry`, J4 servo çerçevesi m: orijin J4 servo üstü, zm ön kol boyunca, xm = -v, ym = zm × xm):
  J5 ekseni (0, *, h5) yönü ym, J4 eksenini keser. J6 ekseni y = j6_offset yönü zm (J5 sıfırken), J5'i keser.
  TCP = Rz(q4)·(L sin q5, j6_offset, h5 + L cos q5),  L = flanş - h5 + takım.   q6 TCP'yi değiştirmez.
  J4 ile J6 kesişmez (66.25 mm kaçık): bilek küresel değil, poz IK'si `ik_pose` ile (1-B tarama + analitik 3R).
Bilek sabitken (J1–J3 hareketi: MoveL, XYZ jog, çalışma hacmi) kol hâlâ 3R'dir: J3 → TCP vektörü ön kol
çerçevesinde sabittir, `_eff` onu eşdeğer 3R boyuna (l3e), yanal ofsete (lateral_e) ve J3 açı kaymasına (phi)
çevirir. Aşağıdaki formüllerde L3 = l3e, e = lateral_e, q3 yerine q3 + phi okunur. Bilek açıları `wrist_deg`
(telemetriden; motor derecesi) modelin anlık durumudur, ayar dosyasına yazılmaz.
Bilek kapalıysa (`wrist.enabled` False, J4 + gripper'lı eski kol) TCP J4 ekseninde, korna yüzü + takım boyunda.
  Dünya: Z yukarı, X ileri, Y sol, taban z=0.
  q1  : taban dönüşü, +Z ekseni etrafında.
  Omuz noktası S = Rz(q1)·(a1, 0, h1)      (h1 taban yüksekliği, a1 yatay ofset)
  q2  : omuz eğimi, dikeyden (+Z) ileriye (+radyal) doğru ölçülür.
  E   : dirsek = S + L2·d2 + e·v,  d2 = sin(q2)·u + cos(q2)·w   (e = yanal ofset)
  q3  : dirsek eğimi, üst kola göreli. Ön kol mutlak eğimi = q2+q3.
  TCP : T = E + L3·d3,       d3 = sin(q2+q3)·u + cos(q2+q3)·w   (bilekle: yukarıdaki eşdeğer 3R)
  (u = radyal yön = (cos q1, sin q1, 0), v = yanal yön = (-sin q1, cos q1, 0), w = (0,0,1))

Tekillik: det J = -L2·L3·sin(q3)·r  (r = TCP'nin taban eksenine radyal uzaklığı).
  q3 ≈ 0  : kol düz, uç kol boyunca hareket edemez.   r ≈ 0 : uç taban ekseninde, yana hareket edemez.

Motor açıları (telemetri, derece) ile model açıları:  q_model = sign · (deg - offset)
Dirsek "yukarı": dirsek, omuz→TCP doğrusunun üstünde (hedef yönünden bakınca).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field
from typing import List, NamedTuple, Optional, Sequence

import numpy as np

from .config import (J4_HORN_FROM_TOP_MM, J4_MAX_DEG, J4_MIN_DEG, J4_TOP_FROM_J3_MM, J5_MAX_DEG, J5_MIN_DEG,
                     J6_MAX_DEG, J6_MIN_DEG, JOINTS, TOOL_LEN_MM, WRIST_FLANGE_MM, WRIST_J5_HEIGHT_MM,
                     WRIST_J6_OFFSET_MM)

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


class IK6Result(NamedTuple):
    solution: Optional[List[float]]     # 6 motor açısı (°): J1..J3 motor, J4..J6 servo
    reason: str = ""
    count: int = 0                      # limit ve zemin denetiminden geçen çözüm sayısı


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


WRIST_LIMITS = ((J4_MIN_DEG, J4_MAX_DEG), (J5_MIN_DEG, J5_MAX_DEG), (J6_MIN_DEG, J6_MAX_DEG))


@dataclass
class WristGeometry:
    """Bilek modülü v3.1 ölçüleri (mm), J4 servo çerçevesinde. Bkz. modül başı."""
    enabled: bool = True
    h5: float = WRIST_J5_HEIGHT_MM          # J5 ekseni, J4 servo üstünden
    j6_offset: float = WRIST_J6_OFFSET_MM   # J6 ekseninin J4 ekseninden kaçıklığı (J5 ekseni boyunca)
    flange: float = WRIST_FLANGE_MM         # flanş yüzü, J4 servo üstünden (J5 = 0)
    tool: float = TOOL_LEN_MM               # flanştan (bileksiz: J4 korna yüzünden) çene uçlarına
    horn: float = J4_HORN_FROM_TOP_MM       # bileksiz kol: J4 servo üstü -> korna yüzü

    def local_tcp(self, q4: float, q5: float) -> np.ndarray:
        """TCP, J4 servo çerçevesinde (mm). q4, q5 radyan."""
        if not self.enabled:
            return np.array([0.0, 0.0, self.horn + self.tool])
        L = self.flange - self.h5 + self.tool
        x, y, z = L * math.sin(q5), self.j6_offset, self.h5 + L * math.cos(q5)
        c, s = math.cos(q4), math.sin(q4)
        return np.array([x * c - y * s, x * s + y * c, z])

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d) -> "WristGeometry":
        if d is None:
            return cls()
        if not isinstance(d, dict):
            raise ValueError("wrist bir sözlük olmalı")
        out = {"enabled": bool(d.get("enabled", True))}
        for key, lo, hi in (("h5", 0, 300), ("j6_offset", -300, 300), ("flange", 0, 400), ("tool", 0, 400),
                            ("horn", 0, 100)):
            v = float(d.get(key, getattr(cls, key)))
            if not (math.isfinite(v) and lo <= v <= hi):
                raise ValueError(f"wrist.{key} = {v} geçersiz ({lo}..{hi})")
            out[key] = v
        if out["enabled"] and out["flange"] <= out["h5"]:
            raise ValueError("wrist.flange J5 ekseninin (h5) üstünde olmalı")
        return cls(**out)


class FK6(NamedTuple):
    """6 eksen ileri kinematik (dünya, mm). R: takım çerçevesi (sütunlar x = çene açılma yönü, y, z = J6 ekseni)."""
    elbow: np.ndarray       # J3 ekseni noktası
    j4: np.ndarray          # J4 servo üstü (bilek modülü orijini)
    j5: np.ndarray          # J4 ve J5 eksenlerinin kesişimi
    j6: np.ndarray          # J5 ve J6 eksenlerinin kesişimi
    flange: np.ndarray      # flanş yüzü merkezi
    tcp: np.ndarray
    R: np.ndarray           # (3,3)


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


@dataclass
class KinematicModel:
    h1: float = 162.8           # taban alt yüzünden omuz (J2) eksenine, mm  (Montaj1.STEP)
    a1: float = 0.0             # omuz ekseninin taban ekseninden yatay ofseti, mm (öneri)
    l2: float = 248.2           # J2 -> J3 eksenleri arası (üst kol), mm  (Montaj1.STEP)
    lateral: float = 40.9       # TCP hattının taban ekseninden yanal kaçıklığı, mm (+ = q1=0 iken +Y); Montaj1.STEP:
                                # ön kol üst kolun yanında (+53.8), J4 mili ön kol ekseninden 9.8 mm içeride → 40.9
    l3: float = J4_TOP_FROM_J3_MM   # J3 -> J4 servo üstü (bilek modülü orijini), ön kol boyunca, mm (Montaj1.STEP)
    floor_z: float = 0.0        # zemin yüksekliği, mm (taban alt yüzü = 0)
    clearance: float = 20.0     # TCP/dirsek ile zemin arasında bırakılacak en az pay, mm
    maps: tuple = field(default_factory=_default_maps)
    home: tuple = (0.0, 0.0, 0.0)           # home pozu, motor açıları (derece; 0 = dik duruş)
    obstacles: tuple = ()                   # yasak bölge kutuları (collision.Box); varsayılan yok
    wrist: WristGeometry = field(default_factory=WristGeometry)
    wrist_deg: tuple = field(default=(0.0, 0.0, 0.0), compare=False)   # anlık J4, J5, J6 (°); kaydedilmez

    # ---- bilek: eşdeğer 3R ----
    def set_wrist(self, j4=None, j5=None, j6=None) -> None:
        """Telemetriden gelen bilek açıları (°). None: değişmez (bilinmiyorsa son değer/0 kalır)."""
        cur = self.wrist_deg
        new = tuple(float(c if v is None else v) for c, v in zip(cur, (j4, j5, j6)))
        if new != cur:
            self.wrist_deg = new

    def tool_vector(self, wrist_deg: Optional[Sequence[float]] = None) -> np.ndarray:
        """J3 ekseninden TCP'ye, ön kol çerçevesinde (e3 = kol düzleminde ön kola dik, v = yanal, d3 = ön kol)."""
        q4, q5 = (math.radians(a) for a in (self.wrist_deg if wrist_deg is None else wrist_deg)[:2])
        a, b, c = self.wrist.local_tcp(q4, q5)       # J4 servo çerçevesi: xm = -v, ym = e3, zm = d3
        return np.array([b, -a, self.l3 + c])

    def _eff(self, wrist_deg: Optional[Sequence[float]] = None) -> tuple:
        """(l3e, lateral_e, phi): bilek sabitken eşdeğer 3R boyu, yanal ofset ve J3 açı kayması (rad)."""
        tx, ty, tz = self.tool_vector(wrist_deg)
        return math.hypot(tz, tx), self.lateral + ty, math.atan2(tx, tz)

    @property
    def l3_eff(self) -> float:
        return self._eff()[0]

    @property
    def lateral_eff(self) -> float:
        return self._eff()[1]

    @property
    def phi_eff(self) -> float:
        return self._eff()[2]

    # ---- motor<->model dönüşümü ----
    def to_model(self, deg_motor: Sequence[float]) -> np.ndarray:
        return np.array([math.radians(m.sign * (d - m.offset_deg))
                         for d, m in zip(deg_motor, self.maps)])

    def to_motor(self, q_model: Sequence[float]) -> list[float]:
        return [math.degrees(q) * m.sign + m.offset_deg
                for q, m in zip(q_model, self.maps)]

    # ---- ileri kinematik ----
    def fk(self, deg_motor: Sequence[float]) -> FKResult:
        q1, q2, q3 = self.to_model(deg_motor[:3])
        l3e, late, phi = self._eff()
        u = np.array([math.cos(q1), math.sin(q1), 0.0])
        w = np.array([0.0, 0.0, 1.0])
        O = np.zeros(3)
        S = u * self.a1 + w * self.h1
        d2 = math.sin(q2) * u + math.cos(q2) * w
        E = S + self.l2 * d2 + self.lateral * np.array([-u[1], u[0], 0.0])
        th = q2 + q3 + phi
        T = E + l3e * (math.sin(th) * u + math.cos(th) * w) + (late - self.lateral) * np.array([-u[1], u[0], 0.0])
        return FKResult(O, S, E, T, q1, u, math.hypot(T[0], T[1]))

    def tool_axis(self, deg_motor: Sequence[float]) -> np.ndarray:
        """Takım ekseni (birim, dünyada; flanştan çene uçlarına) anlık bilek açılarıyla. Bileksiz: ön kol."""
        return self.fk6(list(deg_motor[:3]) + list(self.wrist_deg)).R[:, 2]

    def fk6(self, deg6: Sequence[float]) -> FK6:
        """6 eksen ileri kinematik: J1–J3 motor açıları + J4, J5, J6 (°). Bilek kapalıysa J5/J6 yok sayılır."""
        q1, q2, q3 = self.to_model(deg6[:3])
        q4, q5, q6 = (math.radians(float(a)) for a in deg6[3:6])
        u = np.array([math.cos(q1), math.sin(q1), 0.0])
        v = np.array([-u[1], u[0], 0.0])
        w = np.array([0.0, 0.0, 1.0])
        S = u * self.a1 + w * self.h1
        E = S + self.l2 * (math.sin(q2) * u + math.cos(q2) * w) + self.lateral * v
        th = q2 + q3
        d3 = math.sin(th) * u + math.cos(th) * w
        e3 = math.cos(th) * u - math.sin(th) * w
        Rm = np.stack([-v, e3, d3], axis=1)               # J4 servo çerçevesi (dünyada)
        P4 = E + self.l3 * d3
        g = self.wrist
        if not g.enabled:
            Rt = Rm @ _rz(q4)
            fl = P4 + d3 * g.horn
            return FK6(E, P4, P4, P4, fl, fl + d3 * g.tool, Rt)
        R4 = Rm @ _rz(q4)
        P5 = P4 + R4 @ np.array([0.0, 0.0, g.h5])
        P6 = P4 + R4 @ np.array([0.0, g.j6_offset, g.h5])
        Rt = R4 @ _ry(q5) @ _rz(q6)
        fl = P6 + Rt[:, 2] * (g.flange - g.h5)
        return FK6(E, P4, P5, P6, fl, fl + Rt[:, 2] * g.tool, Rt)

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
        l3e, late, phi = self._eff()
        c1, s1 = np.cos(q1), np.sin(q1)
        u = np.stack([c1, s1, np.zeros_like(c1)], axis=1)
        v = np.stack([-s1, c1, np.zeros_like(c1)], axis=1)
        w = np.array([0.0, 0.0, 1.0])
        S = u * self.a1 + w * self.h1
        E = S + self.l2 * (np.sin(q2)[:, None] * u + np.cos(q2)[:, None] * w) + self.lateral * v
        th = q2 + q3 + phi
        T = E + l3e * (np.sin(th)[:, None] * u + np.cos(th)[:, None] * w) + (late - self.lateral) * v
        return E, T, np.einsum("ij,ij->i", T, u)

    def min_height_many(self, deg_motor: np.ndarray) -> np.ndarray:
        E, T, _ = self.fk_many(deg_motor)
        return np.minimum(E[:, 2], T[:, 2])

    def singular_mask(self, deg_motor: np.ndarray) -> np.ndarray:
        """Tekilliğe yakın satırlar True (kol düz veya uç taban ekseninde)."""
        D = np.asarray(deg_motor, float).reshape(-1, len(self.maps))
        q3 = np.radians((D[:, 2] - self.maps[2].offset_deg) * self.maps[2].sign) + self.phi_eff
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
        q1, q2, q3 = self.to_model(deg_motor[:3])
        l3e, late, phi = self._eff()
        f = self.fk(deg_motor)
        u, v, w = f.u, np.array([-f.u[1], f.u[0], 0.0]), np.array([0.0, 0.0, 1.0])
        e2 = math.cos(q2) * u - math.sin(q2) * w
        e3 = math.cos(q2 + q3 + phi) * u - math.sin(q2 + q3 + phi) * w
        radial = float(f.tcp @ u)
        J = np.stack([radial * v - late * u, self.l2 * e2 + l3e * e3, l3e * e3], axis=1)
        return J * np.array([m.sign for m in self.maps]) * (math.pi / 180.0)

    def singularity(self, deg_motor: Sequence[float]) -> str:
        """Tekilliğe yakınsa açıklaması, değilse ''."""
        q3 = float(self.to_model(deg_motor[:3])[2]) + self.phi_eff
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
                1.0 if float(self.to_model(deg_motor[:3])[2]) + self.phi_eff >= 0 else -1.0)

    def ik_branch(self, pts: np.ndarray, branch: tuple, q1_near: float) -> np.ndarray:
        """pts (n,3) -> model açıları (n,3, rad), sabit dalda ve sürekli. Erişilemeyen satırlar NaN."""
        side, es = branch
        L3, late, phi = self._eff()
        P = np.asarray(pts, float)
        with np.errstate(invalid="ignore"):
            radial = side * np.sqrt(P[:, 0] ** 2 + P[:, 1] ** 2 - late ** 2)
            r, zt = radial - self.a1, P[:, 2] - self.h1
            c3 = (r * r + zt * zt - self.l2 ** 2 - L3 ** 2) / (2 * self.l2 * L3)
            c3 = np.where(np.abs(c3) <= 1 + 1e-9, np.clip(c3, -1, 1), np.nan)
            q3 = es * np.arccos(c3)
            q1 = np.arctan2(P[:, 1], P[:, 0]) - np.arctan2(late, radial)
        q2 = np.arctan2(r, zt) - np.arctan2(L3 * np.sin(q3), self.l2 + L3 * np.cos(q3))
        q3 = q3 - phi
        ok = ~np.isnan(q1)
        if ok.all():
            q1 = np.unwrap(q1)
            q1 += 2 * math.pi * round((q1_near - q1[0]) / (2 * math.pi))
        return np.stack([q1, (q2 + math.pi) % (2 * math.pi) - math.pi, (q3 + math.pi) % (2 * math.pi) - math.pi],
                        axis=1)

    # ---- ters kinematik (analitik, konum) ----
    def ik_solve(self, target_xyz: Sequence[float], q_init_motor: Sequence[float],
                 elbow: str = "nearest") -> IKResult:
        """XYZ hedefi için motor açıları. elbow: 'up', 'down' veya 'nearest' (mevcut açıya en yakın)."""
        x, y, z = (float(v) for v in target_xyz[:3])
        if not all(math.isfinite(v) for v in (x, y, z)):
            return IKResult(None, "Geçersiz hedef")
        L3e, late, phi = self._eff()
        rho2 = x * x + y * y - late ** 2
        if rho2 < -1e-9:
            return IKResult(None, f"Taban eksenine çok yakın (yanal ofset {abs(late):.0f} mm)")
        radial = math.sqrt(max(0.0, rho2))
        if abs(x) < 1e-6 and abs(y) < 1e-6:
            base_options = [(float(self.to_model(q_init_motor)[0]), 0.0)]     # eksen üstü: tabanı koru
        else:                                      # ileri ve "arkaya uzanma"
            a = math.atan2(y, x)
            base_options = [(a - math.atan2(late, rr), rr) for rr in (radial, -radial)]
        reachable = False
        sols: list[list[float]] = []
        for q1, rr in base_options:
            r = rr - self.a1
            zt = z - self.h1
            d2 = r * r + zt * zt
            L2, L3 = self.l2, L3e
            c3 = (d2 - L2 * L2 - L3 * L3) / (2 * L2 * L3)
            if c3 < -1.0 - 1e-9 or c3 > 1.0 + 1e-9:
                continue
            reachable = True
            c3 = max(-1.0, min(1.0, c3))
            for q3 in {math.acos(c3), -math.acos(c3)}:
                psi = math.atan2(L3 * math.sin(q3), L2 + L3 * math.cos(q3))
                q2 = math.atan2(r, zt) - psi
                deg = [(d + 180) % 360 - 180 for d in self.to_motor([q1, q2, q3 - phi])]
                if self._within_limits(deg):
                    sols.append(deg)
        if not reachable:
            dist = math.hypot(radial - abs(self.a1), z - self.h1)
            return IKResult(None, f"Erişim dışı: omuzdan {dist:.0f} mm, kol {abs(self.l2 - L3e):.0f}–"
                                  f"{self.l2 + L3e:.0f} mm arası erişir")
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

    # ---- 6 eksen poz IK (bilek küresel değil: 1-B tarama + analitik 3R) ----
    def ik_pose(self, target_xyz: Sequence[float], z_axis: Sequence[float], q_init6: Sequence[float],
                x_axis: Optional[Sequence[float]] = None, samples: int = 720) -> IK6Result:
        """TCP konumu ve takım ekseni (J6 ekseni, flanştan dışarı) için 6 motor açısı (°).

        J5/J6 kesişimi P6 = TCP - z·(flanş - h5 + takım) hedeften bilinir. J5 ekseni y5 hem z'ye hem ön kola dik
        olmalı; y5'i z'ye dik düzlemde α açısıyla tarar, her α için J4/J5 kesişimi P5 = P6 - j6_offset·y5
        noktasına 3R'yi analitik çözer ve d3·y5 = 0 koşulunun köklerini ikiye bölmeyle bulur. x_axis verilirse
        J6 çenelerin bu yöne açılması için seçilir, verilmezse J6 q_init6'daki değerinde kalır (TCP'yi etkilemez).
        Eklem limitleri, zemin ve dirsek dalları denetlenir; q_init6'ya en yakın çözüm döner."""
        g = self.wrist
        if not g.enabled:
            return IK6Result(None, "Bilek modülü kapalı: 6 eksen poz çözümü yok")
        p = np.asarray(target_xyz, float)[:3]
        z = np.asarray(z_axis, float)[:3]
        if not (np.isfinite(p).all() and np.isfinite(z).all()) or np.linalg.norm(z) < 1e-9:
            return IK6Result(None, "Geçersiz hedef")
        z = z / np.linalg.norm(z)
        P6 = p - z * (g.flange - g.h5 + g.tool)
        a = np.cross(z, [0.0, 0.0, 1.0] if abs(z[2]) < 0.9 else [1.0, 0.0, 0.0])
        a /= np.linalg.norm(a)
        b = np.cross(z, a)
        Lw = self.l3 + g.h5                       # J3 -> J4/J5 kesişimi, ön kol boyunca
        q0 = np.asarray(q_init6, float)
        sols = []

        def y5(al):
            return np.cos(al)[:, None] * a + np.sin(al)[:, None] * b

        def solve(al, side, es):
            Y = y5(al)
            Q = self._ik3(P6 - g.j6_offset * Y, Lw, side, es)
            th = Q[:, 1] + Q[:, 2]
            c1, s1 = np.cos(Q[:, 0]), np.sin(Q[:, 0])
            d3 = np.stack([np.sin(th) * c1, np.sin(th) * s1, np.cos(th)], axis=1)
            return Q, Y, np.einsum("ij,ij->i", d3, Y)

        al = np.linspace(-math.pi, math.pi, samples + 1)
        for side in (1.0, -1.0):
            for es in (1.0, -1.0):
                _, _, f = solve(al, side, es)
                for i in np.flatnonzero(np.isfinite(f[:-1]) & np.isfinite(f[1:]) & (np.sign(f[:-1]) != np.sign(f[1:]))):
                    lo, hi, flo = al[i], al[i + 1], f[i]
                    for _ in range(50):
                        mid = 0.5 * (lo + hi)
                        fm = solve(np.array([mid]), side, es)[2][0]
                        if not math.isfinite(fm):
                            break
                        if np.sign(fm) == np.sign(flo):
                            lo, flo = mid, fm
                        else:
                            hi = mid
                    Q, Y, fm = solve(np.array([0.5 * (lo + hi)]), side, es)
                    if not (math.isfinite(fm[0]) and abs(fm[0]) < 1e-6):
                        continue
                    sol = self._wrist_from_arm(Q[0], Y[0], z, x_axis, float(q0[5]) if len(q0) > 5 else 0.0)
                    if sol is not None:
                        sols.append(sol)
        polished = self._ik_pose_newton(p, z, x_axis, q0)           # başlangıca yakın kök tarama aralığına
        if polished is not None:                                    # sığmayabilir (teğete yakın iki kök)
            sols.append(polished)
        if not sols:
            return IK6Result(None, "Bu konum ve yön için çözüm yok (erişim dışı)")
        ok = [d for d in sols if self._within_limits(d[:3])
              and all(lo - 1e-6 <= v <= hi + 1e-6 for v, (lo, hi) in zip(d[3:], WRIST_LIMITS))]
        if not ok:
            return IK6Result(None, "Hedefe yalnızca eklem limitleri dışındaki bir duruşla ulaşılabiliyor")
        old = self.wrist_deg
        safe = []
        for d in ok:
            f6 = self.fk6(d)
            if min(f6.elbow[2], f6.j5[2], f6.flange[2], f6.tcp[2]) >= self.floor_z + self.clearance:
                safe.append(d)
        self.wrist_deg = old
        if not safe:
            return IK6Result(None, f"Zemine çok yakın (en az {self.floor_z + self.clearance:.0f} mm yükseklik)")
        safe.sort(key=lambda d: float(np.sum((np.asarray(d) - q0[:len(d)]) ** 2)))
        return IK6Result(safe[0], "", len(safe))

    def _ik_pose_newton(self, p, z, x_axis, q0, iters: int = 40) -> Optional[list]:
        """q0'dan sönümlü en küçük kareler (sayısal Jacobian): konum + takım ekseni (+ çene yönü)."""
        if len(q0) < 6 or not np.isfinite(q0[:6]).all():
            return None
        x = None if x_axis is None else np.asarray(x_axis, float)[:3]
        if x is not None:
            x = x - (x @ z) * z
            if np.linalg.norm(x) < 1e-9:
                return None
            x = x / np.linalg.norm(x)
        q = np.asarray(q0[:6], float).copy()
        free = 6 if x is not None else 5                            # çene yönü yoksa J6 sabit

        def res(qq):
            f = self.fk6(qq)
            r = [(f.tcp - p) / 100.0, f.R[:, 2] - z]
            if x is not None:
                r.append(f.R[:, 0] - x)
            return np.concatenate(r)

        for _ in range(iters):
            r = res(q)
            if np.abs(r).max() < 1e-9:
                break
            J = np.empty((len(r), free))
            for k in range(free):
                dq = np.zeros(6)
                dq[k] = 1e-4
                J[:, k] = (res(q + dq) - r) / 1e-4
            step = np.linalg.solve(J.T @ J + 1e-6 * np.eye(free), -J.T @ r)
            q[:free] += np.clip(step, -10.0, 10.0)
        f = self.fk6(q)
        if np.linalg.norm(f.tcp - p) > 1e-4 or np.linalg.norm(f.R[:, 2] - z) > 1e-7 \
                or (x is not None and np.linalg.norm(f.R[:, 0] - x) > 1e-7):
            return None
        q[:3] = (q[:3] + 180) % 360 - 180
        return [float(v) for v in q]

    def _ik3(self, P: np.ndarray, L3: float, side: float, es: float) -> np.ndarray:
        """Ön kol ekseni üstündeki bir nokta (J3'ten L3) için 3R model açıları (n,3, rad); erişilemezse NaN."""
        late = self.lateral
        with np.errstate(invalid="ignore"):
            radial = side * np.sqrt(P[:, 0] ** 2 + P[:, 1] ** 2 - late ** 2)
            r, zt = radial - self.a1, P[:, 2] - self.h1
            c3 = (r * r + zt * zt - self.l2 ** 2 - L3 ** 2) / (2 * self.l2 * L3)
            c3 = np.where(np.abs(c3) <= 1 + 1e-12, np.clip(c3, -1, 1), np.nan)
            q3 = es * np.arccos(c3)
            q1 = np.arctan2(P[:, 1], P[:, 0]) - np.arctan2(late, radial)
            q2 = np.arctan2(r, zt) - np.arctan2(L3 * np.sin(q3), self.l2 + L3 * np.cos(q3))
        wrap = lambda x: (x + math.pi) % (2 * math.pi) - math.pi      # noqa: E731
        return np.stack([wrap(q1), wrap(q2), q3], axis=1)

    def _wrist_from_arm(self, q, y5, z, x_axis, q6_keep) -> Optional[list]:
        """Kol açıları (model, rad) ve J5 ekseni yönünden J4, J5, J6 (°) -> 6 motor açısı."""
        q1, q2, q3 = (float(v) for v in q)
        u = np.array([math.cos(q1), math.sin(q1), 0.0])
        v = np.array([-u[1], u[0], 0.0])
        w = np.array([0.0, 0.0, 1.0])
        th = q2 + q3
        d3 = math.sin(th) * u + math.cos(th) * w
        e3 = math.cos(th) * u - math.sin(th) * w
        q4 = math.atan2(-float(y5 @ -v), float(y5 @ e3))      # y5 = Rm·(-sin q4, cos q4, 0)
        R4 = np.stack([-v, e3, d3], axis=1) @ _rz(q4)
        q5 = math.atan2(float(z @ R4[:, 0]), float(z @ R4[:, 2]))
        if x_axis is None:
            q6 = math.radians(q6_keep)
        else:
            x = np.asarray(x_axis, float)[:3]
            R5 = R4 @ _ry(q5)
            q6 = math.atan2(float(x @ R5[:, 1]), float(x @ R5[:, 0]))
        arm = [(d + 180) % 360 - 180 for d in self.to_motor([q1, q2, q3])]
        return arm + [math.degrees(q4), math.degrees(q5), math.degrees(q6)]

    def ik(self, target_xyz, q_init_motor, elbow: str = "nearest") -> Optional[list[float]]:
        return self.ik_solve(target_xyz, q_init_motor, elbow).solution

    def _within_limits(self, deg: Sequence[float]) -> bool:
        return all(j.min_deg - 1e-6 <= d <= j.max_deg + 1e-6 for d, j in zip(deg, JOINTS))

    def max_reach(self) -> float:
        return self.l2 + self.l3_eff

    # ---- kalıcılık ----
    def to_dict(self) -> dict:
        d = dict(h1=self.h1, a1=self.a1, l2=self.l2, l3=self.l3, lateral=self.lateral, floor_z=self.floor_z,
                 clearance=self.clearance, maps=[asdict(m) for m in self.maps],
                 home=list(self.home), wrist=self.wrist.to_dict(), design_rev=DESIGN_REV)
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
                   l2=num("l2", 248.2, 1, 2000), l3=num("l3", J4_TOP_FROM_J3_MM, 1, 2000),
                   lateral=num("lateral", 40.9, -300, 300),
                   floor_z=num("floor_z", 0.0, -2000, 2000), clearance=num("clearance", 20.0, 0, 500),
                   maps=tuple(maps), home=home, wrist=WristGeometry.from_dict(d.get("wrist")))


BUNDLED_CONFIG = os.path.join(os.path.dirname(__file__), "assets", "robot_config.json")

# Tasarım sürümü: 2 = Montaj1.STEP ölçüleri (HMI 1.11.0). Eski sürümlerin kaydettiği kullanıcı ayarında
# eski paket varsayılanı duran boylar ölçüm değil, yenilenmemiş varsayılandır; yüklerken tasarım değerine
# çevrilir (ör. l3 190 ön kolu 3B'de kısa çiziyordu). Kullanıcının elle/kalibrasyonla girdiği değerlere dokunulmaz.
# 3 = bilek modülü v3.1 (HMI 1.13.0): l3 artık J3 -> J4 servo üstü (251.1); gripper boyu ve bilek `wrist`te.
# Eski l3 (J3 -> çene uçları, J4 korna yüzü + 77 mm gripper) 2. sürümden yüklenirken 82.4 mm kısaltılır;
# kalibrasyonla girilmiş değerler de (aynı gripper varsayımıyla) aynı farkla çevrilir.
DESIGN_REV = 3
_OLD_DESIGN_DEFAULTS = {"h1": (163.0,), "l2": (246.0,), "l3": (190.0,), "lateral": (0.0,)}
_REV3_L3_SHIFT = J4_HORN_FROM_TOP_MM + TOOL_LEN_MM      # 82.4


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
    for key, olds in (_OLD_DESIGN_DEFAULTS.items() if rev < 2 else ()):
        try:
            if key in out and any(abs(float(out[key]) - o) < 1e-6 for o in olds):
                out[key] = getattr(ref, key) + (_REV3_L3_SHIFT if key == "l3" else 0.0)
        except (TypeError, ValueError):
            pass
    if rev < 3 and "l3" in out:                       # J3 -> TCP  =>  J3 -> J4 servo üstü
        try:
            out["l3"] = round(float(out["l3"]) - _REV3_L3_SHIFT, 2)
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
                save_model(model, p, source="Sürüm göçü")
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


CHANGE_LOG_FILE = "ayar_gunlugu.csv"


def config_hash_path(path: Optional[str] = None) -> str:
    """Ayar dosyasının SHA256 özeti yanında durur (ISO 10218-1:2025 5.3.5: ayar bütünlüğü)."""
    return (path or user_config_path()) + ".sha256"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def config_integrity(path: Optional[str] = None) -> str:
    """'ok' · 'missing' (dosya yok) · 'unsigned' (özet yok: eski sürüm yazdı) · 'changed' (uygulama dışında değişmiş)."""
    path = path or user_config_path()
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
    except OSError:
        return "missing"
    try:
        with open(config_hash_path(path), encoding="utf-8") as f:
            want = f.read().split()[0].lower()
    except (OSError, IndexError):
        return "unsigned"
    return "ok" if want == _sha256(text) else "changed"


def _flat(d, prefix: str = "") -> dict:
    """{'maps': [{'sign': 1}]} -> {'maps[1].sign': 1}: değişiklik günlüğü için düz anahtarlar."""
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flat(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(d, list) and d and isinstance(d[0], (dict, list)):
        for i, v in enumerate(d, start=1):
            out.update(_flat(v, f"{prefix}[{i}]"))
    else:
        out[prefix] = d
    return out


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, list):
        return " ".join(_fmt(x) for x in v)
    return "" if v is None else str(v)


def _same(a, b) -> bool:
    if isinstance(a, list) or isinstance(b, list):
        return (isinstance(a, list) and isinstance(b, list) and len(a) == len(b)
                and all(_same(x, y) for x, y in zip(a, b)))
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return a == b


def config_changes(old: Optional[dict], new: dict) -> List[tuple]:
    """(alan, eski, yeni) listesi; sayılarda 1e-6 altı fark yok sayılır."""
    if not old:
        return [("(dosya)", "", "ilk kayıt")]
    a, b = _flat(old), _flat(new)
    return [(key, _fmt(a.get(key)), _fmt(b.get(key))) for key in sorted(set(a) | set(b))
            if key != "design_rev" and not _same(a.get(key), b.get(key))]


def change_log_path() -> str:
    from .config import data_dir
    return os.path.join(data_dir(), CHANGE_LOG_FILE)


def log_changes(changes: Sequence[tuple], source: str = "") -> None:
    """Değişiklik günlüğüne ekler: tarih;saat;kaynak;alan;eski;yeni (Excel'de ; ayraçla açılır)."""
    if not changes:
        return
    path = change_log_path()
    new = not os.path.exists(path)
    lt = time.localtime()
    day, clock = time.strftime("%Y-%m-%d", lt), time.strftime("%H:%M:%S", lt)
    with open(path, "a", encoding="utf-8", newline="") as f:
        if new:
            f.write("\ufeffTarih;Saat;Kaynak;Alan;Eski;Yeni\r\n")
        for key, old, val in changes:
            cells = [day, clock, source or "-", key, old, val]
            f.write(";".join(c.replace(";", ",").replace("\n", " ") for c in cells) + "\r\n")


def save_model(model: KinematicModel, path: Optional[str] = None, source: str = "") -> str:
    """Atomik kayıt + SHA256 özeti; kullanıcı ayarına yazılırken değişen alanlar günlüğe eklenir."""
    path = path or user_config_path()
    old = None
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        pass
    text = model.to_json()
    atomic_write_text(path, text)
    try:
        atomic_write_text(config_hash_path(path), _sha256(text) + "\n")
    except OSError:
        pass
    if os.path.abspath(path) == os.path.abspath(user_config_path()):
        try:
            log_changes(config_changes(old, model.to_dict()), source)
        except OSError:
            pass
    return path
