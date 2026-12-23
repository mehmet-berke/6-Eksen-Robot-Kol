"""Ayarlar kartları görünen genişliğe sığar; açılır kutu ve sayı kutusu okları çizilir."""
import os
import re
import time

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QHBoxLayout, QScrollArea, QWidget

from robot_hmi.controller import RobotController
from robot_hmi.kinematics import load_model
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.ui import theme


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyleSheet(theme.STYLESHEET)
    return a


def pump(app, secs=0.3):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


@pytest.mark.parametrize("size", [(1366, 698), (1280, 650), (1536, 794), (1100, 650)])
def test_settings_content_never_wider_than_view(app, size):
    from robot_hmi.ui.main_window import MainWindow
    st, ev = RobotStateStore(), EventBuffer()
    ctl = RobotController(st, RingBuffer(), LogBuffer(), ev, load_model())
    ctl.start()
    w = MainWindow(st, ctl.ring, ctl.log, ctl, ev)
    try:
        w.resize(*size)
        w.show()
        w._goto(w.pages.index(w.settings))
        pump(app, 0.4)
        for key in w.settings.categories:                     # her kategori sayfası ayrı denetlenir
            w.settings.set_category(key)
            pump(app, 0.3)
            sa = next(s for s in w.settings.findChildren(QScrollArea)
                      if s.widget() is not None and s.isVisible())
            assert sa.widget().width() <= sa.viewport().width(), f"Ayarlar/{key} kartları sağdan kesiliyor"
            m = w.settings.masonries[key]
            need = max([m.COL_MIN] + [c.minimumSizeHint().width() for c in m.cards])
            sp = m.row.spacing()
            if len(m.cards) >= 2 and sa.viewport().width() >= 2 * need + sp:   # iki sütun sığıyorsa
                assert m._n >= 2, key
    finally:
        w.close()
        ctl.shutdown()


def test_arrow_svgs_exist_and_use_tokens():
    paths = re.findall(r'url\("([^"]+)"\)', theme.STYLESHEET)
    assert len(paths) >= 4
    for p in set(paths):
        assert os.path.exists(p), p
        svg = open(p, encoding="utf-8").read().lower()
        colors = set(re.findall(r"#[0-9a-f]{6}", svg))
        assert colors and colors <= {theme.TEXT_DIM.lower(), theme.TEXT_FAINT.lower()}, (p, colors)


def _bright_right(widget, zone_px):
    img = widget.grab().toImage()
    d = img.devicePixelRatio()
    zone = int(zone_px * d)
    n = 0
    for y in range(int(3 * d), img.height() - int(3 * d)):
        for x in range(img.width() - zone, img.width() - int(2 * d)):
            c = QColor(img.pixel(x, y))
            n += (c.red() + c.green() + c.blue()) / 3 > 150
    return n


def test_combo_and_spin_draw_arrows(app):
    host = QWidget()
    host.setStyleSheet(theme.STYLESHEET + "\nQWidget { background: " + theme.BG + "; }")
    lay = QHBoxLayout(host)
    cb = QComboBox()
    cb.addItems(["+ yön", "− yön"])
    cb.setFixedWidth(140)
    sp = QDoubleSpinBox()
    sp.setFixedWidth(140)
    lay.addWidget(cb)
    lay.addWidget(sp)
    host.show()
    pump(app, 0.2)
    assert _bright_right(cb, 22) > 0, "açılır kutuda ok yok"
    assert _bright_right(sp, 18) > 0, "sayı kutusunda ok yok"
    host.close()
