"""J4 bilek servosu (fw0.12): firmware sürücüsü, protokol, MOCK sözleşmesi, controller ve 3B takım geometrisi.

J4 (MG996R, GPIO23) ön kol ekseni etrafında döner (roll). `-DJ4_SERVO=1` ile açılır; `esp32dev-gripper`
profili ("Bilek ve gripper") gripper ile birlikte açar. Bkz. CLAUDE.md "J4".
"""
import json
import os
import re
import subprocess
import time

import numpy as np
import pytest

from robot_hmi import config, protocol as pr
from robot_hmi.controller import RobotController
from robot_hmi.kinematics import KinematicModel
from robot_hmi.program import Program, ProgramRunner, Step, _clone
from robot_hmi.safety import Result
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotSnapshot, RobotStateStore
from robot_hmi.transport import MockRobotTransport

from .fwsim import FW, FirmwareSimTransport, build
from .test_endtoend import HOME, _replies, connect, texts
from .test_firmware_sim import Run

J4 = "-DJ4_SERVO=1"
GRIP = "-DGRIPPER_TYPE=1"


def _runner(exe):
    def run(script: str):
        out = subprocess.run([exe], input=script, capture_output=True, text=True, timeout=60).stdout
        return Run(out.splitlines())
    return run


@pytest.fixture(scope="module")
def exe_plain(tmp_path_factory):
    return build(tmp_path_factory.mktemp("fw_j4_plain"))


@pytest.fixture(scope="module")
def exe_both(tmp_path_factory):
    return build(tmp_path_factory.mktemp("fw_j4_both"), GRIP, J4)


@pytest.fixture(scope="module")
def exe_j4(tmp_path_factory):
    return build(tmp_path_factory.mktemp("fw_j4_only"), J4)


@pytest.fixture(scope="module")
def jsim(exe_both):
    return _runner(exe_both)


def j4_tlm(r: Run):
    """J4'lü telemetri: (ms, açı, durum) listesi."""
    out = []
    for ln in r.lines[:-1]:
        ms, _, body = ln.partition(" ")
        if body.startswith("T,"):
            p = body.split(",")
            assert len(p) == 13, body
            out.append((int(ms), float(p[11]), p[12]))
    return out


def ledc1(r: Run):
    return [tuple(int(x) for x in m.split()[2:4]) for m in r.msgs() if m.startswith("SIM LEDC")]


def duty(us: float) -> int:
    return int(us * 65536 * 50 / 1e6 + 0.5)


def us(deg: float, center: float = 1500.0) -> float:
    return center + deg * 2000.0 / 180.0


# ------------------------------------------------------------------ sabitler tek kaynakta
def test_hmi_j4_constants_match_firmware_config():
    src = open(os.path.join(FW, "src", "config.h"), encoding="utf-8").read()

    def define(name):
        return float(re.search(r"#define " + name + r" (-?[\d.]+)f?", src).group(1))

    def const(name):
        return float(re.search(name + r"\s*=\s*(-?[\d.]+)", src).group(1))

    assert define("J4_PIN") == 23
    assert define("J4_MIN_DEG") == config.J4_MIN_DEG and define("J4_MAX_DEG") == config.J4_MAX_DEG
    assert define("J4_MAX_VEL_DEG_S") == config.J4_MAX_VEL_DEG_S
    assert const("J4_US_CENTER_DEFAULT") == config.J4_US_CENTER_DEFAULT
    assert const("J4_CENTER_MIN") == config.J4_CENTER_MIN and const("J4_CENTER_MAX") == config.J4_CENTER_MAX
    assert const("J4_SPAN_MIN_DEG") == config.J4_SPAN_MIN_DEG
    assert const("J4_VEL_MIN_DEG_S") == config.J4_VEL_MIN_DEG_S
    assert config.J4_US_PER_DEG == pytest.approx(2000.0 / 180.0)
    assert re.search(r"#ifndef J4_SERVO\s*\n#define J4_SERVO 0", src), "varsayılan firmware J4'süz derlenmeli"
    ini = open(os.path.join(FW, "platformio.ini"), encoding="utf-8").read()
    m = re.search(r"^\[env:esp32dev-gripper\]\s*\nbuild_flags = (.+)$", ini, re.M)
    assert m and "J4_SERVO=1" in m.group(1) and "GRIPPER_TYPE=1" in m.group(1)


