"""Arayüz: ekransız (offscreen) gerçek MainWindow + MOCK ile kullanıcı senaryoları."""
import os
import time

import numpy as np
import pytest
from PySide6.QtCore import QPropertyAnimation, QAbstractAnimation, QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QCursor, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QStackedWidget, QWidget

from robot_hmi.controller import RobotController
from robot_hmi.kinematics import load_model
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.ui import theme
from robot_hmi.ui.pages.base import Ctx


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyleSheet(theme.STYLESHEET)
    return a


@pytest.fixture(autouse=True)
def no_uncaught_errors(monkeypatch):
    """Slot/olay süzgecindeki hata Qt'de testi düşürmez, yalnızca sys.excepthook'a gider.

    Uygulamada aynı kanca acil duruş gönderir; bu yüzden yakalanmayan her hata testi düşürür.
    """
    import sys
    import traceback
    errors = []
    monkeypatch.setattr(sys, "excepthook",
                        lambda et, ev, tb: errors.append("".join(traceback.format_exception(et, ev, tb))))
    yield
    assert not errors, "yakalanmayan hata (uygulamada E-STOP tetikler):\n" + errors[0]


@pytest.fixture
def win(app, monkeypatch):
    from robot_hmi.ui.main_window import MainWindow
    monkeypatch.setattr(Ctx, "confirm", lambda self, *a, **k: True)
    st, ev = RobotStateStore(), EventBuffer()
    ctl = RobotController(st, RingBuffer(), LogBuffer(), ev, load_model())
    ctl.start()
    w = MainWindow(st, ctl.ring, ctl.log, ctl, ev)
    w.resize(1280, 760)
    w.show()
    yield w
    w.program.dirty = False
    w.close()
    ctl.shutdown()


def pump(app, secs=0.1, until=None):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if until and until():
            return True
        time.sleep(0.005)
    return until() if until else True


def click_until(app, btn, until, secs=4.0, msg=""):
    """Butona, istenen durum oluşana dek basar.

    Rehber butonları yalnızca Safety Gate izin verdiğinde etkinleşir; yavaş makinede ilk tık
    buton henüz etkin değilken düşebilir ve sessizce kaybolur (yük altında kararsız testin sebebi).
    """
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if btn.isEnabled():
            QTest.mouseClick(btn, Qt.LeftButton)
        if pump(app, 0.3, until):
            return True
    assert False, msg or f"{btn.text()!r} butonu beklenen durumu üretmedi"


def bring_up(app, w):
    s = w.store.snapshot
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 5, lambda: s().has_tlm and not s().tlm_stale), "MOCK telemetrisi gelmedi"
    assert w.control.steps[1].btn.isVisible()
    click_until(app, w.control.steps[1].btn, lambda: s().enabled, msg="Motorları aç")
    pump(app, 0.1)
    click_until(app, w.control.steps[2].btn, lambda: s().homed, msg="Kol home'da")
    assert pump(app, 1, lambda: not w.control.setup.isVisible()), "rehber tamamlandı ama hâlâ görünür"


def key_seq(w, k, mods=Qt.NoModifier, target=None):
    QApplication.sendEvent(target or w, QKeyEvent(QEvent.KeyPress, k, mods))
    QApplication.sendEvent(target or w, QKeyEvent(QEvent.KeyRelease, k, mods))


def key(w, k, target=None):
    QApplication.sendEvent(target or w, QKeyEvent(QEvent.KeyPress, k, Qt.NoModifier))
    QApplication.sendEvent(target or w, QKeyEvent(QEvent.KeyRelease, k, Qt.NoModifier))


def test_full_workflow_jog_estop_clear(app, win):
    w = win
    s = w.store.snapshot
    assert s().speed_pct == 25                                          # güvenli açılış hızı
    bring_up(app, w)
    assert pump(app, 2, lambda: s().device_speed == 25)

    # dead-man jog: basılı tut -> döner, bırak -> durur
    btn = w.control.rows[0].plus
    QTest.mousePress(btn, Qt.LeftButton)
    pump(app, 0.6)
    pump(app, 3, lambda: s().angles[0] > 0.8)                         # yavaş CI: dönmeye başlayana dek tut
    QTest.mouseRelease(btn, Qt.LeftButton)
    a = s().angles[0]
    assert a > 0.5
    pump(app, 0.6)
    # %25 hızda duruş kısadır: fw0.14 ivmesiyle ~1° (%100'de ~15°). Pay, yüklü CI makinesinde bırakma
    # komutunun geç ulaşmasını kapsar (fw0.13'te ölçülen 0.82° ile 0.8° sınırı Windows runner'da kırılmıştı).
    assert abs(s().angles[0] - a) < 2.0 and s().fsm == "READY"

    # Esc: global E-STOP, alarm bandı, hareket kilitli
    key(w, Qt.Key_Escape)
    assert pump(app, 2, lambda: s().fsm == "ESTOP")
    pump(app, 0.1)
    assert w.alarmbar.isVisible() and not w.control.rows[0].plus.isEnabled()
    QTest.mouseClick(w.btn_clear, Qt.LeftButton)
    assert pump(app, 2, lambda: not s().alarms and s().fsm == "READY")
    # Bant ekran tazelemesinde (10 Hz) kapanır; yüklü CI'da sabit 0.1 s yetmeyebiliyordu.
    assert pump(app, 1, lambda: not w.alarmbar.isVisible())


def test_space_in_text_field_is_not_estop(app, win):
    w = win
    bring_up(app, w)
    w._goto(3)
    w.events_page.cmd.setFocus()
    pump(app, 0.05)
    key(w, Qt.Key_Space, w.events_page.cmd)
    pump(app, 0.2)
    assert not w.store.snapshot().alarms
    w._goto(0)
    w.setFocus()
    key(w, Qt.Key_Space)
    assert pump(app, 2, lambda: w.store.snapshot().fsm == "ESTOP")


