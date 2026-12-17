"""Kayıt çözümlemesi: CSV geri yükleme, türev doğruluğu, tork modeli, bozuk dosya."""
import csv
import math
import os

import numpy as np
import pytest

from robot_hmi.config import JOINTS
from robot_hmi.kinematics import KinematicModel
from robot_hmi.recorder import CsvRecorder
from robot_hmi.replay import (SMOOTH_WIN, Session, TorqueParams, analyze, joint_limit_margin,
                              joint_torques, list_recordings, load_csv, speed_envelope)

HEAD = ["unix_s", "device_ms", "state", *(f"{j.key}_deg" for j in JOINTS), "enabled", "homed", "speed_pct"]


def write_csv(path, angles, hz=50.0, state="MOVING", speed=100, t0=1_700_000_000.0):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEAD)
        for i, a in enumerate(angles):
            st = state(i) if callable(state) else state
            w.writerow([f"{t0 + i / hz:.4f}", int(i * 1000 / hz), st,
                        *(f"{v:.3f}" for v in a), 1, 1, speed])
    return path


def sine(n=1000, hz=50.0, amp=(10.0, 20.0, 5.0), w=(1.0, 0.7, 1.0)):
    t = np.arange(n) / hz
    return np.stack([amp[k] * np.sin(w[k] * t) for k in range(3)], axis=1)


def test_roundtrip_recorder_to_session(tmp_path):
    """CsvRecorder'ın yazdığı dosya load_csv ile aynı açılarla geri gelir."""
    p = str(tmp_path / "oturum.csv")
    r = CsvRecorder()
    r.start(p)
    angles = [(1.0, 2.0, 3.0), (1.5, 2.5, 3.5), (2.0, 3.0, 4.0)]
    for i, a in enumerate(angles):
        r.push(i * 20, "MOVING", a, True, True, 50)
    r.stop()
    s = load_csv(p, KinematicModel(), TorqueParams())
    assert s.n == 3
    assert np.allclose(s.angles, np.array(angles), atol=0.01)
    assert s.states == ("MOVING",) * 3
    assert bool(s.enabled[0]) and bool(s.homed[0])
    assert s.tcp is not None and s.tcp.shape == (3, 3)


def test_derivatives_match_analytic_signal(tmp_path):
    """10·sin(t) -> hız 10, ivme 10 (kenar etkisi türevi bozmamalı)."""
    p = write_csv(str(tmp_path / "s.csv"), sine())
    s = load_csv(p, KinematicModel(), TorqueParams())
    assert s.rate_hz == pytest.approx(50.0, abs=0.5)
    vmax = [float(np.max(np.abs(s.vel[:, k]))) for k in range(3)]
    amax = [float(np.max(np.abs(s.acc[:, k]))) for k in range(3)]
    assert vmax[0] == pytest.approx(10.0, rel=0.03)
    assert vmax[1] == pytest.approx(14.0, rel=0.03)       # 20 * 0.7
    assert amax[0] == pytest.approx(10.0, rel=0.08)
    assert amax[1] == pytest.approx(9.8, rel=0.08)        # 20 * 0.49
    # yumuşatma penceresi kenarında yapay sıçrama kalmamalı
    assert float(np.max(np.abs(s.acc[:SMOOTH_WIN]))) <= amax[0] * 1.05


def test_quantization_noise_does_not_explode_acceleration(tmp_path):
    """Duran kol: 0.01° sayısallaştırma gürültüsü ivmeyi uçurmamalı."""
    rng = np.random.default_rng(7)
    a = np.round(rng.normal(0, 0.004, size=(600, 3)), 2)
    p = write_csv(str(tmp_path / "n.csv"), a)
    s = load_csv(p, KinematicModel(), TorqueParams())
    assert float(np.max(np.abs(s.acc))) < 300.0            # ham türev binlerce °/s² verirdi


def test_gravity_torque_signs_and_geometry():
    """Dik duruşta yerçekimi torku yok; kol yatayken J2 torku en büyük."""
    m = KinematicModel()
    pr = TorqueParams(upper_arm_g=400, forearm_g=300)
    up = joint_torques(m, np.array([[0.0, 0.0, 0.0]]), pr)
    assert abs(float(up[0, 1])) < 1e-9 and abs(float(up[0, 2])) < 1e-9
    flat = joint_torques(m, np.array([[0.0, 90.0, 0.0]]), pr)     # kol tamamen yatay
    assert float(flat[0, 1]) > float(flat[0, 2]) > 0
    # J1 dikey eksen: ivme verilmezse tork sıfır
    assert float(flat[0, 0]) == 0.0
    # beklenen büyüklük: elle hesaplanan moment (N·m)
    g, l2, l3 = 9.80665, m.l2 / 1000, m.l3 / 1000
    want = g * (0.4 * l2 / 2 + 0.28 * l2 + 0.3 * (l2 + l3 / 2) + 0.388 * (l2 + l3))
    assert float(flat[0, 1]) == pytest.approx(want, rel=1e-6)


def test_inertia_term_follows_acceleration():
    m = KinematicModel()
    pr = TorqueParams()
    a = np.array([[0.0, 45.0, -30.0]])
    t0 = joint_torques(m, a, pr, np.zeros((1, 3)))
    t1 = joint_torques(m, a, pr, np.array([[50.0, 50.0, 50.0]]))
    assert float(t1[0, 0]) > float(t0[0, 0]) == 0.0
    assert float(t1[0, 1]) > float(t0[0, 1])
    assert float(t1[0, 2]) > float(t0[0, 2])


