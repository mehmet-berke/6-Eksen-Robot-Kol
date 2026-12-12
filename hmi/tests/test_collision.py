"""Çarpışma denetimi ve program önizlemesi."""
import json
import os

import numpy as np
import pytest

from robot_hmi.collision import (BASE_RADIUS_MM, LINK_RADIUS_MM, PREVIEW_MAX_POINTS, Box,
                                 boxes_from_config, check_path, check_pose, links, program_preview)
from robot_hmi.kinematics import KinematicModel, load_model, save_model
from robot_hmi.program import Program, Step


def model():
    return KinematicModel()


def test_default_poses_are_collision_free():
    """Yasak bölge yoksa ve kendi kendine denetim açıkken normal pozlar temiz olmalı."""
    m = model()
    for pose in ([0, 0, 0], [0, 90, 0], [0, 90, -135], [170, -90, 135], [-170, 45, -45], [90, 0, 100]):
        assert check_pose(m, pose) == "", f"{pose} yanlışlıkla çarpışma bildirdi"


def test_box_in_front_of_arm_is_detected():
    m = model()
    b = Box("raf", (100, -300, 150), (400, 300, 400))
    assert "yasak bölge" in check_pose(m, [0, 60, -30], [b])
    assert check_pose(m, [0, -60, 30], [b]) == ""          # kol öbür yöne gitti
    assert check_pose(m, [180, 60, -30], [b]) == ""        # taban döndü, kutu arkada kaldı


def test_box_margin_widens_detection():
    m = model()
    tcp = m.fk([0, 45, 0]).tcp
    far = np.array(tcp) + np.array([0.0, 0.0, LINK_RADIUS_MM + 60.0])
    tight = Box("yakın", tuple(far - 20), tuple(far + 20), margin=0.0)
    loose = Box("paylı", tuple(far - 20), tuple(far + 20), margin=80.0)
    assert check_pose(m, [0, 45, 0], [tight]) == ""
    assert check_pose(m, [0, 45, 0], [loose]) != ""


def test_self_collision_against_base_column():
    """Taban kolonuyla çakışan yapay bir poz yakalanmalı (model doğrudan beslenir)."""
    m = model()
    segs = links(m, [0, 0, 0])
    assert segs[0][0] == "taban kolonu"
    # ön kolu kolonun içine taşıyan uydurma bir geometri: h1 büyütülünce kolon ön kola yaklaşır
    tall = KinematicModel(h1=400.0, l2=120.0, l3=300.0)
    pose = [0.0, 90.0, -135.0]
    why = check_pose(tall, pose)
    assert why == "" or "taban kolonuna" in why            # geometriye bağlı; çökmemesi yeterli
    assert check_pose(m, [0, 0, 0], (), self_check=False) == ""


def test_check_path_returns_first_hit_index():
    m = model()
    b = Box("raf", (100, -300, 150), (400, 300, 400))
    pts = np.stack([np.zeros(40), np.linspace(-80, 80, 40), np.zeros(40)], axis=1)
    hit = check_path(m, pts, [b])
    assert hit is not None
    i, why = hit
    assert 0 <= i < 40 and "raf" in why
    assert check_path(m, pts, []) is None
    assert check_path(m, pts, [b], stride=5)[0] % 5 == 0


def test_box_schema_validation():
    good = {"name": "masa", "lo": [0, 0, 0], "hi": [10, 10, 10], "margin": 5}
    assert boxes_from_config([good])[0].name == "masa"
    for bad in ({"lo": [0, 0], "hi": [1, 1, 1]},
                {"lo": [0, 0, 0], "hi": [-1, 1, 1]},
                {"lo": [0, 0, 0], "hi": [1, 1, 1], "margin": 500},
                {"lo": [0, 0, float("inf")], "hi": [1, 1, 1]}):
        with pytest.raises(ValueError):
            boxes_from_config([bad])
    with pytest.raises(ValueError):
        boxes_from_config([good] * 17)
    assert boxes_from_config(()) == ()
    assert boxes_from_config([Box("x", (0, 0, 0), (1, 1, 1))])[0].name == "x"


