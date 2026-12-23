"""Kalibrasyon sihirbazı ve yardım penceresi: gerçek MainWindow + MOCK, ekransız."""
import json
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest

from robot_hmi.calibration import LIMIT_MARGIN_DEG
from robot_hmi.config import GEAR_RATIO, JOINTS, data_dir
from robot_hmi.kinematics import load_model, user_config_path
from tests.test_ui import app, bring_up, pump, win  # noqa: F401  (fixture'lar yeniden kullanılıyor)

CALIB_PAGE = 5          # Kontrol, Program, İzleme, Kayıt, Olaylar, Kalibrasyon, Ayarlar


def goto_calib(app, w):
    w._goto(CALIB_PAGE)
    pump(app, 0.2)
    return w.calib


def test_calibration_page_order_and_shortcut(app, win):
    w = win
    assert [k for k, _ in w.PAGES][CALIB_PAGE] == "calib"
    assert len(w.pages) == 7 and w.pages[CALIB_PAGE] is w.calib
    seqs = {s.key().toString() for s in w.findChildren(QShortcut)}
    assert QKeySequence("Ctrl+7").toString() in seqs and QKeySequence("F1").toString() in seqs


def test_wizard_steps_navigate(app, win):
    p = goto_calib(app, win)
    assert not p.b_prev.isEnabled() and p.b_next.isEnabled()
    for _ in range(5):
        QTest.mouseClick(p.b_next, Qt.LeftButton)
        pump(app, 0.05)
    assert p.stack.currentIndex() == 5 and not p.b_next.isEnabled() and p.b_prev.isEnabled()
    QTest.mouseClick(p.b_prev, Qt.LeftButton)
    pump(app, 0.05)
    assert p.stack.currentIndex() == 4


def test_measurements_refused_before_home(app, win):
    w = win
    p = goto_calib(app, w)
    pump(app, 0.2)
    assert "Bağlı değil" in p.hint.text()
    p._limit_capture(0, "min")
    p._fit_add()
    assert not p.cal.limits and not p.cal.samples          # hazır değilken ölçüm alınmaz
    assert any("bağlantı" in e.text for e in w.events.history())


