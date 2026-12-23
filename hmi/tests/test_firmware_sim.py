"""Firmware (firmware/src/main.cpp) masaüstünde, sahte Arduino + step modeliyle derlenip senaryolarla sınanır.

Derleyici: `ziglang` paketi (requirements-dev.txt) veya CXX ortam değişkeni. Yoksa testler atlanır.
"""
import os
import re
import subprocess
import sys

import pytest

from .fwsim import FW, ROOT, build

SPD = 200 * 16 * 38.4 / 360.0      # adım/derece


@pytest.fixture(scope="module")
def sim(tmp_path_factory):
    return _runner(tmp_path_factory)


@pytest.fixture(scope="module")
def sim_diag(tmp_path_factory):
    """TMC2209 DIAG pinleri bağlı derleme. Pinler yalnızca test içindir (gerçek GPIO'lar kullanıcıdan)."""
    return _runner(tmp_path_factory, "-DDRIVER_DIAG_ENABLED=true", "-DDIAG_PINS={16,17,22}")


@pytest.fixture(scope="module")
def sim_nvs(tmp_path_factory):
    """Aynı NVS dosyasını paylaşan koşturucu: güç kesintisi (süreci yeniden başlatmak) sınanabilir."""
    exe = build(tmp_path_factory.mktemp("fw_nvs"))
    nvs = str(tmp_path_factory.mktemp("nvs") / "nvs.txt")

    def run(script: str):
        env = dict(os.environ, SIM_NVS=nvs)
        out = subprocess.run([exe], input=script, capture_output=True, text=True, timeout=60, env=env).stdout
        return Run(out.splitlines())
    return run


@pytest.fixture(scope="module")
def sim_hw(tmp_path_factory):
    """Fiziksel E-STOP butonu takılı derleme."""
    return _runner(tmp_path_factory, "-DHW_ESTOP_ENABLED=true")


def _runner(tmp_path_factory, *flags):
    exe = build(tmp_path_factory.mktemp("fw"), *flags)

    def run(script: str):
        out = subprocess.run([exe], input=script, capture_output=True, text=True, timeout=60).stdout
        return Run(out.splitlines())
    return run


class Run:
    def __init__(self, lines):
        self.lines = lines
        # Sürücü kapalıyken adım: gerçek kolda konum kaybı. Her senaryoda yasak (fw0.10 boşta bırakma).
        assert not any("SIMERR" in ln for ln in lines), [ln for ln in lines if "SIMERR" in ln]
        end = lines[-1].split()
        self.en_pin = int(end[2].split("=")[1])
        self.en_pins = [int(c) for c in end[3].split("=")[1]]      # J1, J2, J3 (1 = sürücü kapalı)
        self.steps = [int(x) for x in end[4:]]
        self.deg = [s / SPD for s in self.steps]
        self.tlm = []
        for ln in lines[:-1]:
            ms, _, body = ln.partition(" ")
            if body.startswith("T,"):
                p = body.split(",")
                self.tlm.append(dict(ms=int(ms), state=p[2], a=[float(x) for x in p[3:6]],
                                     en=p[6] == "1", homed=p[7] == "1", speed=int(p[8])))

    def msgs(self):
        return [ln.partition(" ")[2] for ln in self.lines[:-1] if not ln.partition(" ")[2].startswith("T,")]

    def has(self, text):
        return any(text == m or m.startswith(text) for m in self.msgs())


def hb(t0, t1, period=200):
    return "".join(f"{t} HB\n" for t in range(t0, t1, period))


HOMED = "0 TLM 50\n5 EN 1\n10 ZERO\n"


def test_boot_drivers_disabled(sim):
    r = sim("0 STAT\n100 \n")
    assert r.has("BOOT") and r.has("STAT NEEDS_HOME") and r.en_pin == 1      # EN aktif LOW: kapalı


def test_floating_joystick_does_not_move(sim):
    r = sim("0 EN 1\n3000 \n")          # analog pinler 4095 (yüzen / takılı olmayan joystick)
    assert r.steps == [0, 0, 0]


def test_movej_simultaneous_arrival(sim):
    r = sim(HOMED + "20 MOVEJ 30 -20 40\n" + "6000 \n")
    assert all(abs(a - b) < 0.01 for a, b in zip(r.deg, [30, -20, 40]))
    moving = [t for t in r.tlm if t["state"] == "MOVING"]
    assert moving and r.tlm[-1]["state"] == "READY"
    # her eklem hedefe neredeyse aynı anda varır
    arrive = []
    for i, tgt in enumerate((30, -20, 40)):
        arrive.append(next(t["ms"] for t in r.tlm if abs(t["a"][i] - tgt) < 0.05))
    assert max(arrive) - min(arrive) <= 150