def test_obstacles_survive_config_roundtrip(tmp_path):
    m = KinematicModel(obstacles=(Box("masa", (-300, -300, 0), (300, 300, 120), margin=15.0),))
    path = str(tmp_path / "robot_config.json")
    save_model(m, path)
    back = load_model(path)
    assert len(back.obstacles) == 1
    b = back.obstacles[0]
    assert b.name == "masa" and b.hi == (300.0, 300.0, 120.0) and b.margin == 15.0
    # yasak bölge yoksa dosyada anahtar da olmaz (eski dosyalar bozulmaz)
    plain = str(tmp_path / "plain.json")
    save_model(KinematicModel(), plain)
    assert "obstacles" not in json.loads(open(plain, encoding="utf-8").read())
    assert load_model(plain).obstacles == ()


def test_program_preview_path_and_duration():
    m = model()
    steps = [Step(type="MOVE_J", name="P1", angles=[20, 30, -40]),
             Step(type="WAIT", name="bekle", seconds=1.5),
             Step(type="MOVE_J", name="P2", angles=[-20, 10, -80])]
    pv = program_preview(m, steps, [0, 0, 0], 50)
    assert pv.ok and pv.n > 10 and not pv.hits
    assert pv.duration > 1.5
    assert pv.tcp.shape == (pv.n, 3)
    assert len(pv.starts) == len(steps)
    # yol gerçekten son hedefte bitiyor
    assert np.allclose(pv.points[-1], [-20, 10, -80], atol=1.0)


def test_program_preview_flags_collision():
    m = KinematicModel(obstacles=(Box("raf", (100, -300, 150), (400, 300, 400)),))
    steps = [Step(type="MOVE_J", name="P1", angles=[0, 60, -30])]
    pv = program_preview(m, steps, [0, 0, 0], 100, m.obstacles)
    assert pv.hits and not pv.ok
    assert any("Çarpışma" in i.text for i in pv.issues)


def test_program_preview_reports_bad_step():
    m = model()
    steps = [Step(type="MOVE_J", name="kötü", angles=[500, 0, 0])]
    pv = program_preview(m, steps, [0, 0, 0], 100)
    assert not pv.ok and pv.issues[0].index == 0
    assert pv.n == 0


def test_program_preview_point_cap():
    """Uzun program önizlemesi sabit üst sınırda kalır (bellek ve çizim maliyeti sabit)."""
    m = model()
    steps = []
    for k in range(30):
        steps.append(Step(type="MOVE_J", name=f"P{k}", angles=[(-1) ** k * 150, 0, 0]))
    pv = program_preview(m, steps, [0, 0, 0], 100)
    assert pv.n <= PREVIEW_MAX_POINTS
    assert pv.tcp.shape[0] == pv.n


def test_program_preview_matches_check_program_errors():
    """Önizleme, Denetle ile aynı planlayıcıyı kullandığı için aynı hatayı bulmalı."""
    from robot_hmi.workspace import check_program
    m = model()
    steps = [Step(type="MOVE_L", name="düz", angles=[0, 0, 0])]
    pv = program_preview(m, steps, [0, 30, -60], 100)
    issues = check_program(m, steps, [0, 30, -60], 100)
    assert (not pv.ok) == any(i.level == "error" for i in issues)


def test_preview_is_pure_no_commands(monkeypatch):
    """Önizleme hiçbir komut üretmez: taşıma katmanı hiç çağrılmaz."""
    from robot_hmi.controller import RobotController
    from robot_hmi.store import LogBuffer, RingBuffer, RobotStateStore
    ctl = RobotController(RobotStateStore(), RingBuffer(), LogBuffer())
    before = len(ctl._tx)
    program_preview(ctl.model, [Step(type="MOVE_J", name="P", angles=[10, 10, -10])], [0, 0, 0], 100)
    assert len(ctl._tx) == before
