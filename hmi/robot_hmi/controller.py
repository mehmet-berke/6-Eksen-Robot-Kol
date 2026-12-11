"""Application: asenkron I/O worker, öncelikli TX kuyruğu, heartbeat, alarm kilitleme.

UI thread'i seri porta dokunmaz; yalnızca bu sınıfın komut metotlarını çağırır ve RobotStateStore okur.
"""
from __future__ import annotations
import threading
import time
from collections import deque
from typing import Optional, Sequence

from . import protocol as pr
from .config import (HB_PERIOD_S, JOG_TTL_MS, TLM_PERIOD_MS, TX_QUEUE_LIMIT, LATCHED_STATES)
from .safety import SafetyValidator, Result
from .store import RobotStateStore, RingBuffer, LogBuffer
from .transport import ITransport, TransportError


class TxQueue:
    """P0 > P1 > P2 > P3. Kuyruk dolarsa yalnızca en eski JOG (P2) paketi düşer."""

    def __init__(self, limit: int = TX_QUEUE_LIMIT):
        self._q = [deque() for _ in range(4)]
        self._limit = limit
        self._lock = threading.Lock()
        self.dropped = 0

    def put(self, prio: int, text: str) -> bool:
        with self._lock:
            if sum(len(q) for q in self._q) >= self._limit:
                if self._q[pr.P2]:
                    self._q[pr.P2].popleft()
                    self.dropped += 1
                elif prio != pr.P0:
                    return False
            self._q[prio].append(text)
            return True

    def get(self) -> Optional[str]:
        with self._lock:
            for q in self._q:
                if q:
                    return q.popleft()
        return None

    def flush(self):
        with self._lock:
            for q in self._q:
                q.clear()

    def __len__(self):
        with self._lock:
            return sum(len(q) for q in self._q)


ALARM_TEXT = {
    "ESTOP": "ACİL DURUM (E-STOP) aktif",
    "FAULT_COMM_TIMEOUT": "Haberleşme zaman aşımı (heartbeat), kontrollü duruş",
    "LINK_LOST": "Bağlantı koptu (kablo/port)",
}