# ------------------------------------------------------------------ varsayılan firmware: değişiklik yok
def test_default_firmware_rejects_j4_and_keeps_old_jog(exe_plain):
    r = _runner(exe_plain)("0 TLM 100\n5 EN 1\n10 J4 30\n20 J4OFF\n30 J4CAL 1500 -90 90\n40 JOG 4 1\n"
                           "50 !LEDC 1\n300 \n")
    assert [m for m in r.msgs() if m.startswith("ERR")] == ["ERR NO_J4"] * 3 + ["ERR JOINT"]
    assert ledc1(r) == [(-1, 0)]
    for ln in r.lines[:-1]:
        body = ln.partition(" ")[2]
        if body.startswith("T,"):
            assert len(body.split(",")) == 9, body


def test_j4_only_build_reports_no_gripper(exe_j4):
    r = _runner(exe_j4)("0 TLM 100\n10 GRIP 50\n250 \n")
    assert r.has("BOOT robot-kol fw0.17 j4-servo NEEDS_HOME") and r.has("ERR NO_GRIPPER")
    t = [ln.partition(" ")[2] for ln in r.lines[:-1] if ln.partition(" ")[2].startswith("T,")]
    assert t and all(x.split(",")[9:] == ["-1", "N", "0.0", "R"] for x in t)
    m = pr.parse_line(t[0]).tlm
    assert m.grip_state is None and m.j4_state == "R" and m.j4 is None


# ------------------------------------------------------------------ J4'lü firmware
def test_boot_released_until_first_command(jsim):
    r = jsim("0 TLM 100\n5 !LEDC 1\n250 \n")
    assert r.has("BOOT robot-kol fw0.17 gripper-servo j4-servo NEEDS_HOME")
    assert ledc1(r) == [(-1, 0)]
    assert all(s == "R" for _, _, s in j4_tlm(r))


def test_j4_pwm_and_speed_limit_without_motors(jsim):
    """Motorlar kapalı, referans yok: J4 yine çalışır (servo ayrı beslenir). İstenen 60 °/s sınırı."""
    r = jsim("0 TLM 100\n10 J4 30\n20 !LEDC 1\n100 J4 -30 60\n600 !LEDC 1\n1200 !LEDC 1\n1300 \n")
    assert r.has("OK J4")
    lc = ledc1(r)
    assert lc[0] == (23, duty(us(30)))                     # bırakılmışken ilk komut doğrudan hedefe
    assert lc[1][0] == 23 and duty(us(-30)) < lc[1][1] < duty(us(30))
    assert lc[2] == (23, duty(us(-30)))
    t = dict((ms, (a, s)) for ms, a, s in j4_tlm(r))
    assert t[100][0] == pytest.approx(30, abs=1.3)                   # aynı ms'de ilk adım (1.2°) atılmış olabilir
    assert t[600][1] == "M" and t[600][0] == pytest.approx(0, abs=1.5)      # 60 °/s: 0.5 sn'de 30°
    assert t[1200] == (-30.0, "H")


def test_j4_default_speed_is_fast(jsim):
    """fw0.15: hızsız J4 180 °/s (60 °/s'de darbe çerçevede ~13 µs ilerliyor, servo kesik gidiyordu)."""
    r = jsim("0 TLM 100\n10 J4 -30\n100 J4 30\n500 \n")
    t = dict((ms, (a, s)) for ms, a, s in j4_tlm(r))
    assert t[200][1] == "M" and 10 <= t[200][0] + 30 <= 22         # 0.1 sn'de ~18°
    assert t[500] == (30.0, "H")                                   # 60° ~0.33 sn


def test_j4_pwm_updates_once_per_frame(jsim):
    """Darbe en fazla 20 ms'de bir güncellenir: her adım ~3.6° (180 °/s), servo ölü bandının çok üstünde."""
    r = jsim("0 J4 -60\n100 J4 60\n130 !LEDC 1\n135 !LEDC 1\n150 !LEDC 1\n400 \n")
    a, b, c = (d for _, d in ledc1(r))
    assert a == b and c > b                                        # çerçeve içinde değişmez, sonra ilerler


