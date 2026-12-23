"""Gripper altyapısı (fw0.11): firmware sürücü katmanı, protokol, MOCK, controller ve program adımı.

Gripper donanımı henüz yok: varsayılan firmware gripper'sız derlenir ve eski davranışı birebir korur.
Servo gripper `-DGRIPPER_TYPE=1` (env:esp32dev-gripper) ile açılır. Bkz. CLAUDE.md "Gripper".
"""
import json
import os
import re
import subprocess
import time

import pytest

from robot_hmi import config, protocol as pr
from robot_hmi.controller import RobotController
from robot_hmi.kinematics import KinematicModel
from robot_hmi.program import Program, ProgramRunner, Step, _clone, EditHistory
from robot_hmi.safety import Result
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotSnapshot, RobotStateStore
from robot_hmi.transport import MockRobotTransport

from .fwsim import FW, FirmwareSimTransport, build
from .test_endtoend import HOME, _replies, connect, texts
from .test_firmware_sim import Run

GRIP = "-DGRIPPER_TYPE=1"


def _runner(exe):
    def run(script: str):
        out = subprocess.run([exe], input=script, capture_output=True, text=True, timeout=60).stdout
        return Run(out.splitlines())
    return run


@pytest.fixture(scope="module")
def exe_plain(tmp_path_factory):
    return build(tmp_path_factory.mktemp("fw_plain"))


@pytest.fixture(scope="module")
def exe_grip(tmp_path_factory):
    return build(tmp_path_factory.mktemp("fw_grip"), GRIP)


@pytest.fixture(scope="module")
def sim(exe_plain):
    return _runner(exe_plain)


@pytest.fixture(scope="module")
def gsim(exe_grip):
    return _runner(exe_grip)


def grip_tlm(r: Run):
    """Gripper'lı telemetri: (ms, açıklık, durum) listesi."""
    out = []
    for ln in r.lines[:-1]:
        ms, _, body = ln.partition(" ")
        if body.startswith("T,"):
            p = body.split(",")
            assert len(p) == 11, body
            out.append((int(ms), int(p[9]), p[10]))
    return out


def ledc(r: Run):
    """'!LEDC 0' sorgularının yanıtları: (pin, görev) listesi."""
    return [tuple(int(x) for x in m.split()[2:4]) for m in r.msgs() if m.startswith("SIM LEDC")]


def duty(us: float) -> int:
    return int(us * 65536 * 50 / 1e6 + 0.5)


def hb(t0, t1, period=200):
    return "".join(f"{t} HB\n" for t in range(t0, t1, period))


# ------------------------------------------------------------------ sabitler tek kaynakta
def test_hmi_gripper_constants_match_firmware_config():
    src = open(os.path.join(FW, "src", "config.h"), encoding="utf-8").read()

    def define(name):
        return float(re.search(r"#define " + name + r" ([\d.]+)f?", src).group(1))

    def const(name):
        return float(re.search(name + r"\s*=\s*([\d.]+)", src).group(1))

    assert define("GRIPPER_SPEED_PCT_S") == config.GRIPPER_SPEED_PCT_S
    assert define("GRIPPER_CLOSED_DEG") == config.GRIPPER_CLOSED_DEG == 175   # ölçülen 180°'nin 5° gerisi
    assert define("GRIPPER_OPEN_DEG") == config.GRIPPER_OPEN_DEG == 40
    assert define("GRIPPER_PIN") == 32                         # boşta, strapping değil (yardım pin haritası)
    assert const("GRIPPER_SERVO_US_0DEG") == config.GRIPPER_SERVO_US_0DEG == 500     # Servo.attach(pin, 500, 2400)
    assert const("GRIPPER_SERVO_US_180DEG") == config.GRIPPER_SERVO_US_180DEG == 2400
    assert const("GRIPPER_SLOW_ZONE_PCT") == config.GRIPPER_SLOW_ZONE_PCT
    assert const("GRIPPER_SLOW_PCT_S") == config.GRIPPER_SLOW_PCT_S
    assert const("GRIPPER_SPEED_MIN_PCT_S") == config.GRIPPER_SPEED_MIN_PCT_S
    assert (config.GRIPPER_OPEN_US, config.GRIPPER_CLOSED_US) == (922, 2347)
    assert config.grip_us_to_deg(config.grip_deg_to_us(123)) == pytest.approx(123, abs=0.1)
    assert config.grip_pct_to_deg(0) == 175 and config.grip_pct_to_deg(100) == 40
    assert const("GRIPPER_US_MIN ") == config.GRIPPER_US_MIN
    assert const("GRIPPER_US_MAX ") == config.GRIPPER_US_MAX
    assert const("GRIPPER_US_MIN_SPAN") == config.GRIPPER_US_MIN_SPAN
    assert re.search(r"#ifndef GRIPPER_TYPE\s*\n#define GRIPPER_TYPE GRIPPER_NONE", src), \
        "varsayılan firmware gripper'sız derlenmeli"


