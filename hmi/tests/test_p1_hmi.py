"""Rapor 14.2'deki P1 eksikleri: çalışma modu, simülasyon göstergesi, alarm neden/çözüm, 3B numaralı yol,
Ayarlar kategorileri."""
import time

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from robot_hmi import faults
from robot_hmi.controller import AUTO, AUTO_LOCKED, MANUAL, RobotController
from robot_hmi.program import Step
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.transport import MockRobotTransport

from .test_ui import app, bring_up, pump, win  # noqa: F401 (fikstürler)


# ------------------------------------------------------------------ alarm kataloğu
def test_every_fault_has_priority_cause_and_remedy():
    rows = faults.all_faults()
    assert len(rows) == len(faults.BY_CODE)
    for f in rows:
        assert f.priority in faults.PRIORITY_ORDER
        assert f.title and f.cause and f.remedy
        assert f.priority == ("kritik" if f.level == "error" else "uyarı")
    assert [f.code[0] for f in rows] == sorted((f.code[0] for f in rows), key=lambda c: c != "E")   # E önce
    assert faults.PRIORITY_UPPER["uyarı"] == "UYARI" and faults.PRIORITY_UPPER["kritik"] == "KRİTİK"


def test_explain_gives_three_lines_and_unknown_code_is_critical():
    e = faults.explain("SOFT_LIMIT_TRIP", "J2")
    assert e["code"] == "E201" and e["priority"] == "kritik"
    assert "J2" in e["what"] and e["cause"] and e["remedy"]
    u = faults.explain("BILINMEYEN_KOD")
    assert u["priority"] == "kritik" and faults.priority("BILINMEYEN_KOD") == "kritik"
    assert faults.priority("LIMIT_NEAR") == "uyarı"


# ------------------------------------------------------------------ çalışma modu (controller)
def _ready(waiter):
    st, ev = RobotStateStore(), EventBuffer()
    c = RobotController(st, RingBuffer(), LogBuffer(), ev)
    c.set_speed(100)
    assert c.connect(MockRobotTransport(gripper=True, j4=True)).ok
    assert waiter(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale)
    c.set_enable(True)
    assert waiter(lambda: st.snapshot().enabled)
    c.zero()
    assert waiter(lambda: st.snapshot().homed and st.snapshot().fsm == "READY")
    return c, st, ev


def test_auto_mode_locks_manual_motion_but_allows_home(waiter):
    c, st, ev = _ready(waiter)
    try:
        assert c.op_mode == MANUAL and not c.auto                     # açılışta Manuel
        assert c.set_op_mode(AUTO).ok and c.auto
        assert "OTOMATİK" in " ".join(e.text for e in ev.history())
        for r in (c.jog(0, 1), c.jog_xyz(0, 1), c.move_j([10, 0, 0]), c.move_l(c.model.tcp([5, 10, 20])),
                  c.zero(), c.zero_upright(), c.gripper(50), c.gripper_touch(), c.j4_move(10), c.j4_jog(1),
                  c.wrist_move(5, 10), c.wrist_jog(6, 1),
                  c.console("MOVEJ 10 0 0"), c.console("ZERO")):
            assert not r.ok and r.reason == AUTO_LOCKED
        assert c.set_op_mode(MANUAL).ok
        assert c.move_j([10, 0, 0]).ok                                # Manuel'de yine serbest
        assert waiter(lambda: st.snapshot().fsm == "READY" and abs(st.snapshot().angles[0] - 10) < 0.5, 10)
        assert c.set_op_mode(AUTO).ok
        assert c.go_home().ok                                         # güvenli konuma dönüş serbest
        assert waiter(lambda: st.snapshot().fsm == "READY" and abs(st.snapshot().angles[0]) < 0.5, 10)
    finally:
        c.shutdown()


def test_mode_does_not_change_while_moving_or_running(waiter):
    c, st, ev = _ready(waiter)
    try:
        c.set_speed(10)
        assert c.move_j([60, 0, 0]).ok
        assert waiter(lambda: st.snapshot().moving)
        r = c.set_op_mode(AUTO)
        assert not r.ok and "hareket" in r.reason and c.op_mode == MANUAL
        c.stop()
        assert waiter(lambda: not st.snapshot().moving, 5)
        assert not c.set_op_mode("TURBO").ok
    finally:
        c.shutdown()