@pytest.mark.parametrize("cmd,err", [("J4 91", "SOFT_LIMIT"), ("J4 -91", "SOFT_LIMIT"), ("J4", "ARGS"),
                                     ("J4 10 0.5", "ARGS"), ("J4 10 181", "ARGS"), ("J4 1 2 3", "ARGS"),
                                     ("JOG 4 1", "J4_RELEASED")])
def test_j4_rejects_bad_args(jsim, cmd, err):
    r = jsim(f"0 {cmd}\n50 !LEDC 1\n100 \n")
    assert r.has("ERR " + err) and ledc1(r) == [(-1, 0)]


def test_j4_jog_is_dead_man(jsim):
    r = jsim("0 TLM 100\n10 J4 0\n100 JOG 4 1 300\n200 JOG 4 1 300\n1000 \n")
    t = dict((ms, (a, s)) for ms, a, s in j4_tlm(r))
    # son tik 200 ms + 300 ms TTL = 500 ms'de durur: ~72° (180 °/s x 0.4 sn)
    assert t[1000][1] == "H" and 64 <= t[1000][0] <= 80
    assert t[900] == t[1000]


@pytest.mark.parametrize("stop", ["STOP", "ESTOP", "EN 0"])
def test_any_stop_freezes_j4_and_keeps_holding(jsim, stop):
    r = jsim("0 TLM 100\n5 EN 1\n10 J4 -60\n100 J4 60 60\n1000 " + stop + "\n1500 !LEDC 1\n1600 \n")
    t = [(a, s) for ms, a, s in j4_tlm(r) if ms >= 1100]
    assert t and len(set(t)) == 1 and t[0][1] == "H" and -10 < t[0][0] < 10     # yolun ortasında durdu
    pin, d = ledc1(r)[0]
    assert pin == 23 and duty(us(-60)) < d < duty(us(60))  # darbe sürüyor: bilek düşmez


def test_latched_blocks_j4_but_allows_release_and_cal(jsim):
    r = jsim("0 J4 20\n100 ESTOP\n110 J4 40\n120 JOG 4 1\n130 J4CAL 1550 -45 45\n140 J4OFF\n"
             "150 J4CAL 1550 -45 45\n160 !LEDC 1\n170 CLEAR\n180 J4 50\n190 J4 45\n200 !LEDC 1\n400 \n")
    got = [m for m in r.msgs() if m.startswith(("OK J4", "ERR"))]
    assert got == ["OK J4", "ERR LATCHED", "ERR LATCHED", "ERR J4_ACTIVE", "OK J4OFF", "OK J4CAL",
                   "ERR SOFT_LIMIT", "OK J4"]
    assert ledc1(r) == [(-1, 0), (23, duty(us(45, 1550)))]


@pytest.mark.parametrize("args", ["1100 -90 90", "1900 -90 90", "1500 -95 90", "1500 -90 95", "1500 0 5",
                                  "1500 -90", "1500 -90 90 1"])
def test_j4cal_validation(jsim, args):
    r = jsim(f"0 J4CAL {args}\n50 \n")
    assert r.has("ERR ARGS")


def test_gripper_still_works_next_to_j4(jsim):
    r = jsim("0 TLM 100\n10 GRIP 100\n20 J4 -45\n30 !LEDC 0\n40 !LEDC 1\n300 \n")
    assert ledc1(r) == [(32, duty(922)), (23, duty(us(-45)))]


# ------------------------------------------------------------------ protokol
def test_parse_j4_telemetry():
    t = pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,42,M,-12.5,H").tlm
    assert t.gripper == 42 and t.grip_state == "M" and t.j4 == -12.5 and t.j4_state == "H"
    n = pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,-1,N,0.0,R").tlm
    assert n.gripper is None and n.grip_state is None and n.j4 is None and n.j4_state == "R"
    old = pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,42,M").tlm
    assert old.j4 is None and old.j4_state is None
    assert pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,42,M,5,X").kind == "RAW"
    assert pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,42,M,nan,H").kind == "RAW"