def test_stepper_gripper_type_is_reserved_but_refuses_to_compile(tmp_path):
    """STEPPER tipi için yer ayrıldı; sürücü yazılmadan yanlışlıkla yüklenemesin."""
    with pytest.raises(AssertionError, match="STEPPER"):
        build(tmp_path, "-DGRIPPER_TYPE=2")


# ------------------------------------------------------------------ varsayılan firmware: değişiklik yok
def test_default_firmware_has_no_gripper_and_old_telemetry(sim):
    r = sim("0 TLM 100\n10 GRIP 50\n20 GRIPOFF\n30 GRIPCAL 1000 2000\n40 !LEDC 0\n350 \n")
    assert r.has("BOOT robot-kol fw0.16 NEEDS_HOME")            # gripper etiketi yok
    assert [m for m in r.msgs() if m.startswith("ERR")] == ["ERR NO_GRIPPER"] * 3
    for ln in r.lines[:-1]:
        body = ln.partition(" ")[2]
        if body.startswith("T,"):
            assert len(body.split(",")) == 9, body               # eski HMI'lar aynı satırı okur
    assert ledc(r) == [(-1, 0)]                                 # GPIO32'ye hiç dokunulmadı


# ------------------------------------------------------------------ gripper'lı firmware
def test_boot_released_until_first_command(gsim):
    r = gsim("0 TLM 100\n5 !LEDC 0\n250 \n")
    assert r.has("BOOT robot-kol fw0.16 gripper-servo NEEDS_HOME")
    assert ledc(r) == [(-1, 0)]                                 # açılışta darbe yok: servo kendiliğinden oynamaz
    assert all(p == -1 and s == "R" for _, p, s in grip_tlm(r))


def test_grip_pwm_duty_and_speed_limit(gsim):
    """MG90S, 500-2400 µs: açık 40° = 922 µs, kapalı 175° = 2347 µs (Leonardo'da ölçülen açılar)."""
    r = gsim("0 TLM 100\n10 GRIP 100\n20 !LEDC 0\n500 GRIP 0\n590 !LEDC 0\n900 !LEDC 0\n1000 \n")
    assert r.has("OK GRIP")
    lc = ledc(r)
    assert lc[0] == (32, duty(922))                             # bırakılmışken ilk komut doğrudan hedefe
    assert lc[1][0] == 32 and duty(922) < lc[1][1] < duty(2347)    # yolda
    assert lc[2] == (32, duty(2347))
    g = dict((ms, (p, s)) for ms, p, s in grip_tlm(r))
    assert g[400] == (100, "H")
    assert g[600][1] == "M" and 52 <= g[600][0] <= 72           # 400 %/s: 0.1 sn'de ~40 puan
    assert g[800] == (0, "H")                                   # fw0.15: tam strok 0.25 sn, sonda yavaşlamaz


@pytest.mark.parametrize("cmd", ["GRIP 101", "GRIP -1", "GRIP", "GRIP 1 2 3", "GRIP x", "GRIP 50 4",
                                 "GRIP 50 401", "GRIP 50 x"])
def test_grip_rejects_bad_args(gsim, cmd):
    r = gsim(f"0 {cmd}\n50 !LEDC 0\n100 \n")
    assert r.has("ERR ARGS") and ledc(r) == [(-1, 0)]