def test_movej_small_joint_not_late(sim):
    """J1 160° giderken J3 yalnız 0.1° gider: J3'ün hızı ~2 adım/s. Hız tam Hz'e kesilince (1.9 -> 1) J3 yarı
    hızda gidip hareketi ~2 kat uzatıyordu (%30'da 18 s yerine 34 s)."""
    r = sim(HOMED + "15 SPEED 30\n20 MOVEJ 160 0 0.1\n" + "45000 \n")
    assert all(abs(a - b) < 0.01 for a, b in zip(r.deg, [160, 0, 0.1]))
    t_max = 160 / (30 * 0.3) * 1000                       # yavaş eksenin süresi (ms)
    done = next(t["ms"] for t in r.tlm if t["ms"] > 100 and t["state"] == "READY")
    assert done - 20 < t_max + 2500
    j1 = next(t["ms"] for t in r.tlm if abs(t["a"][0] - 160) < 0.01)
    j3 = next(t["ms"] for t in r.tlm if abs(t["a"][2] - 0.1) < 0.005)
    assert abs(j3 - j1) <= 2000                           # eskiden ~16 s


def test_jog_never_exceeds_soft_limit(sim):
    s = HOMED + "20 MOVEJ 160 0 0\n"
    s += "".join(f"{t} JOG 1 1 150\n" for t in range(6000, 9000, 75))
    s += "9500 \n"
    r = sim(s)
    assert max(t["a"][0] for t in r.tlm) <= 170.05          # eski firmware ~7.5° taşıyordu
    assert abs(r.deg[0] - 170.0) < 0.05


def test_jog_ttl_deadman(sim):
    r = sim(HOMED + "20 JOG 2 1 150\n1500 \n")
    stop = r.deg[1]
    assert 0 < stop < 4.0                # 150 ms + yavaşlama, sonra durur
    assert r.tlm[-1]["state"] == "READY"


def test_zero_requires_enable_and_standstill(sim):
    r = sim("0 ZERO\n5 EN 1\n10 ZERO\n20 MOVEJ 30 0 0\n100 ZERO\n200 \n")
    assert r.msgs().count("ERR DISABLED") == 1 and r.has("ERR BUSY")


def test_movej_and_jog_rejected_while_moving(sim):
    r = sim(HOMED + "20 MOVEJ 30 0 0\n100 MOVEJ 0 0 0\n110 JOG 1 -1 150\n200 \n")
    assert r.msgs().count("ERR BUSY") == 2


def test_disable_loses_reference(sim):
    r = sim(HOMED + "100 EN 0\n200 \n")
    assert r.has("WARN HOME_LOST DISABLED") and not r.tlm[-1]["homed"]
    assert r.tlm[-1]["state"] == "NEEDS_HOME" and r.en_pin == 1


def test_estop_while_moving_loses_reference_and_latches(sim):
    r = sim(HOMED + "20 MOVEJ 60 0 0\n500 ESTOP\n600 JOG 1 1 150\n700 MOVEJ 1 1 1\n800 \n")
    assert r.has("ALARM ESTOP CMD") and r.has("WARN HOME_LOST ESTOP")
    assert r.msgs().count("ERR LATCHED") == 2 and r.tlm[-1]["state"] == "ESTOP"


def test_estop_at_standstill_keeps_reference_then_clear(sim):
    r = sim(HOMED + "100 ESTOP\n200 CLEAR\n300 \n")
    assert not r.has("WARN HOME_LOST") and r.tlm[-1]["state"] == "READY" and r.tlm[-1]["homed"]


def test_power_can_be_cut_during_alarm(sim):
    r = sim(HOMED + "100 ESTOP\n200 EN 0\n300 \n")
    assert r.has("OK EN") and r.en_pin == 1


def test_bad_numbers_rejected(sim):
    r = sim(HOMED + "20 MOVEJ nan 0 0\n30 MOVEJ 1O 0 0\n40 MOVEJ inf 0 0\n50 SPEED abc\n100 \n")
    assert r.msgs().count("ERR ARGS") == 4 and r.steps == [0, 0, 0]


def test_soft_limit_movej(sim):
    r = sim(HOMED + "20 MOVEJ 171 0 0\n100 \n")
    assert r.has("ERR SOFT_LIMIT")


def test_heartbeat_timeout_and_bye(sim):
    r = sim(HOMED + hb(20, 1000) + "3000 \n")
    assert r.has("ALARM FAULT_COMM_TIMEOUT") and r.tlm[-1]["state"] == "FAULT_COMM"
    r = sim(HOMED + hb(20, 1000) + "1000 BYE\n4000 \n")
    assert r.has("OK BYE") and not r.has("ALARM FAULT_COMM_TIMEOUT")


