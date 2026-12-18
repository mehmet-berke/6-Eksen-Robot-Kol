"""Görev şeması, atomik kayıt ve ProgramRunner (deterministik sahte saat + gerçek MOCK ile uçtan uca)."""
import time

import pytest

from robot_hmi.program import Program, ProgramRunner, Step, estimate_move_time
from robot_hmi.safety import Result
from robot_hmi.store import Alarm, RobotSnapshot


def prog():
    return Program("Test", [Step("MOVE_J", "P1", [10, 0, 0]), Step("WAIT", "W", seconds=1.0),
                            Step("MOVE_J", "P2", [0, 5, 5])])


def test_schema_roundtrip_and_validation(tmp_path):
    p = prog()
    q = Program.from_json(p.to_json())
    assert [s.to_dict() for s in q.steps] == [s.to_dict() for s in p.steps] and q.name == "Test"
    path = str(tmp_path / "a.json")
    p.save(path)
    assert Program.load(path).steps[2].angles == [0, 5, 5]
    for bad in ('{"schema_version": 99, "steps": []}',
                '{"schema_version": 1, "steps": [{"type": "MOVE_J", "angles": [999, 0, 0]}]}',
                '{"schema_version": 1, "steps": [{"type": "JUMP"}]}',
                '{"schema_version": 1, "steps": [{"type": "WAIT", "seconds": -1}]}'):
        with pytest.raises(ValueError):
            Program.from_json(bad)


class Fake:
    """Runner'ın gördüğü dünya: hareket komutu anında 'vardı' sayılır (kontrollü)."""

    def __init__(self):
        self.t = 0.0
        self.snap = RobotSnapshot(connected=True, fsm="READY", enabled=True, homed=True, tlm_stale=False,
                                  has_tlm=True)
        self.moves, self.stops, self.notes = [], 0, []
        self.reject = None
        self.auto_arrive = True

    def move_j(self, tgt):
        if self.reject:
            return Result(False, self.reject)
        self.moves.append(list(tgt))
        if self.auto_arrive:
            self.snap = RobotSnapshot(**{**self.snap.__dict__, "angles": tuple(tgt)})
        return Result(True)

    def stop(self):
        self.stops += 1

    def runner(self):
        return ProgramRunner(self.move_j, self.stop, lambda: self.snap, lambda lv, t: self.notes.append((lv, t)),
                             clock=lambda: self.t)

    def run(self, r, secs, dt=0.05):
        end = self.t + secs
        while self.t < end:
            self.t += dt
            r.tick()


def test_runner_once_runs_all_steps_in_order():
    f = Fake(); r = f.runner()
    assert r.start(prog()) is None
    f.run(r, 0.5)
    assert f.moves == [[10, 0, 0]] and r.state == "RUNNING" and r.index == 1        # WAIT sürüyor
    f.run(r, 1.5)
    assert f.moves == [[10, 0, 0], [0, 5, 5]] and r.state == "IDLE" and r.cycles == 1
    assert f.notes[-1][0] == "ok"


def test_runner_loop_and_step_modes():
    f = Fake(); r = f.runner()
    r.start(prog(), "loop"); f.run(r, 5.0)
    assert r.state == "RUNNING" and r.cycles >= 2
    r.abort(); assert r.state == "IDLE"
    f = Fake(); r = f.runner()
    r.start(prog(), "step"); f.run(r, 0.5)
    assert r.state == "PAUSED" and r.index == 1 and len(f.moves) == 1
    r.resume(); f.run(r, 1.5)
    assert r.state == "PAUSED" and r.index == 2


def test_runner_pause_resends_step_on_resume():
    f = Fake(); f.auto_arrive = False; r = f.runner()
    r.start(prog()); f.run(r, 0.2)
    r.pause()
    assert r.state == "PAUSED" and f.stops == 1
    r.resume(); f.run(r, 0.2)
    assert f.moves == [[10, 0, 0], [10, 0, 0]]


def test_runner_fails_safe():
    f = Fake(); f.auto_arrive = False; r = f.runner()
    r.start(prog()); f.run(r, 30.0)
    assert r.state == "IDLE" and "zaman aşımı" in f.notes[-1][1] and f.stops >= 1
    f = Fake(); f.reject = "Yol zemine çarpar"; r = f.runner()
    r.start(prog()); f.run(r, 0.2)
    assert r.state == "IDLE" and "zemine" in f.notes[-1][1]
    f = Fake(); f.auto_arrive = False; r = f.runner()
    r.start(prog()); f.run(r, 0.2); r.on_device_error("BUSY")
    assert r.state == "IDLE"
    f = Fake(); r = f.runner()
    r.start(prog()); f.snap = RobotSnapshot(**{**f.snap.__dict__, "alarms": (Alarm("ESTOP", "x", 0),)})
    f.run(r, 0.1)
    assert r.state == "IDLE"
    assert f.runner().start(Program("boş")) == "Program boş"


def test_estimate_move_time():
    assert estimate_move_time([0, 0, 0], [30, 0, 0], 100) == pytest.approx(1.0 + 1.0 + 0.15)   # fw0.14: ivme 30, S eğrisi 0.15 s
    assert estimate_move_time([0, 0, 0], [30, 0, 0], 50) > estimate_move_time([0, 0, 0], [30, 0, 0], 100)