def test_j4_command_builders():
    assert pr.j4(30) == "J4 30.0" and pr.j4(-12.34, 20) == "J4 -12.3 20"
    assert pr.j4_off() == "J4OFF" and pr.j4_cal(1500, -90, 90) == "J4CAL 1500 -90 90"
    assert pr.jog(3, 1.0, 150) == "JOG 4 1.000 150"
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            pr.j4(bad)
    with pytest.raises(ValueError):
        pr.j4(10, 0)
    assert "J4" in pr.MOTION_HEADS and "J4OFF" not in pr.MOTION_HEADS
    assert pr.explain_err("J4_RELEASED").startswith("J4 serbest")


# ------------------------------------------------------------------ MOCK <-> firmware sözleşmesi
J4_SCRIPT = [
    "J4 30", "J4 91", "J4", "J4 10 0.5", "JOG 4 1", "J4CAL 1550 -45 45", "J4OFF", "JOG 4 1", "J4CAL 1550 -45 45",
    "J4CAL 1100 -45 45", "J4CAL 1500 0 5", "J4 50", "J4 -45 20", "JOG 4 0", "JOG 4 -1", "STOP", "ESTOP", "J4 0",
    "JOG 4 1", "J4OFF", "J4CAL 1500 -90 90", "CLEAR", "J4 0", "GRIP 50", "EN 0", "STAT",
]


def test_mock_with_j4_matches_j4_firmware(exe_both):
    real = _replies(FirmwareSimTransport(exe_both), J4_SCRIPT)
    mock = _replies(MockRobotTransport(gripper=True, j4=True), J4_SCRIPT)
    assert mock == real, "\n".join(f"{i:2d} mock={m!r} fw={r!r}"
                                  for i, (m, r) in enumerate(zip(mock + [""] * len(real),
                                                                 real + [""] * len(mock))) if m != r)


def test_mock_j4_only_matches_firmware(exe_j4):
    script = ["GRIP 50", "J4 10", "GRIPOFF", "J4OFF"]
    assert _replies(MockRobotTransport(j4=True), script) == _replies(FirmwareSimTransport(exe_j4), script)


def test_mock_boot_line_and_telemetry_fields():
    m = MockRobotTransport(gripper=True, j4=True)
    m.open()
    m.write("TLM 20")
    time.sleep(0.05)
    lines = m.read_lines()
    assert "BOOT mock fw0.17 gripper-servo j4-servo NEEDS_HOME" in lines
    t = next(pr.parse_line(ln).tlm for ln in lines if ln.startswith("T,"))
    assert t.j4_state == "R" and t.j4 is None and t.grip_state == "R"


# ------------------------------------------------------------------ controller (MOCK)
@pytest.fixture
def rig(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev)
    yield c, st, ev, log, waiter
    c.shutdown()


def _connect(c, st, w, **kw):
    c.set_speed(100)
    m = MockRobotTransport(**kw)
    assert c.connect(m).ok
    assert w(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale)
    return m


def test_controller_drives_j4_without_motors(rig):
    c, st, ev, log, w = rig
    assert not c.j4_move(10).ok                                 # bağlı değil
    assert c.set_j4_cal(1550, -45, 45).ok
    m = _connect(c, st, w, gripper=True, j4=True)
    s = st.snapshot()
    assert s.has_j4 and s.j4_state == "R" and s.j4 is None and not s.enabled
    assert w(lambda: m._j4_center == 1550 and m._j4_lim == (-45, 45))      # serbestken gönderildi
    assert not c.j4_jog(1).ok                                   # konum bilinmiyor
    assert not c.j4_move(60).ok                                 # Ayarlar'daki sınır
    assert c.j4_move(20).ok
    assert w(lambda: st.snapshot().j4 == 20 and st.snapshot().j4_state == "H")
    assert m.j4_us == pytest.approx(1550 + 20 * 2000 / 180)
    for _ in range(4):                                          # dead-man tikleri
        assert c.j4_jog(1).ok
        time.sleep(0.075)
    c.j4_jog_release()
    assert w(lambda: st.snapshot().j4_state == "H" and st.snapshot().j4 > 20)
    # tutarken ayar değişmez; Bırak'tan sonra kendiliğinden gönderilir
    assert c.set_j4_cal(1500, -90, 90).ok
    time.sleep(0.2)
    assert m._j4_center == 1550
    assert c.j4_release().ok
    assert w(lambda: m._j4_center == 1500 and m._j4_lim == (-90, 90))
    assert "Cihaz reddetti" not in texts(ev)