@pytest.mark.parametrize("stop", ["STOP", "ESTOP", "EN 0"])
def test_any_stop_freezes_gripper_and_keeps_holding(gsim, stop):
    r = gsim("0 TLM 100\n5 EN 1\n10 GRIP 100\n500 GRIP 0 100\n800 " + stop + "\n1600 !LEDC 0\n1700 \n")
    g = [(ms, p, s) for ms, p, s in grip_tlm(r) if ms >= 900]
    assert g and len({p for _, p, _ in g}) == 1 and all(s == "H" for _, _, s in g)
    assert 60 <= g[0][1] <= 80                                  # kapanmanın ortasında durdu
    pin, d = ledc(r)[0]
    assert pin == 32 and duty(922) < d < duty(2347)             # darbe sürüyor: nesne düşmez


def test_heartbeat_loss_freezes_gripper(gsim):
    r = gsim("0 TLM 100\n" + hb(0, 600) + "10 GRIP 100\n1500 GRIP 0 20\n3500 \n")   # son HB 400 ms, bekçi ~1900
    assert r.has("ALARM FAULT_COMM_TIMEOUT")
    g = [(p, s) for ms, p, s in grip_tlm(r) if ms >= 2100]
    assert len(set(g)) == 1 and g[0][1] == "H" and g[0][0] > 0   # kapanmayı tamamlamadı, tutuyor


def test_latched_blocks_grip_but_allows_release_and_cal(gsim):
    r = gsim("0 TLM 100\n10 GRIP 30\n100 ESTOP\n110 GRIP 80\n120 GRIPCAL 900 2100\n125 !LEDC 0\n130 GRIPOFF\n"
             "140 GRIPCAL 900 2100\n150 !LEDC 0\n160 CLEAR\n170 GRIP 0\n180 !LEDC 0\n400 \n")
    errs = [m for m in r.msgs() if m.startswith(("OK G", "ERR"))]
    assert errs == ["OK GRIP", "ERR LATCHED", "OK GRIPCAL", "OK GRIPOFF", "OK GRIPCAL", "OK GRIP"]
    # fw0.15: tutarken ayar hemen geçer, açıklık % aynı (30 % -> 900 + 0.3 x 1200 = 1260 µs)
    assert ledc(r) == [(32, duty(1260)), (-1, 0), (32, duty(900))]


@pytest.mark.parametrize("args", ["400 2000", "1000 2450", "1000 1100", "1000", "1000 2000 3"])
def test_gripcal_validation(gsim, args):
    r = gsim(f"0 GRIPCAL {args}\n50 \n")
    assert r.has("ERR ARGS")


def test_reversed_servo_calibration_is_allowed(gsim):
    r = gsim("0 GRIPCAL 2000 1000\n10 GRIP 0\n20 !LEDC 0\n50 \n")
    assert r.has("OK GRIPCAL") and ledc(r) == [(32, duty(2000))]


def test_griphold_freezes_at_current_opening(gsim):
    """Nesneyi ezmeden tutmak: kapanırken GRIPHOLD o anki açıklıkta durdurur, darbe sürer."""
    r = gsim("0 TLM 100\n10 GRIP 100\n200 GRIP 0 20\n1200 GRIPHOLD\n1300 !LEDC 0\n2000 \n")
    assert r.has("OK GRIPHOLD")
    g = [(p, s) for ms, p, s in grip_tlm(r) if ms >= 1300]
    assert len(set(g)) == 1 and g[0][1] == "H" and 78 <= g[0][0] <= 82   # 20 %/s x 1 sn = %20 kapandı
    pin, d = ledc(r)[0]
    assert pin == 32 and duty(922) < d < duty(2347)


def test_griphold_is_allowed_when_latched_and_harmless_when_released(gsim):
    r = gsim("0 GRIPHOLD\n10 GRIP 50\n20 ESTOP\n30 GRIPHOLD\n40 GRIP 10\n50 \n")
    assert [m for m in r.msgs() if m.startswith(("OK G", "ERR"))] == \
        ["OK GRIPHOLD", "OK GRIP", "OK GRIPHOLD", "ERR LATCHED"]


def test_released_griphold_does_not_start_pwm(gsim):
    r = gsim("0 GRIPHOLD\n10 !LEDC 0\n50 \n")
    assert r.has("OK GRIPHOLD") and ledc(r) == [(-1, 0)]