def test_ratio_step_measures_and_reports_deviation(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    p.r_joint.setCurrentIndex(1)
    p.r_cmd.setValue(90.0)
    p.r_meas.setValue(45.0)                                # çıkış yarım döndü
    p._ratio_calc()
    res = p.cal.ratios["J2"]
    assert res.measured == pytest.approx(2 * GEAR_RATIO) and not res.ok
    assert "76" in p.r_out.text()
    assert "config.h" in p.summary_text()


def test_ratio_move_uses_safety_gate_and_current_angle(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    p.r_joint.setCurrentIndex(0)
    p.r_cmd.setValue(10.0)
    p._ratio_move()
    assert pump(app, 5, lambda: abs(w.store.snapshot().angles[0] - 10.0) < 0.3), "MoveJ gitmedi"


def test_limit_capture_applies_margin(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    p._angles = (-100.0, 0.0, 0.0)
    p._limit_capture(0, "min")
    p._angles = (120.0, 0.0, 0.0)
    p._limit_capture(0, "max")
    r = p.cal.limits[JOINTS[0].key]
    assert r.safe_min == pytest.approx(-100 + LIMIT_MARGIN_DEG)
    assert r.safe_max == pytest.approx(120 - LIMIT_MARGIN_DEG)
    assert "−" in p.lim_out[0].text() or "-" in p.lim_out[0].text()
    p._limits_clear()
    assert not p.cal.limits and p.lim_out[0].text() == "—"


def test_lengths_step_writes_config_and_applies_model(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    m0 = w.ctl.model
    p.len_h.setValue(m0.h1 + m0.l2 + 210.0 + float(m0.tool_vector()[2] - m0.l3))   # bilek + gripper boyu
    p.len_lat.setValue(-15.0)
    p._lengths_apply()
    pump(app, 0.2)
    assert w.ctl.model.l3 == pytest.approx(210.0, abs=0.06) and w.ctl.model.lateral == pytest.approx(-15.0)
    on_disk = load_model(user_config_path())                # kutu 0.1 mm'ye yuvarlar
    assert on_disk.l3 == pytest.approx(210.0, abs=0.06) and on_disk.lateral == pytest.approx(-15.0)
    assert w.ctl.model.home == m0.home                     # home pozu korunur
    assert "l3" in p.cal.lengths


def test_lengths_step_refuses_impossible_height(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    before = w.ctl.model.l3
    p.len_h.setValue(10.0)
    p._lengths_apply()
    assert w.ctl.model.l3 == before
    assert any("l3 pozitif" in e.text for e in w.events.history())


def test_fit_step_collects_points_and_applies(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    truth = w.ctl.model.__class__(h1=w.ctl.model.h1, l2=w.ctl.model.l2, l3=215.0, lateral=20.0,
                                  home=w.ctl.model.home)
    for pose in [(0, 10, 20), (30, -20, 40), (-45, 30, -30), (60, 0, 90), (10, 45, -60), (-90, 20, 15)]:
        p._angles = pose
        xyz = truth.fk(list(pose)).tcp
        for sp, v in zip(p.fit_xyz, xyz):
            sp.setValue(float(v))
        p._fit_add()
    assert p.fit_table.rowCount() == 6
    p._fit_run()
    assert p.cal.fit and p.cal.fit.improved
    p._fit_apply()
    pump(app, 0.2)
    assert w.ctl.model.l3 == pytest.approx(215.0, abs=0.1)
    assert w.ctl.model.lateral == pytest.approx(20.0, abs=0.1)
    p.fit_table.setCurrentCell(0, 0)
    p._fit_del()
    assert p.fit_table.rowCount() == 5 and p.cal.fit is None


def test_fit_needs_points(app, win):
    w = win
    p = goto_calib(app, w)
    p._fit_run()
    assert p.cal.fit is None
    p._fit_apply()
    assert any("hesapla" in e.text for e in w.events.history())


def test_summary_saves_json_and_markdown(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    assert "Henüz ölçüm yok" in p.summary_text()
    p.r_cmd.setValue(90.0)
    p.r_meas.setValue(90.0)
    p._ratio_calc()
    p._angles = (-90.0, 0.0, 0.0)
    p._limit_capture(0, "min")
    jpath = p._save_json()
    with open(jpath, encoding="utf-8") as f:
        d = json.load(f)
    assert d["schema_version"] == 1 and "gear_ratios" in d and "joint_limits" in d
    assert jpath == os.path.join(data_dir(), "calibration.json")
    mpath = p._save_md()
    with open(mpath, encoding="utf-8") as f:
        md = f.read()
    assert "kalibrasyon raporu" in md and "### Redüktör oranı" in md and "### Eklem limitleri" in md
    assert os.path.basename(mpath).startswith("kalibrasyon_")


def test_reset_clears_everything(app, win):
    w = win
    bring_up(app, w)
    p = goto_calib(app, w)
    p.r_cmd.setValue(90.0)
    p.r_meas.setValue(80.0)
    p._ratio_calc()
    p._reset()                                             # Ctx.confirm testte True döner
    assert p.cal.empty and "Henüz ölçüm yok" in p.summary_text()


def test_events_page_writes_markdown_report(app, win):
    w = win
    bring_up(app, w)
    w.ctx.notify("warn", "deneme uyarısı")
    pump(app, 0.2)
    path = w.events_page.save_report()
    with open(path, encoding="utf-8") as f:
        md = f.read()
    assert "deneme uyarısı" in md and "## Kinematik model" in md and "MOCK" in md
    assert "## Kalibrasyon" not in md


# ------------------------------------------------------------------------- yardım

def test_help_dialog_opens_on_f1_and_shows_topics(app, win):
    w = win
    dlg = w.show_help()
    pump(app, 0.2)
    assert dlg.isVisible() and dlg.list.count() == 7
    dlg.show_topic("Pin ve kablolama")
    text = dlg.view.toPlainText()
    assert "25 / 26" in text and "doğrulanmadı" in text
    dlg.show_topic("Sorun giderme")
    assert "COM" in dlg.view.toPlainText()
    assert w.show_help("Güvenlik") is dlg                  # tek pencere, yeniden kullanılır
    assert "E-STOP" in dlg.view.toPlainText()
    dlg.close()
    pump(app, 0.1)
    assert not dlg.isVisible()


def test_help_is_not_modal_so_estop_still_works(app, win):
    w = win
    bring_up(app, w)
    dlg = w.show_help()
    pump(app, 0.2)
    assert not dlg.isModal()
    w.do_estop()
    assert pump(app, 2, lambda: w.store.snapshot().fsm == "ESTOP")