def test_controller_j4_validation(rig):
    c, st, ev, log, w = rig
    assert not c.set_j4_cal(1000, -90, 90).ok
    assert not c.set_j4_cal(1500, -100, 90).ok
    assert not c.set_j4_cal(1500, 0, 5).ok
    _connect(c, st, w, gripper=True)                            # J4'süz cihaz
    assert not st.snapshot().has_j4
    r = c.j4_move(0)
    assert not r.ok and "J4 yok" in r.reason
    assert not c.j4_release().ok
    assert c.console("J4CAL 1500 -90 90").ok is False


def test_controller_console_j4_goes_through_safety(rig):
    c, st, ev, log, w = rig
    _connect(c, st, w, gripper=True, j4=True)
    assert not c.console("J4 120").ok
    assert c.console("J4 -15").ok
    assert w(lambda: st.snapshot().j4 == -15)
    assert c.console("J4OFF").ok
    assert w(lambda: st.snapshot().j4_state == "R")


def test_estop_blocks_j4_until_cleared(rig):
    c, st, ev, log, w = rig
    _connect(c, st, w, j4=True)
    assert c.j4_move(10).ok
    assert w(lambda: st.snapshot().j4 == 10)
    c.estop()
    assert w(lambda: st.snapshot().latched)
    assert not c.j4_move(0).ok
    assert c.j4_release().ok                                    # kilitliyken de serbest bırakılır
    assert w(lambda: st.snapshot().j4_state == "R")


# ------------------------------------------------------------------ kinematik / takım
def test_default_tcp_is_gripper_tip():
    """Bileksiz kol (J4 + gripper): J4 korna yüzü J3'ten 256.5 mm (Montaj1.STEP), gripper 42 + 35 mm -> 333.5 mm.
    1.13.0'dan beri l3 = J3 -> J4 servo üstü (251.1) ve takım ayrı (`wrist`)."""
    from robot_hmi.kinematics import BUNDLED_CONFIG, WristGeometry, load_model
    assert config.TOOL_LEN_MM == 77.0
    m = KinematicModel(wrist=WristGeometry(enabled=False))
    assert float(m.tool_vector()[2]) == pytest.approx(config.J4_FLANGE_FROM_J3_MM + config.TOOL_LEN_MM)
    assert np.allclose(m.tool_vector()[:2], 0) and m.l3 == pytest.approx(config.J4_TOP_FROM_J3_MM)
    assert load_model(BUNDLED_CONFIG).l3 == pytest.approx(251.1)


def test_ik_roundtrip_with_gripper_tcp_and_lateral_offset():
    """Bileksiz kolda (J3 -> TCP 333.5) ve ölçülecek ~28 mm yanal ofsetle FK -> IK tutarlı, limitler içinde."""
    from robot_hmi.kinematics import WristGeometry
    bare = WristGeometry(enabled=False)
    for m in (KinematicModel(wrist=bare), KinematicModel(wrist=bare, lateral=28.0)):
        rng = np.random.default_rng(7)
        lo = np.array([j.min_deg for j in config.JOINTS]) + 8
        hi = np.array([j.max_deg for j in config.JOINTS]) - 8
        n = 0
        for _ in range(300):
            q = rng.uniform(lo, hi)
            if abs(q[2]) < 8 or m.fk(q).elbow[2] < m.floor_z + m.clearance:
                continue
            t = m.tcp(q)
            if t[2] < m.floor_z + m.clearance:
                continue
            r = m.ik_solve(t, q)
            assert r.solution is not None, (q, r.reason)
            assert np.linalg.norm(m.tcp(r.solution) - t) < 1e-6
            n += 1
        assert n > 100
    assert KinematicModel(wrist=bare).max_reach() == pytest.approx(248.2 + 333.5, abs=1e-6)


