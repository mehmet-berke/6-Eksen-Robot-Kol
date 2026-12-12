"""Teach & Playback: tiplenmiş görev şeması, atomik kayıt/yükleme ve ProgramRunner.

Dosya şeması (JSON):
  {"schema_version": 1, "name": "...", "steps": [
      {"type": "MOVE_J", "name": "P1", "angles": [j1, j2, j3]},
      {"type": "MOVE_L", "name": "P2", "angles": [j1, j2, j3]},
      {"type": "WAIT", "name": "Bekle", "seconds": 1.5}]}
"""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from .config import JOINTS, N_JOINTS
from .kinematics import atomic_write_text

SCHEMA_VERSION = 1
MOVE_TYPES = ("MOVE_J", "MOVE_L")          # ikisi de hedef pozu eklem açısı olarak saklar; MOVE_L uca düz çizgi
STEP_TYPES = MOVE_TYPES + ("WAIT",)
ARRIVE_TOL_DEG = 0.15


@dataclass
class Step:
    type: str
    name: str = ""
    angles: Optional[List[float]] = None
    seconds: float = 0.0

    def validate(self) -> None:
        if self.type not in STEP_TYPES:
            raise ValueError(f"Bilinmeyen adım tipi: {self.type}")
        if self.type in MOVE_TYPES:
            if not self.angles or len(self.angles) != N_JOINTS or not all(math.isfinite(a) for a in self.angles):
                raise ValueError(f"'{self.name}': {self.type} {N_JOINTS} sonlu açı içermeli")
            for j, a in zip(JOINTS, self.angles):
                if not j.min_deg <= a <= j.max_deg:
                    raise ValueError(f"'{self.name}': {j.key} = {a:.1f}° limit dışı")
        else:
            if not (math.isfinite(self.seconds) and 0 <= self.seconds <= 3600):
                raise ValueError(f"'{self.name}': WAIT 0..3600 sn olmalı")

    def to_dict(self) -> dict:
        d = {"type": self.type, "name": self.name}
        if self.type in MOVE_TYPES:
            d["angles"] = [round(a, 3) for a in self.angles]
        else:
            d["seconds"] = round(self.seconds, 3)
        return d

    def describe(self) -> str:
        if self.type in MOVE_TYPES:
            return "  ".join(f"{j.key} {a:+.1f}°" for j, a in zip(JOINTS, self.angles))
        return f"{self.seconds:.1f} sn bekle"


