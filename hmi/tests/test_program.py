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
    assert estimate_move_time([0, 0, 0], [30, 0, 0], 100) == pytest.approx(1.0 + 0.5)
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