def test_grip_speed_argument_and_slow_zone(gsim):
    r = gsim("0 TLM 100\n10 GRIP 100\n200 GRIP 50 10\n1200 \n")
    g = dict((ms, p) for ms, p, _ in grip_tlm(r))
    assert 89 <= g[1200] <= 91                                  # 10 %/s: 1 sn'de %10
    r = gsim("0 TLM 100\n10 GRIP 0\n200 GRIP 100\n1300 \n")
    g = dict((ms, p) for ms, p, _ in grip_tlm(r))
    assert g[1300] == 100                                       # açılış hep hızlı (yavaşlama yalnız kapanışta)
    r = gsim("0 TLM 100\n10 GRIP 100\n200 GRIP 0 100\n1100 \n")
    g = dict((ms, p) for ms, p, _ in grip_tlm(r))
    assert 14 <= g[1100] <= 19                                  # yavaş istenen kapanış: son %20 25 %/s


def test_default_grip_snaps_without_slow_zone(gsim):
    """fw0.15 (Berke: "tak tak" kapanmıyor): hızsız GRIP tam hızda gider, sonda yavaşlamaz."""
    r = gsim("0 TLM 100\n10 GRIP 100\n200 GRIP 0\n500 \n")
    g = dict((ms, (p, s)) for ms, p, s in grip_tlm(r))
    assert g[500] == (0, "H")                                   # 0.25 sn


# ------------------------------------------------------------------ protokol
def test_parse_old_and_new_telemetry():
    old = pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50").tlm
    assert old.gripper is None and old.grip_state is None
    t = pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,42,M").tlm
    assert t.gripper == 42 and t.grip_state == "M" and t.speed == 50
    rel = pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,-1,R").tlm
    assert rel.gripper is None and rel.grip_state == "R"
    assert pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,42,X").kind == "RAW"
    assert pr.parse_line("T,100,READY,1.00,2.00,3.00,1,1,50,nan,H").kind == "RAW"


def test_grip_command_builders():
    assert pr.grip(0) == "GRIP 0.0" and pr.grip(100) == "GRIP 100.0"
    assert pr.grip_off() == "GRIPOFF" and pr.grip_cal(1000, 2000) == "GRIPCAL 1000 2000"
    assert pr.grip(50, 15) == "GRIP 50.0 15" and pr.grip_hold() == "GRIPHOLD"
    assert pr.priority_of("GRIPHOLD") == pr.P1                  # "Tut" bırakılınca kuyrukta beklemez
    for bad in (-1, 101, float("nan")):
        with pytest.raises(ValueError):
            pr.grip(bad)
    for bad in (4, 401, float("nan")):
        with pytest.raises(ValueError):
            pr.grip(50, bad)
    assert "GRIP" in pr.MOTION_HEADS and "GRIPOFF" not in pr.MOTION_HEADS   # STOP bekleyen GRIP'i atar
    assert pr.explain_err("NO_GRIPPER").startswith("cihaz yazılımında gripper yok")


# ------------------------------------------------------------------ MOCK <-> firmware sözleşmesi
GRIP_SCRIPT = [
    "GRIP 50", "GRIP 101", "GRIP", "GRIPCAL 900 2100", "GRIPOFF", "GRIPCAL 900 2100", "GRIPCAL 400 2000",
    "GRIPCAL 1000 1100", "GRIPCAL 1000 2450", "GRIP 0", "GRIP 50 10", "GRIP 50 4", "GRIP 50 101",
    "GRIPHOLD", "STOP", "ESTOP", "GRIP 10", "GRIPHOLD", "GRIPOFF", "GRIPHOLD", "CLEAR", "GRIP 70", "EN 0",
    "STAT",
]


def test_mock_with_gripper_matches_gripper_firmware(exe_grip):
    real = _replies(FirmwareSimTransport(exe_grip), GRIP_SCRIPT)
    mock = _replies(MockRobotTransport(gripper=True), GRIP_SCRIPT)
    assert mock == real, "\n".join(f"{i:2d} mock={m!r} fw={r!r}"
                                  for i, (m, r) in enumerate(zip(mock + [""] * len(real),
                                                                 real + [""] * len(mock))) if m != r)


def test_mock_without_gripper_matches_default_firmware(exe_plain):
    script = ["GRIP 50", "GRIPOFF", "GRIPCAL 1000 2000", "GRIP 200", "GRIPHOLD"]
    assert _replies(MockRobotTransport(), script) == _replies(FirmwareSimTransport(exe_plain), script) \
        == ["ERR NO_GRIPPER"] * 5


