"""Infrastructure: ITransport soyutlaması, SerialTransport ve fault-injection destekli MockRobotTransport."""
from __future__ import annotations
import abc
import math
import time
from typing import Callable, List

from .config import JOINTS, N_JOINTS, HB_TIMEOUT_S, BAUD


class TransportError(Exception):
    pass


class ITransport(abc.ABC):
    name: str = ""

    @abc.abstractmethod
    def open(self) -> None: ...
    @abc.abstractmethod
    def close(self) -> None: ...
    @abc.abstractmethod
    def write(self, text: str) -> None: ...
    @abc.abstractmethod
    def read_lines(self) -> List[str]: ...
    @property
    @abc.abstractmethod
    def is_open(self) -> bool: ...


# ---------------------------------------------------------------------------
class SerialTransport(ITransport):
    def __init__(self, port: str, baud: int = BAUD):
        self.name = port
        self._port, self._baud = port, baud
        self._ser = None
        self._rx = b""

    def open(self) -> None:
        import serial
        try:
            self._ser = serial.Serial(self._port, self._baud, timeout=0, write_timeout=0.2)
        except (serial.SerialException, OSError) as e:
            raise TransportError(str(e))

    def close(self) -> None:
        if self._ser:
            try:
                self._ser.close()
            except Exception:
                pass
        self._ser = None

    @property
    def is_open(self) -> bool:
        return bool(self._ser and self._ser.is_open)

    def write(self, text: str) -> None:
        import serial
        try:
            self._ser.write((text + "\n").encode("ascii", "ignore"))
        except (serial.SerialException, OSError, AttributeError) as e:
            raise TransportError(str(e))

    def read_lines(self) -> List[str]:
        import serial
        try:
            n = self._ser.in_waiting
            if n:
                self._rx += self._ser.read(n)
        except (serial.SerialException, OSError, AttributeError) as e:
            raise TransportError(str(e))
        out = []
        while b"\n" in self._rx:
            line, self._rx = self._rx.split(b"\n", 1)
            out.append(line.decode("ascii", "ignore").rstrip("\r"))
        if len(self._rx) > 4096:          # çöp veri: tamponu at
            self._rx = b""
        return out


def list_serial_ports() -> List[str]:
    try:
        from serial.tools import list_ports
        return [p.device for p in list_ports.comports()]
    except Exception:
        return []