# ------------------------------------------------------------------ arayüz
def test_sim_badge_frame_and_mode_button(app, win):
    w = win
    assert not w.sim_badge.isVisible() and not w.centralWidget().property("sim")   # bağlı değil
    assert w.btn_mode.text() == "MANUEL" and w.btn_mode.objectName() == "mode_manual"
    bring_up(app, w)
    pump(app, 0.2)
    assert w.sim_badge.isVisible() and w.sim_badge.text().startswith("SİMÜLASYON")
    assert not w.centralWidget().property("sim")                             # mor pencere kenarı yok (kaldırıldı)
    QTest.mouseClick(w.btn_mode, Qt.LeftButton)                               # onay (fikstürde evet)
    assert pump(app, 0.5, lambda: w.btn_mode.text() == "OTOMATİK")
    assert w.ctl.auto and w.btn_mode.objectName() == "mode_auto"
    pump(app, 0.3)
    assert not w.control.rows[0].plus.isEnabled() and not w.control.btn_go.isEnabled()
    assert "Otomatik mod" in w.control.jog_hint.text()
    assert w.control.btn_home.isEnabled() or w.control.btn_home.text() == "Home'da"
    w._goto(w.index_of("program"))
    pump(app, 0.3)
    assert not w.program.b_wait.isEnabled() and not w.program.b_teach.isEnabled()
    assert w.program.name_edit.isReadOnly()
    n = len(w.program.program.steps)
    w.program._insert(Step("WAIT", "Bekle", seconds=1.0))                    # düzenleme reddedilir
    assert len(w.program.program.steps) == n
    QTest.mouseClick(w.btn_mode, Qt.LeftButton)
    assert pump(app, 0.5, lambda: not w.ctl.auto)
    pump(app, 0.3)
    assert w.program.b_wait.isEnabled() and not w.program.name_edit.isReadOnly()


def test_active_alarm_shows_priority_cause_and_remedy(app, win):
    w = win
    bring_up(app, w)
    w.do_estop()
    assert pump(app, 2, lambda: w.store.snapshot().alarms)
    pump(app, 0.3)
    assert w.alarm_text.text().startswith("KRİTİK · E101")
    assert "Neden olabilir" in w.alarm_text.toolTip()
    w._goto(w.index_of("events"))
    pump(app, 0.3)
    txt = w.events_page.alarms.item(0).text()
    assert "KRİTİK" in txt and "Neden olabilir:" in txt and "Ne yapmalı:" in txt
    cat = w.events_page.catalog
    assert cat.rowCount() == len(faults.BY_CODE)
    codes = [cat.item(r, 0).text() for r in range(cat.rowCount())]
    assert "E101" in codes and "W202" in codes
    assert w.events_page.tabs.tabText(1) == "Alarm kodları"


def test_program_path_has_numbered_waypoints(app, win):
    w = win
    p = w.program
    p._insert(Step("MOVE_J", "P1", angles=[0.0, 10.0, 40.0]))
    p._insert(Step("WAIT", "Bekle", seconds=0.5))
    p._insert(Step("MOVE_L", "P2", angles=[20.0, 20.0, 40.0]))
    p._insert(Step("MOVE_J", "P3", angles=[-20.0, 15.0, 50.0]))
    wp = p.viewer.waypoints
    assert wp is not None and wp["labels"] == ["1", "3", "4"]                # tablodaki satır numaraları
    assert wp["segs"][0] is None                                             # ilk noktaya yol yok
    assert len(wp["segs"][1]) == 2                                           # MoveL: düz çizgi
    assert len(wp["segs"][2]) > 2                                            # MoveJ: eğri
    m = w.ctl.model
    assert np.allclose(wp["points"][1], m.tcp([20.0, 20.0, 40.0]))
    assert np.allclose(wp["segs"][2][0], m.tcp([20.0, 20.0, 40.0]), atol=1e-6)
    p.viewer.set_active_waypoint("3")
    assert p.viewer.waypoints["active"] == "3"
    p.viewer.grab()                                                          # çizim hata vermez
    p.program.steps.clear()
    p._refresh_table()
    assert p.viewer.waypoints is None
    p.dirty = False


def test_settings_split_into_categories(app, win):
    w = win
    st = w.settings
    assert st.categories == ["robot", "tool", "motion", "system", "files"]
    assert st.category == "robot"
    where = {}
    for key, m in st.masonries.items():
        for c in m.cards:
            where[c] = key
    assert where[st.kin_card] == "robot" and where[st.fw_card] == "system"
    assert len(where) == 9                                                   # hiçbir kart düşmedi (v1.16: yedek kartı)
    w._goto(w.index_of("settings"))
    pump(app, 0.3)
    QTest.mouseClick(st.cat_buttons["system"], Qt.LeftButton)
    pump(app, 0.2)
    assert st.category == "system" and st.fw_card.isVisible() and not st.kin_card.isVisible()
    st.f["l3"].setValue(st.f["l3"].value() + 1)                              # kaydedilmemiş değişiklik
    assert "•" in st.cat_buttons["robot"].text()
    st._load(w.ctl.model)
    assert "•" not in st.cat_buttons["robot"].text()
    st.set_category("robot")
