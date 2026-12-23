"""v1.13 hareketli öğeler: E-STOP tasarımı, nabızlar, bildirimler, ilerleme halkaları, boş durum, geçişler.

Her öğe gerçek pencerede (MOCK) sınanır. Güvenlik kuralları ayrıca denetlenir: E-STOP basıldığı
anda çalışır ve efekt almaz, katmanlar tıklamayı yutmaz, animasyon hata fırlatmaz.
"""
import os
import time

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from robot_hmi.program import Program, Step
from robot_hmi.ui import motion, theme
from robot_hmi.ui.widgets import Card, EStopButton
from tests.test_record_ui import load_into_page, make_recording
from tests.test_ui import app, bring_up, click_until, pump, win  # noqa: F401 (fikstürler)


# ---------------------------------------------------------------- E-STOP
def test_estop_is_static_and_fires_on_press(app, win):
    w = win
    est = w.btn_estop
    assert isinstance(est, EStopButton) and est.objectName() == "estop"
    assert est.focusPolicy() == Qt.NoFocus
    hits = []
    w.do_estop = lambda: hits.append(1)          # bağlı yuva değil; sinyal doğrudan sayılır
    est.pressed.connect(lambda: hits.append("p"))
    QTest.mousePress(est, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    assert "p" in hits                                                   # bırakmayı beklemeden
    QTest.mouseRelease(est, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    pump(app, 0.1)
    assert est.graphicsEffect() is None
    assert not est.findChildren(QWidget)                                 # dalga/parlama katmanı yok
    assert not [a for a in est.findChildren(motion.QVariantAnimation)]   # hiçbir animasyon takılı değil


def test_estop_renders_hazard_stripes_and_text_contrast(app):
    from tests.test_design import contrast
    b = EStopButton()
    b.resize(160, 52)
    img = b.grab().toImage()
    edge = QColor(img.pixel(3, 26))
    assert edge.red() > 200 and edge.green() > 150 or edge.red() < 40       # sarı ya da siyah şerit
    mid = QColor(img.pixel(80, 40))
    assert mid.red() > 150 and mid.green() < 60                             # kırmızı yüz
    for bg in (theme.DANGER_SOLID, theme.DANGER_SOLID_DOWN):
        assert contrast(theme.TEXT_ON_DANGER, bg) >= 4.5


# ---------------------------------------------------------------- üst bar
def test_telemetry_led_beats_with_data_and_greys_out(app, win):
    w = win
    bring_up(app, w)
    assert pump(app, motion.PulseDot.BEAT_GAP_S + 2, lambda: w.led_tlm.dot.beating)   # nabız en sık 3 sn'de bir
    w.ctl.disconnect()
    assert pump(app, 3, lambda: not w.store.snapshot().connected)
    assert pump(app, 1, lambda: w.led_tlm.dot._to == QColor(theme.IDLE_LED))


def test_connect_button_spins_then_draws_tick(app, win):
    w = win
    pump(app, 0.2)
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 5, lambda: w.store.snapshot().connected)
    assert pump(app, 1, lambda: w._link_phase == "on")
    assert w.btn_connect.findChildren(motion.QVariantAnimation, "fx_tick")    # tik çizildi
    w.ctl.disconnect()
    assert pump(app, 3, lambda: w._link_phase == "off")


def test_state_pill_pulses_while_moving(app, win):
    w = win
    bring_up(app, w)
    w.ctl.move_j([25, 0, 0])
    assert pump(app, 3, lambda: w.pill.moving)
    assert pump(app, 10, lambda: not w.pill.moving)


def test_state_pill_color_fades(app):
    from robot_hmi.ui.widgets import StatePill
    pill = StatePill()
    pill.show()
    pill.set_state("A", theme.OK_LED)
    pump(app, 0.5)
    pill.set_state("B", theme.ALARM)
    assert pill.color() != QColor(theme.ALARM)                             # hemen atlamaz
    assert pump(app, 1, lambda: pill.color() == QColor(theme.ALARM))
    assert pill.text() == "B"                                              # metin gecikmesiz
    pill.close()


def test_toasts_slide_in_stack_and_never_block_clicks(app, win):
    w = win
    for i in range(5):
        w.events.add("warn" if i % 2 else "info", f"bildirim {i}")
    pump(app, 0.2)
    live = [t for t in w.toasts.toasts if motion._alive(t)]
    assert 1 <= len(live) <= motion.ToastHost.MAX
    assert all(t.testAttribute(Qt.WA_TransparentForMouseEvents) for t in live)
    assert live[-1].text == "bildirim 4"
    assert pump(app, 1, lambda: live[-1].opacity > 0.99)
    w.events.add("info", "bildirim 4")                                        # aynısı: ikinci kez yok
    pump(app, 0.05)
    assert sum(1 for t in w.toasts.toasts if motion._alive(t) and t.text == "bildirim 4") == 1


def test_events_badge_counts_unseen_warnings_and_pops(app, win):
    w = win
    w._goto(0)
    w.events.add("info", "bilgi")                         # bilgi sayılmaz
    w.events.add("warn", "uyarı 1")
    w.events.add("error", "hata 1")
    pump(app, 0.1)
    assert w.events_badge.count == 2 and w.events_badge.isVisible()
    assert w.events_badge.color == theme.ALARM
    w._goto(w.index_of("events"))
    assert w.events_badge.count == 0 and not w.events_badge.isVisible()


def test_update_download_progress_bar(app, win):
    st = win.settings
    st.update_progress(40)
    # Ayarlar kategorili (v1.14): çubuk Sistem kategorisinde, o sayfa açık olmayabilir
    assert not st.update_bar.isHidden() and st.update_bar.value() == 40
    st.update_progress(100)
    assert pump(app, 2, lambda: st.update_bar.isHidden())


def test_speed_bar_pulses_once_when_crossing_50(app, win):
    sp = win.speed
    sp.setValue(30)
    pump(app, 0.3)
    assert not sp.warn_pulsing
    sp.setValue(60)
    assert sp.warn_pulsing
    assert pump(app, 1.5, lambda: not sp.warn_pulsing)
    sp.setValue(70)                                                          # zaten üstünde: yeniden atmaz
    assert not sp.warn_pulsing
    sp.setValue(25)


def test_splash_draws_logo_and_closes(app):
    s = motion.Splash("Robot Kol", "1.14.0")
    s.run(200)
    assert s.progress > 0.95 and s.bar.value() == 70
    host = QWidget()
    s.finish(host)
    assert pump(app, 1.5, lambda: not s.isVisible())


# ---------------------------------------------------------------- Kontrol / 3B
def test_view_buttons_tween_camera(app, win):
    v = win.control.viewer
    pump(app, 0.2)
    v.set_view("3B")
    v.set_view("Üst", animate=True)
    assert v.view_animating
    assert pump(app, 0.15, lambda: 18.0 < v.el < 85.0)                      # yolda
    assert pump(app, 1.5, lambda: not v.view_animating)
    assert v.el == pytest.approx(85.0) and v.az % 360 == pytest.approx(270.0)
    v.set_view("Ön")                                                        # animasyonsuz: hemen
    assert (v.az, v.el) == (-90.0, 4.0)


def test_3d_border_pulses_red_while_latched(app, win):
    w = win
    bring_up(app, w)
    w.do_estop()
    assert pump(app, 2, lambda: w.control.alarm_glow.pulsing)
    assert w.control.alarm_glow.testAttribute(Qt.WA_TransparentForMouseEvents)
    w.ctl.clear_fault()
    assert pump(app, 2, lambda: not w.control.alarm_glow.pulsing)


def test_goto_ring_fills_while_moving_and_hides_after(app, win):
    w = win
    bring_up(app, w)
    c = w.control
    for sp, v in zip(c.spins, (40, 10, 10)):
        sp.setValue(v)
    pump(app, 0.1)
    click_until(app, c.btn_go, lambda: c.ring_go.isVisible(), msg="Git")
    assert pump(app, 10, lambda: 20 <= c.ring_go.ring.value() <= 95)
    assert pump(app, 15, lambda: not c.ring_go.isVisible())
    assert c.ring_go.testAttribute(Qt.WA_TransparentForMouseEvents)


def test_setup_guide_draws_tick_when_a_step_completes(app, win):
    w = win
    pump(app, 0.2)
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 5, lambda: w.store.snapshot().connected)
    assert pump(app, 1, lambda: w.control.setup_tick.isVisibleTo(w.control.setup))
    assert pump(app, 1, lambda: w.control.setup_tick.progress > 0.99)