def test_step_jog_and_movej_and_ik(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w.speed.setValue(100)
    assert pump(app, 2, lambda: s().device_speed == 100)
    w.control.jog_mode.group.button(2).click()                       # 1° adım
    QTest.mouseClick(w.control.rows[1].plus, Qt.LeftButton)
    assert pump(app, 4, lambda: abs(s().angles[1] - 1.0) < 0.05 and s().fsm == "READY")
    w.control.spins[0].setValue(5)
    # Git düğmesi önceki hareket bitince bir sonraki UI karesinde açılır; CI'da kare gecikebilir.
    assert pump(app, 2, lambda: w.control.btn_go.isEnabled())
    QTest.mouseClick(w.control.btn_go, Qt.LeftButton)
    assert pump(app, 6, lambda: abs(s().angles[0] - 5) < 0.05 and s().fsm == "READY")
    w.control.tabs.setCurrentIndex(1)
    for sp, v in zip(w.control.xyz, (200, 0, 450)):
        sp.setValue(v)
    w.control.elbow.setCurrentIndex(1)                                  # yukarı
    assert pump(app, 2, lambda: w.control.btn_ik.isEnabled())
    QTest.mouseClick(w.control.btn_ik, Qt.LeftButton)
    assert pump(app, 15, lambda: s().fsm == "READY" and
                abs(w.ctl.model.tcp(s().angles)[2] - 450) < 1 and abs(w.ctl.model.tcp(s().angles)[0] - 200) < 1)
    assert w.ctl.model.elbow_config(s().angles) == "up"


def test_floor_target_is_refused_in_ui(app, win):
    w = win
    bring_up(app, w)
    for sp, v in zip(w.control.spins, (0, 90, 90)):
        sp.setValue(v)
    pump(app, 0.1)
    assert not w.control.btn_go.isEnabled() and "zemin" in w.control.lbl_move.text().lower()


def test_program_teach_and_run(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w.speed.setValue(100)
    assert pump(app, 2, lambda: s().device_speed == 100)
    w._goto(1)
    w.program.add_current_pose()
    w.ctl.move_j([8, 4, 4])
    assert pump(app, 5, lambda: s().fsm == "READY" and abs(s().angles[0] - 8) < 0.05)
    QTest.mouseClick(w.control.btn_teach, Qt.LeftButton)
    assert len(w.program.program.steps) == 2 and w.program.dirty
    pump(app, 0.1)
    click_until(app, w.program.b_run, lambda: w.ctl.runner.active, msg="Çalıştır")
    assert pump(app, 10, lambda: not w.ctl.runner.active)
    assert w.ctl.runner.cycles == 1 and all(abs(a - b) < 0.2 for a, b in zip(s().angles, (8, 4, 4)))
    path = os.path.join(os.environ["ROBOT_HMI_DATA"], "prog_test.json")
    w.program.path = path
    assert w.program.save() and not w.program.dirty and os.path.exists(path)


def test_settings_save_applies_model(app, win):
    w = win
    w._goto(4)
    w.settings.f["l3"].setValue(175)
    w.settings._save()
    pump(app, 0.05)
    assert w.ctl.model.l3 == 175 and w.control.viewer.model.l3 == 175
    assert load_model().l3 == 175                                       # kullanıcı dosyasından okunur
    w.settings._load(type(w.ctl.model)())
    w.settings._save()


def test_disconnect_is_graceful_and_hidden_page_releases_jog(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    btn = w.control.rows[0].plus
    QTest.mousePress(btn, Qt.LeftButton)
    pump(app, 0.2)
    w._goto(2)                                                          # sayfa değişti: jog bırakılmalı
    assert not btn.holding
    w._goto(0)
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 3, lambda: not s().connected)
    assert not s().alarms


def test_all_pages_render(app, win):
    w = win
    bring_up(app, w)
    for i in range(5):
        w._goto(i)
        pump(app, 0.15)
        img = w.grab()
        assert not img.isNull() and img.width() == w.width()


def test_home_at_jogged_pose_is_kept(app, win):
    """Kullanıcı hatası: eğik pozda sıfırlayınca kol dik poza atlıyordu."""
    w = win
    s = w.store.snapshot
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 3, lambda: s().has_tlm and not s().tlm_stale)
    w.speed.setValue(100)
    w.ctl.set_enable(True)
    assert pump(app, 2, lambda: s().enabled and s().device_speed == 100)
    btn = w.control.rows[1].plus                                        # referans yokken J2'yi eğ
    QTest.mousePress(btn, Qt.LeftButton)
    # Sabit 1.5 sn yük altında yetmiyordu: arayüz takılınca jog tikleri 150 ms TTL'yi kaçırıp kol
    # her seferinde S rampasıyla sıfırdan kalkıyor (Windows CI'da 0.5–2.7°). Eğim oluşana dek tut.
    pump(app, 1.5)                      # normal hızda eskisi gibi ~15° (sonraki testler bu home'la başlar)
    assert pump(app, 6.5, lambda: s().angles[1] > 6), f"jog yürümedi: {s().angles}"
    QTest.mouseRelease(btn, Qt.LeftButton)
    # fw0.14 ivmesiyle J2 %100'de (15 °/s) bırakınca ~1.1 s'de durur (+ jog TTL); duruş bitmeden ZERO -> BUSY
    pump(app, 1.8)
    assert pump(app, 4, lambda: s().fsm != "JOGGING")
    pump(app, 0.2)
    pose = s().angles
    assert pose[1] > 5
    tcp = w.ctl.model.tcp(pose)
    assert not w.control.btn_zero.isEnabled()                            # tek yer: rehber
    QTest.mouseClick(w.control.steps[2].btn2, Qt.LeftButton)            # Burayı home yap
    assert pump(app, 2, lambda: s().homed)
    pump(app, 0.3)
    assert all(abs(a - b) < 0.02 for a, b in zip(s().angles, pose))     # dik poza atlamaz
    assert abs(w.ctl.model.tcp(s().angles) - tcp).max() < 0.5
    assert all(abs(a - b) < 0.02 for a, b in zip(load_model().home, pose))      # kalıcı
    assert not w.control.btn_home.isEnabled()                            # zaten home'da
    assert abs(w.control.spins[1].value() - pose[1]) < 0.06              # hedef de bu poza gelir

    w.ctl.move_j([10, 0, 0])
    assert pump(app, 6, lambda: s().fsm == "READY" and abs(s().angles[0] - 10) < 0.05)
    assert pump(app, 2, lambda: w.control.btn_home.isEnabled())       # düğme bir sonraki karede açılır
    QTest.mouseClick(w.control.btn_home, Qt.LeftButton)                 # home = kaydedilen eğik poz
    assert pump(app, 6, lambda: s().fsm == "READY" and all(abs(a - b) < 0.05 for a, b in zip(s().angles, pose)))

    # Ayarlar'ı kaydetmek home'u silmez
    w.settings._save()
    assert abs(load_model().home[1] - pose[1]) < 0.02

    # Cihaz yeniden açıldı, sayaç 0'dan başlar: "kol kayıtlı home pozunda" seçilir
    w.ctl.set_enable(False)
    assert pump(app, 2, lambda: not s().homed)
    w.ctl._transport.reboot()
    assert pump(app, 2, lambda: s().latched)
    w.ctl.clear_fault()
    assert pump(app, 2, lambda: not s().latched and abs(s().angles[1]) < 0.01)
    w.ctl.set_enable(True)
    assert pump(app, 2, lambda: s().enabled)
    assert pump(app, 2, lambda: w.control.steps[2].btn.isEnabled())       # düğme bir sonraki karede açılır
    QTest.mouseClick(w.control.steps[2].btn, Qt.LeftButton)             # Kol home'da
    assert pump(app, 2, lambda: s().homed and abs(s().angles[1] - pose[1]) < 0.02)

    # Referans varken tek tık: yalnızca kaydeder, referansa dokunmaz
    w.ctl.move_j([5, 5, 5])
    assert pump(app, 6, lambda: s().fsm == "READY" and abs(s().angles[0] - 5) < 0.05)
    assert pump(app, 2, lambda: w.control.btn_zero.isEnabled())       # düğme bir sonraki karede açılır
    QTest.mouseClick(w.control.btn_zero, Qt.LeftButton)
    assert all(abs(a - 5) < 0.06 for a in load_model().home) and s().homed
    w.settings._reset_home()
    assert load_model().home == (0.0, 0.0, 0.0)


def test_xyz_jog_and_move_l_from_ui(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w.speed.setValue(100)
    assert pump(app, 2, lambda: s().device_speed == 100)
    w.control.jog_frame.group.button(1).click()
    # Buton durumları arayüz zamanlayıcısında güncellenir: yavaş CI'da sabit bekleme yetmiyordu
    assert pump(app, 2, lambda: w.control.cart_rows[0].isVisible() and not w.control.rows[0].isVisible())
    # Bilekli kolda (1.13.0) dik duruş tekil değil: J6 ekseni J4'ten 66 mm kaçık, J3 -> TCP doğrusu 9° bükük
    assert pump(app, 2, lambda: w.control.cart_rows[0].plus.isEnabled())                              # dik duruş
    w.ctl.move_j([0, 20, 60])
    assert pump(app, 8, lambda: s().fsm == "READY" and abs(s().angles[2] - 60) < 0.05)
    pump(app, 0.15)
    z0 = w.ctl.model.tcp(s().angles)[2]
    btn = w.control.cart_rows[2].plus
    QTest.mousePress(btn, Qt.LeftButton)
    pump(app, 0.8)
    assert pump(app, 5.2, lambda: w.ctl.model.tcp(s().angles)[2] - z0 > 12)  # yük altında da yol alsın
    QTest.mouseRelease(btn, Qt.LeftButton)
    assert pump(app, 3, lambda: s().fsm == "READY")
    p = w.ctl.model.tcp(s().angles)
    assert p[2] - z0 > 10
    w.control.jog_mode.group.button(2).click()                          # 5 mm adım
    pump(app, 0.15)
    QTest.mouseClick(w.control.cart_rows[0].minus, Qt.LeftButton)
    assert pump(app, 4, lambda: s().fsm == "READY" and not s().loading
                and abs(w.ctl.model.tcp(s().angles)[0] - (p[0] - 5)) < 0.2)
    # Düz çizgi denemesi bilinen duruştan: basılı jog yavaş CI'da değişken yol alıp kolu limite yaklaştırıyordu
    w.ctl.move_j([0, 20, 60])
    assert pump(app, 8, lambda: s().fsm == "READY" and abs(s().angles[2] - 60) < 0.05)
    pump(app, 0.15)
    w.control.tabs.setCurrentIndex(1)
    w.control._copy_tcp()
    w.control.motion.setCurrentIndex(1)
    w.control.xyz[1].setValue(60)
    # Önizleme 120 ms gecikmeli: yük altında sabit 0.3 sn yetmiyor, sekme açılışındaki (0, 0, 0) notu kalıyordu
    assert pump(app, 3, lambda: "Düz çizgi" in w.control.lbl_ik.text()), w.control.lbl_ik.text()
    QTest.mouseClick(w.control.btn_ik, Qt.LeftButton)
    assert pump(app, 8, lambda: s().fsm == "READY" and not s().loading
                and abs(w.ctl.model.tcp(s().angles)[1] - 60) < 0.2)


def test_program_undo_redo_covers_every_edit(app, win):
    """Program sayfasındaki her düzenleme geri alınabilmeli ve yinelenebilmeli."""
    from robot_hmi.program import Step

    w = win
    p = w.program
    w._goto(1)
    p.new()
    pump(app, 0.1)
    assert not p.dirty and not p.history.can_undo
    assert not p.b_undo.isEnabled() and not p.b_redo.isEnabled()       # yapılacak bir şey yok

    # ekle, ekle, bekleme ekle
    p._insert(Step("MOVE_J", "P1", angles=[1.0, 2.0, 3.0]))
    p._insert(Step("MOVE_J", "P2", angles=[4.0, 5.0, 6.0]))
    QTest.mouseClick(p.b_wait, Qt.LeftButton)
    names = lambda: [s.name for s in p.program.steps]
    assert names() == ["P1", "P2", "Bekle"] and p.dirty

    # sırala, düzenle, sil
    p.table.selectRow(2)
    QTest.mouseClick(p.b_up, Qt.LeftButton)
    assert names() == ["P1", "Bekle", "P2"]
    p.table.selectRow(0)
    p.e_name.setText("Başlangıç")
    p.e_ang[0].setValue(9.0)
    p._apply_edit()
    assert names() == ["Başlangıç", "Bekle", "P2"] and p.program.steps[0].angles[0] == 9.0
    p.table.selectRow(1)
    QTest.mouseClick(p.b_del, Qt.LeftButton)
    assert names() == ["Başlangıç", "P2"]
    assert pump(app, 2, lambda: p.b_undo.isEnabled() and not p.b_redo.isEnabled())
    assert "silindi" in p.b_undo.toolTip(), p.b_undo.toolTip()

    # altı adım da tek tek geri alınır
    for expected in (["Başlangıç", "Bekle", "P2"], ["P1", "Bekle", "P2"], ["P1", "P2", "Bekle"],
                     ["P1", "P2"], ["P1"], []):
        assert p.history.can_undo, expected
        p.undo()
        assert names() == expected, expected
    assert not p.history.can_undo and not p.dirty           # başlangıç durumu = kaydedilmiş durum
    assert p.program.steps == [] and p.table.rowCount() == 0
    pump(app, 0.1)
    assert not p.b_undo.isEnabled() and p.b_redo.isEnabled()

    # hepsi yinelenir
    for _ in range(6):
        assert p.history.can_redo
        p.redo()
    assert names() == ["Başlangıç", "P2"] and p.program.steps[0].angles[0] == 9.0
    assert not p.history.can_redo

    # kaydetmek "değişiklik var" işaretini sıfırlar, geri almak geri getirir
    path = os.path.join(os.environ["ROBOT_HMI_DATA"], "undo_test.json")
    p.path = path
    assert p.save() and not p.dirty
    p.undo()
    assert p.dirty
    p.redo()
    assert not p.dirty
    p.new()


def test_program_undo_shortcut_only_on_program_page(app, win):
    from robot_hmi.program import Step

    w = win
    p = w.program
    w._goto(1)
    p.new()
    p._insert(Step("MOVE_J", "P1", angles=[0.0, 0.0, 0.0]))
    assert len(p.program.steps) == 1

    w._goto(0)                                              # Kontrol sayfası: kısayol program'a dokunmamalı
    key_seq(w, Qt.Key_Z, Qt.ControlModifier)
    pump(app, 0.1)
    assert len(p.program.steps) == 1

    w._goto(1)
    key_seq(w, Qt.Key_Z, Qt.ControlModifier)
    assert pump(app, 1, lambda: len(p.program.steps) == 0)
    key_seq(w, Qt.Key_Y, Qt.ControlModifier)
    assert pump(app, 1, lambda: len(p.program.steps) == 1)
    p.new()


def test_program_edits_blocked_while_running(app, win):
    """Program çalışırken düzenleme ve geri alma yığına dokunmamalı."""
    from robot_hmi.program import Program, Step

    w = win
    s = w.store.snapshot
    bring_up(app, w)
    p = w.program
    w._goto(1)
    p.new()
    p.program = Program("koş", [Step("MOVE_J", "P1", angles=[2.0, 1.0, 1.0]),
                                Step("MOVE_J", "P2", angles=[0.0, 0.0, 0.0])])
    p._refresh_table()
    assert w.ctl.runner.start(p.program, "loop") is None
    assert pump(app, 2, lambda: w.ctl.runner.active)
    p.table.selectRow(0)
    QTest.mouseClick(p.b_del, Qt.LeftButton)
    p.undo()
    assert len(p.program.steps) == 2 and not p.history.can_undo
    w.ctl.stop()
    assert pump(app, 2, lambda: not w.ctl.runner.active)
    p.new()


def test_power_cut_offers_last_pose_button(app, win):
    """Güç kesintisinden sonra Kontrol sayfasında tek tık: cihazdaki son poza referans."""
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    assert not w.control.btn_last.isVisible()                          # referans varken gizli
    w.control.rows[0].plus.click()                                     # 0.1° adım jog
    pump(app, 0.5)
    pose = s().angles
    w.ctl.transport.reboot()                                           # ESP32 enerjisi kesildi
    assert pump(app, 3, lambda: s().last_pose is not None), "LAST satırı işlenmedi"
    QTest.mouseClick(w.btn_clear, Qt.LeftButton)                       # DEVICE_RESET alarmı
    assert pump(app, 2, lambda: not s().latched)
    click_until(app, w.control.steps[1].btn, lambda: s().enabled, msg="Motorları aç")
    pump(app, 0.2)
    assert w.control.btn_last.isVisible() and "°" in w.control.btn_last.text()
    click_until(app, w.control.btn_last, lambda: s().homed, msg="Son poza referans al")
    assert max(abs(a - b) for a, b in zip(s().angles, pose)) < 0.3
    pump(app, 0.2)
    assert not w.control.btn_last.isVisible()


def test_driver_fault_shows_code_and_remedy(app, win):
    """Sürücü/motor hatası: alarm bandında kod + ne yapmalı, Olaylar sayfasında çözüm satırı."""
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w.ctl.set_speed(100)
    assert pump(app, 2, lambda: s().device_speed == 100)
    w.ctl.transport.freeze(0)                                          # J1 motoru sıkıştı
    w.control.spins[0].setValue(30.0)
    pump(app, 0.2)
    click_until(app, w.control.btn_go, lambda: s().fsm == "MOVING", msg="MoveJ")
    assert pump(app, 8, lambda: s().fsm == "FAULT_DRV"), s().fsm
    pump(app, 0.2)
    assert w.alarmbar.isVisible() and "E403" in w.alarm_text.text()
    assert "24 V" in w.alarm_text.text()                               # çözüm metni bandın içinde
    w._goto(3)
    pump(app, 0.3)
    assert "Ne yapmalı" in w.events_page.alarms.item(0).text()
    assert not w.control.rows[0].plus.isEnabled()                      # hareket kilitli
    w.ctl.transport.freeze(0, False)
    QTest.mouseClick(w.btn_clear, Qt.LeftButton)
    assert pump(app, 2, lambda: not s().alarms and s().fsm == "NEEDS_HOME")


# ------------------------------------------------------------------ yerleşim (13 Ara 2026)
def _pos(wdg, ref):
    return wdg.mapTo(ref, QPoint(0, 0))


def _px(card, wdg, x, y):
    """`wdg` içindeki (x, y) noktasının, kart çizildiğinde aldığı renk."""
    return card.grab().toImage().pixelColor(wdg.mapTo(card, QPoint(x, y))).name()


def _on_card_surface(card, wdg, x, y) -> bool:
    """`wdg` içindeki nokta kartın kendi (cam) yüzeyiyle aynı renkte mi?

    Kart yarı saydam ve dikey degrade: karşılaştırma aynı yükseklikte, kartın sol iç
    kenarına yakın bir noktayla yapılır (pencere zemini görünürse fark büyür)."""
    img = card.grab().toImage()
    p = wdg.mapTo(card, QPoint(x, y))
    a = img.pixelColor(p)
    b = img.pixelColor(theme.SHADOW + theme.SPACE_1, p.y())
    return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue())) <= 6