def test_torque_matches_step_analysis_assumption():
    """Kol tam yatay ve açıkken (en kötü hâl) J2 ≈ 2.9 N·m, J3 ≈ 1.27 N·m (gripper ile l3 = 333.5).

    Link kütleleri 0 sayıldığı için gerçeğin altında. Eski boyla (l3 = 190) J2 ≈ 2.3, J3 ≈ 0.72 idi.
    """
    m = KinematicModel()
    t = joint_torques(m, np.array([[0.0, 90.0, 0.0]]), TorqueParams())
    assert 2.6 < float(t[0, 1]) < 3.2
    assert 1.1 < float(t[0, 2]) < 1.4
    old = joint_torques(KinematicModel(l3=190), np.array([[0.0, 90.0, 0.0]]), TorqueParams())
    assert 2.0 < float(old[0, 1]) < 2.6 and 0.6 < float(old[0, 2]) < 0.85


def test_alarm_spans_and_limit_margin(tmp_path):
    n = 300
    a = np.zeros((n, 3))
    a[:, 0] = 160.0                                         # J1 limiti 170
    p = write_csv(str(tmp_path / "a.csv"), a,
                  state=lambda i: "ESTOP" if 100 <= i < 150 else "READY")
    s = load_csv(p, KinematicModel(), TorqueParams())
    spans = s.alarm_spans()
    assert len(spans) == 1 and spans[0][2] == "ESTOP"
    assert spans[0][0] == pytest.approx(2.0, abs=0.05)      # 100/50 Hz
    assert joint_limit_margin(s)[0] == pytest.approx(10.0, abs=0.01)


def test_speed_envelope_percentages(tmp_path):
    p = write_csv(str(tmp_path / "e.csv"), sine())
    s = load_csv(p, KinematicModel(), TorqueParams())
    env = speed_envelope(s)
    assert env[0][1] == pytest.approx(100 * 10.0 / JOINTS[0].max_vel, rel=0.05)
    assert all(e[1] >= 0 and e[3] >= 0 for e in env)


def test_long_recording_is_decimated(tmp_path):
    p = write_csv(str(tmp_path / "long.csv"), sine(n=5000))
    s = load_csv(p, KinematicModel(), TorqueParams(), max_samples=1000)
    assert s.decimated == 5 and s.n == 1000
    assert s.duration == pytest.approx(99.98, abs=0.1)


def test_broken_rows_are_skipped(tmp_path):
    p = str(tmp_path / "b.csv")
    write_csv(p, sine(n=50))
    with open(p, "a", encoding="utf-8") as f:
        f.write("bozuk,satir\n1700000001.0,20,MOVING,abc,0,0,1,1,100\n")
    s = load_csv(p, KinematicModel(), TorqueParams())
    assert s.n == 50 and s.dropped_rows == 2


def test_wrong_header_is_rejected(tmp_path):
    p = str(tmp_path / "x.csv")
    with open(p, "w", encoding="utf-8") as f:
        f.write("a,b,c\n1,2,3\n")
    with pytest.raises(ValueError):
        load_csv(p, KinematicModel(), TorqueParams())
    empty = str(tmp_path / "empty.csv")
    open(empty, "w").close()
    with pytest.raises(ValueError):
        load_csv(empty, KinematicModel(), TorqueParams())


def test_index_at_and_state_at(tmp_path):
    p = write_csv(str(tmp_path / "i.csv"), sine(n=200))
    s = load_csv(p, KinematicModel(), TorqueParams())
    assert s.index_at(-5.0) == 0
    assert s.index_at(1000.0) == s.n - 1
    assert s.index_at(1.0) == pytest.approx(50, abs=1)
    assert s.state_at(0) == "MOVING" and s.state_at(9999) == ""


def test_list_recordings_newest_first(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOT_HMI_DATA", str(tmp_path))
    d = tmp_path / "recordings"
    d.mkdir()
    for name, mtime in (("a.csv", 1000), ("b.csv", 3000), ("c.txt", 5000)):
        f = d / name
        f.write_text("x")
        os.utime(f, (mtime, mtime))
    got = [os.path.basename(p) for p in list_recordings(str(d))]
    assert got == ["b.csv", "a.csv"]


def test_analyze_without_model_leaves_torque_empty(tmp_path):
    p = write_csv(str(tmp_path / "m.csv"), sine(n=100))
    s = load_csv(p, None, None)
    assert s.vel is not None and s.torque is None and s.tcp is None
    s2 = analyze(s, KinematicModel(), TorqueParams())
    assert s2.torque is not None and s2.tcp is not None


def test_session_summary_fields(tmp_path):
    p = write_csv(str(tmp_path / "s2.csv"), sine(n=120))
    s = load_csv(p, KinematicModel(), TorqueParams())
    d = s.summary()
    for key in ("satir", "sure_s", "hz", "max_hiz", "max_ivme", "max_tork"):
        assert key in d
    assert d["satir"] == 120
    assert all(math.isfinite(v) for v in d["max_tork"])


def test_empty_session_is_safe():
    s = Session(path="x", t=np.zeros(0), angles=np.zeros((0, 3)), enabled=np.zeros(0, bool),
                homed=np.zeros(0, bool), speed=np.zeros(0), states=())
    assert s.n == 0 and s.duration == 0.0 and s.rate_hz == 0.0
    assert s.alarm_spans() == [] and s.index_at(5.0) == 0
