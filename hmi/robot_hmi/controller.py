"""Application: asenkron I/O worker, öncelikli TX kuyruğu, heartbeat, alarm kilitleme, görev yürütme.

UI thread'i seri porta dokunmaz; yalnızca bu sınıfın komut metotlarını çağırır ve RobotStateStore okur.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Optional, Sequence
from dataclasses import replace

import numpy as np

from . import faults, protocol as pr, roles, speedcap
from .config import (GRIPPER_CLOSED_US, GRIPPER_OPEN_US, GRIPPER_PROGRAM_PCT_S, GRIPPER_TOUCH_LEAD_PCT, GRIPPER_TOUCH_PCT_S,
                     GRIPPER_US_MAX, GRIPPER_US_MIN,
                     GRIPPER_US_MIN_SPAN, J4_CENTER_MAX, J4_CENTER_MIN, J4_MAX_DEG, J4_MIN_DEG,
                     J4_SPAN_MIN_DEG, J4_US_CENTER_DEFAULT,
                     IO_POLL_S, N_JOINTS, HB_PERIOD_S, J4_JOG_TTL_MS, J4_MAX_VEL_DEG_S, JOG_TTL_MS, MANUAL_TCP_MAX_MM_S, SPEED_MAX_PCT, SPEED_MIN_PCT, TLM_PERIOD_MS,
                     TLM_STALE_S, TX_QUEUE_LIMIT)
from .kinematics import WRIST_LIMITS, KinematicModel
from .program import ProgramRunner
from .recorder import CsvRecorder
from .safety import OK, Result, SafetyValidator
from .store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from .transport import ITransport, TransportError

log = logging.getLogger("robot_hmi")


def replace_plan_fail(plan, reason: str):
    """Planı başarısız say (LinearPlan NamedTuple ya da dataclass)."""
    try:
        return plan._replace(ok=False, reason=reason)
    except AttributeError:
        return replace(plan, ok=False, reason=reason)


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
                jogs = [c for c in self._q[pr.P2] if pr.head_of(c) in pr.JOG_HEADS]
                if jogs:
                    self._q[pr.P2].remove(jogs[0])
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

    def drop_motion(self) -> int:
        """STOP öncesi: kuyrukta bekleyen JOG/MOVEJ'leri at (STOP'tan sonra yola çıkmasınlar)."""
        with self._lock:
            n = 0
            for q in self._q:
                keep = [c for c in q if pr.head_of(c) not in pr.MOTION_HEADS]
                n += len(q) - len(keep)
                q.clear(); q.extend(keep)
            return n

    def flush(self):
        with self._lock:
            for q in self._q:
                q.clear()

    def __len__(self):
        with self._lock:
            return sum(len(q) for q in self._q)


OLD_FW = "Cihaz yazılımı MoveL / XYZ jog desteklemiyor: fw0.6 yükleyin"

# Çalışma modu (rapor 14.2 #1): Manuel = jog, elle hareket ve program düzenleme; Otomatik = yalnız program
# çalıştırma (jog ve elle hareket kilitli). Açılışta her zaman Manuel. "Home'a git" iki modda da serbest.
MANUAL, AUTO = "MANUAL", "AUTO"
MODE_TEXT = {MANUAL: "MANUEL", AUTO: "OTOMATİK"}
AUTO_LOCKED = "Otomatik modda elle kumanda kapalı (üst bardan Manuel'e geçin)"


def alarm_text(code: str, detail: str = "") -> str:
    """Kullanıcıya gösterilen alarm metni: kod kataloğundan (faults.py)."""
    return faults.describe(code, detail)


class RobotController:
    def __init__(self, store: RobotStateStore, ring: RingBuffer, log_buf: LogBuffer,
                 events: Optional[EventBuffer] = None, model: Optional[KinematicModel] = None):
        self.store, self.ring, self.log = store, ring, log_buf
        self.events = events or EventBuffer()
        self.validator = SafetyValidator(model)
        self.recorder = CsvRecorder()
        self.smooth_movej = False          # True: MoveJ de S-curve yörünge olarak gönderilir
        self.op_mode = MANUAL              # Manuel / Otomatik (set_op_mode)
        self.manual_limit = MANUAL_TCP_MAX_MM_S   # Manuel'de uç hızı sınırı, mm/s (speedcap.py)
        self.speed_note = ""               # son hareketi sınır kıstıysa kısa açıklama (arayüz ipucu)
        self.role = roles.START_ROLE        # Operatör / Mühendis (roles.py); PIN denetimi arayüzde
        self.runner = ProgramRunner(self._move_j_internal, self._stop_motion, store.snapshot, self.events.add,
                                    move_l=self._move_l_to_pose, move_chain=self._move_chain,
                                    gripper=lambda pct: self._gripper_internal(pct, GRIPPER_PROGRAM_PCT_S), j4=self._j4_internal)
        self.grip_cal = (GRIPPER_CLOSED_US, GRIPPER_OPEN_US)   # servo darbesi (µs): kapalı, açık
        self.j4_cal = (J4_US_CENTER_DEFAULT, J4_MIN_DEG, J4_MAX_DEG)   # J4: orta darbe (µs), sınırlar (°)
        self.wrist_cal = {j: (J4_US_CENTER_DEFAULT, *WRIST_LIMITS[j - 4]) for j in (5, 6)}   # bilek modülü J5/J6
        self._tx = TxQueue()
        self._transport: Optional[ITransport] = None
        self._thread: Optional[threading.Thread] = None
        self._quit = threading.Event()
        self._lock = threading.Lock()          # _transport değişimi
        self._io_lock = threading.Lock()       # bir I/O döngüsü / kapanış sırasında port kullanımı
        self.on_estop = []                     # ek durdurma callback'leri
        self._reset_link_state()

    def _reset_link_state(self):
        now = time.monotonic()
        self._next_hb = 0.0
        self._tlm_count, self._tlm_t0 = 0, now
        self._last_tlm_rx = now
        self._next_tlm_req = now + 1.0
        self._next_speed_fix = 0.0
        self._next_io = 0.0
        self._clear_pending = False
        self._zero_pose = None                 # gönderilen referans pozu
        self._traj = None                      # yüklenen MoveL: dict(points, dt, i, state, t)
        self._xyz = None                       # XYZ jog çizgisi: (eksen, yön, başlangıç, son tick)
        self._old_fw = False                   # cihaz MoveL / XYZ jog komutlarını bilmiyor
        self._zero_verify = False              # sonraki telemetri bu pozu göstermeli
        self._run_t = 0.0
        self._fault_t = 0.0
        self._connect_t = now
        self._boot_seen = False
        self._grip_cal_pending = True          # gripper serbestken (telemetri "R") GRIPCAL gönderilecek
        self._j4_cal_pending = True            # J4 serbestken J4CAL gönderilecek
        self._wrist_cal_pending = {5: True, 6: True}

    @property
    def model(self) -> KinematicModel:
        return self.validator.model

    def set_model(self, model: KinematicModel):
        self.validator.model = model

    # ---- yaşam döngüsü --------------------------------------------------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._quit.clear()
        self._thread = threading.Thread(target=self._run, name="io-worker", daemon=True)
        self._thread.start()

    def shutdown(self):
        self.disconnect()
        self._quit.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        self.recorder.stop()

    def connect(self, transport: ITransport) -> Result:
        """Bloklayabilir (port açma): UI'dan arka plan thread'inde çağrılır."""
        self.disconnect()
        try:
            transport.open()
        except TransportError as e:
            self.events.add("error", f"Bağlanılamadı ({transport.name}): {e}")
            return Result(False, str(e))
        with self._io_lock:
            self._tx.flush()
            self._reset_link_state()
            with self._lock:
                self._transport = transport
        self.ring.clear()
        # Kilitli alarmlar bağlantı yenilense de durur (spesifikasyon): CLEAR FAULT ile temizlenir.
        self.store.update(connected=True, port=transport.name, fsm="BOOT", enabled=False, homed=False,
                          tlm_stale=True, has_tlm=False, device_speed=None, tlm_hz=0.0, loading=False,
                          last_pose=None, last_clean=True, fw="", has_gripper=False, gripper=None,
                          grip_state="", has_j4=False, j4=None, j4_state="", has_j56=False, j5=None,
                          j5_state="", j6=None, j6_state="", has_io=False, di=None, di_count=0, estop_pin=None)
        self._tx.put(pr.P3, pr.tlm(TLM_PERIOD_MS))
        self._tx.put(pr.P2, pr.speed(self.store.snapshot().speed_pct))
        self.log.add(f"— {transport.name} bağlandı")
        self.events.add("ok", f"{transport.name} bağlandı")
        self.start()
        return Result(True)

    def disconnect(self, graceful: bool = True):
        """Düzgün ayrılış: STOP + BYE gönderilir, firmware watchdog alarmına düşmez."""
        self.runner.abort("bağlantı kesildi")
        with self._io_lock:
            with self._lock:
                t, self._transport = self._transport, None
            if t:
                if graceful:
                    for cmd in (pr.stop(), pr.bye()):
                        try:
                            t.write(cmd)
                            self.log.add(f"→ {cmd}")
                        except TransportError:
                            break
                try:
                    t.close()
                except Exception:
                    pass
                self.log.add(f"— {t.name} bağlantısı kapatıldı")
                self.events.add("info", f"{t.name} bağlantısı kapatıldı")
        self.store.update(connected=False, fsm="DISCONNECTED", tlm_hz=0.0, enabled=False, tlm_stale=True,
                          loading=False)

    @property
    def transport(self) -> Optional[ITransport]:
        return self._transport

    # ---- komutlar (UI thread'inden; yalnızca kuyruğa yazar) --------------
    def _queue(self, text: str, prio: Optional[int] = None, echo: bool = True):
        self._tx.put(pr.priority_of(text) if prio is None else prio, text)
        if echo:
            self.log.add(f"→ {text}")

    def estop(self):
        """Global E-Stop: (1) görevler durur, (2) TX kuyruğu flush, (3) P0 ESTOP art arda."""
        self.runner.abort("E-STOP")
        for cb in list(self.on_estop):
            try:
                cb()
            except Exception:
                log.exception("on_estop callback")
        self._tx.flush()
        self._cancel_traj()
        if not self.store.snapshot().connected:
            self.events.add("warn", "E-STOP: bağlı cihaz yok")
            return
        for _ in range(3):
            self._tx.put(pr.P0, pr.estop())
        self.store.add_alarm("ESTOP", alarm_text("ESTOP"))
        self.log.add("→ ESTOP ×3 (kuyruk temizlendi)")

    def _cancel_traj(self):
        self._traj = None
        self.store.update(loading=False)

    def _stop_motion(self):
        self._cancel_traj()
        self._xyz = None
        dropped = self._tx.drop_motion()
        self._tx.put(pr.P0, pr.stop())
        self.log.add("→ STOP" + (f" ({dropped} hareket komutu iptal)" if dropped else ""))

    def stop(self):
        """Kullanıcı STOP'u: program da durur."""
        self.runner.abort("STOP")
        self._stop_motion()

    # ---- çalışma modu ----
    def set_op_mode(self, mode: str) -> Result:
        """Manuel ↔ Otomatik. Program çalışırken veya kol hareket ederken değişmez."""
        if mode not in MODE_TEXT:
            return Result(False, f"Bilinmeyen mod: {mode}")
        if mode == self.op_mode:
            return OK
        if self.runner.active:
            return Result(False, "Program çalışırken mod değişmez: önce programı durdurun")
        s = self.store.snapshot()
        if s.connected and s.moving:
            return Result(False, "Kol hareket ediyor: durmasını bekleyin")
        self.op_mode = mode
        self.events.add("info", f"Çalışma modu: {MODE_TEXT[mode]}" +
                        (" (jog ve elle hareket kilitli; yalnız program)" if mode == AUTO else ""))
        if mode == AUTO and self.role == roles.ENGINEER:
            self.set_role(roles.OPERATOR, "Otomatik'e geçildi")
        return OK

    # ---- roller (fark analizi #7) ----
    def set_role(self, role: str, why: str = "") -> Result:
        """Rolü değiştirir. PIN denetimi arayüzün işidir (Mühendis'e yalnız doğru PIN'le çağrılır)."""
        if role not in roles.ROLE_TEXT:
            return Result(False, f"Bilinmeyen rol: {role}")
        if role != self.role:
            self.role = role
            self.events.add("info", f"Rol: {roles.ROLE_TEXT[role].capitalize()}" + (f" ({why})" if why else ""))
        return OK

    @property
    def engineer(self) -> bool:
        return self.role == roles.ENGINEER

    def role_block(self, action: str) -> str:
        """Mühendis gerektiren işlem: Operatör'deyse açıklama, değilse boş metin."""
        return "" if self.engineer else roles.needs_engineer(action)

    @property
    def auto(self) -> bool:
        return self.op_mode == AUTO

    def _manual_only(self) -> Optional[Result]:
        """Elle kumanda: Otomatik modda reddedilir (None = serbest)."""
        return Result(False, AUTO_LOCKED) if self.op_mode == AUTO else None

    # ---- manuel azaltılmış hız (fark analizi #6) ----
    @property
    def speed_capped(self) -> bool:
        """Manuel modda uç hızı sınırlı (Otomatik'te sınır yok: orada yalnız program koşar)."""
        return self.op_mode == MANUAL and self.manual_limit is not None

    def _deg6(self, s) -> list:
        return list(s.angles[:3]) + [s.j4 or 0.0, s.j5 or 0.0, s.j6 or 0.0]

    def _servo_speed(self, s, joint: int, speed: Optional[float]) -> Optional[float]:
        if not self.speed_capped:
            return speed
        out = speedcap.servo_speed(self.model, self._deg6(s), joint, s.speed_pct, speed, self.manual_limit)
        if out != speed:
            self.speed_note = (f"Manuel hız sınırı: J{joint} en çok {out:.0f} °/s "
                               f"(uç ≤{self.manual_limit:.0f} mm/s)")
        return out

    def _servo_jog_frac(self, s, joint: int) -> float:
        if not self.speed_capped:
            return 1.0
        sp = speedcap.servo_speed(self.model, self._deg6(s), joint, s.speed_pct, None, self.manual_limit)
        frac = 1.0 if sp is None else min(1.0, sp / J4_MAX_VEL_DEG_S)
        self.speed_note = (f"Manuel hız sınırı: J{joint} %{frac * 100:.0f} hızda (uç ≤{self.manual_limit:.0f} mm/s)"
                           if frac < 1.0 else "")
        return frac

    def _slow_joint_plan(self, s, plan_fn, what: str):
        """Eklem yörüngesi uç hız sınırını aşıyorsa daha düşük hızla yeniden planla. plan_fn(snapshot) -> plan."""
        plan = plan_fn(s)
        if not self.speed_capped or not plan.ok or plan.points is None or len(plan.points) < 2:
            return plan
        pct = s.speed_pct
        for _ in range(6):
            peak = speedcap.plan_peak(self.model, plan.points, plan.dt_ms)
            if peak <= self.manual_limit:
                if pct != s.speed_pct:
                    self.speed_note = (f"Manuel hız sınırı: {what} %{pct} hızla (uç ≤{self.manual_limit:.0f} mm/s)")
                    self.events.add("info", self.speed_note)
                return plan
            pct = speedcap.capped_pct(pct, peak, self.manual_limit)
            if pct < SPEED_MIN_PCT:
                break
            plan = plan_fn(replace(s, speed_pct=pct))
            if not plan.ok:
                return plan
        return replace_plan_fail(plan, f"Manuel hız sınırı: {what} uç hızı {self.manual_limit:.0f} mm/s altına "
                                       "inmiyor; hız çarpanını düşürün")

    def go_home(self) -> Result:
        """Home pozuna MoveJ: güvenli konuma dönüş, iki modda da serbest."""
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        return self._move_j_internal(list(self.model.home))

    def jog(self, joint_idx: int, direction: int) -> Result:
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        s = self.store.snapshot()
        r = self.validator.check_jog(s, joint_idx, direction)
        if r.ok:
            frac = 1.0
            if self.speed_capped:
                frac = speedcap.jog_frac(self.model, s.angles, joint_idx, s.speed_pct, self.manual_limit)
                self.speed_note = (f"Manuel hız sınırı: J{joint_idx + 1} %{frac * 100:.0f} hızda "
                                   f"(uç ≤{self.manual_limit:.0f} mm/s)" if frac < 0.999 else "")
            self._tx.put(pr.P2, pr.jog(joint_idx, round(float(direction) * frac, 3), JOG_TTL_MS))
        return r

    def jog_xyz(self, axis: int, direction: int) -> Result:
        """Dead-man XYZ jog tick'i (axis 0..2). Çizgi ilk tick'teki konumdan geçer."""
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        if self._old_fw:
            return Result(False, OLD_FW)
        s = self.store.snapshot()
        now = time.monotonic()
        x = self._xyz
        if x is None or x[0] != axis or x[1] != direction or now - x[3] > 0.4:
            x = (axis, direction, self.model.tcp(s.angles), now)
        d = np.zeros(3)
        d[axis] = float(direction)
        p = self.validator.check_jog_xyz(s, d, x[2])
        if not p.ok:
            return Result(False, p.reason)
        self._xyz = (axis, direction, x[2], now)
        self._tx.put(pr.P2, pr.jog_v(p.frac, JOG_TTL_MS))
        return Result(True)

    # ---- gripper (fw0.11) ----
    def gripper(self, pct: float, speed: Optional[float] = None) -> Result:
        """Gripper açıklığı: 0 kapalı, 100 açık; speed %/s (yoksa firmware varsayılanı).

        Program koşarken elle komut yok."""
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        return self._gripper_internal(pct, speed)

    def _gripper_internal(self, pct: float, speed: Optional[float] = None) -> Result:
        r = self.validator.check_gripper(self.store.snapshot(), pct)
        if r.ok:
            try:
                line = pr.grip(pct, speed)
            except ValueError as e:
                return Result(False, str(e))
            self._queue(line)
        return r

    def gripper_touch(self) -> Result:
        """Tut (basılı tutulan butonun her tikinde): yavaşça kapan. Bırakınca gripper_hold() o açıklıkta durdurur.

        Dead-man: hedef her tikte yalnız GRIPPER_TOUCH_LEAD_PCT öne alınır; tik gelmezse gripper kendiliğinden
        durur, tam kapanıp nesneyi ezmez. Konum bilinmeden (gripper serbest) kullanılamaz."""
        if (lock := self._manual_only()) is not None:
            return lock
        s = self.store.snapshot()
        if s.connected and s.has_gripper and s.gripper is None:
            return Result(False, "Gripper serbest: önce Aç ile konumlandırın")
        pos = s.gripper if s.gripper is not None else 0.0
        return self.gripper(max(0.0, pos - GRIPPER_TOUCH_LEAD_PCT), GRIPPER_TOUCH_PCT_S)

    def gripper_hold(self) -> Result:
        """Gripper'ı o anki açıklıkta durdur ve tut (nesneyi ezmeden). Yalnız durdurur: kilitliyken de."""
        s = self.store.snapshot()
        if not (s.connected and s.has_gripper):
            return Result(False, "Cihazda gripper yok")
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        self._queue(pr.grip_hold())
        return Result(True)

    def gripper_release(self) -> Result:
        """Darbeleri keser: servo tork vermez. Kilitli alarmda da serbest (sıkışmayı kurtarmak için)."""
        s = self.store.snapshot()
        if not s.connected:
            return Result(False, "Bağlı değil")
        if not s.has_gripper:
            return Result(False, "Cihazda gripper yok (Gripper profilini yükleyin)")
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        self._queue(pr.grip_off())
        return Result(True)

    def set_gripper_cal(self, closed_us: int, open_us: int) -> Result:
        """Servo darbe ayarı (Ayarlar). Cihaza, gripper serbestken gönderilir."""
        closed_us, open_us = int(closed_us), int(open_us)
        if not all(GRIPPER_US_MIN <= v <= GRIPPER_US_MAX for v in (closed_us, open_us)):
            return Result(False, f"Darbe {GRIPPER_US_MIN}..{GRIPPER_US_MAX} µs olmalı")
        if abs(closed_us - open_us) < GRIPPER_US_MIN_SPAN:
            return Result(False, f"Kapalı ve açık en az {GRIPPER_US_MIN_SPAN} µs ayrı olmalı")
        if (closed_us, open_us) != self.grip_cal:
            self.grip_cal = (closed_us, open_us)
            self._grip_cal_pending = True
        return Result(True)

    # ---- J4 bilek servosu (fw0.12) ----
    @property
    def j4_limits(self) -> tuple:
        return (float(self.j4_cal[1]), float(self.j4_cal[2]))

    def j4_move(self, deg: float, speed: Optional[float] = None) -> Result:
        """J4'ü açıya götür (°, 0 = servo ortası). speed °/s (yoksa firmware en yüksek hızı, SPEED çarpanıyla)."""
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        return self._j4_internal(deg, speed)

    def _j4_internal(self, deg: float, speed: Optional[float] = None) -> Result:
        """Program adımı ve Kontrol kartı için ortak J4 gönderimi (güvenlik denetimiyle)."""
        s = self.store.snapshot()
        r = self.validator.check_wrist(s, 4, deg, self.j4_limits)
        if r.ok:
            try:
                line = pr.j4(deg, self._servo_speed(s, 4, speed))
            except ValueError as e:
                return Result(False, str(e))
            self._queue(line)
        return r

    def j4_jog(self, direction: int) -> Result:
        """Dead-man J4 jog tick'i (basılı tutulan buton). Konum bilinmeden (serbest) kullanılamaz."""
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        s = self.store.snapshot()
        r = self.validator.check_j4(s)
        if not r.ok:
            return r
        if s.j4 is None:
            return Result(False, "J4 serbest: önce bir açıya gönderin (ör. 0°)")
        self._tx.put(pr.P2, pr.jog(3, round(float(direction) * self._servo_jog_frac(s, 4), 3), J4_JOG_TTL_MS))
        return r

    def j4_jog_release(self):
        """Buton bırakıldı: J4 bulunduğu açıda durur (tik gelmese de TTL dolunca durur)."""
        s = self.store.snapshot()
        if s.connected and s.has_j4:
            self._tx.put(pr.P2, pr.jog(3, 0.0, JOG_TTL_MS))

    def j4_release(self) -> Result:
        """J4 darbesini keser (servo tork vermez). Kilitli alarmda da serbest."""
        s = self.store.snapshot()
        if not s.connected:
            return Result(False, "Bağlı değil")
        if not s.has_j4:
            return Result(False, "Cihazda J4 yok (Bilek ve gripper profilini yükleyin)")
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        self._queue(pr.j4_off())
        return Result(True)

    def set_j4_cal(self, center_us: int, min_deg: float, max_deg: float) -> Result:
        """J4 orta darbesi ve sınırları (Ayarlar). Cihaza, J4 serbestken gönderilir."""
        center_us, min_deg, max_deg = int(center_us), round(float(min_deg)), round(float(max_deg))
        if not J4_CENTER_MIN <= center_us <= J4_CENTER_MAX:
            return Result(False, f"Orta darbe {J4_CENTER_MIN}..{J4_CENTER_MAX} µs olmalı")
        if min_deg < J4_MIN_DEG or max_deg > J4_MAX_DEG:
            return Result(False, f"J4 sınırı {J4_MIN_DEG:.0f}..{J4_MAX_DEG:.0f}° içinde olmalı")
        if max_deg - min_deg < J4_SPAN_MIN_DEG:
            return Result(False, f"J4 aralığı en az {J4_SPAN_MIN_DEG:.0f}° olmalı")
        cal = (center_us, float(min_deg), float(max_deg))
        if cal != self.j4_cal:
            self.j4_cal = cal
            self._j4_cal_pending = True
        return Result(True)

    # ---- bilek modülü J5 (eğilme) ve J6 (dönme), fw0.16: J4 ile aynı akış ----
    def wrist_limits(self, joint: int) -> tuple:
        if joint == 4:
            return self.j4_limits
        c = self.wrist_cal[joint]
        return (float(c[1]), float(c[2]))

    def wrist_move(self, joint: int, deg: float, speed: Optional[float] = None) -> Result:
        """J4/J5/J6'yı açıya götür (°, 0 = servo ortası)."""
        if joint == 4:
            return self.j4_move(deg, speed)
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        s = self.store.snapshot()
        r = self.validator.check_wrist(s, joint, deg, self.wrist_limits(joint))
        if r.ok:
            try:
                line = pr.wrist(joint, deg, self._servo_speed(s, joint, speed))
            except ValueError as e:
                return Result(False, str(e))
            self._queue(line)
        return r

    def wrist_jog(self, joint: int, direction: int) -> Result:
        """Dead-man J4/J5/J6 jog tik'i. Konum bilinmeden (serbest) kullanılamaz."""
        if joint == 4:
            return self.j4_jog(direction)
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        s = self.store.snapshot()
        r = self.validator.check_wrist(s, joint)
        if not r.ok:
            return r
        if s.wrist_angle(joint) is None:
            return Result(False, f"J{joint} serbest: önce bir açıya gönderin (ör. 0°)")
        lo, hi = self.wrist_limits(joint)
        ahead = max(lo, min(hi, s.wrist_angle(joint) + direction * 5.0))   # jog bir tikte ~5° gidebilir
        r = self.validator.check_wrist(s, joint, ahead, (lo, hi))
        if not r.ok:
            return r
        self._tx.put(pr.P2, pr.jog(joint - 1, round(float(direction) * self._servo_jog_frac(s, joint), 3),
                                   J4_JOG_TTL_MS))
        return r

    def wrist_jog_release(self, joint: int):
        if joint == 4:
            return self.j4_jog_release()
        s = self.store.snapshot()
        if s.connected and s.has_j56:
            self._tx.put(pr.P2, pr.jog(joint - 1, 0.0, JOG_TTL_MS))

    def wrist_release(self, joint: int) -> Result:
        if joint == 4:
            return self.j4_release()
        s = self.store.snapshot()
        if not s.connected:
            return Result(False, "Bağlı değil")
        if not s.has_j56:
            return Result(False, f"Cihazda J{joint} yok (6 eksen bilek profilini yükleyin)")
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        self._queue(pr.wrist_off(joint))
        return Result(True)

    def set_wrist_cal(self, joint: int, center_us: int, min_deg: float, max_deg: float) -> Result:
        """J5/J6 orta darbesi ve sınırları. Cihaza, servo serbestken gönderilir."""
        if joint == 4:
            return self.set_j4_cal(center_us, min_deg, max_deg)
        center_us, min_deg, max_deg = int(center_us), round(float(min_deg)), round(float(max_deg))
        lo, hi = WRIST_LIMITS[joint - 4]
        if not J4_CENTER_MIN <= center_us <= J4_CENTER_MAX:
            return Result(False, f"Orta darbe {J4_CENTER_MIN}..{J4_CENTER_MAX} µs olmalı")
        if min_deg < lo or max_deg > hi:
            return Result(False, f"J{joint} sınırı {lo:.0f}..{hi:.0f}° içinde olmalı")
        if max_deg - min_deg < J4_SPAN_MIN_DEG:
            return Result(False, f"J{joint} aralığı en az {J4_SPAN_MIN_DEG:.0f}° olmalı")
        cal = (center_us, float(min_deg), float(max_deg))
        if cal != self.wrist_cal[joint]:
            self.wrist_cal[joint] = cal
            self._wrist_cal_pending[joint] = True
        return Result(True)

    def jog_release(self):
        self._stop_motion()

    def move_j(self, targets: Sequence[float]) -> Result:
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        return self._move_j_internal(targets)

    def _move_j_internal(self, targets: Sequence[float]) -> Result:
        s = self.store.snapshot()
        smooth = self.smooth_movej and not self._old_fw
        if not smooth and self.speed_capped and \
                speedcap.movej_peak(self.model, s.angles, targets, s.speed_pct) > self.manual_limit:
            r = self.validator.check_move(s, list(targets))
            if not r.ok:
                return r
            if self._old_fw:
                pct = speedcap.capped_pct(s.speed_pct, speedcap.movej_peak(self.model, s.angles, targets,
                                                                           s.speed_pct), self.manual_limit)
                return Result(False, f"Manuel hız sınırı: bu MoveJ için hız çarpanını %{max(SPEED_MIN_PCT, pct)}'e "
                                     "düşürün (eski firmware yörünge desteklemiyor)")
            smooth = True                       # uç hızı sınırı aşılıyor: kısılmış S-curve yörünge
        if smooth:
            return self._start_linear(self._slow_joint_plan(
                s, lambda snap: self.validator.check_move_j_smooth(snap, list(targets)), "MoveJ"))
        r = self.validator.check_move(s, list(targets))
        if r.ok:
            self._queue(pr.move_j(targets))
        return r

    def _move_chain(self, kind: str, targets, blends):
        """Program adımı zinciri: köşelerde durmadan tek yörünge. (Result, tahmini süre) döner."""
        s = self.store.snapshot()
        if kind == "L":
            plan = self.validator.check_chain(s, kind, targets, blends)
        else:
            plan = self._slow_joint_plan(s, lambda snap: self.validator.check_chain(snap, kind, targets, blends),
                                         "program MoveJ")
        if plan.ok and plan.points is not None and len(plan.points) > 1 and kind == "L" \
                and max(abs(a - b) for a, b in zip(plan.points[-1], targets[-1])) > 1.0:
            return Result(False, "Düz çizgi hedefe farklı bir dirsek duruşuyla varıyor; bu adımı MoveJ yapın"), 0.0
        return self._start_linear(plan), plan.duration

    def move_l(self, xyz: Sequence[float]) -> Result:
        """TCP'yi düz çizgide xyz'ye (mm) götür."""
        if self.runner.active:
            return Result(False, "Program çalışıyor")
        if (lock := self._manual_only()) is not None:
            return lock
        return self._start_linear(self.validator.check_move_l(self.store.snapshot(), xyz))

    def _move_l_to_pose(self, angles: Sequence[float]):
        """Program adımı: 'angles' pozunun ucuna düz çizgi. (Result, tahmini süre) döner."""
        plan = self.validator.check_move_l(self.store.snapshot(), self.model.tcp(angles))
        if plan.ok and max(abs(a - b) for a, b in zip(plan.points[-1], angles)) > 1.0:
            return Result(False, "Düz çizgi hedefe farklı bir dirsek duruşuyla varıyor; bu adımı MoveJ yapın"), 0.0
        return self._start_linear(plan), plan.duration

    def _start_linear(self, plan) -> Result:
        if not plan.ok:
            return Result(False, plan.reason)
        if self._old_fw:
            return Result(False, OLD_FW)
        if len(plan.points) < 2:
            return Result(True)                            # zaten orada
        self.store.update(loading=True)
        self._traj = dict(points=plan.points, dt=plan.dt_ms, i=0, state="begin", t=time.monotonic())
        name = "MoveL" if plan.kind == "L" else "Yörünge"
        self.log.add(f"→ {name}: {plan.length:.0f} {plan.unit}, {plan.duration:.1f} sn, "
                     f"{len(plan.points)} nokta")
        self._tx.put(pr.P3, pr.traj_begin(len(plan.points), plan.dt_ms))
        return Result(True)

    def _traj_fail(self, why: str):
        self._cancel_traj()
        self.events.add("error", f"Yörünge başlatılamadı: {why}")
        self.runner.on_device_error(why)

    def _traj_cycle(self, t: ITransport, now: float):
        """Noktaları hat hızına uygun aralıkla yükle: araya giren ESTOP/HB port tamponunda beklemesin."""
        tr = self._traj
        if tr is None:
            return
        if tr["state"] == "send" and now >= tr["t"]:
            for _ in range(3):
                if tr["i"] < len(tr["points"]):
                    t.write(pr.traj_point(tr["i"], tr["points"][tr["i"]]))
                    tr["i"] += 1
            tr["t"] = now + 0.009
            if tr["i"] >= len(tr["points"]):
                t.write(pr.traj_run())
                tr["state"], tr["t"] = "run", now
        elif tr["state"] in ("begin", "run") and now - tr["t"] > 1.5:
            self._tx.put(pr.P0, pr.stop())
            self._traj_fail("cihaz yanıt vermedi")

    def set_enable(self, on: bool) -> Result:
        r = self.validator.check_enable(self.store.snapshot(), on)
        if r.ok:
            if not on:
                self.runner.abort("motorlar kapatıldı")
                self._tx.drop_motion()
                self._cancel_traj()
            self._queue(pr.enable(on), pr.P0 if not on else None)
        return r

    def zero(self, pose: Optional[Sequence[float]] = None) -> Result:
        """Referans al: kol şu an 'pose' açılarında (verilmezse dik sıfır pozunda)."""
        if (lock := self._manual_only()) is not None:
            return lock
        if self.runner.active:
            return Result(False, "Program çalışıyor: referans alınamaz")
        r = self.validator.check_zero(self.store.snapshot(), pose)
        if r.ok:
            self._zero_pose = tuple(pose) if pose is not None else (0.0,) * N_JOINTS
            self._queue(pr.zero(pose))
        return r

    def upright_pose(self) -> tuple:
        """Dik duruşun motor açıları: modelde her eklem 0 (deg_model = sign*(deg_motor - offset))."""
        return tuple(float(m.offset_deg) for m in self.model.maps)

    def zero_upright(self) -> Result:
        """Kolu düz yap: kol elle dimdik getirildi, referansı buradan al.

        Enkoder yok: kolun nerede olduğunu kullanıcı söyler. Motorlar kapalıysa önce açılır (step
        motorlar enerjilenince yerinde tutar, hareket etmez), sonra ZERO ile dik poza eşitlenir.
        """
        if (lock := self._manual_only()) is not None:
            return lock
        if self.runner.active:
            return Result(False, "Program çalışıyor: referans alınamaz")
        s = self.store.snapshot()
        r = self.validator._link(s)
        if not r.ok:
            return r
        if s.moving:
            return Result(False, "Hareket sürüyor")
        pose = self.upright_pose()
        r = self.validator.check_zero(replace(s, enabled=True), pose)
        if not r.ok:
            return r
        if not s.enabled:
            self._queue(pr.enable(True))            # aynı öncelik: ZERO'dan önce gider
        self._zero_pose = pose
        self._queue(pr.zero(pose))
        return OK

    def clear_fault(self) -> Result:
        if not self.store.snapshot().connected:
            return Result(False, "Bağlı değil")
        self._queue(pr.clear())
        return Result(True)

    def set_speed(self, pct: int):
        pct = max(SPEED_MIN_PCT, min(SPEED_MAX_PCT, int(pct)))
        self.store.update(speed_pct=pct)
        if self.store.snapshot().connected:
            self._tx.put(pr.P2, pr.speed(pct))

    def console(self, text: str) -> Result:
        """Seri konsol: hareket ve güvenlik komutları aynı Safety Gate'ten geçer."""
        text = " ".join(text.split())
        if not text:
            return Result(False, "")
        head, args = pr.head_of(text), text.split()[1:]
        # Otomatik'te zaten yalnız tanınan, hareket dışı komutlar geçer (her biri AUTO_LOCKED denetiminde)
        if self.op_mode == MANUAL and head not in roles.SAFE_CONSOLE and not self.engineer:
            return Result(False, roles.needs_engineer("seri konsoldan komut (Operatör yalnız ESTOP, STOP, STAT, CLEAR)"))
        try:
            if head == "ESTOP":
                self.estop(); return Result(True)
            if head == "STOP":
                self.stop(); return Result(True)
            if head == "JOG":
                return Result(False, "Jog için panel butonlarını kullanın (dead-man gereği)")
            if head == "MOVEJ":
                return self.move_j([float(a) for a in args])
            if head in ("JOGV", "TRAJ", "TP", "TRUN"):
                return Result(False, "Bu komut yalnızca arayüz tarafından gönderilir")
            if head == "MOVEL":
                return self.move_l([float(a) for a in args])
            if head == "EN" and len(args) == 1:
                return self.set_enable(float(args[0]) != 0)
            if head == "ZERO":
                return self.zero([float(a) for a in args] if args else None)
            if head == "CLEAR":
                return self.clear_fault()
            if head == "SPEED" and len(args) == 1:
                self.set_speed(int(float(args[0]))); return Result(True)
            if head in ("TLM", "BYE"):
                return Result(False, f"{head} bağlantı yönetimi için ayrılmıştır")
            if head == "GRIP" and len(args) in (1, 2):
                return self.gripper(float(args[0]), float(args[1]) if len(args) == 2 else None)
            if head == "GRIPHOLD" and not args:
                return self.gripper_hold()
            if head == "GRIPOFF" and not args:
                return self.gripper_release()
            if head == "GRIPCAL":
                return Result(False, "Gripper darbe ayarı Ayarlar > Gripper kartından yapılır")
            if head == "J4" and len(args) in (1, 2):
                return self.j4_move(float(args[0]), float(args[1]) if len(args) == 2 else None)
            if head == "J4OFF" and not args:
                return self.j4_release()
            if head == "J4CAL":
                return Result(False, "J4 ayarı Ayarlar > J4 kartından yapılır")
            if head in ("J5", "J6") and len(args) in (1, 2):
                return self.wrist_move(int(head[1]), float(args[0]), float(args[1]) if len(args) == 2 else None)
            if head in ("J5OFF", "J6OFF") and not args:
                return self.wrist_release(int(head[1]))
            if head in ("J5CAL", "J6CAL"):
                return Result(False, "J5/J6 sınırları şimdilik firmware varsayılanı (±90°, orta 1500 µs); arayüzden ayarlanmaz")
        except ValueError:
            return Result(False, "Argümanlar sayı olmalı")
        if self.op_mode == AUTO:
            # Bilinmeyen/yeni bir firmware komutu Otomatik mod kilidini atlamasın
            return Result(False, "Otomatik modda seri konsoldan yalnız tanınan komutlar gider")
        if not self.store.snapshot().connected:
            return Result(False, "Bağlı değil")
        self._queue(text.upper())
        return Result(True)

    # ---- worker ---------------------------------------------------------
    def _run(self):
        while not self._quit.is_set():
            try:
                with self._io_lock:
                    t = self._transport
                    if t is not None:
                        self._cycle(t)
            except TransportError as e:
                self._on_link_lost(str(e))
            except Exception as e:                   # beklenmeyen: logla, güvenli tarafa geç
                log.exception("I/O worker hatası")
                now = time.monotonic()
                if now - self._fault_t > 1.0:
                    self._fault_t = now
                    self.events.add("error", f"İç hata: {e!r}")
                    self.store.add_alarm("HMI_FAULT", alarm_text("HMI_FAULT"))
                    self.runner.abort("iç hata")
                    self._tx.flush()
                    for _ in range(3):
                        self._tx.put(pr.P0, pr.estop())
            time.sleep(0.002 if self._transport is not None else 0.02)

    def _cycle(self, t: ITransport):
        for line in t.read_lines():
            self._on_line(line)
        now = time.monotonic()
        s = self.store.snapshot()
        stale = now - self._last_tlm_rx > TLM_STALE_S
        if stale != s.tlm_stale:
            self.store.update(tlm_stale=stale)
            if stale and s.has_tlm:
                self.events.add("warn", "Telemetri kesildi: hareket komutları durduruldu")
                self.runner.abort("telemetri yok")
        if now - self._last_tlm_rx > 1.0 and now >= self._next_tlm_req:
            self._tx.put(pr.P3, pr.tlm(TLM_PERIOD_MS))         # telemetri yok: yeniden iste
            self._next_tlm_req = now + 1.0
        if s.has_io and self._boot_seen and now >= self._next_io:
            self._tx.put(pr.P3, pr.io_request())                # dijital girişler (I/O sayfası)
            self._next_io = now + IO_POLL_S
        if now >= self._next_hb and self._boot_seen:
            self._tx.put(pr.P1, pr.heartbeat())
            self._next_hb = now + HB_PERIOD_S
        self.runner.tick()
        while (item := self._tx.get()) is not None:
            t.write(item)
        self._traj_cycle(t, now)
        if now - self._tlm_t0 >= 1.0:
            self.store.update(tlm_hz=self._tlm_count / (now - self._tlm_t0))
            self._tlm_count, self._tlm_t0 = 0, now

    def _on_link_lost(self, why: str):
        self.log.add(f"! Bağlantı koptu: {why}")
        with self._lock:
            t, self._transport = self._transport, None
        if t:
            try:
                t.close()
            except Exception:
                pass
        self._tx.flush()
        self._cancel_traj()
        self.runner.abort("bağlantı koptu")
        self.store.add_alarm("LINK_LOST", alarm_text("LINK_LOST", why))
        self.store.update(connected=False, fsm="DISCONNECTED", tlm_hz=0.0, enabled=False, tlm_stale=True)
        self.events.add("error", f"Bağlantı koptu: {why}")

    def _mark_boot_seen(self):
        if not self._boot_seen:
            self._boot_seen = True
            self._next_hb = time.monotonic() + 1.5   # seri hat dengelensin, ilk HB acele etmesin

    def _on_line(self, line: str):
        msg = pr.parse_line(line)
        if msg is None:
            return
        if msg.kind == "TLM":
            self._mark_boot_seen()
            self._on_tlm(msg.tlm)
            return
        if msg.kind == "IO":                          # 5 Hz sorgu yanıtı: konsolu doldurmasın
            io = pr.parse_io(msg.text)
            if io is not None:
                self.store.update(di=io[0], di_count=io[1], estop_pin=io[2])
            return
        self.log.add(f"← {line.strip()}")
        if msg.kind in ("BOOT", "LAST"):
            self._mark_boot_seen()
        if msg.kind == "ALARM" and not self._boot_seen:
            self.log.add(f"  (eski alarm yoksayıldı: henüz BOOT/TLM gelmedi)")
            return
        if msg.kind == "ALARM":
            code, _, detail = msg.text.partition(" ")
            text = alarm_text(code, detail)
            if self.store.add_alarm(code, text):
                self.events.add("error", f"{text}. {faults.remedy(code)}".strip())
            self.runner.abort("alarm")
        elif msg.kind == "WARN":
            code, _, why = msg.text.partition(" ")
            if faults.lookup(code):
                self.events.add("warn", f"{alarm_text(code, why)}. {faults.remedy(code)}".strip())
            else:
                self.events.add("warn", f"Cihaz uyarısı: {msg.text}")
        elif msg.kind == "ERR" and msg.text.startswith("UNKNOWN") and (
                self._traj or (self._xyz and time.monotonic() - self._xyz[3] < 1.0)):
            if not self._old_fw:
                self._old_fw = True
                self.events.add("error", OLD_FW)
            if self._traj:
                self._cancel_traj()
                self.runner.on_device_error("eski firmware")
        elif msg.kind == "ERR" and self._traj:
            self._traj_fail(pr.explain_err(msg.text))
        elif msg.kind == "ERR" and msg.text.startswith("GRIP_ACTIVE"):
            self._grip_cal_pending = True          # tutarken gönderildi: serbest kalınca yeniden
        elif msg.kind == "ERR" and msg.text.startswith("J4_ACTIVE"):
            self._j4_cal_pending = True
        elif msg.kind == "ERR" and msg.text[:9] in ("J5_ACTIVE", "J6_ACTIVE"):
            self._wrist_cal_pending[int(msg.text[1])] = True
        elif msg.kind == "ERR":
            self.events.add("warn", f"Cihaz reddetti: {pr.explain_err(msg.text)}")
            self.runner.on_device_error(msg.text)
        elif msg.kind == "BOOT":
            self.store.update(enabled=False, homed=False, fw=msg.text.strip(),      # cihaz yeni açıldı: sürücüler kapalı, referans yok
                              has_io=pr.fw_version(msg.text) >= (0, 18), di=None, estop_pin=None)
            if self.store.snapshot().has_tlm:
                self.store.add_alarm("DEVICE_RESET", alarm_text("DEVICE_RESET"))
                self.events.add("error", f'{alarm_text("DEVICE_RESET")}. {faults.remedy("DEVICE_RESET")}')
                self.runner.abort("cihaz yeniden başladı")
            if time.monotonic() - self._connect_t > 1.0:      # bağlanırken zaten gönderildi
                self._tx.put(pr.P3, pr.tlm(TLM_PERIOD_MS))
                self._tx.put(pr.P2, pr.speed(self.store.snapshot().speed_pct))
        elif msg.kind == "LAST":
            self._on_last(msg.text)
        elif msg.kind == "OK" and msg.text.startswith("TRAJ"):
            if self._traj and self._traj["state"] == "begin":
                self._traj.update(state="send", t=0.0)
        elif msg.kind == "OK" and msg.text.startswith("TRUN"):
            self._traj = None                      # loading, hareket telemetride görününce kalkar
            self._run_t = time.monotonic()
        elif msg.kind == "OK" and msg.text.startswith("ZERO"):
            self._zero_verify = True
        elif msg.kind == "OK" and msg.text.startswith("CLEAR"):
            self._clear_pending = True       # alarmlar, sonraki telemetri kilitsiz olunca silinir

    def _on_last(self, text: str):
        """fw0.7 açılış satırı: cihazın NVS'te sakladığı son poz ve düzgün kapanıp kapanmadığı.

        Referans kendiliğinden geri gelmez (enkoder yok): kullanıcı kolun kaymadığını görürse
        'Güç kesintisi öncesi poza referans al' ile tek tıkla alır.
        """
        p = text.split()
        try:
            clean = p[0] == "1"
            pose = (float(p[1]), float(p[2]), float(p[3]))
            homed = p[4].endswith("1") if len(p) > 4 else False
        except (IndexError, ValueError):
            return
        if not homed:
            self.store.update(last_pose=None, last_clean=True)
            return
        self.store.update(last_pose=pose, last_clean=clean)
        poz = ", ".join(f"{a:+.1f}°" for a in pose)
        if clean:
            self.events.add("info", f"Cihazdaki son poz: {poz}. Kol hareket etmediyse bu pozu referans alabilirsiniz.")
        else:
            # Kilitli alarm değil: cihaz arızalı değil, yalnızca saklı poz güvenilmez (home gerekir).
            self.events.add("warn", f'{alarm_text("POWER_LOSS")} (son poz {poz}). {faults.remedy("POWER_LOSS")}')

    def zero_last(self) -> Result:
        """Cihazın sakladığı son poza referans al (güç kesintisi sonrası)."""
        pose = self.store.snapshot().last_pose
        if pose is None:
            return Result(False, "Cihazda saklı poz yok")
        return self.zero(pose)

    def _verify_zero(self, t: pr.Telemetry):
        self._zero_verify = False
        if self._zero_pose and any(abs(a - b) > 0.5 for a, b in zip(t.angles, self._zero_pose)):
            self.events.add("error", "Cihaz home pozunu uygulamadı (eski firmware). Ekrandaki poz yanlış: "
                                     "fw0.6 yükleyip referansı yeniden alın")

    def _on_tlm(self, t: pr.Telemetry):
        now = time.monotonic()
        self._tlm_count += 1
        self._last_tlm_rx = now
        self.ring.append(now, t.angles)
        self.recorder.push(t.t_ms, t.state, t.angles, t.enabled, t.homed, t.speed)
        s = self.store.update(fsm=t.state, angles=t.angles, enabled=t.enabled, homed=t.homed,
                              device_speed=t.speed, tlm_stale=False, has_tlm=True,
                              has_gripper=t.grip_state is not None, gripper=t.gripper,
                              grip_state=t.grip_state or "", has_j4=t.j4_state is not None, j4=t.j4,
                              j4_state=t.j4_state or "", has_j56=t.j5_state is not None, j5=t.j5,
                              j5_state=t.j5_state or "", j6=t.j6, j6_state=t.j6_state or "")
        self.model.set_wrist(*(0.0 if a is None else a for a in (t.j4, t.j5, t.j6)))   # bilinmiyorsa 0 (3B ile aynı)
        if t.grip_state in ("R", "H", "M") and self._grip_cal_pending:   # fw0.15: tutarken de hemen geçer
            self._grip_cal_pending = False
            self._queue(pr.grip_cal(*self.grip_cal))
        if t.j4_state == "R" and self._j4_cal_pending:          # J4 ayarı da yalnız serbestken
            self._j4_cal_pending = False
            self._queue(pr.j4_cal(*self.j4_cal))
        for j, st in ((5, t.j5_state), (6, t.j6_state)):
            if st == "R" and self._wrist_cal_pending[j]:
                self._wrist_cal_pending[j] = False
                self._queue(pr.wrist_cal(j, *self.wrist_cal[j]))
        if s.loading and self._traj is None and (t.state != "READY" or now - self._run_t > 0.3):
            self.store.update(loading=False)
        if self._zero_verify:
            self._verify_zero(t)
        if t.speed is not None and t.speed != s.speed_pct and now >= self._next_speed_fix:
            self._tx.put(pr.P2, pr.speed(s.speed_pct))        # cihaz hızı istenenden farklı: düzelt
            self._next_speed_fix = now + 0.5
        if self._clear_pending and t.state not in ("ESTOP", "FAULT_COMM"):
            self._clear_pending = False
            self.store.clear_alarms()
            self.events.add("ok", "Alarmlar temizlendi")
