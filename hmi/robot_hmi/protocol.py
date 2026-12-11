"""Satır tabanlı ASCII protokol (CLAUDE.md, Firmware bölümü). Saf fonksiyonlar, I/O yok.

Not: CLAUDE.md'deki binary ICD (CRC16) sonraki aşamada bu katmanın yerine geçer.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional, Sequence

# TX öncelikleri (küçük = yüksek öncelik)
P0, P1, P2, P3 = 0, 1, 2, 3


def estop() -> str: return "ESTOP"
def stop() -> str: return "STOP"
def heartbeat() -> str: return "HB"
def clear() -> str: return "CLEAR"
def zero() -> str: return "ZERO"
def enable(on: bool) -> str: return f"EN {1 if on else 0}"
def speed(pct: int) -> str: return f"SPEED {int(pct)}"
def tlm(period_ms: int) -> str: return f"TLM {int(period_ms)}"
def jog(joint_idx: int, vel: float, ttl_ms: int) -> str:
    return f"JOG {joint_idx + 1} {vel:.3f} {int(ttl_ms)}"
def move_j(angles: Sequence[float]) -> str:
    return "MOVEJ " + " ".join(f"{a:.3f}" for a in angles)


def priority_of(cmd: str) -> int:
    head = cmd.split(" ", 1)[0].upper()
    if head in ("ESTOP", "STOP"):
        return P0
    if head in ("HB",):
        return P1
    if head in ("JOG", "SPEED"):
        return P2
    return P3


@dataclass(frozen=True)
class Telemetry:
    t_ms: int
    state: str
    angles: tuple
    enabled: bool
    homed: bool


@dataclass(frozen=True)
class Message:
    kind: str          # TLM | OK | ERR | ALARM | BOOT | STAT | JOY | RAW
    text: str = ""
    tlm: Optional[Telemetry] = None


def parse_line(line: str) -> Optional[Message]:
    line = line.strip()
    if not line:
        return None
    if line.startswith("T,"):
        p = line.split(",")
        try:
            t = Telemetry(int(p[1]), p[2], (float(p[3]), float(p[4]), float(p[5])),
                          p[6] == "1", p[7] == "1")
            return Message("TLM", tlm=t)
        except (IndexError, ValueError):
            return Message("RAW", line)           # bozuk paket: yok say
    head, _, rest = line.partition(" ")
    if head in ("OK", "ERR", "ALARM", "BOOT", "STAT", "JOY"):
        return Message(head, rest)
    return Message("RAW", line)