def test_tcp_trail_fades_out_after_two_seconds(app, win):
    from robot_hmi.ui import viewer3d
    w = win
    bring_up(app, w)
    w._goto(0)                                              # 3B ikiz yalnız Kontrol sayfasında çalışır
    pump(app, 0.3)
    a = list(w.store.snapshot().angles)
    a[1] = a[1] + 12 if a[1] < 40 else a[1] - 12           # omuz: uç belirgin yol alır (J1 dik duruşta ucu az kımıldatır)
    r = w.ctl.move_j(a)
    assert r.ok, r.reason
    v = w.control.viewer
    # yüklü CI'da kare seyrek gelir ve noktalar 2 sn'de söner: iz oluştuğunu görmek yeter
    assert pump(app, 5, lambda: w.store.snapshot().fsm == "MOVING")      # READY'ye bakmadan önce hareket başlamış olsun
    assert pump(app, 10, lambda: len(v._trail) >= 1)
    assert pump(app, 30, lambda: w.store.snapshot().fsm == "READY")    # %25 hızda J2 ~3.75 °/s
    assert pump(app, viewer3d.TRAIL_S + 5, lambda: len(v._trail) == 0)


# ---------------------------------------------------------------- Program
def _two_point_program(w):
    p = w.program
    p.program = Program("anim", [Step("MOVE_J", "P1", [30, 5, 5]), Step("WAIT", "Bekle", seconds=0.6),
                                 Step("MOVE_J", "P2", [0, 0, 0])])
    p.history.reset()
    p._refresh_table()
    return p


