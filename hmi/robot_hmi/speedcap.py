"""Manuel modda azaltılmış hız: kol ucu (TCP) en çok MANUAL_TCP_MAX_MM_S (ISO 10218-1, 250 mm/s).

Saf modül (Qt yok). Eklem hızları %100'de J1 30, J2 15, J3 20 °/s ve bilek servoları 180 °/s; kol uzanmışken
J1 jog'u ucu ~360 mm/s'ye, J4 ise bükük bilekte ~600 mm/s'ye çıkarabiliyordu (fark analizi #6, tahmin).
Sınır duruşa göre hesaplanır: eklemin uca kolu (mm/°) kadar hız kısılır, kol topluyken jog tam hızda kalır.

- Eklem jog'u (J1–J3): JOG hız oranı (−1..1) kısılır.
- MoveJ: firmware eklemleri aynı anda vardırır (hız vektörü sabit yön); yol boyunca en yüksek uç hızı
  ölçülür, aşarsa hareket daha düşük hızla S-curve yörünge olarak gönderilir.
- Bilek servoları (J4–J6): °/s komutu kısılır.
- MoveL (100 mm/s) ve XYZ jog (60 mm/s) zaten sınırın altında.
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np

from .config import J4_MAX_VEL_DEG_S, JOINTS, MANUAL_TCP_MAX_MM_S

VMAX = np.array([j.max_vel for j in JOINTS], float)
PATH_SAMPLES = 33


def _pct(speed_pct: float) -> float:
    return max(0.01, float(speed_pct) / 100.0)


def joint_lever(model, angles: Sequence[float], idx: int) -> float:
    """J1–J3: eklem 1° döndüğünde ucun yer değiştirmesi (mm/°)."""
    return float(np.linalg.norm(model.jacobian(list(angles)[:3])[:, idx]))


def jog_frac(model, angles: Sequence[float], idx: int, speed_pct: float,
             limit: float = MANUAL_TCP_MAX_MM_S) -> float:
    """Eklem jog'unda gönderilecek hız oranı (0..1): uç hızı limit'i aşmasın."""
    v = joint_lever(model, angles, idx) * VMAX[idx] * _pct(speed_pct)
    return 1.0 if v <= limit else max(0.0, limit / v)


def movej_peak(model, q0: Sequence[float], q1: Sequence[float], speed_pct: float) -> float:
    """Firmware MoveJ'nin (eşzamanlı varış, seyir hızı) yol boyunca en yüksek uç hızı, mm/s."""
    q0, q1 = np.asarray(q0[:3], float), np.asarray(q1[:3], float)
    d = q1 - q0
    t = float(np.max(np.abs(d) / (VMAX * _pct(speed_pct))))
    if t <= 1e-9:
        return 0.0
    v = d / t
    return max(float(np.linalg.norm(model.jacobian(list(q0 + s * d)) @ v))
               for s in np.linspace(0.0, 1.0, PATH_SAMPLES))


def plan_peak(model, points, dt_ms: float) -> float:
    """Yörünge noktalarının (motor açıları, dt aralıklı) en yüksek uç hızı, mm/s."""
    P = np.asarray(points, float)
    if len(P) < 2 or dt_ms <= 0:
        return 0.0
    _, tcp, _ = model.fk_many(P[:, :3])
    return float(np.max(np.linalg.norm(np.diff(tcp, axis=0), axis=1)) / (dt_ms / 1000.0))


def wrist_lever(model, deg6: Sequence[float], joint: int) -> float:
    """J4/J5/J6: eklem 1° döndüğünde ucun yer değiştirmesi (mm/°), sayısal türev."""
    q = [float(a) if a is not None else 0.0 for a in list(deg6) + [0.0] * (6 - len(deg6))][:6]
    i = joint - 1
    a, b = list(q), list(q)
    a[i] += 0.5
    b[i] -= 0.5
    return float(np.linalg.norm(model.fk6(a).tcp - model.fk6(b).tcp))


def servo_speed(model, deg6: Sequence[float], joint: int, speed_pct: float,
                requested: Optional[float] = None, limit: float = MANUAL_TCP_MAX_MM_S) -> Optional[float]:
    """Bilek servosuna gönderilecek °/s (firmware ayrıca SPEED % ile çarpar). Sınır bağlamıyorsa requested."""
    want = float(requested) if requested is not None else J4_MAX_VEL_DEG_S
    lever = wrist_lever(model, deg6, joint)
    if lever <= 1e-6:
        return requested
    cap = limit / (lever * _pct(speed_pct))
    if want <= cap:
        return requested
    return max(1.0, math.floor(cap))


def capped_pct(speed_pct: float, peak: float, limit: float = MANUAL_TCP_MAX_MM_S) -> int:
    """Uç hızını limit'e indiren hız yüzdesi (uç hızı yüzdeyle doğru orantılı; %5 pay)."""
    if peak <= limit:
        return int(speed_pct)
    return max(1, int(math.floor(float(speed_pct) * limit / peak * 0.95)))
