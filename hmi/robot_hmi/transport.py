"""Infrastructure: ITransport soyutlaması, SerialTransport ve fault-injection destekli MockRobotTransport."""
from __future__ import annotations

import abc
import math
import time
from typing import Callable, List, Optional

from .config import (ACC_RISE_S, BAUD, GRIPPER_CLOSED_US, GRIPPER_OPEN_US, GRIPPER_SLOW_PCT_S, GRIPPER_SLOW_ZONE_PCT,
                     GRIPPER_SPEED_MIN_PCT_S, GRIPPER_SPEED_PCT_S, GRIPPER_US_MAX, GRIPPER_US_MIN,
                     GRIPPER_US_MIN_SPAN, HB_TIMEOUT_S, J4_CENTER_MAX, J4_CENTER_MIN, J4_MAX_DEG,
                     J4_MAX_VEL_DEG_S, J4_MIN_DEG, J4_SPAN_MIN_DEG, J4_US_CENTER_DEFAULT, J4_US_PER_DEG,
                     J4_VEL_MIN_DEG_S, J5_MAX_DEG, J5_MIN_DEG, J6_MAX_DEG, J6_MIN_DEG, JOINTS, N_JOINTS,
                     TRAJ_MAX_POINTS)

# firmware/src/config.h ile aynı (test_firmware_sim.py denetler)
LIMIT_SLOW_DEG = 3.0
LIMIT_SLOW_MIN = 0.15
LIMIT_TRIP_DEG = 1.5
MOVE_TIMEOUT_FACTOR = 2.0
MOVE_TIMEOUT_EXTRA_S = 1.5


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
    MAX_RX = 8192

    def __init__(self, port: str, baud: int = BAUD):
        self.name = port
        self._port, self._baud = port, baud
        self._ser = None
        self._rx = b""

    def open(self) -> None:
        import serial
        try:
            self._ser = serial.Serial(self._port, self._baud, timeout=0, write_timeout=0.2)
            time.sleep(0.05)
            self._ser.reset_input_buffer()
            self._rx = b""
        except (serial.SerialException, OSError, ValueError) as e:
            raise TransportError(str(e)) from e

    def close(self) -> None:
        ser, self._ser = self._ser, None
        if ser:
            try:
                ser.close()
            except Exception:
                pass

    @property
    def is_open(self) -> bool:
        return bool(self._ser and self._ser.is_open)

    def write(self, text: str) -> None:
        import serial
        ser = self._ser
        if ser is None:
            raise TransportError("Port kapalı")
        try:
            ser.write((text + "\n").encode("ascii", "replace"))
        except (serial.SerialException, OSError) as e:
            raise TransportError(str(e)) from e

    def read_lines(self) -> List[str]:
        import serial
        ser = self._ser
        if ser is None:
            raise TransportError("Port kapalı")
        try:
            n = ser.in_waiting
            if n:
                self._rx += ser.read(n)
        except (serial.SerialException, OSError) as e:
            raise TransportError(str(e)) from e
        out = []
        while b"\n" in self._rx:
            line, self._rx = self._rx.split(b"\n", 1)
            out.append(line.decode("ascii", "replace").rstrip("\r"))
        if len(self._rx) > self.MAX_RX:          # satır sonu gelmeyen çöp veri
            self._rx = b""
        return out


def list_serial_ports() -> List[tuple]:
    """[(cihaz, açıklama)] — ör. ('COM5', 'Silicon Labs CP210x USB to UART Bridge')."""
    try:
        from serial.tools import list_ports
        return [(p.device, p.description or p.device) for p in sorted(list_ports.comports(), key=lambda p: p.device)]
    except Exception:
        return []