@dataclass
class Program:
    name: str = "Yeni program"
    steps: List[Step] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps({"schema_version": SCHEMA_VERSION, "name": self.name,
                           "steps": [s.to_dict() for s in self.steps]}, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "Program":
        d = json.loads(text)
        if not isinstance(d, dict) or d.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Desteklenmeyen program dosyası (schema_version)")
        steps = []
        for raw in d.get("steps", []):
            st = Step(type=str(raw.get("type")), name=str(raw.get("name", "")),
                      angles=[float(a) for a in raw["angles"]] if "angles" in raw else None,
                      seconds=float(raw.get("seconds", 0.0)))
            st.validate()
            steps.append(st)
        return cls(name=str(d.get("name", "Program")), steps=steps)

    def save(self, path: str) -> None:
        for s in self.steps:
            s.validate()
        atomic_write_text(path, self.to_json())

    @classmethod
    def load(cls, path: str) -> "Program":
        with open(path, encoding="utf-8") as f:
            return cls.from_json(f.read())


def estimate_move_time(start, end, speed_pct: int) -> float:
    p = max(0.1, speed_pct / 100.0)
    t = 0.0
    for j, a, b in zip(JOINTS, start, end):
        v, acc = j.max_vel * p, j.max_acc * p
        t = max(t, abs(b - a) / v + v / acc)
    return t


class ProgramRunner:
    """Görev yürütücü. tick() I/O worker thread'inden çağrılır; komutlar UI thread'inden gelir.

    Durumlar: IDLE, RUNNING, PAUSED. Modlar: 'once', 'loop', 'step' (her adımdan sonra duraklar).
    """

    def __init__(self, move_j: Callable, stop_motion: Callable, snapshot: Callable,
                 notify: Callable[[str, str], None], clock: Callable[[], float] = time.monotonic,
                 move_l: Optional[Callable] = None):
        self._move_j, self._stop_motion, self._snapshot = move_j, stop_motion, snapshot
        self._notify, self._clock = notify, clock
        self._move_l = move_l
        self._lock = threading.RLock()
        self.state = "IDLE"
        self.program: Optional[Program] = None
        self.index = 0
        self.mode = "once"
        self.cycles = 0
        self._started = False
        self._t_start = 0.0
        self._deadline = 0.0
        self._target = None

    @property
    def active(self) -> bool:
        return self.state != "IDLE"

    def status(self):
        with self._lock:
            return self.state, self.index, self.cycles, self.mode

    # ---- UI komutları ----
    def start(self, program: Program, mode: str = "once", from_index: int = 0) -> Optional[str]:
        with self._lock:
            if not program.steps:
                return "Program boş"
            try:
                for s in program.steps:
                    s.validate()
            except ValueError as e:
                return str(e)
            self.program = Program(program.name, [Step(**vars(s)) for s in program.steps])  # kopya
            self.mode = mode
            self.index = max(0, min(from_index, len(program.steps) - 1))
            self.cycles = 0
            self._started = False
            self.state = "RUNNING"
            self._notify("info", f"Program başladı: {program.name} ({len(program.steps)} adım)")
            return None

    def pause(self):
        with self._lock:
            if self.state == "RUNNING":
                self.state = "PAUSED"
                self._started = False             # devamda adım yeniden gönderilir
                self._stop_motion()
                self._notify("info", f"Program duraklatıldı (adım {self.index + 1})")

    def resume(self):
        with self._lock:
            if self.state == "PAUSED":
                self.state = "RUNNING"

    def abort(self, why: str = ""):
        with self._lock:
            if self.state != "IDLE":
                self.state = "IDLE"
                self._started = False
                self._notify("warn", f"Program durduruldu{': ' + why if why else ''}")

    def on_device_error(self, text: str):
        with self._lock:
            if self.state == "RUNNING" and self._started:
                self._fail(f"cihaz reddetti ({text})")

    def _fail(self, why: str):
        self.state = "IDLE"
        self._started = False
        self._stop_motion()
        self._notify("error", f"Program hata ile durdu, adım {self.index + 1}: {why}")

    # ---- worker ----
    def tick(self):
        with self._lock:
            if self.state != "RUNNING" or self.program is None:
                return
            s = self._snapshot()
            now = self._clock()
            if not s.connected:
                return self._fail("bağlantı yok")
            if s.latched:
                return self._fail("alarm")
            step = self.program.steps[self.index]
            if not self._started:
                self._started = True
                self._t_start = now
                if step.type == "WAIT":
                    self._deadline = now + step.seconds
                else:
                    self._target = list(step.angles)
                    if step.type == "MOVE_L":
                        r, est = self._move_l(self._target)
                        est *= 1.6                                # nokta yükleme süresi dahil
                    else:
                        r = self._move_j(self._target)
                        est = estimate_move_time(s.angles, self._target, s.speed_pct)
                    if not r.ok:
                        return self._fail(r.reason)
                    self._deadline = now + 2 * est + 3.0
                return
            if step.type == "WAIT":
                if now >= self._deadline:
                    self._advance()
                return
            arrived = (s.fsm == "READY" and not s.loading and now - self._t_start > 0.1 and
                       all(abs(a - b) <= ARRIVE_TOL_DEG for a, b in zip(s.angles, self._target)))
            if arrived:
                self._advance()
            elif now > self._deadline:
                self._fail("zaman aşımı (hedefe varılamadı)")

    def _advance(self):
        self._started = False
        self.index += 1
        if self.index >= len(self.program.steps):
            self.index = 0
            self.cycles += 1
            if self.mode != "loop":
                self.state = "IDLE"
                self._notify("ok", f"Program tamamlandı: {self.program.name}")
                return
        if self.mode == "step":
            self.state = "PAUSED"