def test_heartbeat_across_millisecond_boundary(sim):
    """HB işlenirken ms sınırı geçilirse (loop'taki now < lastHbMs) bekçi yanlışlıkla tetiklenmemeli."""
    r = sim("0 !RXTICK 1\n" + HOMED + hb(20, 3000) + "3000 \n")
    assert not r.has("ALARM FAULT_COMM_TIMEOUT") and r.tlm[-1]["state"] == "READY"
    r = sim("0 !RXTICK 1\n" + HOMED + hb(20, 1000) + "3000 \n")          # gerçek kayıp yine yakalanır
    assert r.has("ALARM FAULT_COMM_TIMEOUT")


def test_overlong_line_is_discarded_whole(sim):
    r = sim(HOMED + "20 " + "X" * 120 + " MOVEJ 30 0 0\n500 \n")
    assert r.has("ERR LINE_TOO_LONG") and r.steps == [0, 0, 0]


def test_speed_in_telemetry_and_scaling(sim):
    r = sim(HOMED + "20 SPEED 25\n30 JOG 1 1 300\n1000 \n")
    assert r.tlm[-1]["speed"] == 25
    assert r.deg[0] < 3.0                # %25: 7.5°/s tepe hız


def test_jog_release_stops_short_at_low_speed(sim):
    r = sim(HOMED + "20 SPEED 25\n" + "".join(f"{t} JOG 1 1 150\n" for t in range(100, 2000, 75)) + "3000 \n")
    rel = next(t["a"][0] for t in r.tlm if t["ms"] >= 2150)      # son JOG (1975 ms) + TTL 150 ms doldu
    assert r.deg[0] - rel < 1.1                                     # fw0.14: 7.5²/(2·30) + S eğrisi ≈ 0.97° (fw0.13: ~0.47°)


def test_config_matches_hmi():
    """firmware/src/config.h ile hmi config.py aynı limitleri kullanmalı."""
    sys.path.insert(0, os.path.join(ROOT, "hmi"))
    from robot_hmi.config import JOINTS, HB_TIMEOUT_S, JOG_TTL_MS
    h = open(os.path.join(FW, "src", "config.h"), encoding="utf-8").read()

    def arr(name):
        m = re.search(name + r"\[3\]\s*=\s*\{([^}]*)\}", h)
        return [float(x.strip().rstrip("f")) for x in m.group(1).split(",")]
    assert arr("MIN_DEG") == [j.min_deg for j in JOINTS]
    assert arr("MAX_DEG") == [j.max_deg for j in JOINTS]
    assert arr("MAX_VEL_DEG_S") == [j.max_vel for j in JOINTS]
    assert arr("MAX_ACC_DEG_S2") == [j.max_acc for j in JOINTS]
    assert int(re.search(r"HB_TIMEOUT_MS\s*=\s*(\d+)", h).group(1)) == int(HB_TIMEOUT_S * 1000)
    assert int(re.search(r"JOG_TTL_DEFAULT\s*=\s*(\d+)", h).group(1)) == JOG_TTL_MS


def test_zero_with_pose_sets_reference_there(sim):
    r = sim("0 TLM 50\n5 EN 1\n10 ZERO 10 45 -30\n100 STAT\n200 MOVEJ 0 45 -30\n3000 \n")
    first = next(t for t in r.tlm if t["homed"])
    assert all(abs(a - b) < 0.01 for a, b in zip(first["a"], (10, 45, -30)))     # 0'a atlamaz
    assert all(abs(a - b) < 0.01 for a, b in zip(r.deg, (0, 45, -30)))


def test_zero_with_bad_pose_rejected(sim):
    r = sim("0 EN 1\n5 ZERO 0 95 0\n10 ZERO 1 2\n15 ZERO nan 0 0\n20 STAT\n50 \n")
    assert r.has("ERR SOFT_LIMIT") and r.msgs().count("ERR ARGS") == 2 and r.has("STAT NEEDS_HOME")


# ---------------------------------------------------------------- MoveL yörüngesi ve XYZ jog (fw0.5)
def _load(points, t0, dt=50):
    n = len(points)
    s = f"{t0} TRAJ {n} {dt}\n"
    s += "".join(f"{t0 + 1 + i // 3} TP {i} {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}\n" for i, p in enumerate(points))
    return s + f"{t0 + 3 + n // 3} TRUN\n", t0 + 3 + n // 3