def test_mock_boot_line_and_telemetry_fields():
    m = MockRobotTransport(gripper=True)
    m.open()
    m.write("TLM 20")
    time.sleep(0.05)
    lines = m.read_lines()
    assert "BOOT mock fw0.16 gripper-servo NEEDS_HOME" in lines
    t = next(pr.parse_line(ln).tlm for ln in lines if ln.startswith("T,"))
    assert t.grip_state == "R" and t.gripper is None
    plain = MockRobotTransport()
    plain.open()
    assert "BOOT mock fw0.16 NEEDS_HOME" in plain.read_lines()


# ------------------------------------------------------------------ controller (MOCK)
@pytest.fixture
def rig(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev)
    yield c, st, ev, log, waiter
    c.shutdown()


def _ready(c, st, w, gripper=True):
    c.set_speed(100)
    m = MockRobotTransport(gripper=gripper)
    assert c.connect(m).ok
    assert w(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale)
    c.set_enable(True)
    assert w(lambda: st.snapshot().enabled)
    c.zero()
    assert w(lambda: st.snapshot().homed and st.snapshot().fsm == "READY")
    return m


def test_controller_detects_gripper_and_sends_calibration(rig):
    c, st, ev, log, w = rig
    assert c.set_gripper_cal(1100, 1900).ok
    m = _ready(c, st, w)
    assert st.snapshot().has_gripper and st.snapshot().grip_state == "R"
    assert w(lambda: m._grip_cal == (1100, 1900)), log.tail(20) if hasattr(log, "tail") else ""
    assert c.gripper(100).ok
    assert w(lambda: st.snapshot().gripper == 100 and st.snapshot().grip_state == "H")
    assert m.grip_us == pytest.approx(1900)
    # fw0.15: tutarken de hemen geçer (eskiden Bırak'a kadar bekliyordu, servo eski açıda kalıyordu)
    assert c.set_gripper_cal(1200, 1800).ok
    assert w(lambda: m._grip_cal == (1200, 1800))
    assert m.grip_us == pytest.approx(1800)
    assert "Cihaz reddetti" not in texts(ev)


def test_controller_gripper_validation(rig):
    c, st, ev, log, w = rig
    assert not c.gripper(50).ok                                 # bağlı değil
    _ready(c, st, w, gripper=False)
    r = c.gripper(50)
    assert not r.ok and "gripper yok" in r.reason
    assert not c.gripper_release().ok
    assert not c.set_gripper_cal(1000, 1100).ok and not c.set_gripper_cal(100, 2000).ok
    assert not st.snapshot().has_gripper and st.snapshot().gripper is None


def test_gripper_allowed_with_motors_off_but_not_when_latched(rig):
    c, st, ev, log, w = rig
    _ready(c, st, w)
    c.set_enable(False)
    assert w(lambda: not st.snapshot().enabled)
    assert c.gripper(40).ok                                     # ayrı beslenir: motor gücü gerekmez
    assert w(lambda: st.snapshot().gripper == 40)
    c.estop()
    assert w(lambda: st.snapshot().fsm == "ESTOP")
    assert not c.gripper(0).ok
    assert c.gripper_release().ok                               # sıkışmayı kurtarmak için serbest
    assert w(lambda: st.snapshot().grip_state == "R")


def test_touch_closes_slowly_and_hold_stops_without_squeezing(rig):
    """Kontrol > Gripper > Tut: basılıyken yavaş kapanır, bırakınca (GRIPHOLD) o açıklıkta kalır."""
    c, st, ev, log, w = rig
    m = _ready(c, st, w)
    r = c.gripper_touch()
    assert not r.ok and "Aç" in r.reason                        # serbestken konum bilinmez
    assert c.gripper(100).ok
    assert w(lambda: st.snapshot().gripper == 100 and st.snapshot().grip_state == "H")
    t_end = time.monotonic() + 1.0
    while time.monotonic() < t_end:                              # basılı buton: JOG_PERIOD_S tikleri
        assert c.gripper_touch().ok
        time.sleep(0.075)
    assert c.gripper_hold().ok
    assert w(lambda: st.snapshot().grip_state == "H")
    held = st.snapshot().gripper
    assert 58 <= held <= 85                                     # ~30 %/s ile ~1 sn
    time.sleep(0.4)
    assert st.snapshot().gripper == held and m._grip_target == m._grip_pos