# ---------------------------------------------------------------------------
class _SimJoint:
    """FastAccelStepper davranış modeli (derece cinsinden): firmware ile aynı rampa mantığı."""

    def __init__(self):
        self.pos = 0.0
        self.vel = 0.0
        self.mode = "idle"      # idle | run | target | stopping
        self.dir = 1
        self.target = 0.0
        self.v = 1.0
        self.a = 1.0
        self.T, self.vh, self.sh = 0.0, 0.0, 0.0
        self.frozen = False      # yalnızca hata enjeksiyonu: motor sıkıştı

    @property
    def running(self) -> bool:
        return self.mode != "idle"

    def start(self, mode: str, v: float, a: float, target: float = 0.0, direction: int = 1):
        self.mode, self.v, self.a, self.target, self.dir = mode, max(v, 1e-3), max(a, 1e-3), target, direction
        # S eğrisi (fw0.14): sıfır hız çevresinde ivme ACC_RISE_S içinde doğrusal değişir (setLinearAcceleration)
        self.T = ACC_RISE_S
        self.vh = self.a * self.T / 2
        self.sh = self.a * self.T ** 2 / 6

    def _ramp_v(self, t: float) -> float:
        return self.a * t * t / (2 * self.T) if t <= self.T else self.vh + self.a * (t - self.T)

    def _ramp_t(self, v: float) -> float:
        return math.sqrt(2 * self.T * v / self.a) if v <= self.vh else self.T + (v - self.vh) / self.a

    def _brake_speed(self, rem: float) -> float:
        if self.T <= 0:
            return math.sqrt(2 * self.a * rem)
        if rem <= self.sh:
            return self._ramp_v((6 * self.T * rem / self.a) ** (1 / 3))
        return math.sqrt(self.vh ** 2 + 2 * self.a * (rem - self.sh))

    def stop(self):
        if self.mode != "idle":
            self.mode = "stopping"

    def force_stop(self):
        self.mode, self.vel = "idle", 0.0

    def step(self, dt: float):
        if self.frozen:
            return
        vd = 0.0
        if self.mode == "run":
            vd = self.dir * self.v
        elif self.mode == "target":
            rem = self.target - self.pos
            vd = math.copysign(min(self.v, self._brake_speed(abs(rem))), rem)
        lim = self.a * dt
        if self.T <= 0:
            self.vel += max(-lim, min(lim, vd - self.vel))
        else:
            m = abs(self.vel)
            same = self.vel == 0 or (self.vel > 0) == (vd > 0)
            if same and abs(vd) > m:
                sg = math.copysign(1.0, self.vel if self.vel != 0 else vd)
                self.vel = sg * min(abs(vd), self._ramp_v(self._ramp_t(m) + dt))
            else:
                floor = abs(vd) if same else 0.0
                # target'ta vd duruş eğrisinin kendisi: üstüne binilir (kütüphane rampayı önceden planlar)
                nm = floor if self.mode == "target" and same else max(floor, self._ramp_v(max(0.0, self._ramp_t(m) - dt)))
                self.vel = math.copysign(nm, self.vel) if nm > 0 else 0.0
        before = self.target - self.pos
        self.pos += self.vel * dt
        if self.mode == "target" and before * (self.target - self.pos) < 0:     # hedefi geçmez
            self.pos, self.vel, self.mode = self.target, 0.0, "idle"
            return
        if self.mode == "target" and abs(self.target - self.pos) < 0.01 and abs(self.vel) < lim * 4 + 0.15:
            self.pos, self.vel, self.mode = self.target, 0.0, "idle"
        if self.mode == "stopping" and self.vel == 0.0:
            self.mode = "idle"


class _SimServo:
    """Bilek servosu (J5/J6) modeli: firmware'deki WristServo ile aynı (hız sınırı, dead-man jog, tutma)."""

    def __init__(self, lo: float, hi: float):
        self.hard = (lo, hi)
        self.lim = (lo, hi)
        self.center = float(J4_US_CENTER_DEFAULT)
        self.on = False                        # açılışta darbe yok
        self.pos = self.target = 0.0
        self.speed = J4_MAX_VEL_DEG_S
        self.jog_v, self.jog_end = 0.0, 0.0

    @property
    def state(self) -> str:
        return "R" if not self.on else ("M" if self.pos != self.target else "H")

    @property
    def us(self) -> Optional[float]:
        return None if not self.on else min(2500.0, max(500.0, self.center + self.pos * J4_US_PER_DEG))

    def set(self, deg: float, speed: float):
        self.speed, self.jog_v = speed, 0.0
        if not self.on:                        # konum bilinmiyor: servo hedefe kendi hızıyla gider
            self.on, self.pos = True, deg
        self.target = deg

    def hold(self):
        if self.on:
            self.target = self.pos
        self.jog_v = 0.0

    def jog(self, v: float, t: float, ttl_ms: float):
        v = max(-1.0, min(1.0, v))
        if v == 0:
            return self.hold()
        self.speed = max(J4_VEL_MIN_DEG_S, abs(v) * J4_MAX_VEL_DEG_S)
        self.target = self.lim[1] if v > 0 else self.lim[0]
        self.jog_v = v
        self.jog_end = t + max(0.0, min(ttl_ms, 300.0)) / 1000.0

    def step(self, t: float, dt: float, speed_pct: float):
        if not self.on:
            return
        if self.jog_v != 0 and self.jog_end <= t:      # dead-man
            self.hold()
        d = self.target - self.pos
        if d:
            lim = self.speed * speed_pct / 100.0 * dt
            self.pos = self.target if abs(d) <= lim else self.pos + math.copysign(lim, d)