def _plan(pct=100, delta=(30, 100, -60)):
    from robot_hmi.kinematics import KinematicModel
    from robot_hmi.trajectory import plan_linear
    m = KinematicModel(lateral=50)
    q0 = (0.0, 20.0, 60.0)
    a = m.tcp(q0)
    p = plan_linear(m, q0, a + list(delta), pct)
    assert p.ok, p.reason
    return m, p, a, a + list(delta)


def _dev(m, tlm, a, b):
    import numpy as np
    P = np.array([m.tcp(t["a"]) for t in tlm])
    u = (b - a) / np.linalg.norm(b - a)
    d = P - a
    return np.linalg.norm(d - np.outer(d @ u, u), axis=1).max()


START = "0 TLM 20\n5 EN 1\n10 ZERO 0 20 60\n"


def test_trajectory_runs_straight_on_real_firmware_code(sim):
    m, p, a, b = _plan()
    s, t = _load(p.points, 50)
    r = sim(START + s + f"{t + int(p.duration * 1000) + 500} \n")
    assert r.has("OK TRUN") and r.tlm[-1]["state"] == "READY" and r.tlm[-1]["homed"]
    assert all(abs(x - y) < 0.01 for x, y in zip(r.deg, p.points[-1]))
    assert _dev(m, r.tlm, a, b) < 0.3
    mv = [x["ms"] for x in r.tlm if x["state"] == "MOVING"]
    assert abs((mv[-1] - mv[0]) / 1000 - p.duration) < 0.15                    # süre plana uyar


def test_trajectory_stop_decelerates_on_path(sim):
    m, p, a, b = _plan()
    s, t = _load(p.points, 50)
    mid = t + int(p.duration * 500)
    r = sim(START + s + f"{mid} STOP\n{mid + 1500} \n")
    assert r.tlm[-1]["state"] == "READY" and r.tlm[-1]["homed"] and _dev(m, r.tlm, a, b) < 0.3
    assert max(abs(x - y) for x, y in zip(r.deg, p.points[-1])) > 1
    ang = [x["a"] for x in r.tlm if x["ms"] >= mid]
    v = [max(abs(q[i] - w[i]) for i in range(3)) for w, q in zip(ang, ang[1:])]
    assert v[5] > 0 and v[-1] == 0                                              # ani değil, rampalı duruş


def test_trajectory_after_estop_still_moves(sim):
    """Kütüphane tuzağı: forceStop sonrası moveTimed sessizce yok sayılır; TRUN önce kuyruğu uyandırmalı."""
    m, p, a, b = _plan()
    s, t = _load(p.points, 200)
    r = sim(START + "50 ESTOP\n100 CLEAR\n" + s + f"{t + int(p.duration * 1000) + 600} \n")
    assert all(abs(x - y) < 0.01 for x, y in zip(r.deg, p.points[-1]))


def test_trajectory_estop_and_heartbeat_loss(sim):
    m, p, a, b = _plan()
    s, t = _load(p.points, 50)
    r = sim(START + s + f"{t + 700} ESTOP\n{t + 701} STAT\n{t + 1500} \n")
    at = next(x["a"] for x in r.tlm if x["ms"] >= t + 701)
    assert r.tlm[-1]["a"] == at and r.has("WARN HOME_LOST ESTOP")               # anında durur
    r = sim(START + s + f"{t + 100} HB\n{t + 2500} \n")
    assert r.has("ALARM FAULT_COMM_TIMEOUT") and r.tlm[-1]["homed"] and _dev(m, r.tlm, a, b) < 0.3


def test_trajectory_validation(sim):
    ok = "20 TRAJ 2 50\n21 TP 0 0 20 60\n"
    assert sim(START + "20 TRAJ 2 50\n21 TP 1 0 20 60\n30 \n").has("ERR TRAJ_DATA")
    assert sim(START + ok + "22 TRUN\n30 \n").has("ERR TRAJ_DATA")              # eksik nokta
    assert sim(START + ok + "22 TP 1 20 20 60\n23 TRUN\n30 \n").has("ERR TRAJ_SPEED")
    assert sim(START + ok + "22 TP 1 0 95 60\n30 \n").has("ERR SOFT_LIMIT")
    assert sim(START + "20 TRAJ 2 50\n21 TP 0 5 20 60\n22 TP 1 5 20 60\n23 TRUN\n30 \n").has("ERR TRAJ_START")
    r = sim(START + ok + "22 JOG 1 1 150\n23 TP 1 0 20 60\n24 TRUN\n400 \n")     # araya giren komut iptal eder
    assert r.has("ERR TRAJ_DATA")


