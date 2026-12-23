"""Kontrol > Hedefe git > Nesne al sekmesi (bitirme fikir 3): ekransız gerçek MainWindow + MOCK."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from .test_ui import app, bring_up, no_uncaught_errors, pump, win  # noqa: F401  (pytest fikstürleri)


def _open_tab(app, w):
    c = w.control
    c.tabs.setCurrentIndex(c.pick_index)
    assert pump(app, 2, lambda: c.pick.plan is not None and len(c.viewer._objects) == 1)
    return c, c.pick


def test_object_drawn_and_unreachable_is_red(app, win):
    w = win
    c, t = _open_tab(app, w)
    assert t.plan.ok, t.plan.reason
    assert c.viewer._objects[0][1] is True                              # erişilebilir: mavi kutu
    assert c.viewer._ghost is not None                                  # tutma duruşu yeşil gölge
    t.spins["x"].setValue(900)
    assert pump(app, 2, lambda: t.plan is not None and not t.plan.ok)
    assert c.viewer._objects[0][1] is False                             # erişim dışı: kırmızı
    assert c.viewer._point is not None and c.viewer._point[1] is False  # kırmızı çarpı
    assert t.lbl.text().startswith("⚠") and "erişilemiyor" in t.lbl.text()
    assert not t.btn_go.isEnabled()
    c.tabs.setCurrentIndex(0)                                           # başka sekme: kutu kalkar
    assert pump(app, 1, lambda: not c.viewer._objects)


def test_preview_then_confirm_runs_program_and_stop_aborts(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    assert pump(app, 2, lambda: s().has_gripper and s().has_j4)
    c, t = _open_tab(app, w)
    assert pump(app, 2, lambda: t.plan is not None and t.plan.ok and t._plan_q == tuple(s().angles))
    pump(app, 0.2)
    assert not t.btn_go.isEnabled()                                     # önizlemeden onay yok
    assert "Önizle" in t.btn_go.toolTip()
    QTest.mouseClick(t.btn_preview, Qt.LeftButton)
    assert c.viewer.preview_active and t._own_preview
    assert pump(app, 1.5, lambda: abs(c.viewer._grip - t.plan.open_pct) < 1.0 or c.viewer._grip > 60), \
        "önizleme gripper'ı açmadı"
    assert pump(app, 1, lambda: t.btn_go.isEnabled()), t.btn_go.toolTip()
    plan = t.plan
    QTest.mouseClick(t.btn_go, Qt.LeftButton)                           # onay penceresi testte "evet"
    r = w.ctl.runner
    assert pump(app, 1, lambda: r.active)
    assert not c.viewer.preview_active                                  # gerçek koşu: önizleme kapanır
    assert [st.type for st in r.program.steps] == [st.type for st in plan.steps]
    assert pump(app, 4, lambda: s().gripper is not None and abs(s().gripper - plan.open_pct) <= 1.5), \
        "ilk adım gripper'ı nesneye göre açmadı"
    assert pump(app, 6, lambda: s().j4 is not None and abs(s().j4 - plan.j4_deg) <= 1.5), "J4 hizalanmadı"
    w.ctl.stop()                                                        # STOP: program durur
    assert pump(app, 2, lambda: not r.active)
    assert pump(app, 2, lambda: s().fsm == "READY")


def test_no_confirm_when_arm_moved_after_preview(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    c, t = _open_tab(app, w)
    assert pump(app, 2, lambda: t.plan is not None and t.plan.ok)
    QTest.mouseClick(t.btn_preview, Qt.LeftButton)
    assert pump(app, 1, lambda: t.btn_go.isEnabled())
    c.viewer.stop_preview()
    assert w.ctl.move_j([10.0, 0.0, 0.0]).ok                            # kol önizlemeden sonra oynadı
    assert pump(app, 6, lambda: abs(s().angles[0] - 10.0) < 0.2 and not s().moving)
    # hareket bitince sayfa bir sonraki yenilemede nedeni günceller (o ana kadar "Hareket sürüyor" kalabilir)
    assert pump(app, 2, lambda: not t.btn_go.isEnabled() and "Önizle" in t.btn_go.toolTip()), t.btn_go.toolTip()
