"""Kaldığı yerden devam (fark analizi #12): alarm / STOP / kopma sonrası yarıda kalan adımdan."""
from dataclasses import replace

from robot_hmi.program import Program, Step, fingerprint
from robot_hmi.store import Alarm

from .test_program import Fake, prog
from .test_ui import app, bring_up, pump, win  # noqa: F401 (fikstürler)


def test_resume_point_kept_on_abort_and_fail():
    f = Fake(); f.auto_arrive = False; r = f.runner()
    p = prog()
    r.start(p); f.run(r, 0.2)
    assert r.resume_point is None
    r.abort("STOP")
    rp = r.resume_point
    assert rp is not None and rp.index == 0 and rp.why == "STOP" and rp.total == 3 and rp.matches(p)
    f.auto_arrive = True
    assert r.start(p, "once", rp.index) is None and r.resume_point is None    # yeni başlangıç noktayı siler
    f.run(r, 0.5)
    assert r.index == 1                                                          # WAIT sürüyor
    f.snap = replace(f.snap, alarms=(Alarm("ESTOP", "x", 0.0),))
    f.run(r, 0.1)
    assert r.state == "IDLE" and r.resume_point.index == 1 and "alarm" in r.resume_point.why
    f.snap = replace(f.snap, alarms=())
    r.start(p, "once", r.resume_point.index)
    f.run(r, 2.0)
    assert r.state == "IDLE" and r.cycles == 1 and r.resume_point is None       # tamamlandı: nokta yok
    assert f.moves[-1] == [0, 5, 5]


def test_resume_point_only_for_same_program():
    f = Fake(); f.auto_arrive = False; r = f.runner()
    p = prog()
    r.start(p); f.run(r, 0.2); r.abort()
    other = prog()
    other.steps[2].angles = [0, 6, 5]
    assert r.resume_point.matches(p) and not r.resume_point.matches(other)
    assert fingerprint(p) != fingerprint(other)


def test_program_page_resume_flow(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w._goto(w.index_of("program"))
    page = w.program
    page.program = Program("Devam", [Step("MOVE_J", "A", [20, 0, 0]), Step("MOVE_J", "B", [20, 10, 10]),
                                     Step("MOVE_J", "C", [0, 0, 0])])
    page._refresh_table()
    w.ctl.set_speed(10)
    page._run()
    assert pump(app, 10, lambda: w.ctl.runner.index == 1 and s().moving)
    w.ctl.stop()                                                                # adım 2'de durdur
    assert pump(app, 5, lambda: not w.ctl.runner.active and not s().moving)
    pump(app, 0.3)
    assert page.resume_row.isVisible() and "Adım 2/3" in page.lbl_resume.text()
    assert page.b_resume.isEnabled() and "✓ referans" in page.lbl_resume.text()
    w.ctl.set_speed(100)
    page._resume()
    assert pump(app, 1, lambda: w.ctl.runner.active)
    assert w.ctl.runner.index == 1
    assert pump(app, 30, lambda: not w.ctl.runner.active)
    assert abs(s().angles[0]) < 0.5 and w.ctl.runner.resume_point is None
    pump(app, 0.2)
    assert not page.resume_row.isVisible()