def test_control_driver_card_above_jog_and_target_tabs_on_card_background(app, win):
    w = win
    w.resize(1600, 1000)            # normal yoğunluk: kısa ekranda kurulum sırasında Hedefe git gizlenir
    w._goto(0)
    pump(app, 0.3)
    c = w.control
    assert _pos(c.btn_enable, w).y() < _pos(c.rows[0], w).y()          # Sürücü, Jog'un üstünde
    card = c.tabs.parentWidget()
    stack = c.tabs.findChild(QStackedWidget)
    # sekme sayfasının üst boşluğu kartın kendi rengi olmalı (eskiden pencere zemini: koyu blok)
    assert _on_card_surface(card, stack, stack.width() // 2, 3)


def test_program_preview_left_steps_right_editor_bottom_right(app, win):
    w = win
    # Sağ sütunun içerik genişliği ~590 px: en dar pencerede (1280) iki taraf yaklaşık eşit,
    # kullanılan Full HD pencerede artan genişliğin tamamı önizlemeye gider.
    w.resize(1600, 900)
    w._goto(1)
    pump(app, 0.5)
    p = w.program
    steps = p.table.parentWidget()
    assert _pos(p.viewer, w).x() + p.viewer.width() <= _pos(steps, w).x()   # önizleme solda
    assert p.viewer.width() > steps.width()                                  # ve en büyük alan
    assert _pos(steps, w).y() < _pos(p.ed_card, w).y()                       # seçili adım altta
    ed = p.editor
    assert _on_card_surface(p.ed_card, ed, ed.width() - 3, ed.height() - 3)


def test_speed_bar_animates_and_keeps_slider_api(app, win):
    w = win
    bar = w.speed
    assert bar.width() >= 200
    bar.setValue(40)
    pump(app, 0.4)
    bar.setValue(90)
    # Yolda: kayarak gidiyor. Ara değer zamanla değil animasyonun ortasına sarılarak denetlenir;
    # CI'da tek bir yavaş kare 220 ms'lik animasyonu baştan sona atlatabiliyordu.
    assert bar._val_anim.state() == QAbstractAnimation.Running
    bar._val_anim.setCurrentTime(bar._val_anim.duration() // 2)
    assert 41 < bar.shown_value() < 89
    assert pump(app, 1.0, lambda: abs(bar.shown_value() - 90) < 0.01)
    assert w.lbl_speed.text().startswith("%90")
    assert bar._fill_color(90).name() == QColor(theme.WARN).name()
    assert bar._fill_color(40).name() == QColor(theme.ACCENT).name()
    # tıklanan noktaya gider (5'lik adıma yuvarlanır)
    QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(int(bar._x_of(60)), bar.height() // 2))
    assert bar.value() == 60


# ------------------------------------------------------------------ efektler
def test_button_glow_fades_in_and_is_removed_after_leave(app, win):
    from robot_hmi.ui import fx
    btn = QPushButton("Dene", win)
    btn.setObjectName("primary")
    btn.show()
    # İmleç gerçekten düğmenin üstünde olsun: yoksa işletim sistemi (Windows CI) imlecin gerçek
    # yerine göre kendi Leave olayını gönderip yapay Enter'ın başlattığı parlamayı geri çeviriyordu.
    QCursor.setPos(btn.mapToGlobal(btn.rect().center()))
    pump(app, 0.1)
    QApplication.sendEvent(btn, QEvent(QEvent.Enter))
    eff = fx.ButtonGlow.effect(btn, create=False)
    assert eff is not None
    assert pump(app, 1.0, lambda: float(eff.property("lvl")) > 0.99)
    assert eff.color().alpha() > 100
    QApplication.sendEvent(btn, QEvent(QEvent.Leave))
    assert pump(app, 1.0, lambda: btn.graphicsEffect() is None)       # boşta efekt kalmaz


def test_safety_buttons_never_get_effects(app, win):
    for b in (win.btn_estop, win.btn_stop, win.control.rows[0].plus):
        QApplication.sendEvent(b, QEvent(QEvent.Enter))
        pump(app, 0.05)
        assert b.graphicsEffect() is None, b.objectName()


def test_page_switch_slides_in_and_settles(app, win):
    w = win
    w._goto(0)
    pump(app, 0.4)
    w._goto(1)
    page = w.stack.currentWidget()
    # Kayma animasyonu kuruldu mu: konumu örneklemek yavaş makinede tutmuyordu (ilk kare animasyon
    # süresinden geç gelince sayfa doğrudan yerinde çizilir; Windows CI'da hep 0 okundu).
    from PySide6.QtCore import QPropertyAnimation
    anim = page.findChild(QPropertyAnimation, "fx_slide")
    assert anim is not None and anim.startValue().x() > anim.endValue().x()   # sağdan kayarak giriyor
    assert pump(app, 1.0, lambda: page.pos().x() == 0)                  # ve tam yerine oturuyor


def test_button_pulse_twice_raises_nothing(app, win):
    """Aynı butona ikinci basış (ör. Bağlan): v1.9.0.16'da efekt TypeError atıyor, kanca E-STOP gönderiyordu."""
    from robot_hmi.ui import fx
    glow = fx.install(app)
    btn = win.btn_connect
    glow.pulse(btn)
    pump(app, 0.5)                       # ilk nabız bitsin: ikincisi bitmiş animasyonu yeniden kurar
    glow.pulse(btn)
    pump(app, 0.05)
    glow.animate(btn, 0.0, 50)
    pump(app, 0.3)
    glow.pulse(btn)
    pump(app, 0.5)
    sb = win.speed
    sb._animate_to(80)
    sb._animate_to(20)
    pump(app, 0.4)


# ------------------------------------------------------------------ gripper (fw0.11)
def test_gripper_card_drives_mock_gripper(app, win):
    w = win
    s = w.store.snapshot
    card = w.control.grip_card
    pump(app, 0.2)
    assert card.isVisible()                                             # bağlı değilken de yerinde
    assert not any(b.isEnabled() for b in w.control.grip_buttons)       # ama pasif
    assert w.control.grip_state.text() == "bağlı değil"
    bring_up(app, w)
    assert pump(app, 2, lambda: s().has_gripper and w.control.btn_grip_open.isEnabled()), \
        "MOCK gripper'ı kart sürmedi"
    QTest.mouseClick(w.control.btn_grip_open, Qt.LeftButton)
    assert pump(app, 3, lambda: s().gripper == 100 and s().grip_state == "H")
    # Tut: basılıyken yavaş kapanır, bırakınca o açıklıkta durur (nesneyi ezmez)
    assert pump(app, 2, lambda: w.control.btn_grip_touch.isEnabled())   # ekran 10 Hz yenilenir
    QTest.mousePress(w.control.btn_grip_touch, Qt.LeftButton)
    pump(app, 1.0)
    QTest.mouseRelease(w.control.btn_grip_touch, Qt.LeftButton)
    assert pump(app, 2, lambda: s().grip_state == "H")
    held = s().gripper
    assert 70 <= held < 100
    pump(app, 0.4)
    assert s().gripper == held and "°" in w.control.grip_state.text()
    QTest.mouseClick(w.control.btn_grip_close, Qt.LeftButton)
    assert pump(app, 4, lambda: s().gripper == 0 and s().grip_state == "H")
    key(w, Qt.Key_Escape)                                               # E-STOP: gripper tutar, Bırak açık
    assert pump(app, 2, lambda: s().fsm == "ESTOP")
    # düğmeler arayüz zamanlayıcısında güncellenir: yavaş CI'da 0.1 sn yetmiyordu
    assert pump(app, 2, lambda: not w.control.btn_grip_open.isEnabled() and w.control.btn_grip_off.isEnabled())
    QTest.mouseClick(w.control.btn_grip_off, Qt.LeftButton)
    assert pump(app, 2, lambda: s().grip_state == "R")
    QTest.mouseClick(w.btn_clear, Qt.LeftButton)
    assert pump(app, 2, lambda: s().fsm == "READY")


def test_gripper_buttons_same_size_no_slider(app, win):
    """Gripper kartı: kaydırıcı yok, dört düğme (Aç · Tut · Kapat · Bırak) tek sırada ve aynı boyda."""
    from PySide6.QtWidgets import QSlider
    w = win
    bring_up(app, w)
    card = w.control.grip_card
    assert pump(app, 2, lambda: card.isVisible())
    pump(app, 0.1)
    assert not card.findChildren(QSlider)
    btns = w.control.grip_buttons
    assert [b.text() for b in btns] == ["Aç", "Tut", "Kapat", "Bırak"]
    sizes = [(b.width(), b.height()) for b in btns]
    assert max(b.width() for b in btns) - min(b.width() for b in btns) <= 1, sizes
    assert len({b.height() for b in btns}) == 1, sizes
    assert len({b.y() for b in btns}) == 1                              # tek sıra
    assert not any(sl.isVisible() for sl in w.control.findChildren(QSlider))  # Kontrol'de kaydırıcı yok


def test_gripper_card_disabled_without_gripper(app, win, monkeypatch):
    from robot_hmi.transport import MockRobotTransport
    from robot_hmi.ui import main_window

    class NoGripper(MockRobotTransport):
        def __init__(self, *a, **k):
            super().__init__()

    monkeypatch.setattr(main_window, "MockRobotTransport", NoGripper)
    w = win
    bring_up(app, w)
    pump(app, 0.3)
    c = w.control
    assert not w.store.snapshot().has_gripper and c.grip_card.isVisible()   # kart yerinde kalır
    assert not any(b.isEnabled() for b in c.grip_buttons) and c.grip_state.text() == "yok"
    assert "sürmüyor" in c.grip_hint.text()
    w._goto(w.pages.index(w.settings))                                  # sayfa yalnız görünürken yenilenir
    assert pump(app, 2, lambda: "gripper yok" in w.settings.lbl_grip.text())


def test_program_gripper_step_edit_and_run(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w.speed.setValue(100)
    w._goto(1)
    p = w.program
    QTest.mouseClick(p.b_grip, Qt.LeftButton)                          # gripper serbest: varsayılan Kapat
    assert [st.type for st in p.program.steps] == ["GRIPPER"] and p.program.steps[0].grip == 0
    p.table.selectRow(0)
    pump(app, 0.05)
    assert p.editor.currentIndex() == 3
    p.g_pct.setValue(60)
    p._apply_edit()
    assert p.program.steps[0].grip == 60 and "Gripper %60 açık" in p.table.item(0, 3).text()
    click_until(app, p.b_run, lambda: w.ctl.runner.active, msg="Çalıştır")
    assert pump(app, 8, lambda: not w.ctl.runner.active)
    assert w.ctl.runner.cycles == 1 and s().gripper == 60
    # öğretme: gripper'ın şu anki açıklığı (ör. Tut ile nesneye kapanmış) yeni adıma yazılır
    assert pump(app, 2, lambda: p.b_grip.isEnabled())                 # düğmeler program bitince açılır
    p.table.selectRow(0)
    QTest.mouseClick(p.b_grip, Qt.LeftButton)
    assert len(p.program.steps) == 2 and p.program.steps[1].grip == 60 and p.program.steps[1].name == "Tut"


def test_settings_gripper_calibration_saved(app, win):
    w = win
    bring_up(app, w)
    w._goto(w.pages.index(w.settings))
    from robot_hmi.config import GRIPPER_CLOSED_DEG, GRIPPER_OPEN_DEG, grip_deg_to_us
    assert (w.settings.sp_grip_closed.value(), w.settings.sp_grip_open.value()) == (175, 40)   # MG90S açıları
    w.settings.sp_grip_closed.setValue(170)
    w.settings.sp_grip_open.setValue(45)
    assert "2294 µs" in w.settings.lbl_grip_us.text()
    w.settings._grip_apply()
    assert w.ctl.grip_cal == (grip_deg_to_us(170), grip_deg_to_us(45))
    m = w.mock_transport()
    assert m is not None and pump(app, 2, lambda: m._grip_cal == w.ctl.grip_cal)
    w.settings.sp_grip_closed.setValue(GRIPPER_CLOSED_DEG)
    w.settings.sp_grip_open.setValue(GRIPPER_OPEN_DEG)
    w.settings._grip_apply()


# ------------------------------------------------------------------ J4 bilek (fw0.12)
def test_j4_jog_row_drives_mock_j4(app, win):
    """J4, Jog kartında J1–J3 gibi bir satır: basılı tut, adım, J4 0°, J4 bırak."""
    w = win
    s = w.store.snapshot
    c = w.control
    row = c.j4_row
    pump(app, 0.2)
    assert row.isVisible() and not row.plus.isEnabled() and not c.btn_j4_zero.isEnabled()  # bağlı değil: pasif
    assert not hasattr(c, "j4_card") and not hasattr(c, "j4_slider")     # ayrı J4 kartı ve kaydırıcı yok
    bring_up(app, w)
    w.speed.setValue(100)
    assert pump(app, 2, lambda: s().has_j4 and c.btn_j4_zero.isEnabled()), "MOCK J4'ü Jog satırında sürmedi"
    assert c.rows[-1].y() < row.y()                                     # J3'ün altında
    assert s().j4 is None and s().j4_state == "R"                       # açılışta serbest
    assert (row.joint.min_deg, row.joint.max_deg) == (-90, 90)
    assert row.readout.text() == "—" and "serbest" in row.limit_note.text()
    assert not row.plus.isEnabled()                                     # konum bilinmeden jog yok
    QTest.mouseClick(c.btn_j4_zero, Qt.LeftButton)
    assert pump(app, 3, lambda: s().j4 == 0 and s().j4_state == "H")
    c.jog_mode.group.button(3).click()                                  # 5° adım
    assert pump(app, 2, lambda: row.plus.isEnabled())
    QTest.mouseClick(row.plus, Qt.LeftButton)
    assert pump(app, 3, lambda: s().j4 == 5 and s().j4_state == "H")
    assert pump(app, 1, lambda: row.readout.text() == "+5.00°")
    QTest.mouseClick(row.minus, Qt.LeftButton)
    QTest.mouseClick(row.minus, Qt.LeftButton)
    assert pump(app, 4, lambda: s().j4 == -5 and s().j4_state == "H")
    c.jog_mode.group.button(0).click()                                  # basılı tut
    w.ctl.j4_move(30)
    assert pump(app, 3, lambda: s().j4 == 30 and s().j4_state == "H")
    QTest.mousePress(row.plus, Qt.LeftButton)                           # basılı tut: artı yönde döner
    pump(app, 0.6)
    QTest.mouseRelease(row.plus, Qt.LeftButton)
    assert pump(app, 2, lambda: s().j4_state == "H")
    pump(app, 0.3)                      # yavaş CI'da son telemetri "H"den sonra gelebiliyor
    held = s().j4
    assert 30 < held <= 90
    pump(app, 0.4)
    assert s().j4 == held                                               # dead-man: bırakınca durdu
    QTest.mouseClick(w.control.btn_j4_zero, Qt.LeftButton)
    assert pump(app, 4, lambda: s().j4 == 0 and s().j4_state == "H")
    w.ctl.j4_move(-45)
    pump(app, 0.2)
    key(w, Qt.Key_Escape)                                               # E-STOP: J4 bulunduğu açıda tutar
    assert pump(app, 2, lambda: s().fsm == "ESTOP")
    pump(app, 0.3)
    frozen = s().j4
    pump(app, 0.4)
    assert s().j4 == frozen and s().j4_state == "H"
    assert not row.plus.isEnabled() and not w.control.btn_j4_zero.isEnabled()
    assert w.control.btn_j4_off.isEnabled()
    QTest.mouseClick(w.control.btn_j4_off, Qt.LeftButton)
    assert pump(app, 2, lambda: s().j4_state == "R" and s().j4 is None)
    QTest.mouseClick(w.btn_clear, Qt.LeftButton)
    assert pump(app, 2, lambda: s().fsm == "READY")
    c.jog_frame.group.button(1).click()                                 # XYZ çerçevesinde J4 satırı yok
    assert pump(app, 1, lambda: not row.isVisible())
    c.jog_frame.group.button(0).click()
    assert pump(app, 1, lambda: row.isVisible())


def test_simulation_shows_and_drives_j5_j6(app, win):
    """MOCK (simülasyon) 6 eksen bilek profiliyle açılır: J5/J6 satırları ve düğmeleri görünür, kolu sürer."""
    w = win
    s = w.store.snapshot
    c = w.control
    pump(app, 0.2)
    assert not any(r.isVisible() for r in c.wr_rows.values())          # bağlı değilken gizli
    bring_up(app, w)
    w.speed.setValue(100)
    assert pump(app, 2, lambda: s().has_j56 and all(r.isVisible() for r in c.wr_rows.values())), \
        "simülasyonda J5/J6 satırları görünmedi"
    assert c.wr_bar.isVisible() and c.btn_wr_zero.isVisible() and c.btn_wr_off.isVisible()
    assert c.j4_row.y() < c.wr_rows[5].y() < c.wr_rows[6].y()          # J4'ün altında, sırayla
    assert (c.wr_rows[5].joint.name, c.wr_rows[6].joint.name) == ("Bilek eğ.", "Bilek dön.")
    assert s().j5_state == "R" and s().j6_state == "R"                 # açılışta serbest
    assert pump(app, 2, lambda: c.btn_wr_zero.isEnabled())
    QTest.mouseClick(c.btn_wr_zero, Qt.LeftButton)
    assert pump(app, 4, lambda: s().j5 == 0 and s().j6 == 0 and s().j5_state == "H" and s().j6_state == "H")
    c.jog_mode.group.button(3).click()                                  # 5° adım
    row5 = c.wr_rows[5]
    assert pump(app, 2, lambda: row5.plus.isEnabled())
    QTest.mouseClick(row5.plus, Qt.LeftButton)
    assert pump(app, 3, lambda: s().j5 == 5 and s().j5_state == "H")
    assert pump(app, 1, lambda: row5.readout.text() == "+5.00°")
    assert pump(app, 1, lambda: c.viewer.wrist_deg[1] == 5)              # 3B ikizde bilek döner
    row6 = c.wr_rows[6]
    QTest.mouseClick(row6.minus, Qt.LeftButton)
    assert pump(app, 3, lambda: s().j6 == -5 and s().j6_state == "H")
    assert pump(app, 2, lambda: c.btn_wr_off.isEnabled())
    QTest.mouseClick(c.btn_wr_off, Qt.LeftButton)
    assert pump(app, 2, lambda: s().j5_state == "R" and s().j6_state == "R")
    c.jog_frame.group.button(1).click()                                 # XYZ çerçevesinde J5/J6 satırı yok
    assert pump(app, 1, lambda: not any(r.isVisible() for r in c.wr_rows.values()))


def test_j4_card_hidden_without_j4(app, win, monkeypatch):
    from robot_hmi.transport import MockRobotTransport
    from robot_hmi.ui import main_window

    class GripperOnly(MockRobotTransport):
        def __init__(self, *a, **k):
            super().__init__(gripper=True)

    monkeypatch.setattr(main_window, "MockRobotTransport", GripperOnly)
    w = win
    bring_up(app, w)
    pump(app, 0.3)
    assert w.store.snapshot().has_gripper and not w.store.snapshot().has_j4
    c = w.control
    assert c.j4_row.isVisible() and c.j4_bar.isVisible()                # satır yerinde kalır, pasif
    assert not any(b.isEnabled() for b in (c.j4_row.minus, c.j4_row.plus, c.btn_j4_zero, c.btn_j4_off))
    assert not w.ctl.j4_move(10).ok


def test_settings_j4_calibration_saved(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    assert pump(app, 2, lambda: s().has_j4)
    w._goto(w.pages.index(w.settings))
    st = w.settings
    assert (st.sp_j4_center.value(), st.sp_j4_min.value(), st.sp_j4_max.value()) == (1500, -90, 90)
    st.sp_j4_center.setValue(1520)
    st.sp_j4_min.setValue(-60)
    st.sp_j4_max.setValue(75)
    st._j4_apply()
    assert w.ctl.j4_cal == (1520, -60, 75) and w.ctl.j4_limits == (-60.0, 75.0)
    m = w.mock_transport()
    assert m is not None and pump(app, 2, lambda: m._j4_center == 1520)
    w._goto(0)
    row = w.control.j4_row
    assert pump(app, 2, lambda: (row.joint.min_deg, row.joint.max_deg) == (-60, 75))
    assert (row.lo_lbl.text(), row.hi_lbl.text()) == ("-60°", "+75°")
    assert not w.ctl.j4_move(80).ok                                     # yeni sınırın dışı
    st.sp_j4_center.setValue(1500)
    st.sp_j4_min.setValue(-90)
    st.sp_j4_max.setValue(90)
    st._j4_apply()


def test_program_j4_step_edit_and_run(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w.speed.setValue(100)
    w._goto(1)
    p = w.program
    QTest.mouseClick(p.b_j4, Qt.LeftButton)                            # J4 serbest: varsayılan 0°
    assert [st.type for st in p.program.steps] == ["J4"] and p.program.steps[0].j4 == 0
    p.table.selectRow(0)
    pump(app, 0.05)
    assert p.editor.currentIndex() == 4
    p.j_deg.setValue(40)
    p._apply_edit()
    assert p.program.steps[0].j4 == 40 and "Bilek J4 +40.0°" in p.table.item(0, 3).text()
    click_until(app, p.b_run, lambda: w.ctl.runner.active, msg="Çalıştır")
    assert pump(app, 8, lambda: not w.ctl.runner.active)
    assert w.ctl.runner.cycles == 1 and s().j4 == 40
    assert pump(app, 2, lambda: p.b_j4.isEnabled())
    p.table.selectRow(0)
    QTest.mouseClick(p.b_j4, Qt.LeftButton)                            # öğretme: şu anki açı
    assert len(p.program.steps) == 2 and p.program.steps[1].j4 == 40


def test_viewer_tool_follows_j4_and_gripper(app, win):
    w = win
    s = w.store.snapshot
    bring_up(app, w)
    w.speed.setValue(100)
    assert pump(app, 2, lambda: s().has_j4)
    w.ctl.j4_move(60)
    assert pump(app, 3, lambda: s().j4 == 60)
    v = w.control.viewer
    assert pump(app, 2, lambda: abs(v._j4 - 60) < 1e-6)
    img = v.grab()
    assert not img.isNull()


def test_control_right_panel_never_wider_than_its_view(app, win):
    """Sağ panel yatayda pencereden taşmaz: en küçük pencerede ve ayırıcı sona çekilmişken de
    her düğme ve açı değeri görünen alanın içinde kalır."""
    from PySide6.QtWidgets import QWidget
    w = win
    w._goto(0)
    c = w.control
    sc = c.right_scroll
    split = sc.parentWidget()
    for size in ((1200, 600), (1366, 698), (1920, 1010)):
        w.resize(*size)
        for sizes in ([10000, 1], [880, 500]):
            split.setSizes(sizes)
            pump(app, 0.3)
            vp = sc.viewport()
            assert sc.widget().width() <= vp.width() + 1, (size, sizes)
            for x in sc.widget().findChildren(QWidget):
                if x.isVisibleTo(sc.widget()) and x.width() > 0:
                    right = x.mapTo(vp, x.rect().topRight()).x()
                    assert right <= vp.width() + 1, (size, sizes, type(x).__name__, x.objectName())


def test_window_buttons_top_right_windows_order(app, win):
    """Pencere düğmeleri sağ üstte, E-STOP'un sağında; Windows sırası: küçült, büyüt, kapat."""
    w = win
    pump(app, 0.2)
    L = w.lights
    x = lambda b: b.mapTo(w, b.rect().center()).x()
    assert x(L) > x(w.btn_estop)
    assert w.width() - L.mapTo(w, L.rect().topRight()).x() < 40            # sağ kenara yakın
    assert x(L.btn_min) < x(L.btn_max) < x(L.btn_close)


def test_setup_card_in_right_column_below_gripper(app, win):
    """Hazırlık rehberi geniş ekranda sağ sütunda, Gripper'ın altında; J4 ve Gripper her zaman görünür."""
    w = win
    c = w.control
    w.resize(1920, 1010)                                                 # 1920x1080 %100, büyütülmüş
    sc = c.setup_fit.scroll
    from robot_hmi.ui.fit import _need

    def settled():
        return (c.setup_fit.is_home and c.grip_fit.is_home and sc.verticalScrollBar().maximum() == 0
                and sc.viewport().height() - _need(sc.widget(), sc.viewport().width()) > 40)

    # Düzen pencere boyutlandıktan sonra olay kuyruğunda adım adım oturur; sabit 0.5 sn yüklü CI
    # makinesinde (ubuntu ve windows) ara durumu yakalıyordu. Son duruma varılmasını bekle, sonra denetle.
    pump(app, 4.0, until=settled)
    pump(app, 0.3)
    assert c.setup_fit.is_home and c.grip_fit.is_home
    room = sc.viewport().height() - _need(sc.widget(), sc.viewport().width())
    def cards():
        out = []
        for x in sc.widget().findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            t = getattr(x, "title", None)
            name = t.text() if hasattr(t, "text") else type(x).__name__
            out.append((name, x.isVisible(), x.height(), _need(x, sc.viewport().width()),
                        [(type(k).__name__, k.text()[:30], k.height()) for k in x.findChildren(QWidget)
                         if k.isVisible() and k.height() > 40 and hasattr(k, "text")]))
        return out
    assert room > 40, (room, sc.viewport().size().toTuple(), c._density, cards())
    assert sc.verticalScrollBar().maximum() == 0
    assert sum(st.isVisible() for st in c.steps) == 1 and c.setup_progress.text() == "adım 1/3"
    assert c.setup.parentWidget() is c.grip_card.parentWidget()
    assert c.setup.y() > c.grip_card.y()
    assert c.j4_row.isVisible() and c.grip_card.isVisible() and c.setup.isVisible()
    w.resize(1366, 728)                                                  # kısa ekran: önce Hazırlık sola
    # Taşıma pencere yeniden boyutlanınca olay kuyruğundan, düzen oturdukça adım adım yapılır (ara
    # ölçümde Gripper da bir an taşınıp geri dönebilir). Yüklü Windows makinesinde sabit 0.5 sn
    # yetmeyebiliyordu: son duruma varılmasını bekle, sonra kısa süre daha işleyip durağan olduğunu gör.
    pump(app, 4.0, until=lambda: not c.setup_fit.is_home and c.grip_fit.is_home)
    pump(app, 0.3)
    assert not c.setup_fit.is_home and c.grip_fit.is_home and c.grip_card.isVisible()


def test_upright_button_takes_reference_with_motors_off(app, win):
    """Kolu düz yap: motorlar kapalıyken elle dik getirilen kol, ekranda koşulsuz dik görünür."""
    w = win
    s = w.store.snapshot
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    QTest.mouseClick(w.btn_connect, Qt.LeftButton)
    assert pump(app, 3, lambda: s().has_tlm and not s().tlm_stale)
    w.speed.setValue(100)
    w.ctl.set_enable(True)
    assert pump(app, 2, lambda: s().enabled and s().device_speed == 100)
    w.ctl.zero()
    assert pump(app, 2, lambda: s().homed)
    w.ctl.move_j([10, 8, -6])                                            # sayaç eğik pozda
    assert pump(app, 8, lambda: s().fsm == "READY" and abs(s().angles[1] - 8) < 0.05)
    w.ctl.set_enable(False)                                             # motorlar kapalı, kol elle dik getirildi
    assert pump(app, 2, lambda: not s().enabled and not s().homed)
    pump(app, 0.2)
    assert w.control.btn_upright.isEnabled()
    QTest.mouseClick(w.control.btn_upright, Qt.LeftButton)
    assert pump(app, 3, lambda: s().enabled and s().homed and all(abs(a) < 0.01 for a in s().angles))
    assert abs(w.ctl.model.to_model(s().angles)).max() < 1e-6             # ikiz dimdik
    tcp = w.ctl.model.tcp(s().angles)
    assert np.allclose(tcp, w.ctl.model.tcp([0, 0, 0]), atol=0.5) and tcp[2] > 740
    pump(app, 0.2)
    QTest.mouseClick(w.control.btn_zero, Qt.LeftButton)                 # Burayı home yap: dik poz kaydedilir
    assert all(abs(a) < 0.01 for a in load_model().home)

    # Referans varken de koşulsuz: eğik sayaç dik kabul edilir
    w.ctl.move_j([0, 6, 0])
    assert pump(app, 8, lambda: s().fsm == "READY" and abs(s().angles[1] - 6) < 0.05)
    pump(app, 0.2)
    QTest.mouseClick(w.control.btn_upright, Qt.LeftButton)
    assert pump(app, 2, lambda: abs(s().angles[1]) < 0.01)
    w.settings._reset_home()
