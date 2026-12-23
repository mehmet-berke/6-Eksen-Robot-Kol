"""Arayüzün ekran görüntüleri ve taşma denetimi (ekransız, MOCK).

Kullanım:
    python tools/screenshots.py ÇIKTI_KLASÖRÜ [--hmi HMI_KLASÖRÜ] [--matrix | --size 1440x880 --scale 1.0]

`--matrix` her yaygın ekran için ayrı süreç açar (ölçek, Qt başlamadan ayarlanmalı) ve her
birini ÇIKTI/<ekran>/ altına çeker. Pencere, ekranın görev çubuğu ve başlık çubuğu dışında
kalan alanına büyütülmüş gibi boyutlanır; pencere bu alandan büyük kalırsa (asgari boyut)
görüntü yalnız görünen kısmı gösterir. Her sayfada görünen öğeler gezilir; ekrandan taşan,
kabının dışına kırpılan, metni sığmayan öğeler ve kaydırma çubuğu çıkan alanlar
ÇIKTI/<ekran>/denetim.txt dosyasına, özeti ÇIKTI/rapor.txt dosyasına yazılır.

`--hmi` başka bir kopyanın (ör. main dalının) `hmi` klasörünü gösterirse onun arayüzü çekilir;
CI aynı betikle hem PR'ın hem ana dalın görüntülerini üretir (`.github/workflows/screenshots.yml`).
Hiçbir şey gerçek porta bağlanmaz; kullanıcı verisi geçici klasöre yazılır.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# (ad, Windows ölçeği, pencerenin mantıksal boyutu). Büyütülmüş pencere ≈ ekran / ölçek,
# yükseklikten görev çubuğu + başlık çubuğu (~70 mantıksal px) düşülür.
MATRIX = (
    ("1366x768", 1.0, 1366, 698),
    ("1920x1080", 1.0, 1920, 1010),
    ("1920x1080-125", 1.25, 1536, 794),
    ("1920x1080-150", 1.5, 1280, 650),
)


def run_matrix(a) -> int:
    os.makedirs(a.out, exist_ok=True)
    summary = []
    rc = 0
    for tag, scale, w, h in MATRIX:
        out = os.path.join(a.out, tag)
        cmd = [sys.executable, os.path.abspath(__file__), out, "--hmi", a.hmi,
               "--size", f"{w}x{h}", "--scale", str(scale)]
        print("==>", tag, flush=True)
        r = subprocess.run(cmd)
        rc = rc or r.returncode
        rep = os.path.join(out, "denetim.txt")
        txt = open(rep, encoding="utf-8").read() if os.path.exists(rep) else "(denetim yok: çekim başarısız)\n"
        summary.append(f"## {tag} (ölçek %{int(scale * 100)}, pencere {w}x{h})\n{txt}")
    with open(os.path.join(a.out, "rapor.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(summary))
    print("\n".join(summary))
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--hmi", default=os.path.dirname(HERE))
    ap.add_argument("--size", default="1440x880")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--matrix", action="store_true")
    a = ap.parse_args(argv)
    a.hmi = os.path.abspath(a.hmi)
    if a.matrix:
        return run_matrix(a)

    os.environ["ROBOT_HMI_DATA"] = tempfile.mkdtemp(prefix="robot_hmi_shot_")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if a.scale != 1.0:
        os.environ["QT_SCALE_FACTOR"] = str(a.scale)
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
    sys.path.insert(0, a.hmi)
    os.makedirs(a.out, exist_ok=True)

    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea, QApplication,
                                   QPlainTextEdit, QTextEdit,
                                   QComboBox, QLabel, QScrollArea, QStackedWidget, QWidget)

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

    report = []
    if w.width() > W or w.height() > H:
        report.append(f"PENCERE: asgari boyut {w.minimumWidth()}x{w.minimumHeight()} ekrana sığmıyor "
                      f"(görünen alan {W}x{H}); pencere {w.width()}x{w.height()} kaldı, kenarlar ekran dışında")

    def name_of(x: QWidget) -> str:
        n = type(x).__name__
        if x.objectName():
            n += "#" + x.objectName()
        t = ""
        if isinstance(x, (QLabel, QAbstractButton)):
            t = x.text()
        elif isinstance(x, QComboBox):
            t = x.currentText()
        if not t and x.accessibleName():
            t = x.accessibleName()
        t = " ".join(t.split())
        return f"{n} '{t[:40]}'" if t else n

    def under(x: QWidget, kinds) -> bool:
        p = x.parentWidget()
        while p is not None and p is not w:
            if isinstance(p, kinds):
                return True
            p = p.parentWidget()
        return False

    def audit(page: str):
        """Görünen öğelerde taşma / kırpılma / sığmayan metin / kaydırma çubuğu arar."""
        lines = []
        win = QRect(0, 0, min(W, w.width()), min(H, w.height()))
        for x in w.findChildren(QWidget):
            if not x.isVisible() or x.width() <= 0 or x.height() <= 0 or x.isWindow():
                continue
            if under(x, (QAbstractItemView, QAbstractScrollArea)):
                continue          # kaydırılabilir içerik: kaydırma alanının kendisi denetlenir
            p = x.parentWidget()
            r = QRect(x.mapTo(w, QPoint(0, 0)), x.size())
            if not win.contains(r):
                pr = QRect(p.mapTo(w, QPoint(0, 0)), p.size()) if p is not None and p is not w else win
                if win.contains(pr) or p is w:
                    lines.append(f"ekran dışı: {name_of(x)} @{r.x()},{r.y()} {r.width()}x{r.height()}")
                continue
            if p is not None and p is not w and not isinstance(p, QStackedWidget):
                if not QRect(0, 0, p.width(), p.height()).contains(x.geometry()):
                    lines.append(f"kabından taşıyor: {name_of(x)} {x.geometry().getRect()} "
                                 f"> {name_of(p)} {p.width()}x{p.height()}")
            if isinstance(x, QLabel) and x.text() and not x.pixmap():
                if x.wordWrap():
                    need = x.heightForWidth(x.width())
                    if need > x.height() + 1:
                        lines.append(f"metin kırpık: {name_of(x)} {x.width()}x{x.height()} (gereken yükseklik {need})")
                else:
                    hint = x.minimumSizeHint()
                    if x.width() + 1 < hint.width() or x.height() + 1 < hint.height():
                        lines.append(f"metin kırpık: {name_of(x)} {x.width()}x{x.height()} < {hint.width()}x{hint.height()}")
            elif isinstance(x, (QAbstractButton, QComboBox)):
                hint = x.minimumSizeHint()
                if x.width() + 2 < hint.width() or x.height() + 2 < hint.height():
                    lines.append(f"sığmıyor: {name_of(x)} {x.width()}x{x.height()} < {hint.width()}x{hint.height()}")
            if isinstance(x, QAbstractScrollArea) and not isinstance(x, (QAbstractItemView, QPlainTextEdit, QTextEdit)):
                sb = x.verticalScrollBar()
                if sb.isVisible() and sb.maximum() > 0:
                    inner = x.widget().height() if isinstance(x, QScrollArea) and x.widget() else 0
                    lines.append(f"kaydırma çubuğu: {name_of(x)} görünen {x.viewport().height()} px, "
                                 f"içerik {inner} px (+{sb.maximum()})")
        lines = sorted(set(lines))
        report.append(f"[{page}] " + ("sorun yok" if not lines else f"{len(lines)} sorun"))
        report.extend("  - " + ln for ln in lines[:60])

    def shot(name, page=None):
        pump(0.45)                                    # sayfa geçiş animasyonu otursun
        img = w.grab().toImage()
        dpr = img.devicePixelRatio()
        img = img.copy(0, 0, int(min(W, w.width()) * dpr), int(min(H, w.height()) * dpr))
        path = os.path.join(a.out, f"{name}.png")
        img.save(path)
        print("yazıldı", path, img.width(), img.height())
        if page:
            audit(page)

    keys = [k for k, _ in MainWindow.PAGES]
    shot("00-baglanti-yok")

    s = st.snapshot
    w.port_combo.setCurrentIndex(w.port_combo.findData("MOCK"))
    w._toggle_connect()
    pump(5, lambda: s().has_tlm and not s().tlm_stale)
    shot("01-kurulum-rehberi", "kurulum rehberi")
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
        shot(f"{i + 1:02d}-{k}", k)

    # Ayarlar kategorileri (v1.13+): her kategori ayrı görüntü ve denetim
    cats = getattr(w.settings, "categories", None)
    if cats:
        w._goto(keys.index("settings"))
        for c in cats[1:]:
            w.settings.set_category(c)
            shot(f"{keys.index('settings') + 1:02d}-settings-{c}", f"settings/{c}")
        w.settings.set_category(cats[0])

    # Otomatik mod (v1.13+): Kontrol'de jog kilitli, Program'da düzenleme kilitli
    if hasattr(w, "btn_mode") and hasattr(ctl, "set_op_mode"):
        ctl.set_op_mode("AUTO")
        w._goto(0)
        shot("22-otomatik-kontrol", "otomatik kontrol")
        w._goto(keys.index("program"))
        shot("23-otomatik-program", "otomatik program")
        ctl.set_op_mode("MANUAL")

    w._goto(0)
    w.do_estop()
    pump(1.0)
    shot("21-acil-durum", "acil durum")

    with open(os.path.join(a.out, "denetim.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    print("\n".join(report))

    w.program.dirty = False
    w.close()
    ctl.shutdown()
    pump(0.3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
