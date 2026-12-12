"""Asenkron CSV oturum kaydı: telemetri satırları sınırlı kuyruktan ayrı thread ile diske yazılır."""
from __future__ import annotations

import csv
import queue
import threading
import time
from typing import Optional

from .config import JOINTS


class CsvRecorder:
    def __init__(self, max_queue: int = 20000):
        self._q: queue.Queue = queue.Queue(maxsize=max_queue)
        self._thread: Optional[threading.Thread] = None
        self.path: Optional[str] = None
        self.rows = 0
        self.dropped = 0

    @property
    def active(self) -> bool:
        return self._thread is not None

    def start(self, path: str) -> None:
        self.stop()
        self.path, self.rows, self.dropped = path, 0, 0
        f = open(path, "w", newline="", encoding="utf-8")
        self._thread = threading.Thread(target=self._run, args=(f,), name="csv-recorder", daemon=True)
        self._thread.start()

    def push(self, t_ms: int, state: str, angles, enabled: bool, homed: bool, speed) -> None:
        if self._thread is None:
            return
        try:
            self._q.put_nowait((round(time.time(), 3), t_ms, state, *(f"{a:.2f}" for a in angles),
                                int(enabled), int(homed), "" if speed is None else speed))
        except queue.Full:
            self.dropped += 1

    def stop(self) -> Optional[str]:
        t, self._thread = self._thread, None
        if t:
            self._q.put(None)
            t.join(timeout=3.0)
        return self.path

    def _run(self, f):
        with f:
            w = csv.writer(f)
            w.writerow(["unix_s", "device_ms", "state", *(f"{j.key}_deg" for j in JOINTS),
                        "enabled", "homed", "speed_pct"])
            while True:
                row = self._q.get()
                if row is None:
                    break
                w.writerow(row)
                self.rows += 1
                if self._q.empty():
                    f.flush()
