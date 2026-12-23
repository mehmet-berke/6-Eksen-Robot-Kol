"""Teach & Playback: tiplenmiş görev şeması, atomik kayıt/yükleme ve ProgramRunner.

Ayrıca EditHistory: program düzenlemelerinin geri al / yinele yığını (Command Pattern, WP 5.3).

Dosya şeması (JSON):
  {"schema_version": 1, "name": "...", "steps": [
      {"type": "MOVE_J", "name": "P1", "angles": [j1, j2, j3], "blend": 0},
      {"type": "MOVE_L", "name": "P2", "angles": [j1, j2, j3]},
      {"type": "WAIT", "name": "Bekle", "seconds": 1.5},
      {"type": "GRIPPER", "name": "Kapat", "grip": 0},
      {"type": "J4", "name": "Bilek", "j4": 45}]}

blend: bu noktada durmadan köşeyi yuvarlatarak sonraki noktaya geçme payı (MOVE_L'de mm, MOVE_J'de derece).
0 = köşede tam dur. schema_version 1 dosyalarında alan yoktur, 0 sayılır.
grip: GRIPPER adımında açıklık yüzdesi (0 kapalı, 100 açık). GRIPPER adımı içeren dosya schema_version 3
yazılır: eski arayüz onu "desteklenmiyor" diye reddeder, adımı sessizce atlamaz. Gripper'sız dosyalar 2 kalır.
j4: J4 adımında bilek açısı (derece, 0 = servo ortası). J4 adımı içeren dosya schema_version 4 yazılır (aynı sebeple).
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Callable, List, Optional

from .config import (ACC_RISE_S, GRIPPER_SETTLE_S, GRIPPER_STEP_S, GRIPPER_TOL_PCT, J4_MAX_DEG, J4_MAX_VEL_DEG_S, J4_MIN_DEG,
                     J4_SETTLE_S, J4_TOL_DEG, JOINTS, N_JOINTS)
from .kinematics import atomic_write_text

SCHEMA_VERSION = 4                         # en yeni; J4 adımı yoksa 3, gripper da yoksa 2 yazılır (eski arayüzle uyumlu)
SCHEMA_GRIPPER = 3
SCHEMA_NO_GRIPPER = 2
ACCEPTED_SCHEMAS = (1, 2, 3, 4)
BLEND_MAX = 200.0
MOVE_TYPES = ("MOVE_J", "MOVE_L")          # ikisi de hedef pozu eklem açısı olarak saklar; MOVE_L uca düz çizgi
STEP_TYPES = MOVE_TYPES + ("WAIT", "GRIPPER", "J4")
ARRIVE_TOL_DEG = 0.15


@dataclass
class Step:
    type: str
    name: str = ""
    angles: Optional[List[float]] = None
    seconds: float = 0.0
    blend: float = 0.0          # köşe yuvarlatma payı: MOVE_L mm, MOVE_J derece (0 = tam dur)
    grip: float = 0.0           # GRIPPER: açıklık %, 0 kapalı, 100 açık
    j4: float = 0.0             # J4: bilek açısı (°)

    def validate(self) -> None:
        if self.type not in STEP_TYPES:
            raise ValueError(f"Bilinmeyen adım tipi: {self.type}")
        if self.type in MOVE_TYPES:
            if not self.angles or len(self.angles) != N_JOINTS or not all(math.isfinite(a) for a in self.angles):
                raise ValueError(f"'{self.name}': {self.type} {N_JOINTS} sonlu açı içermeli")
            for j, a in zip(JOINTS, self.angles):
                if not j.min_deg <= a <= j.max_deg:
                    raise ValueError(f"'{self.name}': {j.key} = {a:.1f}° limit dışı")
            if not (math.isfinite(self.blend) and 0 <= self.blend <= BLEND_MAX):
                raise ValueError(f"'{self.name}': blend 0..{BLEND_MAX:.0f} olmalı")
        elif self.type == "GRIPPER":
            if not (math.isfinite(self.grip) and 0 <= self.grip <= 100):
                raise ValueError(f"'{self.name}': gripper açıklığı 0..100 olmalı")
        elif self.type == "J4":
            if not (math.isfinite(self.j4) and J4_MIN_DEG <= self.j4 <= J4_MAX_DEG):
                raise ValueError(f"'{self.name}': J4 açısı {J4_MIN_DEG:.0f}..{J4_MAX_DEG:.0f}° olmalı")
        else:
            if not (math.isfinite(self.seconds) and 0 <= self.seconds <= 3600):
                raise ValueError(f"'{self.name}': WAIT 0..3600 sn olmalı")

    def to_dict(self) -> dict:
        d = {"type": self.type, "name": self.name}
        if self.type in MOVE_TYPES:
            d["angles"] = [round(a, 3) for a in self.angles]
            if self.blend > 0:
                d["blend"] = round(self.blend, 2)
        elif self.type == "GRIPPER":
            d["grip"] = round(self.grip, 1)
        elif self.type == "J4":
            d["j4"] = round(self.j4, 1)
        else:
            d["seconds"] = round(self.seconds, 3)
        return d

    def describe(self) -> str:
        if self.type in MOVE_TYPES:
            txt = "  ".join(f"{j.key} {a:+.1f}°" for j, a in zip(JOINTS, self.angles))
            if self.blend > 0:
                txt += f"   ⤳ {self.blend:.0f} {'mm' if self.type == 'MOVE_L' else '°'}"
            return txt
        if self.type == "GRIPPER":
            return grip_text(self.grip)
        if self.type == "J4":
            return f"Bilek J4 {self.j4:+.1f}°"
        return f"{self.seconds:.1f} sn bekle"


def j4_step_time(prev_deg: Optional[float], target_deg: float, speed_pct: float) -> float:
    """J4 adımının tahmini süresi (sn). prev None: J4 serbest, servo hedefe kendi hızıyla atlar (en kötü 180°)."""
    v = J4_MAX_VEL_DEG_S * max(0.1, speed_pct / 100.0)
    d = (J4_MAX_DEG - J4_MIN_DEG) if prev_deg is None else abs(target_deg - prev_deg)
    return d / v + J4_SETTLE_S


def grip_text(pct: float) -> str:
    if pct <= 0:
        return "Gripper kapat"
    if pct >= 100:
        return "Gripper aç"
    return f"Gripper %{pct:.0f} açık"


@dataclass
class Program:
    name: str = "Yeni program"
    steps: List[Step] = field(default_factory=list)

    def to_json(self) -> str:
        types = {s.type for s in self.steps}
        ver = SCHEMA_VERSION if "J4" in types else SCHEMA_GRIPPER if "GRIPPER" in types else SCHEMA_NO_GRIPPER
        return json.dumps({"schema_version": ver, "name": self.name,
                           "steps": [s.to_dict() for s in self.steps]}, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "Program":
        d = json.loads(text)
        if not isinstance(d, dict) or d.get("schema_version") not in ACCEPTED_SCHEMAS:
            raise ValueError("Desteklenmeyen program dosyası (schema_version)")
        steps = []
        for raw in d.get("steps", []):
            st = Step(type=str(raw.get("type")), name=str(raw.get("name", "")),
                      angles=[float(a) for a in raw["angles"]] if "angles" in raw else None,
                      seconds=float(raw.get("seconds", 0.0)), blend=float(raw.get("blend", 0.0)),
                      grip=float(raw.get("grip", 0.0)), j4=float(raw.get("j4", 0.0)))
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


class EditCommand:
    """Bir düzenleme işlemi: adını ve işlemden önceki/sonraki program durumunu taşır.

    Program (en çok birkaç yüz adım) küçük olduğu için her komut tam durumu saklar.
    Böylece geri alma, her işlem için ayrı bir ters işlem yazmaya gerek kalmadan kesinleşir:
    bir düzenleme eklenmeyi unutursa yığın bozulmaz, en kötü o işlem geri alınamaz.
    """

    __slots__ = ("label", "before", "after", "coalesce_key")

    def __init__(self, label: str, before: Program, after: Program, coalesce_key: Optional[str] = None):
        self.label = label
        self.before = before
        self.after = after
        self.coalesce_key = coalesce_key          # aynı anahtarlı ardışık işlemler tek adımda birleşir


class EditHistory:
    """Geri al / yinele yığını.

    Kullanım: `h.begin()` düzenlemeden önce, `h.commit("etiket")` sonra.
    `undo()` / `redo()` uygulanacak program durumunu döner (None: yapılacak bir şey yok).
    `clean` işareti, kaydedilmiş duruma göre 'değişiklik var mı' sorusunu yanıtlar.
    """

    LIMIT = 100

    def __init__(self, limit: int = LIMIT):
        self._limit = max(1, limit)
        self.reset()

    def reset(self):
        """Yeni veya açılmış program: yığın boşalır, mevcut durum kaydedilmiş sayılır."""
        self._done: List[EditCommand] = []
        self._undone: List[EditCommand] = []
        self._pending: Optional[Program] = None
        self._clean_depth = 0

    # ---- düzenleme kaydı ----
    def begin(self, program: Program):
        self._pending = _clone(program)

    def abort(self):
        self._pending = None

    def commit(self, program: Program, label: str, coalesce_key: Optional[str] = None) -> bool:
        """Düzenlemeyi yığına yazar. Durum gerçekten değiştiyse True döner."""
        before, self._pending = self._pending, None
        if before is None:
            return False
        after = _clone(program)
        if after.to_json() == before.to_json():
            return False
        top = self._done[-1] if self._done else None
        if (top is not None and coalesce_key is not None and top.coalesce_key == coalesce_key
                and not self._undone and len(self._done) != self._clean_depth):
            top.after, top.label = after, label          # ardışık yazım/sürükleme tek adım
            return True
        self._undone.clear()
        self._done.append(EditCommand(label, before, after, coalesce_key))
        if len(self._done) > self._limit:
            drop = len(self._done) - self._limit
            del self._done[:drop]
            self._clean_depth = max(-1, self._clean_depth - drop)   # -1: kaydedilmiş durum yığından düştü
        return True

    # ---- geri al / yinele ----
    @property
    def can_undo(self) -> bool:
        return bool(self._done)

    @property
    def can_redo(self) -> bool:
        return bool(self._undone)

    @property
    def undo_label(self) -> str:
        return self._done[-1].label if self._done else ""

    @property
    def redo_label(self) -> str:
        return self._undone[-1].label if self._undone else ""

    def undo(self) -> Optional[Program]:
        if not self._done:
            return None
        cmd = self._done.pop()
        self._undone.append(cmd)
        return _clone(cmd.before)

    def redo(self) -> Optional[Program]:
        if not self._undone:
            return None
        cmd = self._undone.pop()
        self._done.append(cmd)
        return _clone(cmd.after)

    # ---- kaydedilmiş durum ----
    def mark_clean(self):
        self._clean_depth = len(self._done)

    @property
    def clean(self) -> bool:
        return len(self._done) == self._clean_depth


def _clone(p: Program) -> Program:
    """Derin kopya: açı listeleri de kopyalanır, yoksa yığındaki durum sonradan değişebilir.

    Tüm alanlar kopyalanır (eskiden blend düşüyordu: geri alınca köşe yuvarlatması kayboluyordu).
    """
    return Program(p.name, [replace(s, angles=list(s.angles) if s.angles else None) for s in p.steps])


def estimate_move_time(start, end, speed_pct: int) -> float:
    p = max(0.1, speed_pct / 100.0)
    t = 0.0
    for j, a, b in zip(JOINTS, start, end):
        v, acc = j.max_vel * p, j.max_acc * p
        t = max(t, abs(b - a) / v + v / acc + ACC_RISE_S)     # S eğrisi: kalkış ve duruşta +T/2
    return t


def fingerprint(program: "Program") -> str:
    """Programın içerik özeti: devam noktası yalnız aynı programa uygulanır."""
    return hashlib.sha256(program.to_json().encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class ResumePoint:
    """Yarıda kalan program: hangi adımda, neden. Kaldığı yerden devam bu adımı baştan çalıştırır."""
    fingerprint: str
    name: str
    index: int                 # 0 tabanlı: yarıda kalan (yeniden çalışacak) adım
    total: int
    mode: str
    why: str
    ts: float

    def matches(self, program: "Program") -> bool:
        return len(program.steps) == self.total and fingerprint(program) == self.fingerprint


class ProgramRunner:
    """Görev yürütücü. tick() I/O worker thread'inden çağrılır; komutlar UI thread'inden gelir.

    Durumlar: IDLE, RUNNING, PAUSED. Modlar: 'once', 'loop', 'step' (her adımdan sonra duraklar).
    """

    def __init__(self, move_j: Callable, stop_motion: Callable, snapshot: Callable,
                 notify: Callable[[str, str], None], clock: Callable[[], float] = time.monotonic,
                 move_l: Optional[Callable] = None, move_chain: Optional[Callable] = None,
                 gripper: Optional[Callable] = None, j4: Optional[Callable] = None):
        self._move_j, self._stop_motion, self._snapshot = move_j, stop_motion, snapshot
        self._notify, self._clock = notify, clock
        self._move_l = move_l
        self._move_chain = move_chain          # (kind, targets, blends) -> (Result, süre): blendli zincir
        self._gripper = gripper                # (açıklık %) -> Result
        self._j4 = j4                          # (açı °) -> Result
        self._settle = 0.0                     # gripper adımı: hedefe varıldıktan sonra beklenecek an
        self._chain_end = 0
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
        self.resume_point: Optional[ResumePoint] = None   # yarıda kalan program (kaldığı yerden devam)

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
            if any(s.type == "GRIPPER" for s in program.steps):
                if self._gripper is None:
                    return "Gripper adımı bu bağlantıda desteklenmiyor"
                if not self._snapshot().has_gripper:
                    return "Programda gripper adımı var ama cihazda gripper yok (Gripper profilini yükleyin)"
            if any(s.type == "J4" for s in program.steps):
                if self._j4 is None:
                    return "J4 adımı bu bağlantıda desteklenmiyor"
                if not self._snapshot().has_j4:
                    return "Programda J4 adımı var ama cihazda J4 yok (Bilek ve gripper profilini yükleyin)"
            self.program = _clone(program)                                              # kopya
            self.resume_point = None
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

    def _keep_resume(self, why: str):
        """Yarıda kalan adımı sakla: alarm, STOP, E-STOP, bağlantı kopması sonrası oradan devam edilebilir."""
        if self.program is not None and self.program.steps:
            self.resume_point = ResumePoint(fingerprint(self.program), self.program.name, self.index,
                                            len(self.program.steps), self.mode, why, time.time())

    def abort(self, why: str = ""):
        with self._lock:
            if self.state != "IDLE":
                self._keep_resume(why or "durduruldu")
                self.state = "IDLE"
                self._started = False
                self._notify("warn", f"Program durduruldu{': ' + why if why else ''}")

    def on_device_error(self, text: str):
        with self._lock:
            if self.state == "RUNNING" and self._started:
                self._fail(f"cihaz reddetti ({text})")

    def _fail(self, why: str):
        self._keep_resume(why)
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
                self._chain_end = self.index
                if step.type == "WAIT":
                    self._deadline = now + step.seconds
                elif step.type == "GRIPPER":
                    r = self._gripper(step.grip) if self._gripper else None
                    if r is None or not r.ok:
                        return self._fail(r.reason if r is not None else "gripper desteklenmiyor")
                    self._settle = 0.0
                    self._deadline = now + 2 * GRIPPER_STEP_S + 2.0
                elif step.type == "J4":
                    r = self._j4(step.j4) if self._j4 else None
                    if r is None or not r.ok:
                        return self._fail(r.reason if r is not None else "J4 desteklenmiyor")
                    self._settle = 0.0
                    self._deadline = now + 2 * j4_step_time(s.j4, step.j4, s.speed_pct) + 2.0
                else:
                    end = self._chain_last(self.index)
                    self._chain_end = end
                    if end > self.index:                          # köşelerde durmayan blendli zincir
                        steps = self.program.steps[self.index:end + 1]
                        kind = "L" if step.type == "MOVE_L" else "J"
                        blends = [st.blend for st in steps[:-1]] + [0.0]
                        self._target = list(steps[-1].angles)
                        r, est = self._move_chain(kind, [st.angles for st in steps], blends)
                        est *= 1.6
                    else:
                        self._target = list(step.angles)
                        if step.type == "MOVE_L":
                            r, est = self._move_l(self._target)
                            est *= 1.6                            # nokta yükleme süresi dahil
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
            if step.type == "GRIPPER":
                there = (s.grip_state == "H" and s.gripper is not None and now - self._t_start > 0.1
                         and abs(s.gripper - step.grip) <= GRIPPER_TOL_PCT)
                if there and not self._settle:
                    self._settle = now + GRIPPER_SETTLE_S         # servo mekaniği komuta yetişsin
                if self._settle and now >= self._settle:
                    self._advance()
                elif now > self._deadline:
                    self._fail("zaman aşımı (gripper hedefe varmadı)")
                return
            if step.type == "J4":
                there = (s.j4_state == "H" and s.j4 is not None and now - self._t_start > 0.1
                         and abs(s.j4 - step.j4) <= J4_TOL_DEG)
                if there and not self._settle:
                    self._settle = now + J4_SETTLE_S              # servo mekaniği komuta yetişsin
                if self._settle and now >= self._settle:
                    self._advance()
                elif now > self._deadline:
                    self._fail("zaman aşımı (J4 hedefe varmadı)")
                return
            arrived = (s.fsm == "READY" and not s.loading and now - self._t_start > 0.1 and
                       all(abs(a - b) <= ARRIVE_TOL_DEG for a, b in zip(s.angles, self._target)))
            if arrived:
                self._advance()
            elif now > self._deadline:
                self._fail("zaman aşımı (hedefe varılamadı)")

    def _chain_last(self, i: int) -> int:
        """i. adımdan başlayan blendli zincirin son adımı (blend yoksa i)."""
        steps = self.program.steps
        if self._move_chain is None or self.mode == "step" or steps[i].type not in MOVE_TYPES:
            return i
        end = i
        while (end + 1 < len(steps) and steps[end].blend > 0
               and steps[end + 1].type == steps[end].type):
            end += 1
        return end

    def _advance(self):
        self._started = False
        self.index = max(self.index, self._chain_end)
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