class RobotController:
    def __init__(self, store: RobotStateStore, ring: RingBuffer, log: LogBuffer):
        self.store, self.ring, self.log = store, ring, log
        self.validator = SafetyValidator()
        self._tx = TxQueue()
        self._transport: Optional[ITransport] = None
        self._thread: Optional[threading.Thread] = None
        self._quit = threading.Event()
        self._lock = threading.Lock()
        self._next_hb = 0.0
        self._tlm_count = 0
        self._tlm_t0 = time.monotonic()
        self.on_estop = []          # Task Runner vb. durdurma callback'leri
        self._clear_pending = False
        self._last_tlm_rx = 0.0
        self._next_tlm_req = 0.0

    # ---- yaşam döngüsü --------------------------------------------------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._quit.clear()
        self._thread = threading.Thread(target=self._run, name="io-worker", daemon=True)
        self._thread.start()

    def shutdown(self):
        self._quit.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        self.disconnect()

    def connect(self, transport: ITransport) -> Result:
        self.disconnect()
        try:
            transport.open()
        except TransportError as e:
            self.store.update(last_error=f"Bağlanılamadı: {e}")
            return Result(False, str(e))
        self._tx.flush()
        with self._lock:
            self._transport = transport
        self.store.clear_alarms()
        self.store.update(connected=True, port=transport.name, fsm="BOOT", last_error="",
                          enabled=False, homed=False)
        self._next_hb = 0.0
        self._last_tlm_rx = time.monotonic()
        self._next_tlm_req = time.monotonic() + 1.0
        self.ring_reset()
        self._tx.put(pr.P3, pr.tlm(TLM_PERIOD_MS))
        self.start()
        return Result(True)

    def ring_reset(self):
        self._tlm_count, self._tlm_t0 = 0, time.monotonic()

    def disconnect(self):
        with self._lock:
            t, self._transport = self._transport, None
        if t:
            try:
                t.close()
            except Exception:
                pass
        self.store.update(connected=False, fsm="DISCONNECTED", tlm_hz=0.0, enabled=False)

    @property
    def transport(self) -> Optional[ITransport]:
        return self._transport

    # ---- komutlar (UI thread'inden çağrılır, yalnızca kuyruğa yazar) ------
    def send_raw(self, text: str):
        self._tx.put(pr.priority_of(text), text)
        self.log.add(f"→ {text}")

    def estop(self):
        """Global E-Stop: (1) görevler durur, (2) TX kuyruğu flush, (3) P0 ESTOP art arda."""
        for cb in list(self.on_estop):
            try:
                cb()
            except Exception:
                pass
        self._tx.flush()
        for _ in range(3):
            self._tx.put(pr.P0, pr.estop())
        self.store.add_alarm("ESTOP", ALARM_TEXT["ESTOP"])
        self.log.add("→ ESTOP (x3, kuyruk temizlendi)")

    def stop(self):
        self._tx.put(pr.P0, pr.stop())

    def jog(self, joint_idx: int, direction: int) -> Result:
        r = self.validator.check_jog(self.store.snapshot(), joint_idx, direction)
        if r.ok:
            self._tx.put(pr.P2, pr.jog(joint_idx, float(direction), JOG_TTL_MS))
        return r

    def move_j(self, targets: Sequence[float]) -> Result:
        r = self.validator.check_move(self.store.snapshot(), targets)
        if r.ok:
            self.send_raw(pr.move_j(targets))
        return r

    def set_enable(self, on: bool): self.send_raw(pr.enable(on))
    def zero(self): self.send_raw(pr.zero())
    def clear_fault(self): self.send_raw(pr.clear())

    def set_speed(self, pct: int):
        pct = max(10, min(100, int(pct)))
        self.store.update(speed_pct=pct)
        self._tx.put(pr.P2, pr.speed(pct))

    # ---- worker ---------------------------------------------------------
    def _run(self):
        while not self._quit.is_set():
            with self._lock:
                t = self._transport
            if t is None:
                time.sleep(0.02)
                continue
            try:
                for line in t.read_lines():
                    self._on_line(line)
                now = time.monotonic()
                if now - self._last_tlm_rx > 1.0 and now >= self._next_tlm_req:
                    self._tx.put(pr.P3, pr.tlm(TLM_PERIOD_MS))      # telemetri yok: yeniden iste
                    self._next_tlm_req = now + 1.0
                if now >= self._next_hb:
                    self._tx.put(pr.P1, pr.heartbeat())
                    self._next_hb = now + HB_PERIOD_S
                while True:
                    item = self._tx.get()
                    if item is None:
                        break
                    t.write(item)
                if now - self._tlm_t0 >= 1.0:
                    self.store.update(tlm_hz=self._tlm_count / (now - self._tlm_t0))
                    self._tlm_count, self._tlm_t0 = 0, now
            except TransportError as e:
                self._on_link_lost(str(e))
            time.sleep(0.002)

    def _on_link_lost(self, why: str):
        self.log.add(f"! Bağlantı koptu: {why}")
        with self._lock:
            self._transport = None
        self._tx.flush()
        self.store.add_alarm("LINK_LOST", ALARM_TEXT["LINK_LOST"])
        self.store.update(connected=False, fsm="DISCONNECTED", tlm_hz=0.0, enabled=False,
                          last_error="Bağlantı koptu: " + why)

    def _on_line(self, line: str):
        msg = pr.parse_line(line)
        if msg is None:
            return
        if msg.kind == "TLM":
            t = msg.tlm
            self._tlm_count += 1
            self._last_tlm_rx = time.monotonic()
            self.ring.append(time.monotonic(), t.angles)
            self.store.update(fsm=t.state, angles=t.angles, enabled=t.enabled, homed=t.homed)
            if self._clear_pending and t.state not in LATCHED_STATES:
                self._clear_pending = False
                self.store.clear_alarms()           # firmware kilidi bıraktı
            return
        self.log.add(f"← {line.strip()}")
        if msg.kind == "ALARM":
            code = msg.text.split(" ", 1)[0]
            self.store.add_alarm(code, ALARM_TEXT.get(code, msg.text))
        elif msg.kind == "ERR":
            self.store.update(last_error=f"Cihaz reddetti: {msg.text}")
        elif msg.kind == "OK" and msg.text.startswith("CLEAR"):
            self._clear_pending = True                 # alarmlar, sonraki telemetri kilitsiz olunca silinir
