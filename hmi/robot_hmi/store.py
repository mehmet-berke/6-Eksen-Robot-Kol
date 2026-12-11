"""RobotStateStore: UI yalnızca immutable snapshot okur. RingBuffer: sabit bellekli telemetri."""
from __future__ import annotations
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from typing import Tuple

import numpy as np

from .config import N_JOINTS, RING_CAPACITY


@dataclass(frozen=True)
class Alarm:
    code: str
    text: str
    ts: float


@dataclass(frozen=True)
class RobotSnapshot:
    connected: bool = False
    port: str = ""
    fsm: str = "DISCONNECTED"
    angles: Tuple[float, ...] = (0.0,) * N_JOINTS
    enabled: bool = False
    homed: bool = False
    speed_pct: int = 100
    alarms: Tuple[Alarm, ...] = ()
    tlm_hz: float = 0.0
    last_error: str = ""


class RobotStateStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._snap = RobotSnapshot()

    def snapshot(self) -> RobotSnapshot:
        with self._lock:
            return self._snap

    def update(self, **kw) -> RobotSnapshot:
        with self._lock:
            self._snap = replace(self._snap, **kw)
            return self._snap

    def add_alarm(self, code: str, text: str):
        with self._lock:
            if any(a.code == code for a in self._snap.alarms):
                return
            self._snap = replace(self._snap, alarms=self._snap.alarms + (Alarm(code, text, time.time()),))

    def clear_alarms(self):
        with self._lock:
            self._snap = replace(self._snap, alarms=())


class RingBuffer:
    """Sabit boyutlu halka tampon: sütun 0 = zaman (s), 1..n = eklem açıları."""

    def __init__(self, capacity: int = RING_CAPACITY, channels: int = N_JOINTS):
        self._buf = np.zeros((capacity, channels + 1))
        self._cap = capacity
        self._n = 0
        self._head = 0
        self._lock = threading.Lock()

    def append(self, t: float, values) -> None:
        with self._lock:
            self._buf[self._head, 0] = t
            self._buf[self._head, 1:] = values
            self._head = (self._head + 1) % self._cap
            self._n = min(self._n + 1, self._cap)

    def latest(self, n: int | None = None) -> np.ndarray:
        with self._lock:
            n = self._n if n is None else min(n, self._n)
            if n == 0:
                return np.zeros((0, self._buf.shape[1]))
            idx = (self._head - n + np.arange(n)) % self._cap
            return self._buf[idx].copy()

    def __len__(self):
        return self._n


class LogBuffer:
    """Seri konsol kaydı (UI sayaçla yeni satırları çeker)."""

    def __init__(self, maxlen: int = 500):
        self._lines = deque(maxlen=maxlen)
        self._count = 0
        self._lock = threading.Lock()

    def add(self, text: str):
        with self._lock:
            self._lines.append(text)
            self._count += 1

    def since(self, last_count: int):
        with self._lock:
            new = min(self._count - last_count, len(self._lines))
            lines = list(self._lines)[-new:] if new > 0 else []
            return self._count, lines