# ------------------------------------------------------------------ program adımı
def test_j4_step_schema_roundtrip(tmp_path):
    p = Program("b", [Step("MOVE_J", "P1", angles=list(HOME)), Step("J4", "Bilek", j4=45.0),
                      Step("GRIPPER", "Kapat", grip=0.0)])
    d = json.loads(p.to_json())
    assert d["schema_version"] == 4
    assert d["steps"][1] == {"type": "J4", "name": "Bilek", "j4": 45.0}
    path = str(tmp_path / "b.json")
    p.save(path)
    q = Program.load(path)
    assert q.steps[1].j4 == 45.0 and q.steps[1].describe() == "Bilek J4 +45.0°"
    assert _clone(q).steps[1].j4 == 45.0
    # J4 adımı yoksa eski sürümlerin okuduğu şema yazılır
    assert json.loads(Program("g", [Step("GRIPPER", grip=0.0)]).to_json())["schema_version"] == 3
    assert json.loads(Program("w", [Step("WAIT", seconds=1)]).to_json())["schema_version"] == 2
    with pytest.raises(ValueError):
        Program.from_json(json.dumps({"schema_version": 5, "steps": []}))


def test_j4_step_validation():
    for bad in (-90.5, 91.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            Step("J4", "x", j4=bad).validate()
    Step("J4", "x", j4=-90.0).validate()
    Step("J4", "x", j4=90.0).validate()


def _snap(**kw):
    base = dict(connected=True, tlm_stale=False, enabled=True, homed=True, fsm="READY", speed_pct=100)
    return RobotSnapshot(**{**base, **kw})


def test_runner_refuses_j4_program_without_j4():
    snap = _snap()
    r = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap, lambda *a: None, j4=lambda d: Result(True))
    err = r.start(Program("p", [Step("J4", "b", j4=10.0)]))
    assert err and "J4 yok" in err
    r2 = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap, lambda *a: None)
    assert "desteklenmiyor" in r2.start(Program("p", [Step("J4", "b", j4=10.0)]))


def test_runner_waits_for_j4_to_arrive_and_settle():
    clock = [0.0]
    snap = [_snap(has_j4=True, j4=0.0, j4_state="H")]
    sent, notes = [], []
    r = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap[0], lambda lvl, t: notes.append(t),
                      clock=lambda: clock[0], j4=lambda d: sent.append(d) or Result(True))
    assert r.start(Program("p", [Step("J4", "b", j4=60.0)])) is None
    r.tick()
    assert sent == [60.0]
    for t, pos, st in ((0.2, 12.0, "M"), (0.6, 36.0, "M"), (1.0, 60.0, "H")):
        clock[0] = t
        snap[0] = RobotSnapshot(**{**vars(snap[0]), "j4": pos, "j4_state": st})
        r.tick()
        assert r.state == "RUNNING"
    clock[0] = 1.0 + config.J4_SETTLE_S + 0.01
    r.tick()
    assert r.state == "IDLE" and any("tamamlandı" in n for n in notes)


def test_runner_j4_timeout_and_refusal_fail():
    clock = [0.0]
    snap = _snap(has_j4=True, j4=0.0, j4_state="M")
    notes = []
    r = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap, lambda lvl, t: notes.append(t),
                      clock=lambda: clock[0], j4=lambda d: Result(True))
    r.start(Program("p", [Step("J4", "b", j4=90.0)]))
    r.tick()
    clock[0] = 2 * (90 / config.J4_MAX_VEL_DEG_S + config.J4_SETTLE_S) + 2.5
    r.tick()
    assert r.state == "IDLE" and any("J4 hedefe varmadı" in n for n in notes)
    r3 = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap, lambda lvl, t: notes.append(t),
                       clock=lambda: clock[0], j4=lambda d: Result(False, "sınır dışı"))
    r3.start(Program("p", [Step("J4", "b", j4=80.0)]))
    r3.tick()
    assert r3.state == "IDLE" and "sınır dışı" in notes[-1]


def test_program_duration_and_preview_count_j4_steps():
    from robot_hmi.collision import program_preview
    from robot_hmi.program import j4_step_time
    from robot_hmi.workspace import program_duration
    m = KinematicModel()
    steps = [Step("J4", "a", j4=60.0), Step("J4", "b", j4=-30.0), Step("WAIT", "c", seconds=1.0)]
    first = 180 / config.J4_MAX_VEL_DEG_S + config.J4_SETTLE_S      # başta J4 bilinmiyor: en kötü durum
    second = 90 / config.J4_MAX_VEL_DEG_S + config.J4_SETTLE_S
    assert j4_step_time(None, 60.0, 100) == pytest.approx(first)
    assert j4_step_time(0.0, 30.0, 50) == pytest.approx(30 / (config.J4_MAX_VEL_DEG_S * 0.5) + config.J4_SETTLE_S)
    assert program_duration(m, steps, list(HOME), 100) == pytest.approx(first + second + 1.0)
    pv = program_preview(m, steps, list(HOME), 100)
    assert pv.duration == pytest.approx(first + second + 1.0) and not pv.issues