def test_program_strip_ring_and_row_pulse_while_running(app, win):
    w = win
    bring_up(app, w)
    w.speed.setValue(100)
    w._goto(1)
    p = _two_point_program(w)
    click_until(app, p.b_run, lambda: w.ctl.runner.active, msg="Başlat")
    assert pump(app, 2, lambda: p.strip.isVisible() and p.run_ring.isVisible())
    assert pump(app, 2, lambda: p._row_pulse.state() == motion.QVariantAnimation.Running)
    assert pump(app, 10, lambda: p.strip.idx >= 1 and p.run_ring.value() >= 33)
    assert pump(app, 20, lambda: not w.ctl.runner.active)
    pump(app, 0.2)
    assert not p.strip.isVisible() and not p.run_ring.isVisible()
    assert p._row_pulse.state() != motion.QVariantAnimation.Running
    p.dirty = False


def test_program_check_marks_rows_one_by_one(app, win):
    w = win
    w._goto(1)
    p = w.program
    p.program = Program("denetim", [Step("MOVE_J", "iyi", [10, 0, 0]), Step("MOVE_J", "kötü", [500, 0, 0])])
    p._refresh_table()
    p._check()
    assert p.check_marks[1] == "error" and p.check_marks[0] in ("ok", "warn")
    assert pump(app, 1, lambda: not p.table.item(1, 0).icon().isNull())
    assert not p.table.item(0, 0).icon().isNull()
    p._refresh_table()
    assert p.check_marks == {}
    p.dirty = False


def test_program_save_draws_tick(app, win):
    w = win
    w._goto(1)
    p = w.program
    p.path = os.path.join(os.environ["ROBOT_HMI_DATA"], "tik.json")
    p.program = Program("tik", [Step("WAIT", "Bekle", seconds=1.0)])
    assert p.save()
    assert p.b_save.findChildren(motion.QVariantAnimation, "fx_tick")


# ---------------------------------------------------------------- İzleme / Kayıt / Olaylar
def test_monitor_record_dot_blinks_and_counts(app, win):
    w = win
    bring_up(app, w)
    w._goto(w.index_of("monitor"))
    m = w.monitor
    QTest.mouseClick(m.b_rec, Qt.LeftButton)
    assert pump(app, 2, lambda: m._rec_blink.state() == motion.QVariantAnimation.Running)
    assert pump(app, 2.5, lambda: m.rec_time.text() in ("00:01", "00:02"))
    QTest.mouseClick(m.b_rec, Qt.LeftButton)
    assert pump(app, 1, lambda: m._rec_blink.state() != motion.QVariantAnimation.Running)
    assert m.rec_time.text() == ""


def test_record_empty_state_arm_and_load_bar(app, win):
    w = win
    w._goto(w.index_of("record"))
    page = w.record
    assert pump(app, 1, lambda: page.empty.isVisible() and page.empty.arm.running)
    path = make_recording("oturum_anim.csv", n=300)
    load_into_page(app, w, path)
    assert not page.empty.isVisible() and not page.empty.arm.running
    assert not page.load_bar.isVisible()