class MockRobotTransport(ITransport):
    """Firmware davranışını taklit eder (aynı komut seti, aynı FSM). Gerçek donanım gerekmez.

    gripper=False: varsayılan firmware (gripper komutları ERR NO_GRIPPER, telemetri 9 alan).
    gripper=True: gripper'lı derleme (GRIPPER_TYPE=1) gibi davranır.
    j4=True: J4 bilek servolu derleme (J4_SERVO=1) gibi davranır. Bilek ve gripper profili
    (env:esp32dev-gripper, fw0.12) = gripper=True, j4=True.
    j56=True: bilek modülü J5/J6 servoları da (J56_SERVO=1, env:esp32dev-6eksen, fw0.16); j4'ü de açar.
    Fault injection: drop_heartbeat, pull_cable(), reboot(), freeze(j), lose_steps(j, deg).
    """
    name = "MOCK"
    DT = 0.005

    def __init__(self, clock: Callable[[], float] = time.monotonic, gripper: bool = False, j4: bool = False,
                 j56: bool = False):
        self._clock = clock
        self.gripper = gripper
        self.j56 = j56
        self.j4 = j4 or j56
        self._open = False
        self.drop_heartbeat = False
        self.di = 0                            # fw0.18 dijital girişler (bit i = IO_IN_PIN[i]); testler değiştirir
        self.di_count = 3
        self._cable_pulled = False
        self._reset()

    # -- ITransport -----------------------------------------------------
    def open(self) -> None:
        last = (getattr(self, "_last_pose", None), getattr(self, "_last_homed", False),
                getattr(self, "_last_clean", True))
        self._reset()
        if last[0] is not None:
            self._last_pose, self._last_homed, self._last_clean = last
        self._open = True
        self._cable_pulled = False
        self._lines.append(self._boot_line())
        self._report_last()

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

    def reboot(self, power_loss: bool = False) -> None:
        """ESP32 yeniden başlaması (brown-out, reset butonu). power_loss: enerji hareket sırasında kesildi."""
        pose, homed = list(self.positions), self._homed
        self._reset()
        self._last_pose, self._last_homed = pose, homed
        self._last_clean = not power_loss
        self._lines.append(self._boot_line())
        self._report_last()

    def _boot_line(self) -> str:
        return ("BOOT mock fw0.18" + (" gripper-servo" if self.gripper else "") + (" j4-servo" if self.j4 else "")
                + (" j56-servo" if self.j56 else "") + " NEEDS_HOME")

    def wrist_us(self, joint: int) -> Optional[float]:
        """J5/J6 servosuna giden darbe (µs); None = serbest. Testler için."""
        return self._w56[joint - 5].us

    @property
    def j4_us(self) -> Optional[float]:
        """J4 servosuna giden darbe (µs); None = serbest. Testler için."""
        if not self._j4_on:
            return None
        return min(2500.0, max(500.0, self._j4_center + self._j4_pos * J4_US_PER_DEG))

    @property
    def grip_us(self) -> Optional[float]:
        """Servoya giden darbe (µs); None = darbe yok (serbest). Testler için."""
        if not self._grip_on:
            return None
        c, o = self._grip_cal
        return c + (o - c) * self._grip_pos / 100.0

    def freeze(self, joint: int, on: bool = True) -> None:
        """Motor sıkıştı / bobin kopuk: eklem komutu alır ama dönmez (MOTION_TIMEOUT)."""
        self.joints[joint].frozen = on

    def lose_steps(self, joint: int, deg: float) -> None:
        """Adım kaybı veya elle zorlama: konum sıçraması."""
        self.joints[joint].pos += deg

    # -- iç durum --------------------------------------------------------
    def _check(self):
        if not self._open or self._cable_pulled:
            raise TransportError("Mock bağlantı koptu")

    def _reset(self):
        self._lines: List[str] = []
        self._t0 = self._clock()
        self._sim_t = 0.0
        self.joints = [_SimJoint() for _ in range(N_JOINTS)]
        self._jog_v = [0.0] * N_JOINTS
        self._jog_end = [0.0] * N_JOINTS
        self._move_active = False
        self._enabled = False
        self._homed = False
        self._speed = 100
        self._state = "NEEDS_HOME"
        self._tr = None                        # yörünge: None | 'load' | 'run'
        self._tr_pts, self._tr_n, self._tr_dt = [], 0, 0.05
        self._tr_t, self._tr_rate, self._tr_hold = 0.0, 1.0, False
        self._hb_seen = False
        self._last_hb = 0.0
        self._tlm_period = 0.0
        self._next_tlm = 0.0
        self._limit_warned = [False] * N_JOINTS
        self._move_watch = False
        self._move_target = [0.0] * N_JOINTS
        self._move_deadline = 0.0
        self._last_pose = [0.0] * N_JOINTS
        self._last_homed = False
        self._last_clean = True
        self._grip_on = False                  # firmware ile aynı: açılışta darbe yok
        self._grip_pos = self._grip_target = -1.0
        self._grip_cal = (GRIPPER_CLOSED_US, GRIPPER_OPEN_US)
        self._grip_speed = GRIPPER_SPEED_PCT_S
        self._j4_on = False                    # firmware ile aynı: açılışta darbe yok
        self._j4_pos = self._j4_target = 0.0
        self._j4_speed = J4_MAX_VEL_DEG_S
        self._j4_jog_v, self._j4_jog_end = 0.0, 0.0
        self._j4_center = float(J4_US_CENTER_DEFAULT)
        self._j4_lim = (J4_MIN_DEG, J4_MAX_DEG)
        self._w56 = [_SimServo(J5_MIN_DEG, J5_MAX_DEG), _SimServo(J6_MIN_DEG, J6_MAX_DEG)]

    @property
    def positions(self) -> List[float]:
        return [j.pos for j in self.joints]

    def _latched(self):
        return self._state in ("ESTOP", "FAULT_COMM", "FAULT_DRV")

    def _report_last(self):
        p = self._last_pose
        self._lines.append(f"LAST {int(self._last_clean)} {p[0]:.2f} {p[1]:.2f} {p[2]:.2f} "
                           f"homed={int(self._last_homed)}")

    def _fault(self, code: str, joint: int):
        """Sürücü/motor hatası: kontrollü duruş, kilitli alarm, referans silinir (firmware ile aynı)."""
        self._stop_all(hard=False)
        self._state = "FAULT_DRV"
        self._lines.append(f"ALARM {code} J{joint + 1}")
        self._lose_ref(code)

    def _any_running(self):
        return self._tr == "run" or any(j.running for j in self.joints)

    def _jog_active(self):
        return any(v != 0 and e > self._sim_t for v, e in zip(self._jog_v, self._jog_end))

    def _advance(self):
        now = self._clock() - self._t0
        while self._sim_t + self.DT <= now:
            self._sim_t += self.DT
            self._step(self.DT)

    def _stop_all(self, hard: bool):
        for j in self.joints:
            j.force_stop() if hard else j.stop()
        self._jog_v = [0.0] * N_JOINTS
        self._move_active = False
        self._move_watch = False
        if self._grip_on:
            self._grip_target = self._grip_pos   # gripper bulunduğu yerde durur ve tutar
        self._j4_hold()
        for w in self._w56:
            w.hold()
        if self._tr == "run" and not hard:
            self._tr_hold = True               # yol üstünde kalarak 0.5 sn'de yavaşla
        else:
            self._tr = None

    def _j4_hold(self):
        if self._j4_on:
            self._j4_target = self._j4_pos
        self._j4_jog_v = 0.0

    def _j4_step(self, t: float, dt: float):
        if not self._j4_on:
            return
        if self._j4_jog_v != 0 and self._j4_jog_end <= t:      # dead-man
            self._j4_hold()
        d = self._j4_target - self._j4_pos
        if d:
            lim = self._j4_speed * self._speed / 100.0 * dt
            self._j4_pos = self._j4_target if abs(d) <= lim else self._j4_pos + math.copysign(lim, d)

    def _lose_ref(self, why: str):
        if self._homed:
            self._homed = False
            self._lines.append(f"WARN HOME_LOST {why}")

    def _step(self, dt: float):
        t = self._sim_t
        if self._hb_seen and not self._latched() and t - self._last_hb > HB_TIMEOUT_S:
            self._stop_all(hard=False)
            self._state = "FAULT_COMM"
            self._lines.append("ALARM FAULT_COMM_TIMEOUT")
        for i in range(N_JOINTS):
            if self._jog_v[i] != 0 and self._jog_end[i] <= t:
                self.joints[i].stop()
                self._jog_v[i] = 0.0
        for j in self.joints:
            j.step(dt)
        self._traj_step(dt)
        if not self._latched():
            running = self._any_running()
            if not running:
                self._move_active = False
            if self._move_active:
                self._state = "MOVING"
            elif running or self._jog_active():
                self._state = "JOGGING"
            else:
                self._state = "READY" if self._homed else "NEEDS_HOME"
        self._limit_service()
        self._move_service(t)
        if self._grip_on and self._grip_pos != self._grip_target:
            d = self._grip_target - self._grip_pos
            slow = self._grip_speed < GRIPPER_SPEED_PCT_S and -GRIPPER_SLOW_ZONE_PCT <= d < 0   # firmware ile aynı
            v = min(self._grip_speed, GRIPPER_SLOW_PCT_S) if slow else self._grip_speed
            lim = v * dt
            self._grip_pos = self._grip_target if abs(d) <= lim else self._grip_pos + math.copysign(lim, d)
        self._j4_step(t, dt)
        for w in self._w56:
            w.step(t, dt, self._speed)
        if self._tlm_period > 0 and t >= self._next_tlm:
            self._next_tlm = t + self._tlm_period
            p = self.positions
            line = (f"T,{int(t * 1000)},{self._state},{p[0]:.2f},{p[1]:.2f},{p[2]:.2f},"
                    f"{int(self._enabled)},{int(self._homed)},{self._speed}")
            if self.gripper:
                pos = int(math.floor(self._grip_pos + 0.5)) if self._grip_on else -1
                st = "R" if not self._grip_on else ("M" if self._grip_pos != self._grip_target else "H")
                line += f",{pos},{st}"
            elif self.j4:
                line += ",-1,N"
            if self.j4:
                st = "R" if not self._j4_on else ("M" if self._j4_pos != self._j4_target else "H")
                line += f",{self._j4_pos if self._j4_on else 0.0:.1f},{st}"
            if self.j56:
                for w in self._w56:
                    line += f",{w.pos if w.on else 0.0:.1f},{w.state}"
            self._lines.append(line)

    def _limit_service(self):
        if not self._homed or self._latched():
            return
        for i, (jd, jt) in enumerate(zip(JOINTS, self.joints)):
            if jt.pos > jd.max_deg + LIMIT_TRIP_DEG or jt.pos < jd.min_deg - LIMIT_TRIP_DEG:
                return self._fault("SOFT_LIMIT_TRIP", i)

    def _move_service(self, t: float):
        if not self._move_watch or self._latched():
            return
        if self._move_active:
            if t <= self._move_deadline:
                return
            j = next((i for i, x in enumerate(self.joints) if x.running), 0)
            self._move_watch = False
            return self._fault("MOTION_TIMEOUT", j)
        self._move_watch = False
        for i, jt in enumerate(self.joints):
            if abs(jt.pos - self._move_target[i]) > 1.0:          # POS_ERR_TRIP_DEG
                return self._fault("STEP_MISMATCH", i)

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
            if not all(math.isfinite(x) for x in f):
                raise ValueError
        except ValueError:
            self._reply(False, "ARGS")
            return
        if cmd == "HB":
            if not self.drop_heartbeat:
                self._last_hb, self._hb_seen = t, True
            return
        if cmd == "ESTOP":
            was = self._any_running()
            self._stop_all(hard=True)
            self._state = "ESTOP"
            self._lines.append("ALARM ESTOP CMD")
            if was:
                self._lose_ref("ESTOP")
            return
        if cmd == "BYE":
            if not self._latched():
                self._stop_all(hard=False)
            self._hb_seen, self._tlm_period = False, 0.0
            return self._reply(True, "BYE")
        if cmd == "STOP":
            self._stop_all(hard=False)
            return self._reply(True, "STOP")
        if cmd == "CLEAR":
            if self._latched():
                self._state = "READY" if self._homed else "NEEDS_HOME"
                self._hb_seen = False
            return self._reply(True, "CLEAR")
        if cmd == "LAST":
            return self._report_last()
        if cmd == "STAT":
            self._lines.append(f"STAT {self._state} homed={int(self._homed)} en={int(self._enabled)} "
                               f"speed={self._speed}")
            return
        if cmd == "IO":                                   # fw0.18: dijital girişler
            self._lines.append(f"IO di={int(self.di)} n={self.di_count} estop=-1")
            return
        if cmd == "TLM" and f:
            self._tlm_period = max(0.0, f[0]) / 1000.0
            self._next_tlm = t
            return self._reply(True, "TLM")
        if cmd == "SPEED" and f:
            self._speed = max(10, min(100, int(f[0])))
            return self._reply(True, "SPEED")
        if cmd == "EN" and f and f[0] == 0:
            was_on = self._enabled
            self._stop_all(hard=True)
            self._enabled = False
            if was_on:
                self._lose_ref("DISABLED")
            return self._reply(True, "EN")
        if cmd == "GRIPOFF":                       # kilitliyken de serbest (firmware ile aynı)
            if not self.gripper:
                return self._reply(False, "NO_GRIPPER")
            self._grip_on, self._grip_pos, self._grip_target = False, -1.0, -1.0
            return self._reply(True, "GRIPOFF")
        if cmd == "GRIPHOLD":                      # yalnız durdurur: kilitliyken de
            if not self.gripper:
                return self._reply(False, "NO_GRIPPER")
            if self._grip_on:
                self._grip_target = self._grip_pos
            return self._reply(True, "GRIPHOLD")
        if cmd == "J4OFF":                         # kilitliyken de serbest (firmware ile aynı)
            if not self.j4:
                return self._reply(False, "NO_J4")
            self._j4_on, self._j4_jog_v = False, 0.0
            return self._reply(True, "J4OFF")
        if cmd == "J4CAL":
            if not self.j4:
                return self._reply(False, "NO_J4")
            if (len(f) != 3 or not J4_CENTER_MIN <= f[0] <= J4_CENTER_MAX or f[1] < J4_MIN_DEG
                    or f[2] > J4_MAX_DEG or f[2] - f[1] < J4_SPAN_MIN_DEG):
                return self._reply(False, "ARGS")
            if self._j4_on:
                return self._reply(False, "J4_ACTIVE")
            self._j4_center, self._j4_lim = f[0], (f[1], f[2])
            return self._reply(True, "J4CAL")
        if cmd in ("J5OFF", "J6OFF"):              # kilitliyken de serbest (firmware ile aynı)
            if not self.j56:
                return self._reply(False, f"NO_{cmd[:2]}")
            w = self._w56[int(cmd[1]) - 5]
            w.on, w.jog_v = False, 0.0
            return self._reply(True, cmd)
        if cmd in ("J5CAL", "J6CAL"):
            if not self.j56:
                return self._reply(False, f"NO_{cmd[:2]}")
            w = self._w56[int(cmd[1]) - 5]
            if (len(f) != 3 or not J4_CENTER_MIN <= f[0] <= J4_CENTER_MAX or f[1] < w.hard[0]
                    or f[2] > w.hard[1] or f[2] - f[1] < J4_SPAN_MIN_DEG):
                return self._reply(False, "ARGS")
            if w.on:
                return self._reply(False, f"{cmd[:2]}_ACTIVE")
            w.center, w.lim = f[0], (f[1], f[2])
            return self._reply(True, cmd)
        if cmd == "GRIPCAL":
            if not self.gripper:
                return self._reply(False, "NO_GRIPPER")
            if (len(f) != 2 or not all(GRIPPER_US_MIN <= v <= GRIPPER_US_MAX for v in f)
                    or abs(f[0] - f[1]) < GRIPPER_US_MIN_SPAN):
                return self._reply(False, "ARGS")
            self._grip_cal = (round(f[0]), round(f[1]))          # fw0.15: tutarken de (açıklık % aynı kalır)
            return self._reply(True, "GRIPCAL")
        if self._latched():
            return self._reply(False, "LATCHED")
        if self._tr == "load" and cmd not in ("TP", "TRUN"):
            self._tr = None
        if cmd == "EN" and f:
            self._enabled = True
            self._reply(True, "EN")
        elif cmd == "ZERO":
            if not self._enabled:
                return self._reply(False, "DISABLED")
            if self._any_running():
                return self._reply(False, "BUSY")
            if len(f) not in (0, N_JOINTS):
                return self._reply(False, "ARGS")
            pose = f or [0.0] * N_JOINTS
            if any(not jd.min_deg <= v <= jd.max_deg for jd, v in zip(JOINTS, pose)):
                return self._reply(False, "SOFT_LIMIT")
            for j, v in zip(self.joints, pose):
                j.pos = v
            self._homed = True
            self._state = "READY"
            self._reply(True, "ZERO")
        elif cmd == "JOG" and len(f) >= 2 and self.j4 and f[0] == 4:   # J4: servo, EN/referans gerekmez
            if not self._j4_on:
                return self._reply(False, "J4_RELEASED")
            v = max(-1.0, min(1.0, f[1]))
            if v == 0:
                return self._j4_hold()
            self._j4_speed = max(J4_VEL_MIN_DEG_S, abs(v) * J4_MAX_VEL_DEG_S)
            self._j4_target = self._j4_lim[1] if v > 0 else self._j4_lim[0]
            self._j4_jog_v = v
            self._j4_jog_end = t + max(0.0, min(f[2] if len(f) > 2 else 150.0, 300.0)) / 1000.0
        elif cmd == "JOG" and len(f) >= 2 and self.j56 and f[0] in (5, 6):   # J5/J6: J4 ile aynı
            w = self._w56[int(f[0]) - 5]
            if not w.on:
                return self._reply(False, f"J{int(f[0])}_RELEASED")
            w.jog(f[1], t, f[2] if len(f) > 2 else 150.0)
        elif cmd == "JOG" and len(f) >= 2:
            self._jog(f)
        elif cmd == "JOGV" and len(f) >= 3:
            self._jogv(f)
        elif cmd == "MOVEJ":
            self._movej(f)
        elif cmd == "TRAJ":
            self._traj_begin(f)
        elif cmd == "TP":
            self._traj_point(f)
        elif cmd == "TRUN":
            self._traj_run()
        elif cmd == "GRIP":
            if not self.gripper:
                return self._reply(False, "NO_GRIPPER")
            if (not 1 <= len(f) <= 2 or not 0 <= f[0] <= 100
                    or (len(f) == 2 and not GRIPPER_SPEED_MIN_PCT_S <= f[1] <= GRIPPER_SPEED_PCT_S)):
                return self._reply(False, "ARGS")
            self._grip_speed = f[1] if len(f) == 2 else GRIPPER_SPEED_PCT_S
            if not self._grip_on:                  # bırakılmışken konum bilinmiyor: doğrudan hedef
                self._grip_on, self._grip_pos = True, f[0]
            self._grip_target = f[0]
            self._reply(True, "GRIP")
        elif cmd == "J4":
            if not self.j4:
                return self._reply(False, "NO_J4")
            if not 1 <= len(f) <= 2 or (len(f) == 2 and not J4_VEL_MIN_DEG_S <= f[1] <= J4_MAX_VEL_DEG_S):
                return self._reply(False, "ARGS")
            if not self._j4_lim[0] <= f[0] <= self._j4_lim[1]:
                return self._reply(False, "SOFT_LIMIT")
            self._j4_speed = f[1] if len(f) == 2 else J4_MAX_VEL_DEG_S
            self._j4_jog_v = 0.0
            if not self._j4_on:                    # konum bilinmiyor: servo hedefe kendi hızıyla gider
                self._j4_on, self._j4_pos = True, f[0]
            self._j4_target = f[0]
            self._reply(True, "J4")
        elif cmd in ("J5", "J6"):
            if not self.j56:
                return self._reply(False, f"NO_{cmd}")
            w = self._w56[int(cmd[1]) - 5]
            if not 1 <= len(f) <= 2 or (len(f) == 2 and not J4_VEL_MIN_DEG_S <= f[1] <= J4_MAX_VEL_DEG_S):
                return self._reply(False, "ARGS")
            if not w.lim[0] <= f[0] <= w.lim[1]:
                return self._reply(False, "SOFT_LIMIT")
            w.set(f[0], f[1] if len(f) == 2 else J4_MAX_VEL_DEG_S)
            self._reply(True, cmd)
        else:
            self._reply(False, "UNKNOWN")

    # -- yörünge (MoveL) ---------------------------------------------------
    def _traj_begin(self, f):
        if not self._homed:
            return self._reply(False, "NOT_HOMED")
        if not self._enabled:
            return self._reply(False, "DISABLED")
        if self._any_running():
            return self._reply(False, "BUSY")
        if len(f) != 2 or not 2 <= f[0] <= TRAJ_MAX_POINTS or not 20 <= f[1] <= 200:
            return self._reply(False, "ARGS")
        self._tr, self._tr_pts, self._tr_n, self._tr_dt = "load", [], int(f[0]), f[1] / 1000.0
        self._reply(True, "TRAJ")

    def _traj_fail(self, code):
        self._tr = None
        self._reply(False, code)

    def _traj_point(self, f):
        if self._tr != "load":
            return
        if len(f) != 4 or int(f[0]) != len(self._tr_pts) or len(self._tr_pts) >= self._tr_n:
            return self._traj_fail("TRAJ_DATA")
        if any(not j.min_deg <= a <= j.max_deg for j, a in zip(JOINTS, f[1:])):
            return self._traj_fail("SOFT_LIMIT")
        self._tr_pts.append(f[1:])

    def _traj_run(self):
        if self._tr != "load" or len(self._tr_pts) != self._tr_n:
            return self._traj_fail("TRAJ_DATA")
        if any(abs(a - j.pos) > 0.1 for a, j in zip(self._tr_pts[0], self.joints)):
            return self._traj_fail("TRAJ_START")
        dt = self._tr_dt
        for i, j in enumerate(JOINTS):
            prev = 0.0
            for k in range(1, self._tr_n + 1):
                d = self._tr_pts[k][i] - self._tr_pts[k - 1][i] if k < self._tr_n else 0.0
                if abs(d) / dt > j.max_vel * 1.05 or abs(d - prev) / dt ** 2 > j.max_acc * 1.25 + 2.0:
                    return self._traj_fail("TRAJ_SPEED")
                prev = d
        self._tr, self._tr_t, self._tr_rate, self._tr_hold = "run", 0.0, 1.0, False
        self._move_active = True
        self._state = "MOVING"
        self._reply(True, "TRUN")

    def _traj_step(self, dt: float):
        if self._tr != "run":
            return
        if self._tr_hold:
            self._tr_rate = max(0.0, self._tr_rate - 2.0 * dt)
        P, n, end = self._tr_pts, self._tr_n, (self._tr_n - 1) * self._tr_dt
        self._tr_t = min(end, self._tr_t + self._tr_rate * dt)
        k = min(int(self._tr_t / self._tr_dt), n - 2)
        u = min(1.0, self._tr_t / self._tr_dt - k)
        for i, j in enumerate(self.joints):
            p0, p1 = P[k][i], P[k + 1][i]
            m0 = (p1 - P[k - 1][i]) / 2 if k > 0 else 0.0
            m1 = (P[k + 2][i] - p0) / 2 if k + 2 < n else 0.0
            j.pos = ((2 * u ** 3 - 3 * u * u + 1) * p0 + (u ** 3 - 2 * u * u + u) * m0
                     + (3 * u * u - 2 * u ** 3) * p1 + (u ** 3 - u * u) * m1)
        if self._tr_t >= end or self._tr_rate <= 0:
            self._tr = None

    def _jogv(self, f):
        if not self._homed:
            return self._reply(False, "NOT_HOMED")
        if not self._enabled:
            return self._reply(False, "DISABLED")
        if self._move_active or self._tr == "run":
            return self._reply(False, "BUSY")
        if any((v > 0 and jt.pos >= jd.max_deg) or (v < 0 and jt.pos <= jd.min_deg)
               for v, jt, jd in zip(f, self.joints, JOINTS)):
            return self._stop_all(hard=False)
        peak = max(abs(v) for v in f[:3])
        ttl = f[3] if len(f) > 3 else 150.0
        for i in range(N_JOINTS):
            self._jog([i + 1, f[i], ttl], max(0.02, abs(f[i]) / peak) if peak > 0 else 1.0)

    def _jog(self, f, acc_scale: float = 1.0):
        i = int(f[0]) - 1
        if not 0 <= i < N_JOINTS:
            return self._reply(False, "JOINT")
        if not self._enabled:
            return self._reply(False, "DISABLED")
        if self._move_active or self._tr == "run":
            return self._reply(False, "BUSY")
        jd, jt = JOINTS[i], self.joints[i]
        v = max(-1.0, min(1.0, f[1]))
        if self._homed and ((v > 0 and jt.pos >= jd.max_deg) or (v < 0 and jt.pos <= jd.min_deg)):
            jt.stop(); self._jog_v[i] = 0.0
            return
        ttl = max(0.0, min(f[2] if len(f) > 2 else 150.0, 300.0)) / 1000.0
        self._jog_v[i] = v
        self._jog_end[i] = self._sim_t + ttl
        if v == 0:
            jt.stop(); return
        pct = self._speed / 100.0
        slow = 1.0
        if self._homed:                       # limitin son derecelerinde hız kısılır
            rem = jd.max_deg - jt.pos if v > 0 else jt.pos - jd.min_deg
            if rem < LIMIT_SLOW_DEG:
                slow = max(LIMIT_SLOW_MIN, rem / LIMIT_SLOW_DEG)
                if not self._limit_warned[i]:
                    self._limit_warned[i] = True
                    self._lines.append(f"WARN LIMIT_NEAR J{i + 1}")
            else:
                self._limit_warned[i] = False
        vel, acc = abs(v) * jd.max_vel * pct * slow, jd.max_acc * acc_scale   # firmware: jog ivmesi ölçeklenmez
        if self._homed:                       # limite giden konum hareketi: limitte tam durur
            jt.start("target", vel, acc, target=jd.max_deg if v > 0 else jd.min_deg)
        else:
            jt.start("run", vel, acc, direction=1 if v > 0 else -1)

    def _movej(self, a):
        if not self._homed:
            return self._reply(False, "NOT_HOMED")
        if not self._enabled:
            return self._reply(False, "DISABLED")
        if len(a) != N_JOINTS:
            return self._reply(False, "ARGS")
        if self._any_running():
            return self._reply(False, "BUSY")
        for j, v in zip(JOINTS, a):
            if not j.min_deg <= v <= j.max_deg:
                return self._reply(False, "SOFT_LIMIT")
        pct = self._speed / 100.0
        dist = [abs(v - jt.pos) for v, jt in zip(a, self.joints)]
        tmax = max(d / (j.max_vel * pct) for d, j in zip(dist, JOINTS))
        for i, j in enumerate(JOINTS):
            if dist[i] < 0.005:
                continue
            v = dist[i] / tmax if tmax > 0 else j.max_vel * pct
            self.joints[i].start("target", v, j.max_acc * pct * (v / (j.max_vel * pct)), target=a[i])
            self._move_active = True
        self._move_target = list(a)
        self._move_watch = self._move_active
        self._move_deadline = self._sim_t + tmax * MOVE_TIMEOUT_FACTOR + MOVE_TIMEOUT_EXTRA_S
        self._reply(True, "MOVEJ")


def make_transport(port: str, mock_label: Optional[str] = None) -> ITransport:
    return MockRobotTransport(gripper=True, j56=True) if port == (mock_label or "MOCK") else SerialTransport(port)