def test_program_end_to_end_on_mock(waiter):
    from robot_hmi.controller import RobotController
    from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
    from robot_hmi.transport import MockRobotTransport
    st = RobotStateStore()
    c = RobotController(st, RingBuffer(), LogBuffer(), EventBuffer())
    c.set_speed(100)
    c.connect(MockRobotTransport())
    assert waiter(lambda: st.snapshot().has_tlm)
    c.set_enable(True); assert waiter(lambda: st.snapshot().enabled)
    c.zero(); assert waiter(lambda: st.snapshot().homed)
    p = Program("e2e", [Step("MOVE_J", "a", [6, 3, -3]), Step("WAIT", "w", seconds=0.2),
                        Step("MOVE_J", "b", [0, 0, 0])])
    assert c.runner.start(p) is None
    assert not c.jog(0, 1).ok and not c.move_j([1, 1, 1]).ok          # program sürerken manuel yok
    assert waiter(lambda: not c.runner.active, timeout=10)
    assert c.runner.cycles == 1 and max(abs(a) for a in st.snapshot().angles) < 0.2
    c.runner.start(p, "loop"); time.sleep(0.3)
    c.estop()
    assert not c.runner.active
    c.shutdown()


# ---------------------------------------------------------------- geri al / yinele (EditHistory)
def _prog(*names):
    from robot_hmi.program import Program, Step
    return Program("p", [Step("MOVE_J", n, angles=[0.0, 0.0, 0.0]) for n in names])


def _hist():
    from robot_hmi.program import EditHistory
    return EditHistory()


def test_history_starts_empty_and_clean():
    h = _hist()
    assert not h.can_undo and not h.can_redo and h.clean
    assert h.undo() is None and h.redo() is None


def test_undo_and_redo_restore_exact_state():
    from robot_hmi.program import Step
    h, p = _hist(), _prog("P1")
    h.begin(p)
    p.steps.append(Step("WAIT", "bekle", seconds=2.0))
    assert h.commit(p, "bekleme eklendi")
    assert h.can_undo and not h.can_redo and not h.clean and h.undo_label == "bekleme eklendi"

    back = h.undo()
    assert [s.name for s in back.steps] == ["P1"]
    assert h.can_redo and h.redo_label == "bekleme eklendi"
    fwd = h.redo()
    assert [s.name for s in fwd.steps] == ["P1", "bekle"] and fwd.steps[1].seconds == 2.0


def test_history_snapshots_are_independent_copies():
    h, p = _hist(), _prog("P1")
    h.begin(p)
    p.steps[0].angles[0] = 10.0
    h.commit(p, "açı")
    p.steps[0].angles[0] = 99.0                     # sonradan değişen program yığını bozmamalı
    assert h.undo().steps[0].angles[0] == 0.0
    assert h.redo().steps[0].angles[0] == 10.0


def test_no_change_is_not_recorded():
    h, p = _hist(), _prog("P1")
    h.begin(p)
    assert not h.commit(p, "boş düzenleme")         # hiçbir şey değişmedi
    assert not h.can_undo and h.clean


def test_aborted_edit_is_not_recorded():
    h, p = _hist(), _prog("P1")
    h.begin(p)
    p.steps.clear()
    h.abort()
    assert not h.commit(p, "iptal") and not h.can_undo


def test_new_edit_clears_redo_branch():
    h, p = _hist(), _prog("P1")
    for name in ("A", "B"):
        h.begin(p)
        p.steps[0].name = name
        h.commit(p, name)
    p = h.undo()                                    # "B" geri alındı
    assert h.can_redo
    h.begin(p)
    p.steps[0].name = "C"
    h.commit(p, "C")
    assert not h.can_redo and h.undo_label == "C"


def test_consecutive_same_key_edits_coalesce():
    h, p = _hist(), _prog("P1")
    for name in ("Pr", "Pro", "Prog"):              # ad yazılıyor: tek geri alma adımı
        h.begin(p)
        p.name = name
        h.commit(p, "program adı", coalesce_key="name")
    assert h.undo().name == "p"
    assert not h.can_undo


def test_different_key_edits_do_not_coalesce():
    h, p = _hist(), _prog("P1")
    h.begin(p)
    p.name = "yeni"
    h.commit(p, "program adı", coalesce_key="name")
    h.begin(p)
    p.steps[0].name = "P9"
    h.commit(p, "adım düzenlendi", coalesce_key="step")
    assert h.undo().steps[0].name == "P1"
    assert h.undo().name == "p"


def test_clean_flag_follows_save_and_undo():
    h, p = _hist(), _prog("P1")
    h.begin(p)
    p.steps[0].name = "P2"
    h.commit(p, "ad")
    assert not h.clean
    h.mark_clean()                                  # kaydedildi
    assert h.clean
    h.undo()
    assert not h.clean                              # kayıttan önceki duruma dönüldü
    h.redo()
    assert h.clean                                  # yeniden kaydedilmiş durumda


def test_edit_after_save_is_its_own_step():
    """Kaydettikten sonra yazmaya devam etmek, kaydedilen adımı değiştirmemeli."""
    h, p = _hist(), _prog("P1")
    h.begin(p)
    p.name = "a"
    h.commit(p, "program adı", coalesce_key="name")
    h.mark_clean()
    h.begin(p)
    p.name = "ab"
    h.commit(p, "program adı", coalesce_key="name")
    assert not h.clean
    assert h.undo().name == "a" and h.clean


def test_history_is_bounded():
    from robot_hmi.program import EditHistory
    h, p = EditHistory(limit=3), _prog("P1")
    for i in range(6):
        h.begin(p)
        p.steps[0].name = f"P{i}"
        h.commit(p, f"ad {i}")
    n = 0
    while h.undo() is not None:
        n += 1
    assert n == 3                                   # en eski adımlar düşer, yığın büyümez