def test_jogv_moves_together_and_expires(sim):
    r = sim(START + "".join(f"{t} JOGV 0.5 -0.5 1 150\n" for t in range(50, 1000, 75)) + "2500 \n")
    d = [a - b for a, b in zip(r.deg, (0, 20, 60))]
    assert d[0] > 5 and d[1] < -2 and d[2] > 5 and r.tlm[-1]["state"] == "READY"
    assert abs(d[0] / 15 - d[2] / 20) < 0.05 and abs(d[1] / -7.5 - d[2] / 20) < 0.05   # oran korunur: birlikte durur
    assert sim("0 EN 1\n5 JOGV 1 0 0 150\n20 \n").has("ERR NOT_HOMED")


def test_traj_size_matches_hmi():
    from robot_hmi.config import TRAJ_MAX_POINTS
    src = open(os.path.join(FW, "src", "config.h"), encoding="utf-8").read()
    assert f"TRAJ_MAX        = {TRAJ_MAX_POINTS};" in src


# ---------------------------------------------------------------- fiziksel E-STOP butonu (GPIO34, NC: basılı = HIGH)
REL = "0 !PIN 34 0\n"


def test_hw_estop_at_standstill_cuts_drivers_and_reference(sim_hw):
    r = sim_hw(REL + START + "100 !PIN 34 1\n200 \n")
    assert r.has("ALARM ESTOP HW") and r.has("WARN HOME_LOST HW_ESTOP") and r.en_pin == 1
    assert r.tlm[-1]["state"] == "ESTOP" and not r.tlm[-1]["homed"] and not r.tlm[-1]["en"]
    assert r.msgs().count("ALARM ESTOP HW") == 1


def test_hw_estop_while_moving_stops_at_once(sim_hw):
    m, p, a, b = _plan()
    s, t = _load(p.points, 50)
    for move, at in (("50 MOVEJ 60 20 60\n", 900), (s, t + 700)):
        r = sim_hw(REL + START + move + f"{at} !PIN 34 1\n{at + 1} STAT\n{at + 800} \n")
        pos = [x["a"] for x in r.tlm if x["ms"] > at]
        assert pos[0] == pos[-1] and r.en_pin == 1 and not r.tlm[-1]["homed"]


def test_hw_estop_release_needs_clear_enable_and_home(sim_hw):
    r = sim_hw(REL + START + "100 !PIN 34 1\n150 CLEAR\n160 EN 1\n200 !PIN 34 0\n250 MOVEJ 10 20 60\n300 \n")
    assert r.has("ERR HW_ESTOP_PRESSED") and r.msgs().count("ERR LATCHED") == 2 and r.en_pin == 1
    r = sim_hw(REL + START + "100 !PIN 34 1\n200 !PIN 34 0\n250 CLEAR\n260 MOVEJ 10 20 60\n300 \n")
    assert r.has("ERR NOT_HOMED") and r.en_pin == 1                           # kendiliğinden enerjilenmez
    r = sim_hw(REL + START + "100 !PIN 34 1\n200 !PIN 34 0\n250 CLEAR\n260 EN 1\n270 ZERO 0 20 60\n"
               "300 MOVEJ 10 20 60\n3000 \n")
    assert r.en_pin == 0 and abs(r.deg[0] - 10) < 0.01


def test_hw_estop_after_software_estop_still_cuts_drivers(sim_hw):
    r = sim_hw(REL + START + "100 ESTOP\n150 STAT\n200 !PIN 34 1\n250 !PIN 34 0\n300 CLEAR\n350 \n")
    assert r.has("STAT ESTOP homed=1 en=1") and r.has("WARN HOME_LOST HW_ESTOP")
    assert r.en_pin == 1 and r.tlm[-1]["state"] == "NEEDS_HOME"


def test_hw_estop_open_wire_at_boot_is_alarm(sim_hw):
    """Buton kopuk/takılı değil: dış pull-up GPIO34'ü HIGH tutar (sim açılışta öyle başlatır) = alarm."""
    r = sim_hw("0 TLM 20\n5 EN 1\n100 \n")
    assert r.has("ALARM ESTOP HW") and r.has("ERR LATCHED") and r.en_pin == 1


def test_hw_estop_disabled_by_default(sim):
    r = sim(START + "100 !PIN 34 1\n200 \n")
    assert r.tlm[-1]["state"] == "READY" and not r.has("ALARM ESTOP HW")


