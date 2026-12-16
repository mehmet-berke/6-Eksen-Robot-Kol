"""Arayüzün ekran görüntüleri (ekransız, MOCK): tasarım değişikliklerini önce/sonra karşılaştırmak için.

Kullanım:
    python tools/screenshots.py ÇIKTI_KLASÖRÜ [--hmi HMI_KLASÖRÜ]

`--hmi` başka bir kopyanın (ör. main dalının) `hmi` klasörünü gösterirse onun arayüzü çekilir;
CI aynı betikle hem PR'ın hem ana dalın görüntülerini üretir (`.github/workflows/screenshots.yml`).
Hiçbir şey gerçek porta bağlanmaz; kullanıcı verisi geçici klasöre yazılır.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--hmi", default=os.path.dirname(HERE))
    ap.add_argument("--size", default="1440x880")
    a = ap.parse_args(argv)

    os.environ["ROBOT_HMI_DATA"] = tempfile.mkdtemp(prefix="robot_hmi_shot_")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
    sys.path.insert(0, os.path.abspath(a.hmi))
    os.makedirs(a.out, exist_ok=True)

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from robot_hmi.controller import RobotController
    from robot_hmi.kinematics import load_model
    from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
    from robot_hmi.ui import theme
    from robot_hmi.ui.pages.base import Ctx

    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setPalette(theme.dark_palette())
    app.setStyleSheet(theme.STYLESHEET)
    Ctx.confirm = lambda self, *x, **k: True        # onay pencereleri ekransız akışı durdurmasın

    from robot_hmi.ui.main_window import MainWindow

    def pump(secs=0.2, until=None):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            app.processEvents()
            if until and until():
                return True
            time.sleep(0.005)
        return bool(until()) if until else True

    def click_until(btn, until, secs=5.0):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if btn.isEnabled() and btn.isVisible():
                btn.click()
            if pump(0.3, until):
                return True
        return False

    st, ev = RobotStateStore(), EventBuffer()
    ctl = RobotController(st, RingBuffer(), LogBuffer(), ev, load_model())
    ctl.start()
    w = MainWindow(st, ctl.ring, ctl.log, ctl, ev)
    for t in ("_update_timer", "_update_first"):     # görüntüler internetteki sürüme bağlı olmasın
        if hasattr(w, t):
            getattr(w, t).stop()
    W, H = (int(v) for v in a.size.lower().split("x"))
    w.resize(W, H)
    w.show()
    pump(0.6)

    def shot(name):
        pump(0.45)                                    # sayfa geçiş animasyonu otursun
        img = w.grab()
        path = os.path.join(a.out, f"{name}.png")
        img.save(path)
        print("yazıldı", path, img.width(), img.height())

    keys = [k for k, _ in MainWindow.PAGES]
    shot("00-baglanti-yok")

    s = st.snapshot
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    w._toggle_connect()
    pump(5, lambda: s().has_tlm and not s().tlm_stale)
    shot("01-kurulum-rehberi")
    try:
        click_until(w.control.steps[1].btn, lambda: s().enabled)
        pump(0.1)
        click_until(w.control.steps[2].btn, lambda: s().homed)
    except Exception as e:                            # eski/yeni sürümde rehber farklı olabilir
        print("rehber atlandı:", e)
    pump(15, lambda: s().homed and s().fsm == "READY")

    def move_to(target):
        """Hareket bitene dek bekler: önce hareketin başlamasını, sonra READY'ye dönmesini."""
        n = len(s().angles)
        ctl.move_j((list(target) + [0.0] * n)[:n])
        pump(1.5, lambda: s().fsm != "READY")
        pump(15, lambda: s().fsm == "READY")
        pump(0.3)

    # Program sayfasında içerik olsun: birkaç poz öğret
    try:
        for target in ((0, 20, 60), (35, 30, 50), (-30, 15, 70)):
            move_to(target)
            w.program.add_current_pose()
        w.program.dirty = False
        move_to((20, 35, 55))                         # kontrol sayfasında kol düz durmasın
    except Exception as e:
        print("program içeriği atlandı:", e)

    for i, k in enumerate(keys):
        w._goto(i)
        shot(f"{i + 1:02d}-{k}")

    # Dar pencere ve alarm durumu
    w._goto(0)
    w.resize(1280, 740)
    shot("20-kontrol-dar")
    w.resize(W, H)
    w.do_estop()
    pump(1.0)
    shot("21-acil-durum")

    w.program.dirty = False
    w.close()
    ctl.shutdown()
    pump(0.3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
