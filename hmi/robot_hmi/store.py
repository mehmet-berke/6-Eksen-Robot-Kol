"""RobotStateStore: UI yalnızca immutable snapshot okur. RingBuffer: sabit bellekli telemetri.

EventBuffer: worker thread'den UI'a giden olay/bildirim kanalı (UI kendi zamanlayıcısıyla çeker).
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, replace
from typing import List, Optional, Tuple

import numpy as np

from .config import DEFAULT_SPEED_PCT, N_JOINTS, RING_CAPACITY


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
    speed_pct: int = DEFAULT_SPEED_PCT          # kullanıcının istediği
    device_speed: Optional[int] = None          # cihazın telemetride bildirdiği
    alarms: Tuple[Alarm, ...] = ()
    tlm_hz: float = 0.0
    tlm_stale: bool = True                      # telemetri yok/eski: durum bilinmiyor
    loading: bool = False                       # MoveL noktaları cihaza yükleniyor
    has_tlm: bool = False                       # bu bağlantıda en az bir telemetri alındı
    last_pose: Optional[Tuple[float, ...]] = None   # cihazın NVS'te sakladığı son poz (fw0.7)
    last_clean: bool = True                     # son kapanış düzgün duruşta mıydı
    fw: str = ""                                # cihazın BOOT satırı: "robot-kol fw0.7"
    has_gripper: bool = False                   # telemetride gripper alanları var (fw0.11 Gripper profili)
    gripper: Optional[float] = None             # açıklık %: 0 kapalı, 100 açık; None = bilinmiyor/serbest
    grip_state: str = ""                        # "R" serbest, "M" gidiyor, "H" tutuyor
    has_j4: bool = False                        # telemetride J4 alanları var (fw0.12 Bilek + gripper profili)
    j4: Optional[float] = None                  # bilek açısı (°); None = bilinmiyor/serbest
    j4_state: str = ""                          # "R" serbest, "M" gidiyor, "H" tutuyor
    has_j56: bool = False                       # telemetride J5/J6 alanları var (fw0.16, 6 eksen bilek profili)
    j5: Optional[float] = None                  # bilek modülü J5 (eğilme) / J6 (dönme) açısı (°); None = serbest
    j5_state: str = ""
    j6: Optional[float] = None
    j6_state: str = ""
    has_io: bool = False                        # cihaz IO komutunu biliyor (fw0.18+)
    di: Optional[int] = None                    # dijital girişler, bit i = giriş i (None: henüz okunmadı)
    di_count: int = 0
    estop_pin: Optional[int] = None             # fiziksel E-STOP pini (1 = açık/basılı); profil kapalıysa None

    def wrist_angle(self, joint: int) -> Optional[float]:
        return {4: self.j4, 5: self.j5, 6: self.j6}[joint]

    def wrist_state(self, joint: int) -> str:
        return {4: self.j4_state, 5: self.j5_state, 6: self.j6_state}[joint]

    def has_wrist(self, joint: int) -> bool:
        return self.has_j4 if joint == 4 else self.has_j56

    @property
    def latched(self) -> bool:
        from .config import LATCHED_STATES
        return bool(self.alarms) or self.fsm in LATCHED_STATES

    @property
    def moving(self) -> bool:
        from .config import MOTION_STATES
        return self.loading or self.fsm in MOTION_STATES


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

    def add_alarm(self, code: str, text: str) -> bool:
        with self._lock:
            if any(a.code == code for a in self._snap.alarms):
                return False
            self._snap = replace(self._snap, alarms=self._snap.alarms + (Alarm(code, text, time.time()),))
            return True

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
        self._total = 0                     # bugüne dek gelen örnek sayısı (azalmaz; arayüz nabzı için)
        self._lock = threading.Lock()

    @property
    def total(self) -> int:
        return self._total

    def append(self, t: float, values) -> None:
        with self._lock:
            self._total += 1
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

    def clear(self):
        with self._lock:
            self._n = 0
            self._head = 0

    def __len__(self):
        return self._n


class LogBuffer:
    """Seri konsol kaydı (UI sayaçla yeni satırları çeker)."""

    def __init__(self, maxlen: int = 1000):
        self._lines = deque(maxlen=maxlen)
        self._count = 0
        self._lock = threading.Lock()

    def add(self, text: str):
        with self._lock:
            self._lines.append(f"{time.strftime('%H:%M:%S')}  {text}")
            self._count += 1

    def since(self, last_count: int):
        with self._lock:
            new = min(self._count - last_count, len(self._lines))
            lines = list(self._lines)[-new:] if new > 0 else []
            return self._count, lines


@dataclass(frozen=True)
class Event:
    level: str        # info | ok | warn | error
    text: str
    ts: float


class EventBuffer:
    """Kullanıcıya gösterilecek olaylar. Her olay bir kez çekilir (bildirim) ve geçmişte tutulur."""

    def __init__(self, maxlen: int = 300, sink=None):
        self._hist = deque(maxlen=maxlen)
        self._count = 0
        self._lock = threading.Lock()
        self._sink = sink            # ör. dosya günlüğü: sink(level, text)

    def add(self, level: str, text: str):
        with self._lock:
            self._hist.append(Event(level, text, time.time()))
            self._count += 1
        if self._sink:
            try:
                self._sink(level, text)
            except Exception:
                pass

    def since(self, last_count: int) -> Tuple[int, List[Event]]:
        with self._lock:
            new = min(self._count - last_count, len(self._hist))
            return self._count, (list(self._hist)[-new:] if new > 0 else [])

    def history(self) -> List[Event]:
        with self._lock:
            return list(self._hist)