# ---------------------------------------------------------------- limit koruması ve hata izleme (fw0.7)
def test_jog_slows_down_in_limit_band(sim):
    """Limitin son 3°'sinde hız kısılır: kullanıcı duvara dayanmak yerine süzülerek durur."""
    s = "0 TLM 20\n5 EN 1\n10 ZERO 166 0 0\n"
    s += "".join(f"{t} JOG 1 1 150\n" for t in range(20, 3000, 75)) + "4000 \n"
    r = sim(s)
    assert r.msgs().count("WARN LIMIT_NEAR J1") == 1          # bir kez uyarır, her tick'te değil
    assert abs(r.deg[0] - 170.0) < 0.05                       # limitte tam durur
    t_band = next(x["ms"] for x in r.tlm if x["a"][0] >= 167.0)
    t_end = next(x["ms"] for x in r.tlm if x["a"][0] >= 169.95)
    assert t_end - t_band > 3000 / 30.0                       # bantsız 3° ≈ 100 ms; yavaşlatıldı


def test_limit_trip_alarms_and_loses_reference(sim):
    """Konum limitin 1.5° ötesine geçerse (adım kaybı/elle zorlama) kilitli alarm."""
    r = sim("0 TLM 20\n5 EN 1\n10 ZERO 169 0 0\n20 !LOSE 0 2000\n100 MOVEJ 0 0 0\n200 \n")
    assert r.has("ALARM SOFT_LIMIT_TRIP J1") and r.has("WARN HOME_LOST SOFT_LIMIT_TRIP")
    assert r.has("ERR LATCHED") and r.tlm[-1]["state"] == "FAULT_DRV" and not r.tlm[-1]["homed"]


def test_motion_timeout_when_motor_stalls(sim):
    """Motor dönmüyorsa (sıkışma, kopuk bobin, sürücü enerjisiz) hareket zaman aşımına düşer."""
    r = sim(HOMED + "20 !FREEZE 0 1\n30 MOVEJ 30 0 0\n9000 \n")
    assert r.has("ALARM MOTION_TIMEOUT J1") and r.tlm[-1]["state"] == "FAULT_DRV"
    assert r.has("WARN HOME_LOST MOTION_TIMEOUT") and r.en_pin == 0      # tork korunur, enerji kesilmez


def test_step_mismatch_when_driver_commands_are_swallowed(sim):
    """Hareket 'bitti' ama konum hedeften uzak: sürücü komutu yutulmuş (kütüphane tuzağı)."""
    r = sim(HOMED + "20 !DROP 0 1\n30 MOVEJ 30 0 0\n500 \n")
    assert r.has("OK MOVEJ") and r.has("ALARM STEP_MISMATCH J1")
    assert r.tlm[-1]["state"] == "FAULT_DRV" and not r.tlm[-1]["homed"]


def test_normal_move_raises_no_fault(sim):
    r = sim(HOMED + "20 MOVEJ 30 -20 40\n6000 \n")
    assert not any(m.startswith("ALARM") for m in r.msgs()) and r.tlm[-1]["state"] == "READY"


def test_fault_is_latched_until_clear(sim):
    r = sim(HOMED + "20 !FREEZE 0 1\n30 MOVEJ 30 0 0\n9000 !FREEZE 0 0\n9100 MOVEJ 0 0 0\n"
            "9200 CLEAR\n9300 EN 1\n9400 ZERO\n9500 MOVEJ 5 0 0\n12000 \n")
    assert r.msgs().count("ERR LATCHED") == 1 and r.tlm[-1]["state"] == "READY"
    assert abs(r.deg[0] - 5.0) < 0.05                          # CLEAR + ZERO sonrası yine çalışır


def test_driver_diag_cuts_drivers(sim_diag):
    r = sim_diag("0 TLM 20\n5 EN 1\n10 ZERO 0 20 60\n100 !PIN 16 1\n300 \n")
    assert r.has("ALARM DRIVER_FAULT J1") and r.en_pin == 1 and not r.tlm[-1]["en"]
    assert r.tlm[-1]["state"] == "FAULT_DRV" and not r.tlm[-1]["homed"]


def test_driver_diag_disabled_by_default(sim):
    r = sim("0 TLM 20\n5 EN 1\n10 ZERO 0 20 60\n100 !PIN 16 1\n300 \n")
    assert not r.has("ALARM DRIVER_FAULT J1") and r.tlm[-1]["state"] == "READY"


def test_diag_profile_refuses_to_compile_without_pins(tmp_path):
    """Pin yazılmadan DIAG profili yüklenirse yüzen pin sürekli alarm verirdi: derleme durmalı."""
    with pytest.raises(AssertionError):
        build(tmp_path, "-DDRIVER_DIAG_ENABLED=true")


