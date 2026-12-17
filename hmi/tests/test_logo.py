"""Uygulama logosu ("İkiz"): uygulama içi marka alanı, pencere/görev çubuğu simgesi ve exe/kurulum ikonu."""
import os
import sys

import pytest
from PySide6.QtGui import QColor
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from robot_hmi.ui import icons

HMI = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ASSETS = os.path.join(HMI, "robot_hmi", "assets")
sys.path.insert(0, os.path.join(HMI, "tools"))
import make_app_icon  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("name", ["logo.svg", "logo-small.svg"])
def test_logo_svgs_are_valid(name):
    r = QSvgRenderer(os.path.join(ASSETS, name))
    assert r.isValid()
    assert r.viewBox().width() == r.viewBox().height()


def test_small_sizes_use_simplified_logo():
    assert icons.logo_path(16).endswith("logo-small.svg")
    assert icons.logo_path(24).endswith("logo-small.svg")
    assert icons.logo_path(32).endswith("logo.svg")


@pytest.mark.parametrize("size", [16, 24, 32, 256])
def test_rendered_logo_is_opaque_tile_with_transparent_corners(size):
    img = icons.render_app_icon(size)
    assert (img.width(), img.height()) == (size, size)
    assert QColor(img.pixel(0, 0)).alpha() == 0, "köşe saydam olmalı (yuvarlak karo)"
    assert QColor(img.pixel(size // 2, size // 2)).alpha() == 255
    # boş/tek renk değil: kolun mavisi görünür
    blues = sum(1 for y in range(size) for x in range(size)
                if (c := QColor(img.pixel(x, y))).alpha() > 200 and c.blue() > 180 and c.red() < 90)
    assert blues >= max(3, size * size // 60)


def test_app_icon_has_every_size():
    sizes = {s.width() for s in icons.app_icon().availableSizes()}
    assert set(icons.LOGO_SIZES) <= sizes


def test_committed_ico_has_all_sizes():
    sizes = make_app_icon.read_ico_sizes(os.path.join(ASSETS, "app.ico"))
    assert sorted(sizes) == sorted(make_app_icon.ICO_SIZES)


def test_ico_builder_reproduces_sizes(tmp_path):
    ico, png = make_app_icon.build(str(tmp_path))
    assert sorted(make_app_icon.read_ico_sizes(ico)) == sorted(make_app_icon.ICO_SIZES)
    with open(png, "rb") as f:
        assert f.read(8) == b"\x89PNG\r\n\x1a\n"


def test_exe_and_installer_use_the_logo_icon():
    spec = open(os.path.join(HMI, "RobotHMI.spec"), encoding="utf-8").read()
    iss = open(os.path.join(HMI, "installer", "RobotHMI.iss"), encoding="utf-8").read()
    assert 'icon="robot_hmi/assets/app.ico"' in spec
    assert "SetupIconFile=..\\robot_hmi\\assets\\app.ico" in iss