def test_touch_is_dead_man(rig):
    """Arayüz takılır da tik gelmezse gripper en fazla ~%5 daha kapanıp kendiliğinden durur."""
    c, st, ev, log, w = rig
    _ready(c, st, w)
    assert c.gripper(100).ok
    assert w(lambda: st.snapshot().gripper == 100 and st.snapshot().grip_state == "H")
    assert c.gripper_touch().ok                                 # tek tik, sonra sessizlik
    assert w(lambda: st.snapshot().grip_state == "H" and st.snapshot().gripper < 100, timeout=3)
    assert st.snapshot().gripper >= 100 - config.GRIPPER_TOUCH_LEAD_PCT - 1


def test_console_gripper_commands(rig):
    c, st, ev, log, w = rig
    _ready(c, st, w)
    assert c.console("grip 60").ok
    assert w(lambda: st.snapshot().gripper == 60)
    assert c.console("GRIP 40 50").ok and c.console("GRIPHOLD").ok
    assert not c.console("GRIP 40 2").ok
    assert not c.console("GRIPCAL 1000 2000").ok
    assert c.console("GRIPOFF").ok
    assert w(lambda: st.snapshot().grip_state == "R")


def test_stop_drops_queued_grip():
    from robot_hmi.controller import TxQueue
    q = TxQueue()
    q.put(pr.P3, pr.grip(10))
    q.put(pr.P3, pr.grip_off())
    assert q.drop_motion() == 1 and q.get() == "GRIPOFF"


# ------------------------------------------------------------------ program adımı
def test_gripper_step_schema_roundtrip(tmp_path):
    p = Program("g", [Step("MOVE_J", "P1", angles=[0.0, 20.0, 60.0], blend=5.0),
                      Step("GRIPPER", "Kapat", grip=0.0), Step("GRIPPER", "Yarım", grip=45.5)])
    d = json.loads(p.to_json())
    assert d["schema_version"] == 3
    assert d["steps"][1] == {"type": "GRIPPER", "name": "Kapat", "grip": 0.0}
    path = str(tmp_path / "g.json")
    p.save(path)
    q = Program.load(path)
    assert [s.grip for s in q.steps[1:]] == [0.0, 45.5] and q.steps[0].blend == 5.0
    assert q.steps[2].describe() == "Gripper %46 açık" and q.steps[1].describe() == "Gripper kapat"
    # gripper adımı yoksa eski arayüzler dosyayı okumaya devam eder
    assert json.loads(Program("m", [Step("WAIT", seconds=1)]).to_json())["schema_version"] == 2


def test_gripper_step_validation():
    for bad in (-1.0, 100.5, float("nan")):
        with pytest.raises(ValueError):
            Step("GRIPPER", "x", grip=bad).validate()
    Step("GRIPPER", "x", grip=100.0).validate()


def test_edit_history_keeps_grip_and_blend():
    """_clone eskiden blend'i düşürüyordu: geri al, köşe yuvarlatmasını siliyordu."""
    p = Program("h", [Step("MOVE_L", "P1", angles=[0.0, 20.0, 60.0], blend=12.0), Step("GRIPPER", "G", grip=30.0)])
    c = _clone(p)
    assert c.steps[0].blend == 12.0 and c.steps[1].grip == 30.0
    assert c.steps[0].angles is not p.steps[0].angles
    h = EditHistory()
    h.begin(p)
    p.steps[1].grip = 90.0
    assert h.commit(p, "değişti")
    assert h.undo().steps[1].grip == 30.0


def test_runner_refuses_gripper_program_without_gripper():
    snap = RobotSnapshot(connected=True, tlm_stale=False, enabled=True, homed=True, fsm="READY")
    r = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap, lambda *a: None,
                      gripper=lambda pct: Result(True))
    err = r.start(Program("p", [Step("GRIPPER", "Kapat", grip=0.0)]))
    assert err and "gripper yok" in err
    r2 = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap, lambda *a: None)
    assert "desteklenmiyor" in r2.start(Program("p", [Step("GRIPPER", "Kapat", grip=0.0)]))