def test_controller_limits_apply_to_program_steps(rig):
    c, st, ev, log, w = rig
    assert c.set_j4_cal(1500, -45, 45).ok
    _connect(c, st, w, j4=True)
    assert c.runner.start(Program("p", [Step("J4", "b", j4=60.0)])) is None   # dosya sınırı ±90 içinde
    assert w(lambda: c.runner.status()[0] == "IDLE")
    assert "Program hata ile durdu" in texts(ev) and st.snapshot().j4 is None


# ------------------------------------------------------------------ uçtan uca: gerçek firmware kodu
@pytest.fixture
def e2e(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev, model=KinematicModel())
    yield c, st, ev, log, waiter
    c.shutdown()


def test_pick_rotate_place_program_on_firmware(e2e, exe_both):
    """J1–J3 + J4 + gripper: al, bileği çevir, bırak; gerçek firmware koduyla."""
    c, st, ev, log, w = e2e
    connect(c, st, w, exe_both)
    c.set_speed(100)
    assert w(lambda: st.snapshot().has_j4 and st.snapshot().has_gripper and st.snapshot().j4_state == "R")
    p = Program("al-çevir-bırak", [
        Step("GRIPPER", "Aç", grip=100.0),
        Step("J4", "Düz", j4=0.0),
        Step("MOVE_J", "Al", angles=[8.0, 20.0, 60.0]),
        Step("GRIPPER", "Kapat", grip=0.0),
        Step("J4", "Çevir", j4=90.0),
        Step("MOVE_L", "Bırak", angles=list(HOME)),
        Step("J4", "Eğ", j4=-45.0),
        Step("GRIPPER", "Aç", grip=100.0),
    ])
    assert c.runner.start(p, "once") is None
    assert w(lambda: c.runner.status()[0] == "IDLE" and c.runner.cycles == 1, timeout=60), texts(ev)
    assert "Program tamamlandı" in texts(ev), texts(ev)
    s = st.snapshot()
    assert s.j4 == -45 and s.j4_state == "H" and s.gripper == 100 and not s.alarms
    assert all(abs(a - b) < 0.2 for a, b in zip(s.angles, HOME))


def test_estop_during_j4_step_holds_on_firmware(e2e, exe_both):
    c, st, ev, log, w = e2e
    connect(c, st, w, exe_both)
    c.set_speed(20)                                             # 12 °/s: yarı yolda yakalanır
    assert c.j4_move(-90).ok
    assert w(lambda: st.snapshot().j4 == -90 and st.snapshot().j4_state == "H")
    assert c.runner.start(Program("j", [Step("J4", "b", j4=90.0)]), "once") is None
    assert w(lambda: st.snapshot().j4_state == "M", timeout=3)
    time.sleep(0.5)
    c.estop()
    assert w(lambda: st.snapshot().fsm == "ESTOP" and st.snapshot().j4_state == "H", timeout=2)
    a = st.snapshot().j4
    time.sleep(0.4)
    assert st.snapshot().j4 == a and -90 < a < 90
    assert c.runner.status()[0] == "IDLE"


def test_app_mock_port_has_gripper_and_j4():
    """Arayüzdeki MOCK seçeneği tam donanımlı kolu (6 eksen bilek profili) taklit etmeli; yoksa J4–J6 satırları
    simülasyonda görünmez (v1.15.2)."""
    import ast
    src = open(os.path.join(os.path.dirname(__file__), "..", "robot_hmi", "ui", "main_window.py"), encoding="utf-8").read()
    calls = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call)
             and getattr(n.func, "id", "") == "MockRobotTransport"]
    assert calls and all({k.arg: getattr(k.value, "value", None) for k in c.keywords} == {"gripper": True, "j56": True}
                         for c in calls)
    from robot_hmi.transport import make_transport
    m = make_transport("MOCK")
    assert m.gripper and m.j4 and m.j56