# ---------------------------------------------------------------- güç kesintisi sonrası (NVS)
def test_pose_survives_power_cut(sim_nvs):
    """Açılışta LAST satırı: referans kendiliğinden gelmez, kullanıcıya son poz bildirilir."""
    first = sim_nvs(HOMED + "20 MOVEJ 30 -20 40\n6000 \n")
    assert first.has("LAST 1 0.00 0.00 0.00 homed=0")          # ilk açılışta saklı poz yok
    r = sim_nvs("0 LAST\n50 \n")
    last = [m for m in r.msgs() if m.startswith("LAST")]
    assert last and last[0].startswith("LAST 1 30.00 -20.00 40.00 homed=1")
    assert r.tlm == [] and r.en_pin == 1                       # sürücüler kapalı, referans yok


def test_power_cut_during_motion_is_marked_dirty(sim_nvs):
    sim_nvs(HOMED + "20 MOVEJ 60 0 0\n800 \n")               # hareket sürerken enerji kesildi
    r = sim_nvs("0 LAST\n50 \n")
    assert [m for m in r.msgs() if m.startswith("LAST 0 ")], r.msgs()


def test_stored_pose_is_kept_until_rehome(sim_nvs):
    """Referans alınmadan saklı poz üzerine yazılmaz: kullanıcı onu geri yükleyebilsin."""
    sim_nvs(HOMED + "20 MOVEJ 10 10 10\n4000 \n")
    before = [m for m in sim_nvs("0 LAST\n20 \n").msgs() if m.startswith("LAST")][0]
    sim_nvs("0 EN 1\n10 JOG 1 1 150\n2000 \n")              # referans yok: jog yapıldı, poz korunur
    after = [m for m in sim_nvs("0 LAST\n20 \n").msgs() if m.startswith("LAST")][0]
    assert before == after


# ---------------- Boşta sürücü bırakma: akım test yazılımı (fw0.10, env:esp32dev-akim-test) ----------------
# PDN 3V3'te olduğu için sürücü dururken akımı kendisi düşürmüyor (cızırtı, ısınma). Akım test yazılımı boşta
# kalan eklemin EN'ini bırakır; yalnızca J1 (J2/J3 yerçekimi yükü taşır). Varsayılan firmware'de kapalı.
AKIM = "-DIDLE_RELEASE_MS=2000"


@pytest.fixture(scope="module")
def sim_akim(tmp_path_factory):
    return _runner(tmp_path_factory, AKIM)


@pytest.fixture(scope="module")
def sim_akim_all(tmp_path_factory):
    return _runner(tmp_path_factory, AKIM, "-DIDLE_RELEASE_MASK=0b111")


def test_default_firmware_never_releases(sim):
    r = sim(HOMED + "5000 \n")
    assert r.en_pins == [0, 0, 0]                                    # eski davranış aynen: tork hep tutulur
    assert r.has("BOOT robot-kol fw0.17 NEEDS_HOME")                 # etiket yok


def test_idle_release_only_j1(sim_akim):
    r = sim_akim(HOMED + "1900 \n")
    assert r.en_pins == [0, 0, 0]                                    # 2 s dolmadan bırakılmaz
    r = sim_akim(HOMED + "2100 STAT\n2200 \n")
    assert r.has("BOOT robot-kol fw0.17 akim-test NEEDS_HOME")       # hangi imaj yüklü, arayüzde görünür
    assert r.en_pins == [1, 0, 0]                                    # J1 bırakıldı, J2/J3 tork tutuyor
    assert r.has("STAT READY homed=1 en=1")                          # mantıksal olarak açık, referans korunur
    assert not r.has("WARN HOME_LOST") and r.tlm[-1]["en"] and r.tlm[-1]["homed"]


def test_idle_wake_before_jog_and_movej(sim_akim):
    jog = "".join(f"{t} JOG 1 1 150\n" for t in range(3000, 3500, 75))
    r = sim_akim(HOMED + jog + "3600 \n")
    assert r.en_pins[0] == 0 and r.deg[0] > 1.0                      # sürücü önce açıldı, sonra adım (SIMERR yok)
    r = sim_akim(HOMED + "3000 MOVEJ 10 -5 0\n3300 \n")
    assert r.en_pins == [0, 0, 0] and r.has("OK MOVEJ") and 0 < r.deg[0] < 10


def test_idle_rerelease_after_motion(sim_akim):
    r = sim_akim(HOMED + "3000 MOVEJ 5 0 0\n7000 \n")             # ~1.3 s hareket, sonra tekrar 2 s boşta
    assert abs(r.deg[0] - 5) < 0.01 and r.en_pins == [1, 0, 0]
    assert r.has("OK MOVEJ") and not r.has("ALARM")