def test_runner_waits_for_gripper_to_arrive_and_settle():
    clock = [0.0]
    snap = [RobotSnapshot(connected=True, tlm_stale=False, enabled=True, homed=True, fsm="READY",
                          has_gripper=True, gripper=100.0, grip_state="H")]
    sent = []
    notes = []
    r = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap[0], lambda lvl, t: notes.append(t),
                      clock=lambda: clock[0], gripper=lambda pct: sent.append(pct) or Result(True))
    assert r.start(Program("p", [Step("GRIPPER", "Kapat", grip=0.0)])) is None
    r.tick()
    assert sent == [0.0]
    for t, pos, st in ((0.2, 80.0, "M"), (0.6, 40.0, "M"), (1.1, 0.0, "H")):
        clock[0] = t
        snap[0] = RobotSnapshot(**{**vars(snap[0]), "gripper": pos, "grip_state": st})
        r.tick()
        assert r.state == "RUNNING"
    clock[0] = 1.1 + config.GRIPPER_SETTLE_S + 0.01
    r.tick()
    assert r.state == "IDLE" and any("tamamlandı" in n for n in notes)


def test_runner_gripper_timeout_fails():
    clock = [0.0]
    snap = RobotSnapshot(connected=True, tlm_stale=False, enabled=True, homed=True, fsm="READY",
                         has_gripper=True, gripper=100.0, grip_state="M")
    notes = []
    r = ProgramRunner(lambda t: Result(True), lambda: None, lambda: snap, lambda lvl, t: notes.append(t),
                      clock=lambda: clock[0], gripper=lambda pct: Result(True))
    r.start(Program("p", [Step("GRIPPER", "Kapat", grip=0.0)]))
    r.tick()
    clock[0] = 2 * config.GRIPPER_STEP_S + 2.5
    r.tick()
    assert r.state == "IDLE" and any("gripper hedefe varmadı" in n for n in notes)


def test_program_duration_counts_gripper_steps():
    from robot_hmi.workspace import program_duration
    m = KinematicModel()
    steps = [Step("GRIPPER", "a", grip=0.0), Step("WAIT", "b", seconds=1.0)]
    assert program_duration(m, steps, list(HOME), 100) == pytest.approx(config.GRIPPER_STEP_S + 1.0)


# ------------------------------------------------------------------ uçtan uca: gerçek firmware kodu
@pytest.fixture
def e2e(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev, model=KinematicModel(lateral=50))
    yield c, st, ev, log, waiter
    c.shutdown()


def test_pick_and_place_program_on_gripper_firmware(e2e, exe_grip):
    c, st, ev, log, w = e2e
    connect(c, st, w, exe_grip)
    c.set_speed(100)
    assert w(lambda: st.snapshot().has_gripper and st.snapshot().grip_state == "R")
    p = Program("al-bırak", [
        Step("GRIPPER", "Aç", grip=100.0),
        Step("MOVE_J", "Al", angles=[8.0, 20.0, 60.0]),
        Step("GRIPPER", "Kapat", grip=0.0),
        Step("MOVE_J", "Bırak", angles=list(HOME)),
        Step("GRIPPER", "Aç", grip=100.0),
    ])
    assert c.runner.start(p, "once") is None
    assert w(lambda: c.runner.status()[0] == "IDLE" and c.runner.cycles == 1, timeout=40), texts(ev)
    assert "Program tamamlandı" in texts(ev), texts(ev)
    s = st.snapshot()
    assert s.gripper == 100 and s.grip_state == "H" and not s.alarms


def test_estop_during_gripper_step_freezes_on_firmware(e2e, exe_grip):
    c, st, ev, log, w = e2e
    connect(c, st, w, exe_grip)
    assert c.gripper(100).ok
    assert w(lambda: st.snapshot().gripper == 100 and st.snapshot().grip_state == "H")
    p = Program("g", [Step("GRIPPER", "Kapat", grip=0.0)])
    assert c.runner.start(p, "once") is None
    assert w(lambda: st.snapshot().grip_state == "M", timeout=3)
    c.estop()
    assert w(lambda: st.snapshot().fsm == "ESTOP" and st.snapshot().grip_state == "H", timeout=2)
    g = st.snapshot().gripper
    time.sleep(0.4)
    assert st.snapshot().gripper == g and 0 < g < 100
    assert c.runner.status()[0] == "IDLE"
