"""SafetyValidator: ITransport'a inen her hareket komutu önce buradan geçer.

Kontroller: bağlantı, taze telemetri, kilitli alarm, enable, homing, hareket sürüyor mu,
yazılım limitleri, zemin çarpışması (yol boyunca).
"""
from __future__ import annotations

import math
from typing import NamedTuple, Optional, Sequence

import numpy as np

from .config import J4_MAX_DEG, J4_MIN_DEG, JOG_PERIOD_S, JOG_TTL_MS, JOINTS, N_JOINTS, ramp_stop_deg
from .kinematics import WRIST_LIMITS, KinematicModel
from .trajectory import JogPlan, LinearPlan, plan_cartesian, plan_joint, plan_linear, plan_xyz_jog
from .store import RobotSnapshot


class Result(NamedTuple):
    ok: bool
    reason: str = ""


OK = Result(True)


class SafetyValidator:
    def __init__(self, model: Optional[KinematicModel] = None):
        self.model = model or KinematicModel()

    # ---- ortak önkoşullar ----
    def _link(self, s: RobotSnapshot) -> Result:
        if not s.connected:
            return Result(False, "Bağlı değil")
        if s.tlm_stale:
            return Result(False, "Cihazdan telemetri gelmiyor")
        if s.latched:
            return Result(False, "Kilitli alarm var, önce CLEAR FAULT")
        return OK

    def _common(self, s: RobotSnapshot) -> Result:
        r = self._link(s)
        if not r.ok:
            return r
        if not s.enabled:
            return Result(False, "Motorlar kapalı")
        return OK

    # ---- komut bazlı ----
    def check_enable(self, s: RobotSnapshot, on: bool) -> Result:
        if not s.connected:
            return Result(False, "Bağlı değil")
        if on:
            return self._link(s)
        return OK                                  # gücü kesmek her zaman serbest

    def check_j4(self, s: RobotSnapshot, deg: Optional[float] = None,
                 limits: Optional[tuple] = None) -> Result:
        """J4 bilek servosu. Step motorlardan bağımsız (servo ayrı beslenir): EN/referans gerekmez,
        ama kilitli alarmda hareket yok. Sınır: Ayarlar'daki J4 aralığı."""
        r = self._link(s)
        if not r.ok:
            return r
        if not s.has_j4:
            return Result(False, "Cihazda J4 yok (Bilek ve gripper profilini yükleyin)")
        if deg is not None:
            mn, mx = limits or (J4_MIN_DEG, J4_MAX_DEG)
            if not (math.isfinite(deg) and mn <= deg <= mx):
                return Result(False, f"J4 açısı {mn:.0f}..{mx:.0f}° olmalı")
        return OK

    def check_wrist(self, s: RobotSnapshot, joint: int, deg: Optional[float] = None,
                    limits: Optional[tuple] = None) -> Result:
        """Bilek modülü J5/J6 (J4 için check_j4). Önkoşullar J4 ile aynı; ayrıca yeni açıda flanş ve TCP
        zemin payının altına inmemeli (bilek ucu J1–J3'ten bağımsız hareket ettirir)."""
        if joint == 4:
            r = self.check_j4(s, deg, limits)
        else:
            r = self._link(s)
            if r.ok and not s.has_j56:
                r = Result(False, f"Cihazda J{joint} yok (6 eksen bilek profilini yükleyin)")
            if r.ok and deg is not None:
                mn, mx = limits or WRIST_LIMITS[joint - 4]
                if not (math.isfinite(deg) and mn <= deg <= mx):
                    r = Result(False, f"J{joint} açısı {mn:.0f}..{mx:.0f}° olmalı")
        if not r.ok or deg is None or not self.model.wrist.enabled or not s.homed:
            return r
        w = [0.0 if a is None else float(a) for a in (s.j4, s.j5, s.j6)]
        w[joint - 4] = float(deg)
        f = self.model.fk6(list(s.angles[:3]) + w)
        if min(f.flange[2], f.tcp[2]) < self.model.floor_z + self.model.clearance:
            return Result(False, f"Bu J{joint} açısında uç zemine çok yakın "
                                 f"(en az {self.model.floor_z + self.model.clearance:.0f} mm)")
        return OK

    def check_gripper(self, s: RobotSnapshot, pct: Optional[float] = None) -> Result:
        """Gripper aç/kapat. Motorların açık ya da referanslı olması gerekmez (gripper ayrı beslenir);
        pct verilmezse yalnızca önkoşullar (panelin etkinliği için)."""
        r = self._link(s)
        if not r.ok:
            return r
        if not s.has_gripper:
            return Result(False, "Cihazda gripper yok (Gripper profilini yükleyin)")
        if pct is not None and not (math.isfinite(pct) and 0.0 <= pct <= 100.0):
            return Result(False, "Gripper açıklığı 0..100 olmalı")
        return OK

    def check_zero(self, s: RobotSnapshot, pose: Optional[Sequence[float]] = None) -> Result:
        r = self._common(s)
        if not r.ok:
            return r
        if s.moving:
            return Result(False, "Hareket sürüyor")
        if pose is not None:
            if len(pose) != N_JOINTS or not all(math.isfinite(a) for a in pose):
                return Result(False, "Geçersiz referans pozu")
            for j, a in zip(JOINTS, pose):
                if not j.min_deg <= a <= j.max_deg:
                    return Result(False, f"{j.key} {a:+.1f}° limit dışı ({j.min_deg:.0f}..{j.max_deg:.0f}°)")
        return OK

    def stop_distance(self, joint_idx: int, speed_pct: int) -> float:
        """Jog bırakıldığında eklemin kat edeceği en fazla açı (derece): gecikme + yavaşlama."""
        j = JOINTS[joint_idx]
        p = max(0.1, speed_pct / 100.0)
        v, a = j.max_vel * p, j.max_acc                    # firmware: jog ivmesi ölçeklenmez
        return v * (JOG_TTL_MS / 1000.0 + JOG_PERIOD_S) + ramp_stop_deg(v, a)

    def check_jog(self, s: RobotSnapshot, joint_idx: int, direction: int) -> Result:
        r = self._common(s)
        if not r.ok:
            return r
        if s.fsm == "MOVING" or s.loading:
            return Result(False, "Hareket sürüyor, bitmesini bekleyin veya STOP")
        if not s.homed:
            return OK                              # konum bilinmiyor: limit/çarpışma denetlenemez
        j = JOINTS[joint_idx]
        a = s.angles[joint_idx]
        if (direction > 0 and a >= j.max_deg) or (direction < 0 and a <= j.min_deg):
            return Result(False, f"{j.key} yazılım limitinde")
        ahead = list(s.angles)
        ahead[joint_idx] = a + direction * self.stop_distance(joint_idx, s.speed_pct)
        ahead[joint_idx] = max(j.min_deg, min(j.max_deg, ahead[joint_idx]))
        m = self.model
        if m.hits_floor(ahead) and m.min_height(ahead) < m.min_height(s.angles) - 1e-6:
            return Result(False, "Zemine yaklaşıyor (çarpışma koruması)")
        return OK

    def check_move(self, s: RobotSnapshot, targets: Sequence[float]) -> Result:
        r = self._common(s)
        if not r.ok:
            return r
        if not s.homed:
            return Result(False, "Önce referans alın (Home yap)")
        if s.moving:
            return Result(False, "Hareket sürüyor, bitmesini bekleyin veya STOP")
        if len(targets) != N_JOINTS or not all(math.isfinite(t) for t in targets):
            return Result(False, "Geçersiz hedef")
        for j, t in zip(JOINTS, targets):
            if not (j.min_deg <= t <= j.max_deg):
                return Result(False, f"{j.key} hedefi limit dışı ({j.min_deg:.0f}..{j.max_deg:.0f}°)")
        return self.check_path(s.angles, targets)

    def check_move_l(self, s: RobotSnapshot, xyz: Sequence[float]) -> LinearPlan:
        """Düz çizgi planı; erişim, limit, tekillik ve zemin denetimi planlayıcının içinde."""
        r = self.check_move(s, s.angles)
        if not r.ok:
            return LinearPlan(False, r.reason)
        return plan_linear(self.model, s.angles, xyz, s.speed_pct)

    def check_chain(self, s: RobotSnapshot, kind: str, targets, blends) -> LinearPlan:
        """Blendli zincir planı (kind 'L' = uçta düz çizgiler, 'J' = eklem uzayı)."""
        r = self.check_move(s, s.angles)
        if not r.ok:
            return LinearPlan(False, r.reason)
        for t in targets:
            r = self.check_move(s, list(t))
            if not r.ok:
                return LinearPlan(False, r.reason)
        if kind == "L":
            return plan_cartesian(self.model, s.angles, [self.model.tcp(t) for t in targets], s.speed_pct, blends)
        return plan_joint(self.model, s.angles, targets, s.speed_pct, blends)

    def check_move_j_smooth(self, s: RobotSnapshot, targets) -> LinearPlan:
        """MoveJ'yi S-curve yörünge olarak planla (yumuşak MoveJ)."""
        r = self.check_move(s, list(targets))
        if not r.ok:
            return LinearPlan(False, r.reason)
        return plan_joint(self.model, s.angles, [list(targets)], s.speed_pct)

    def check_jog_xyz(self, s: RobotSnapshot, direction: np.ndarray, origin: np.ndarray) -> JogPlan:
        r = self._common(s)
        if not r.ok:
            return JogPlan(False, r.reason)
        if not s.homed:
            return JogPlan(False, "XYZ jog referans ister: önce home alın")
        if s.fsm == "MOVING" or s.loading:
            return JogPlan(False, "Hareket sürüyor, bitmesini bekleyin veya STOP")
        return plan_xyz_jog(self.model, s.angles, direction, origin, s.speed_pct)

    def check_path(self, start: Sequence[float], end: Sequence[float]) -> Result:
        """MoveJ eklem uzayında doğrusal (tüm eklemler aynı anda varır): yolu 1°'lik adımlarla tara."""
        a, b = np.asarray(start, float), np.asarray(end, float)
        n = int(max(2, np.max(np.abs(b - a)) // 1.0 + 2))
        m = self.model
        start_h = m.min_height(a)
        for k in range(1, n + 1):
            q = a + (b - a) * (k / n)
            h = m.min_height(q)
            # zaten zemine yakın bir pozdan uzaklaşmaya izin ver, yaklaşmaya verme
            if h < m.floor_z + m.clearance and h < start_h - 1e-6:
                return Result(False, f"Yol zemine çarpar (en düşük nokta {h:.0f} mm)")
        return OK
