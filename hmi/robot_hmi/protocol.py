"""Satır tabanlı ASCII protokol (CLAUDE.md, Firmware bölümü). Saf fonksiyonlar, I/O yok.

Not: CLAUDE.md'deki binary ICD (CRC16) sonraki aşamada bu katmanın yerine geçer.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from .config import GRIPPER_SPEED_MIN_PCT_S, GRIPPER_SPEED_PCT_S

# TX öncelikleri (küçük = yüksek öncelik)
P0, P1, P2, P3 = 0, 1, 2, 3


def estop() -> str: return "ESTOP"
def stop() -> str: return "STOP"
def bye() -> str: return "BYE"
def heartbeat() -> str: return "HB"
def clear() -> str: return "CLEAR"
def enable(on: bool) -> str: return f"EN {1 if on else 0}"
def speed(pct: int) -> str: return f"SPEED {int(pct)}"
def tlm(period_ms: int) -> str: return f"TLM {int(period_ms)}"


def jog(joint_idx: int, vel: float, ttl_ms: int) -> str:
    return f"JOG {joint_idx + 1} {vel:.3f} {int(ttl_ms)}"


def move_j(angles: Sequence[float]) -> str:
    if not all(math.isfinite(a) for a in angles):
        raise ValueError("MOVEJ açıları sonlu sayı olmalı")
    return "MOVEJ " + " ".join(f"{a:.3f}" for a in angles)


def zero(pose: Optional[Sequence[float]] = None) -> str:
    """Referans: kol şu an 'pose' açılarında (verilmezse dik sıfır pozunda)."""
    if pose is None:
        return "ZERO"
    if not all(math.isfinite(a) for a in pose):
        raise ValueError("ZERO açıları sonlu sayı olmalı")
    return "ZERO " + " ".join(f"{a:.3f}" for a in pose)


def jog_v(frac: Sequence[float], ttl_ms: int) -> str:
    return "JOGV " + " ".join(f"{v:.4f}" for v in frac) + f" {int(ttl_ms)}"


def traj_begin(n: int, dt_ms: int) -> str: return f"TRAJ {int(n)} {int(dt_ms)}"
def traj_point(i: int, a: Sequence[float]) -> str: return f"TP {i} " + " ".join(f"{v:.3f}" for v in a)
def traj_run() -> str: return "TRUN"


# Gripper (fw0.11): açıklık yüzdesi, 0 = kapalı, 100 = açık
def grip(pct: float, speed: Optional[float] = None) -> str:
    """GRIP p [v]: açıklık %, isteğe bağlı hız %/s (5..400). Hızsız: tam hız. Yavaş v'de kapanışın son %20'si 25 %/s."""
    if not (math.isfinite(pct) and 0.0 <= pct <= 100.0):
        raise ValueError("gripper açıklığı 0..100 olmalı")
    if speed is None:
        return f"GRIP {pct:.1f}"
    if not (math.isfinite(speed) and GRIPPER_SPEED_MIN_PCT_S <= speed <= GRIPPER_SPEED_PCT_S):
        raise ValueError(f"gripper hızı {GRIPPER_SPEED_MIN_PCT_S:g}..{GRIPPER_SPEED_PCT_S:g} %/s olmalı")
    return f"GRIP {pct:.1f} {speed:.0f}"


def grip_hold() -> str: return "GRIPHOLD"   # o anki açıklıkta dur ve tut


def grip_off() -> str: return "GRIPOFF"


def grip_cal(closed_us: int, open_us: int) -> str: return f"GRIPCAL {int(closed_us)} {int(open_us)}"


# J4 bilek servosu (fw0.12): derece, 0 = servo ortası. Jog için JOG 4 v ttl (jog(3, ...)).
def j4(deg: float, speed: Optional[float] = None) -> str:
    """J4 a [v]: bilek açısı (°), isteğe bağlı hız °/s (firmware 1..60 kabul eder, SPEED çarpanı uygulanır)."""
    if not math.isfinite(deg):
        raise ValueError("J4 açısı sonlu sayı olmalı")
    if speed is None:
        return f"J4 {deg:.1f}"
    if not (math.isfinite(speed) and speed > 0):
        raise ValueError("J4 hızı pozitif olmalı")
    return f"J4 {deg:.1f} {speed:.0f}"


def j4_off() -> str: return "J4OFF"


def j4_cal(center_us: int, min_deg: float, max_deg: float) -> str:
    return f"J4CAL {int(center_us)} {min_deg:.0f} {max_deg:.0f}"


# Bilek modülü J5 (eğilme) ve J6 (dönme), fw0.16: J4 ile aynı komutlar, J5 / J5OFF / J5CAL, JOG 5 / JOG 6.
def wrist(joint: int, deg: float, speed: Optional[float] = None) -> str:
    """J4/J5/J6 a [v] (joint 4..6)."""
    if joint not in (4, 5, 6):
        raise ValueError("bilek eklemi 4..6 olmalı")
    return f"J{joint}" + j4(deg, speed)[2:]


def wrist_off(joint: int) -> str:
    if joint not in (4, 5, 6):
        raise ValueError("bilek eklemi 4..6 olmalı")
    return f"J{joint}OFF"


def wrist_cal(joint: int, center_us: int, min_deg: float, max_deg: float) -> str:
    if joint not in (4, 5, 6):
        raise ValueError("bilek eklemi 4..6 olmalı")
    return f"J{joint}" + j4_cal(center_us, min_deg, max_deg)[2:]


JOG_HEADS = ("JOG", "JOGV")
# STOP gelince kuyruktaki bu komutlar atılır (GRIP de hareket: durduktan sonra çalışmamalı)
MOTION_HEADS = JOG_HEADS + ("MOVEJ", "TRAJ", "TP", "TRUN", "GRIP", "J4", "J5", "J6")


def head_of(cmd: str) -> str:
    return cmd.split(" ", 1)[0].upper()


def priority_of(cmd: str) -> int:
    head = head_of(cmd)
    if head in ("ESTOP", "STOP"):
        return P0
    if head in ("HB", "GRIPHOLD"):           # GRIPHOLD: "Tut" bırakılınca bekletmeden dur
        return P1
    if head in JOG_HEADS + ("SPEED",):
        return P2
    return P3


@dataclass(frozen=True)
class Telemetry:
    t_ms: int
    state: str
    angles: tuple
    enabled: bool
    homed: bool
    speed: Optional[int] = None       # fw0.3+
    gripper: Optional[float] = None   # fw0.11, yalnızca gripper'lı derleme: açıklık %, None = bilinmiyor
    grip_state: Optional[str] = None  # "R" serbest, "M" gidiyor, "H" tutuyor; None = gripper yok
    j4: Optional[float] = None        # fw0.12, yalnızca J4'lü derleme: bilek açısı (°), None = serbest/bilinmiyor
    j4_state: Optional[str] = None    # "R" serbest, "M" gidiyor, "H" tutuyor; None = J4 yok
    j5: Optional[float] = None        # fw0.16, yalnızca J56'lı derleme (bilek modülü): J5 / J6 açısı (°)
    j5_state: Optional[str] = None
    j6: Optional[float] = None
    j6_state: Optional[str] = None


@dataclass(frozen=True)
class Message:
    kind: str          # TLM | OK | ERR | ALARM | WARN | BOOT | STAT | JOY | LAST | RAW
    text: str = ""
    tlm: Optional[Telemetry] = None


def parse_line(line: str) -> Optional[Message]:
    line = line.strip()
    if not line:
        return None
    if line.startswith("T,"):
        p = line.split(",")
        try:
            angles = (float(p[3]), float(p[4]), float(p[5]))
            if not all(math.isfinite(a) for a in angles) or p[6] not in "01" or p[7] not in "01":
                raise ValueError
            spd = int(p[8]) if len(p) > 8 else None
            gpos = gst = j4pos = j4st = None
            if len(p) > 10:
                if p[10] not in ("R", "M", "H", "N"):          # N: J4'lü derlemede gripper yok
                    raise ValueError
                g = float(p[9])
                if not math.isfinite(g):
                    raise ValueError
                if p[10] != "N":
                    gst = p[10]
                    gpos = None if g < 0 else g
            if len(p) > 12:
                if p[12] not in ("R", "M", "H"):
                    raise ValueError
                a4 = float(p[11])
                if not math.isfinite(a4):
                    raise ValueError
                j4st = p[12]
                j4pos = None if j4st == "R" else a4
            w56 = []
            if len(p) > 16:
                for k in (13, 15):
                    if p[k + 1] not in ("R", "M", "H"):
                        raise ValueError
                    a = float(p[k])
                    if not math.isfinite(a):
                        raise ValueError
                    w56 += [None if p[k + 1] == "R" else a, p[k + 1]]
            return Message("TLM", tlm=Telemetry(int(p[1]), p[2], angles, p[6] == "1", p[7] == "1", spd,
                                                gpos, gst, j4pos, j4st, *w56))
        except (IndexError, ValueError):
            return Message("RAW", line)           # bozuk paket: yok say
    head, _, rest = line.partition(" ")
    if head in ("OK", "ERR", "ALARM", "WARN", "BOOT", "STAT", "JOY", "LAST", "IO"):
        return Message(head, rest)
    return Message("RAW", line)


def io_request() -> str:
    return "IO"


def parse_io(text: str) -> Optional[tuple]:
    """'di=5 n=3 estop=-1' -> (bitler, giriş sayısı, E-STOP pini 1/0 ya da None). Bozuksa None."""
    try:
        kv = dict(part.split("=", 1) for part in text.split())
        bits, n, est = int(kv["di"]), int(kv["n"]), int(kv.get("estop", -1))
    except (KeyError, ValueError):
        return None
    if not (0 <= n <= 8 and 0 <= bits < (1 << max(n, 1)) and est in (-1, 0, 1)):
        return None
    return bits, n, (None if est < 0 else est)


def fw_version(boot: str) -> tuple:
    """BOOT satırındaki 'fw0.18' -> (0, 18); bulunamazsa (0, 0)."""
    import re
    m = re.search(r"fw(\d+)\.(\d+)", boot or "")
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


# Cihaz hata kodlarının kullanıcıya açıklaması
ERR_TEXT = {
    "LATCHED": "kilitli alarm var, önce CLEAR FAULT",
    "NOT_HOMED": "referans yok, önce homing (ZERO)",
    "DISABLED": "motorlar kapalı",
    "SOFT_LIMIT": "hedef yazılım limiti dışında",
    "JOINT": "geçersiz eklem numarası",
    "ARGS": "geçersiz argüman",
    "BUSY": "hareket sürüyor, bitmesini bekleyin veya STOP",
    "UNKNOWN": "bilinmeyen komut",
    "LINE_TOO_LONG": "satır çok uzun",
    "TRAJ_DATA": "MoveL noktaları eksik veya bozuk ulaştı",
    "TRAJ_START": "kol MoveL başlangıç noktasında değil",
    "TRAJ_SPEED": "MoveL eklem hız/ivme limitini aşıyor",
    "HW_ESTOP_PRESSED": "donanım E-Stop butonu basılı",
    "NO_GRIPPER": "cihaz yazılımında gripper yok (Gripper profilini yükleyin)",
    "GRIP_ACTIVE": "gripper tutarken ayar değiştirilemez, önce Bırak",
    "NO_J4": "cihaz yazılımında J4 yok (Bilek ve gripper profilini yükleyin)",
    "J4_ACTIVE": "J4 tutarken ayar değiştirilemez, önce J4'ü bırakın",
    "J4_RELEASED": "J4 serbest: önce bir açıya gönderin (konumu bilinmiyor)",
    "NO_J5": "cihaz yazılımında J5 yok (6 eksen bilek profilini yükleyin)",
    "NO_J6": "cihaz yazılımında J6 yok (6 eksen bilek profilini yükleyin)",
    "J5_ACTIVE": "J5 tutarken ayar değiştirilemez, önce J5'i bırakın",
    "J6_ACTIVE": "J6 tutarken ayar değiştirilemez, önce J6'yı bırakın",
    "J5_RELEASED": "J5 serbest: önce bir açıya gönderin (konumu bilinmiyor)",
    "J6_RELEASED": "J6 serbest: önce bir açıya gönderin (konumu bilinmiyor)",
}


def explain_err(text: str) -> str:
    code = text.split(" ", 1)[0]
    return ERR_TEXT.get(code, text)