def test_record_slider_glows_inside_alarm_span(app, win):
    w = win
    page = load_into_page(app, w, make_recording("oturum_anim2.csv", n=300))
    page._spans = [(1.0, 2.0)]
    page._apply_position(1.5)
    assert page.slider_glow.pulsing
    page._apply_position(4.0)
    assert not page.slider_glow.pulsing


def test_events_new_rows_open_and_highlight(app, win):
    w = win
    w._goto(w.index_of("events"))
    ev = w.events_page
    pump(app, 0.2)
    w.events.add("warn", "yeni olay")
    pump(app, 0.05)
    assert ev.table.item(0, 2).text() == "yeni olay"
    assert pump(app, 1.0, lambda: ev.table.rowHeight(0) == ev.table.verticalHeader().defaultSectionSize())
    assert pump(app, 2.0, lambda: ev.table.item(0, 0).background().color().alpha() < 5)


def test_report_button_draws_tick(app, win):
    ev = win.events_page
    assert ev.save_report()
    assert ev.b_report.findChildren(motion.QVariantAnimation, "fx_tick")


# ---------------------------------------------------------------- Kalibrasyon / Ayarlar / genel
def test_calibration_step_bar_flows_and_page_slides(app, win):
    w = win
    w._goto(w.index_of("calib"))
    c = w.calib
    c.steps.setCurrentRow(0)
    pump(app, 0.3)
    c.steps.setCurrentRow(3)
    assert c.step_bar.value() == round(100 * 4 / 6)
    page = c.stack.currentWidget()
    assert pump(app, 0.15, lambda: page.pos().x() > 0)
    assert pump(app, 1.0, lambda: page.pos().x() == 0)


def test_fit_result_ring_shows_improvement(app, win):
    w = win
    bring_up(app, w)
    w._goto(w.index_of("calib"))
    pump(app, 0.3)
    p = w.calib
    m = w.ctl.model                       # önceki testler modeli değiştirmiş olabilir: gerçek ondan uzak
    truth = m.__class__(h1=m.h1, l2=m.l2, l3=m.l3 + 25.0, lateral=m.lateral - 15.0, home=m.home)
    for pose in [(0, 10, 20), (30, -20, 40), (-45, 30, -30), (60, 0, 90), (10, 45, -60), (-90, 20, 15)]:
        p._angles = pose
        for sp, v in zip(p.fit_xyz, truth.fk(list(pose)).tcp):
            sp.setValue(float(v))
        p._fit_add()
    p._fit_run()
    assert not p.fit_ring.isHidden() and p.fit_ring.value() > 90 and not p.fit_ring.isPaused()


def test_settings_save_button_pulses_while_dirty(app, win):
    st = win.settings
    win._goto(win.index_of("settings"))
    st.f["l3"].setValue(st.f["l3"].value() + 1)
    assert st.save_glow.pulsing
    st._clear_kin_dirty()
    assert not st.save_glow.pulsing


def test_firmware_done_flashes_green(app, win, tmp_path, monkeypatch):
    from robot_hmi import flasher
    from tests.test_firmware_ui import OK_LINES, prepare
    from tests.test_flasher import FakeProc
    card = prepare(win, tmp_path)
    monkeypatch.setattr(flasher, "_popen", lambda argv: FakeProc(OK_LINES))
    card.b_flash.click()
    assert pump(app, 5, lambda: not card.busy)
    assert card.done_glow.color == theme.OK_LED and not card.done_glow.isHidden()


def test_card_lifts_on_hover(app):
    c = Card("Kart")
    c.resize(200, 120)
    c.show()
    QApplication.sendEvent(c, QEvent(QEvent.Enter))
    assert pump(app, 1, lambda: c.lift > 0.99)
    QApplication.sendEvent(c, QEvent(QEvent.Leave))
    assert pump(app, 1, lambda: c.lift < 0.01)
    c.close()


def test_help_window_fades_in(app, win):
    dlg = win.show_help()
    assert pump(app, 1, lambda: dlg.windowOpacity() > 0.99)
    dlg.close()


def test_overlays_never_swallow_clicks(app):
    btn = QPushButton("Bas")
    btn.resize(160, 40)
    btn.show()
    hits = []
    btn.clicked.connect(lambda: hits.append(1))
    ring = motion.RingOverlay(btn)
    ring.set_fraction(0.5)
    glow = motion.BorderGlow(btn, theme.ACCENT)
    glow.pulse()
    pump(app, 0.05)
    QTest.mouseClick(btn, Qt.LeftButton, Qt.NoModifier, QPoint(150, 20))      # halkanın üstüne
    assert hits == [1]
    btn.close()
