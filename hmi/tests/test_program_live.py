"""Program > Seçili adım: açılar değiştikçe 3B önizleme anlık güncellenir, program ve robot değişmez (v1.16.0)."""
from __future__ import annotations

import copy
import time

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from robot_hmi.program import Step
from robot_hmi.ui.pages.program import LIVE_PREVIEW_MS

from .test_ui import app, pump, win  # noqa: F401 (fikstürler)


def _setup(w):
    p = w.program
    p._insert(Step("MOVE_J", "P1", angles=[0.0, 10.0, 40.0]))
    p._insert(Step("MOVE_J", "P2", angles=[20.0, 20.0, 40.0]))
    p._insert(Step("MOVE_J", "P3", angles=[-20.0, 15.0, 50.0]))
    p.table.selectRow(1)
    assert p._sel() == 1
    return p


def test_spinbox_change_moves_ghost_and_path_without_touching_program(app, win):
    w = win
    p = _setup(w)
    m = w.ctl.model
    saved = copy.deepcopy(p.program.steps)
    sent = []
    orig = w.ctl.move_j
    w.ctl.move_j = lambda *a, **k: sent.append(a) or orig(*a, **k)
    try:
        p.e_ang[1].setValue(48.0)
        p.e_ang[2].setValue(-59.36)
        assert pump(app, 1, lambda: np.allclose(p.viewer._ghost, [20.0, 48.0, -59.36]))
        wp = p.viewer.waypoints
        new_tcp = m.tcp([20.0, 48.0, -59.36])
        assert np.allclose(wp["points"][1], new_tcp)                     # P2 noktası yeni yerde
        assert np.allclose(wp["segs"][1][-1], new_tcp, atol=1e-6)        # P1 → P2 yolu yeni noktada biter
        assert np.allclose(wp["segs"][2][0], new_tcp, atol=1e-6)         # P2 → P3 yolu yeni noktadan çıkar
        assert p.program.steps == saved                                  # program değişmedi
        assert p.table.item(1, 3).text() == saved[1].describe()          # tablo da
        assert not sent                                                  # robota komut gitmedi
    finally:
        w.ctl.move_j = orig


def test_typing_updates_preview_before_enter(app, win):
    w = win
    p = _setup(w)
    sp = p.e_ang[0]
    sp.setFocus()
    sp.lineEdit().selectAll()
    QTest.keyClicks(sp.lineEdit(), "35")                                  # Enter yok
    assert pump(app, 1, lambda: abs(p.viewer._ghost[0] - 35.0) < 1e-6)
    assert p.program.steps[1].angles[0] == 20.0


def test_type_change_previews_straight_line(app, win):
    w = win
    p = _setup(w)
    assert len(p.viewer.waypoints["segs"][1]) > 2                         # MoveJ: eğri
    p.e_type.setCurrentIndex(1)                                           # MoveL
    assert pump(app, 1, lambda: len(p.viewer.waypoints["segs"][1]) == 2)
    assert p.program.steps[1].type == "MOVE_J"


def test_discard_restores_preview_and_apply_keeps_it(app, win):
    w = win
    p = _setup(w)
    m = w.ctl.model
    p.e_ang[1].setValue(30.0)
    assert pump(app, 1, lambda: np.allclose(p.viewer._ghost, [20.0, 30.0, 40.0]))
    p.table.selectRow(2)                                                  # başka adım: düzenleme atılır
    assert np.allclose(p.viewer._ghost, [-20.0, 15.0, 50.0])
    assert np.allclose(p.viewer.waypoints["points"][1], m.tcp([20.0, 20.0, 40.0]))
    pump(app, 0.1)
    assert np.allclose(p.viewer.waypoints["points"][1], m.tcp([20.0, 20.0, 40.0]))   # geç kalan tazeleme dönmez
    p.table.selectRow(1)
    p.e_ang[1].setValue(30.0)
    p._apply_edit()
    assert p.program.steps[1].angles == [20.0, 30.0, 40.0]
    assert np.allclose(p.viewer.waypoints["points"][1], m.tcp([20.0, 30.0, 40.0]))
    assert np.allclose(p.viewer._ghost, [20.0, 30.0, 40.0])


def test_redraws_are_throttled(app, win):
    w = win
    p = _setup(w)
    calls = []
    orig = p._update_waypoints
    p._update_waypoints = lambda steps=None: calls.append(1) or orig(steps)
    try:
        t0 = time.monotonic()
        for k in range(60):                                               # ok tuşunu basılı tutmak gibi
            p.e_ang[0].setValue(20.0 + k * 0.5)
        pump(app, 0.3)
        dt = time.monotonic() - t0
        assert len(calls) <= dt * 1000 / LIVE_PREVIEW_MS + 2
        assert abs(p.viewer._ghost[0] - (20.0 + 59 * 0.5)) < 1e-6            # son değer çizildi
    finally:
        p._update_waypoints = orig


def test_wait_step_editor_does_not_preview(app, win):
    w = win
    p = w.program
    p._insert(Step("MOVE_J", "P1", angles=[0.0, 10.0, 40.0]))
    p._insert(Step("WAIT", "Bekle", seconds=1.0))
    p.table.selectRow(1)
    assert p.viewer._ghost is None
    p._live_preview()
    assert p.viewer._ghost is None