# ---------------------------------------------------------------------------
class MockRobotTransport(ITransport):
    """Firmware davranışını taklit eder (aynı komut seti, aynı FSM). Gerçek donanım gerekmez.

    Fault injection: drop_heartbeat, pull_cable().
    """
    name = "MOCK"
    DT = 0.01

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._open = False
        self.drop_heartbeat = False
        self._cable_pulled = False
        self._reset()

    # -- ITransport -----------------------------------------------------
    def open(self) -> None:
        self._reset()
        self._open = True
        self._cable_pulled = False
        self._t0 = self._clock()
        self._lines.append("BOOT mock fw0.2 NEEDS_HOME")

    def close(self) -> None:
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open and not self._cable_pulled

    def write(self, text: str) -> None:
        self._check()
        self._advance()
        self._handle(text.strip())

    def read_lines(self) -> List[str]:
        self._check()
        self._advance()
        out, self._lines = self._lines, []
        return out

    # -- fault injection -------------------------------------------------
    def pull_cable(self) -> None:
        self._cable_pulled = True

    # -- iç durum --------------------------------------------------------
    def _check(self):
        if not self._open or self._cable_pulled:
            raise TransportError("Mock bağlantı koptu")

    def _reset(self):
        self._lines: List[str] = []
        self._t0 = self._clock()
        self._sim_t = 0.0
        self._pos = [0.0] * N_JOINTS
        self._vel = [0.0] * N_JOINTS
        self._tgt = [None] * N_JOINTS
        self._vcap = [j.max_vel for j in JOINTS]
        self._acap = [j.max_acc for j in JOINTS]
        self._jog_v = [0.0] * N_JOINTS
        self._jog_end = [0.0] * N_JOINTS
        self._enabled = False
        self._homed = False
        self._speed = 100
        self._state = "NEEDS_HOME"
        self._hb_seen = False
        self._last_hb = 0.0
        self._tlm_period = 0.0
        self._next_tlm = 0.0

    def _latched(self):
        return self._state in ("ESTOP", "FAULT_COMM")

    def _advance(self):
        now = self._clock() - self._t0
        while self._sim_t + self.DT <= now:
            self._sim_t += self.DT
            self._step(self.DT)

    def _jog_active(self, i):
        return self._jog_v[i] != 0 and self._jog_end[i] > self._sim_t

    def _step(self, dt: float):
        t = self._sim_t
        if self._hb_seen and not self._latched() and t - self._last_hb > HB_TIMEOUT_S:
            self._stop_all(hard=False)
            self._state = "FAULT_COMM"
            self._lines.append("ALARM FAULT_COMM_TIMEOUT")
        pct = self._speed / 100.0
        moving = False
        for i, j in enumerate(JOINTS):
            if self._jog_active(i):
                vd = self._jog_v[i] * j.max_vel * pct
                self._tgt[i] = None
            elif self._tgt[i] is not None:
                rem = self._tgt[i] - self._pos[i]
                vd = math.copysign(min(self._vcap[i], math.sqrt(2 * self._acap[i] * abs(rem))), rem)
                if abs(rem) < 0.02 and abs(self._vel[i]) < 0.5:
                    self._pos[i], self._vel[i], self._tgt[i] = self._tgt[i], 0.0, None
                    vd = 0.0
            else:
                vd = 0.0
                self._jog_v[i] = 0.0 if not self._jog_active(i) else self._jog_v[i]
            a = self._acap[i]
            self._vel[i] += max(-a * dt, min(a * dt, vd - self._vel[i]))
            self._pos[i] += self._vel[i] * dt
            if self._homed and not self._latched():          # soft limit
                if self._pos[i] > j.max_deg or self._pos[i] < j.min_deg:
                    self._pos[i] = max(j.min_deg, min(j.max_deg, self._pos[i]))
                    self._vel[i] = 0.0
                    self._tgt[i] = None
            if abs(self._vel[i]) > 0.01 or self._tgt[i] is not None or self._jog_active(i):
                moving = True
        if not self._latched():
            self._state = "NEEDS_HOME" if (not self._homed and not moving) else ("MOVING" if moving else "READY")
        if self._tlm_period > 0 and t >= self._next_tlm:
            self._next_tlm = t + self._tlm_period
            p = self._pos
            self._lines.append(f"T,{int(t * 1000)},{self._state},{p[0]:.2f},{p[1]:.2f},{p[2]:.2f},"
                               f"{int(self._enabled)},{int(self._homed)}")

    def _stop_all(self, hard: bool):
        for i in range(N_JOINTS):
            self._tgt[i] = None
            self._jog_v[i] = 0.0
            if hard:
                self._vel[i] = 0.0

    def _reply(self, ok: bool, msg: str):
        self._lines.append(f"{'OK' if ok else 'ERR'} {msg}")

    def _handle(self, line: str):
        parts = line.split()
        if not parts:
            return
        cmd, args = parts[0].upper(), parts[1:]
        t = self._sim_t
        try:
            f = [float(a) for a in args]
        except ValueError:
            self._reply(False, "ARGS")
            return
        if cmd == "HB":
            if not self.drop_heartbeat:
                self._last_hb, self._hb_seen = t, True
            return
        if cmd == "ESTOP":
            self._stop_all(hard=True)
            self._state = "ESTOP"
            self._lines.append("ALARM ESTOP CMD")
            return
        if cmd == "STOP":
            self._stop_all(hard=False)
            self._reply(True, "STOP")
            return
        if cmd == "CLEAR":
            if self._latched():
                self._state = "READY" if self._homed else "NEEDS_HOME"
                self._hb_seen = False
            self._reply(True, "CLEAR")
            return
        if cmd == "TLM" and f:
            self._tlm_period = max(0.0, f[0]) / 1000.0
            self._next_tlm = t
            self._reply(True, "TLM")
            return
        if cmd == "SPEED" and f:
            self._speed = max(10, min(100, int(f[0])))
            self._reply(True, "SPEED")
            return
        if self._latched():
            self._reply(False, "LATCHED")
            return
        if cmd == "EN" and f:
            self._enabled = f[0] != 0
            self._reply(True, "EN")
        elif cmd == "ZERO":
            self._pos = [0.0] * N_JOINTS
            self._homed = True
            self._state = "READY"
            self._reply(True, "ZERO")
        elif cmd == "JOG" and len(f) >= 2:
            j = int(f[0]) - 1
            if not 0 <= j < N_JOINTS:
                self._reply(False, "JOINT")
            elif not self._enabled:
                self._reply(False, "DISABLED")
            else:
                ttl = min(f[2] if len(f) > 2 else 150.0, 300.0) / 1000.0
                self._jog_v[j] = max(-1.0, min(1.0, f[1]))
                self._jog_end[j] = t + ttl
        elif cmd == "MOVEJ":
            self._movej(f)
        else:
            self._reply(False, "UNKNOWN")

    def _movej(self, a):
        if not self._homed:
            return self._reply(False, "NOT_HOMED")
        if not self._enabled:
            return self._reply(False, "DISABLED")
        if len(a) != N_JOINTS:
            return self._reply(False, "ARGS")
        for j, v in zip(JOINTS, a):
            if not j.min_deg <= v <= j.max_deg:
                return self._reply(False, "SOFT_LIMIT")
        pct = self._speed / 100.0
        dist = [abs(v - p) for v, p in zip(a, self._pos)]
        tmax = max(d / (j.max_vel * pct) for d, j in zip(dist, JOINTS))
        for i, j in enumerate(JOINTS):
            if dist[i] < 0.01:
                continue
            v = dist[i] / tmax if tmax > 0 else j.max_vel * pct
            self._vcap[i] = v
            self._acap[i] = j.max_acc * pct * (v / (j.max_vel * pct))
            self._tgt[i] = a[i]
        self._reply(True, "MOVEJ")