def test_idle_release_all_joints_and_trajectory(sim_akim_all):
    r = sim_akim_all(HOMED + "2500 \n")
    assert r.en_pins == [1, 1, 1] and r.tlm[-1]["en"]
    pts = "".join(f"{3000 + k} TP {k} {k * 0.3:.1f} {k * 0.15:.2f} 0\n" for k in range(5))   # fw0.14 ivme sınırı içinde
    r = sim_akim_all(HOMED + "2900 TRAJ 5 100\n" + pts + "3010 TRUN\n3400 \n")
    assert r.has("OK TRUN") and r.en_pins == [0, 0, 0]               # yörünge üç eklemi birlikte uyandırır


def test_idle_release_cleared_by_en(sim_akim):
    r = sim_akim(HOMED + "2500 EN 0\n2600 EN 1\n2700 \n")
    assert r.en_pins == [0, 0, 0]                                    # EN 1 üç sürücüyü de açar
    r = sim_akim(HOMED + "2500 EN 0\n2700 \n")
    assert r.en_pins == [1, 1, 1] and r.has("WARN HOME_LOST DISABLED")


# ---------------------------------------------------------------- S eğrili rampa (fw0.14)
HOMED_FAST = "0 TLM 10\n5 EN 1\n10 ZERO\n"                          # 100 Hz telemetri: rampa ayrıntısı görünsün

def test_ramp_starts_smoothly(sim):
    """Kalkışta ivme 0'dan başlar (S eğrisi): ilk 0.1 s'de yol sabit ivmeli rampanın çok altında kalır.

    Duruş tarafı aynı rampayla (setLinearAcceleration iki uca da uygulanır); mesafesi aşağıdaki testte."""
    r = sim(HOMED_FAST + "20 SPEED 100\n100 MOVEJ 10 0 0\n2500 \n")
    a = {t["ms"]: t["a"][0] for t in r.tlm}
    start = max(ms for ms in a if ms <= 100)
    t1 = min(ms for ms in a if ms >= start + 100)
    dt = (t1 - start) / 1000.0
    assert 0 < a[t1] < 0.5 * 30 * dt ** 2 / 2                         # sabit 30 °/s² olsa 0.15° (fw0.13: 0.3°)
    assert r.has("OK MOVEJ") and abs(r.deg[0] - 10) < 0.01
    assert max(a.values()) < 10.005                                    # duruşta hedefi aşmaz


def test_ramp_rise_time_matches_hmi():
    sys.path.insert(0, os.path.join(ROOT, "hmi"))
    from robot_hmi.config import ACC_RISE_S
    h = open(os.path.join(FW, "src", "config.h"), encoding="utf-8").read()
    assert float(re.search(r"ACC_RISE_S\s*=\s*([\d.]+)f", h).group(1)) == ACC_RISE_S
    src = open(os.path.join(FW, "src", "main.cpp"), encoding="utf-8").read()
    assert "setLinearAcceleration" in src                             # applySpeed her harekette S eğrisini kurar


def test_jog_stop_distance_matches_hmi_estimate(sim):
    """Arayüzün duruş mesafesi formülü (ramp_stop_deg) firmware rampasıyla aynı."""
    sys.path.insert(0, os.path.join(ROOT, "hmi"))
    from robot_hmi.config import JOINTS, ramp_stop_deg
    ticks = list(range(100, 2500, 75))
    r = sim(HOMED_FAST + "20 SPEED 100\n" + "".join(f"{t} JOG 1 1 150\n" for t in ticks) + "4000 \n")
    v = JOINTS[0].max_vel
    rel = next(t["a"][0] for t in r.tlm if t["ms"] >= ticks[-1] + 150)   # TTL doldu, duruş başladı
    assert abs((r.deg[0] - rel) - ramp_stop_deg(v, JOINTS[0].max_acc)) < 0.5   # ~15.0°, 10 ms örnekleme payı


def test_mock_joint_uses_same_ramp():
    """MOCK eklem modeli firmware ile aynı S eğrili rampayı izler: aynı duruş mesafesi."""
    sys.path.insert(0, os.path.join(ROOT, "hmi"))
    from robot_hmi.config import JOINTS, ramp_stop_deg
    from robot_hmi.transport import _SimJoint
    j = _SimJoint()
    j.start("run", JOINTS[0].max_vel, JOINTS[0].max_acc)
    for _ in range(3000):
        j.step(0.001)
    assert j.vel == pytest.approx(JOINTS[0].max_vel)
    p0 = j.pos
    j.stop()
    while j.running:
        j.step(0.001)
    assert j.pos - p0 == pytest.approx(ramp_stop_deg(JOINTS[0].max_vel, JOINTS[0].max_acc), abs=0.05)
