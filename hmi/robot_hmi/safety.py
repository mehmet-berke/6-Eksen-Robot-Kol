"""SafetyValidator: ITransport'a inen her hareket komutu önce buradan geçer."""
from __future__ import annotations
from typing import NamedTuple, Sequence

from .config import JOINTS, LATCHED_STATES
from .store import RobotSnapshot


class Result(NamedTuple):
    ok: bool
    reason: str = ""


OK = Result(True)


class SafetyValidator:
    def _common(self, s: RobotSnapshot) -> Result:
        if not s.connected:
            return Result(False, "Bağlı değil")
        if s.alarms or s.fsm in LATCHED_STATES:
            return Result(False, "Kilitli alarm var, önce CLEAR FAULT")
        if not s.enabled:
            return Result(False, "Motorlar kapalı")
        return OK

    def check_jog(self, s: RobotSnapshot, joint_idx: int, direction: int) -> Result:
        r = self._common(s)
        if not r.ok:
            return r
        if s.homed:
            j = JOINTS[joint_idx]
            a = s.angles[joint_idx]
            if (direction > 0 and a >= j.max_deg) or (direction < 0 and a <= j.min_deg):
                return Result(False, f"{j.key} yazılım limitinde")
        return OK

    def check_move(self, s: RobotSnapshot, targets: Sequence[float]) -> Result:
        r = self._common(s)
        if not r.ok:
            return r
        if not s.homed:
            return Result(False, "Önce homing yap ve ZERO ver")
        for j, t in zip(JOINTS, targets):
            if not (j.min_deg <= t <= j.max_deg):
                return Result(False, f"{j.key} hedefi limit dışı ({j.min_deg:.0f}..{j.max_deg:.0f}°)")
        return OK
