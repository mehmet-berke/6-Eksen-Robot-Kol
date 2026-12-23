"""Uçtan uca: gerçek HMI (RobotController + protocol) <-> gerçek firmware kodu (src/main.cpp).

MOCK ve firmware iki ayrı uygulamadır; bu dosya ikisinin arasındaki protokol sözleşmesini
taklit kullanmadan sınar: arayüzün gönderdiği satırları firmware'in kendi ayrıştırıcısı okur,
firmware'in ürettiği telemetriyi arayüzün kendi ayrıştırıcısı yorumlar.
"""
import os
import time

import pytest

from robot_hmi.controller import RobotController
from robot_hmi.kinematics import KinematicModel
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.transport import MockRobotTransport

from .fwsim import FW, FirmwareSimTransport, build

HOME = (0.0, 20.0, 60.0)        # tekillikten uzak, MoveL için uygun bir poz


@pytest.fixture(scope="module")
def fw_exe(tmp_path_factory):
    """Donanım E-STOP butonu yok (HW_ESTOP_ENABLED=false): varsayılan derleme."""
    return build(tmp_path_factory.mktemp("fw_e2e"))


@pytest.fixture(scope="module")
def fw_exe_hw(tmp_path_factory):
    """Fiziksel E-STOP butonu bağlı derleme (Aşama 3'te yüklenecek olan)."""
    return build(tmp_path_factory.mktemp("fw_e2e_hw"), "-DHW_ESTOP_ENABLED=true")


@pytest.fixture(scope="module")
def fw_exe_diag(tmp_path_factory):
    """TMC2209 DIAG pinleri bağlı derleme (pinler yalnızca test içindir)."""
    return build(tmp_path_factory.mktemp("fw_e2e_diag"), "-DDRIVER_DIAG_ENABLED=true",
                 "-DDIAG_PINS={16,17,22}")


@pytest.fixture
def rig(waiter):
    st, ev, log = RobotStateStore(), EventBuffer(), LogBuffer()
    c = RobotController(st, RingBuffer(), log, ev, model=KinematicModel(lateral=50))
    yield c, st, ev, log, waiter
    c.shutdown()


def connect(c, st, waiter, exe, pose=HOME, hw_estop=False):
    # init_lines: süreç açılır açılmaz butonu "bırakılmış" konuma al (NC kontak -> GND = LOW)
    t = FirmwareSimTransport(exe, init_lines=("!PIN 34 0",) if hw_estop else ())
    assert c.connect(t).ok
    assert waiter(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale), "telemetri gelmedi"
    if hw_estop:                                             # açılışta pin kısa süre yüksekti: alarmı temizle
        c.clear_fault()
    assert waiter(lambda: st.snapshot().fsm == "NEEDS_HOME" and not st.snapshot().alarms), st.snapshot().fsm
    assert c.set_enable(True).ok
    assert waiter(lambda: st.snapshot().enabled), "motorlar açılmadı"
    assert c.zero(pose).ok
    assert waiter(lambda: st.snapshot().homed and st.snapshot().fsm == "READY"), "referans alınmadı"
    assert all(abs(a - b) < 0.05 for a, b in zip(st.snapshot().angles, pose))
    return t


def texts(ev):
    return " | ".join(e.text for e in ev.history())


# ---------------------------------------------------------------- temel akış
def test_connect_enable_home_on_real_firmware(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    s = st.snapshot()
    assert s.device_speed == s.speed_pct                     # hız eşitlendi
    assert w(lambda: st.snapshot().tlm_hz > 25), st.snapshot().tlm_hz
    assert "Cihaz home pozunu uygulamadı" not in texts(ev)


def test_telemetry_rate_and_no_spurious_alarm(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    time.sleep(1.5)                                          # heartbeat sürekli gitmeli
    s = st.snapshot()
    assert s.fsm == "READY" and not s.alarms, texts(ev)
    assert 35 < s.tlm_hz < 65, s.tlm_hz                      # TLM 20 ms = 50 Hz


def test_movej_reaches_target(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.set_speed(100)
    assert w(lambda: st.snapshot().device_speed == 100)
    assert c.move_j((20.0, 20.0, 60.0)).ok
    assert w(lambda: st.snapshot().fsm == "MOVING", timeout=2)
    assert w(lambda: st.snapshot().fsm == "READY", timeout=8)
    assert abs(st.snapshot().angles[0] - 20.0) < 0.1, st.snapshot().angles


def test_soft_limit_rejected_by_device(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    assert not c.move_j((200.0, 20.0, 60.0)).ok              # Safety Gate hiç göndermez
    c._queue("MOVEJ 200.0 20.0 60.0")                        # ham komut: cihaz da reddetmeli
    assert w(lambda: "yazılım limiti" in texts(ev) or "SOFT_LIMIT" in texts(ev)
             or "limiti dışında" in texts(ev)), texts(ev)
    assert st.snapshot().fsm == "READY"


def test_jog_deadman_release_stops(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.set_speed(100)
    end = time.monotonic() + 0.9
    while time.monotonic() < end:                            # basılı tutulan jog: 75 ms'de bir tick
        assert c.jog(0, 1).ok
        time.sleep(0.075)
    c.jog_release()
    assert w(lambda: st.snapshot().fsm == "READY", timeout=3)
    moved = st.snapshot().angles[0]
    assert moved > 1.0, moved
    time.sleep(0.4)
    assert abs(st.snapshot().angles[0] - moved) < 0.05       # bırakınca gerçekten durdu


def test_estop_latches_and_clear_recovers(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.move_j((15.0, 20.0, 60.0))
    assert w(lambda: st.snapshot().fsm == "MOVING", timeout=2)
    c.estop()
    assert w(lambda: st.snapshot().fsm == "ESTOP", timeout=2)
    assert any(a.code == "ESTOP" for a in st.snapshot().alarms)
    assert w(lambda: not st.snapshot().homed)                # hareket sırasında ESTOP referansı siler
    assert not c.move_j(HOME).ok                             # Safety Gate kilitli alarmda geçirmez
    c.clear_fault()
    assert w(lambda: st.snapshot().fsm == "NEEDS_HOME" and not st.snapshot().alarms, timeout=3), texts(ev)


def test_hw_estop_button_cuts_drivers_and_needs_clear(rig, fw_exe_hw):
    c, st, ev, log, w = rig
    t = connect(c, st, w, fw_exe_hw, hw_estop=True)
    t.set_pin(34, 1)                                          # mantar butona basıldı
    assert w(lambda: st.snapshot().fsm == "ESTOP", timeout=2)
    assert w(lambda: not st.snapshot().enabled and not st.snapshot().homed, timeout=2)
    assert "Referans kayboldu (HW_ESTOP)" in texts(ev), texts(ev)
    c.clear_fault()                                          # buton basılıyken reddedilir
    assert w(lambda: "donanım E-Stop butonu basılı" in texts(ev), timeout=2), texts(ev)
    assert st.snapshot().fsm == "ESTOP"
    t.set_pin(34, 0)                                          # buton bırakıldı
    c.clear_fault()
    assert w(lambda: st.snapshot().fsm == "NEEDS_HOME" and not st.snapshot().alarms, timeout=3)
    assert not st.snapshot().enabled                         # kendiliğinden enerjilenmez
    assert c.set_enable(True).ok and w(lambda: st.snapshot().enabled)


def test_cable_pull_raises_alarm(rig, fw_exe):
    c, st, ev, log, w = rig
    t = connect(c, st, w, fw_exe)
    t.pull_cable()
    assert w(lambda: any(a.code == "LINK_LOST" for a in st.snapshot().alarms), timeout=3), texts(ev)
    assert not st.snapshot().connected


def test_heartbeat_loss_faults_device(rig, fw_exe):
    """Arayüz durursa firmware kontrollü duruşa geçmeli (watchdog)."""
    c, st, ev, log, w = rig
    t = connect(c, st, w, fw_exe)
    time.sleep(2.0)                                           # grace period geçsin, HB akışı başlasın
    t.deaf = True                                            # HMI'ın yazdıkları hatta çıkmıyor
    time.sleep(2.0)
    t.deaf = False
    assert w(lambda: st.snapshot().fsm == "FAULT_COMM", timeout=3), texts(ev)
    assert any(a.code == "FAULT_COMM_TIMEOUT" for a in st.snapshot().alarms)
    c.clear_fault()
    assert w(lambda: st.snapshot().fsm == "READY" and not st.snapshot().alarms, timeout=3)


# ---------------------------------------------------------------- MoveL (TRAJ/TP/TRUN akışı)
def test_move_l_loads_and_runs_on_real_firmware(rig, fw_exe):
    """En kırılgan akış: yüzlerce TP satırı 115200 baud'luk hatta sığmalı ve firmware hepsini almalı."""
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.set_speed(100)
    assert w(lambda: st.snapshot().device_speed == 100)
    start = c.model.tcp(st.snapshot().angles)
    target = [start[0] + 30, start[1] + 80, start[2] - 40]
    r = c.move_l(target)
    assert r.ok, r.reason
    assert w(lambda: st.snapshot().loading, timeout=2)
    assert w(lambda: st.snapshot().fsm == "MOVING", timeout=5), texts(ev)
    assert w(lambda: st.snapshot().fsm == "READY", timeout=25), texts(ev)
    assert not st.snapshot().loading
    assert "MoveL başlatılamadı" not in texts(ev), texts(ev)
    reached = c.model.tcp(st.snapshot().angles)
    assert max(abs(a - b) for a, b in zip(reached, target)) < 2.0, (reached, target)


def test_move_l_stop_mid_path_keeps_reference(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    start = c.model.tcp(st.snapshot().angles)
    assert c.move_l([start[0], start[1] + 80, start[2]]).ok
    assert w(lambda: st.snapshot().fsm == "MOVING", timeout=5), texts(ev)
    time.sleep(0.5)
    c.stop()
    assert w(lambda: st.snapshot().fsm == "READY", timeout=5)
    assert st.snapshot().homed                               # STOP referansı silmez


def test_xyz_jog_moves_tcp_along_axis(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.set_speed(100)
    assert w(lambda: st.snapshot().device_speed == 100)
    p0 = c.model.tcp(st.snapshot().angles)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        r = c.jog_xyz(2, 1)                                  # +Z
        assert r.ok, r.reason
        time.sleep(0.075)
    pr = c.model.tcp(st.snapshot().angles)
    c.jog_release()
    assert w(lambda: st.snapshot().fsm == "READY", timeout=3)
    p1 = c.model.tcp(st.snapshot().angles)
    assert p1[2] - p0[2] > 5.0, (p0, p1)
    # Basılı tutarken uç çizgide kalır.
    assert abs(pr[0] - p0[0]) < 3.0 and abs(pr[1] - p0[1]) < 3.0, (p0, pr)
    # Bırakınca eklemler kendi rampalarıyla durur (eklem uzayında düz, Kartezyende hafif yay). fw0.14'te ivme
    # yarıya indiği için %100 hızda duruş yolu uzar ve sapma ~1 mm'den ~8 mm'ye çıkar (bilinen yan etki).
    assert abs(p1[0] - p0[0]) < 10.0 and abs(p1[1] - p0[1]) < 10.0, (p0, p1)
    assert "desteklemiyor" not in texts(ev), texts(ev)


# ---------------------------------------------------------------- blendli zincir ve yumuşak MoveJ
def test_blended_chain_runs_without_stopping_on_real_firmware(rig, fw_exe):
    """Üç MOVE_L adımı tek yörünge olarak yüklenir; firmware köşelerde durmadan yürütür."""
    from robot_hmi.program import Program, Step
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.set_speed(100)
    assert w(lambda: st.snapshot().device_speed == 100)
    q0 = st.snapshot().angles
    pts = [[q0[0] + 4, q0[1] + 4, q0[2] - 3], [q0[0] + 8, q0[1] + 7, q0[2] - 6],
           [q0[0] + 12, q0[1] + 4, q0[2] - 3]]
    p = Program("blend", [Step("MOVE_L", "P1", pts[0], blend=8.0), Step("MOVE_L", "P2", pts[1], blend=8.0),
                          Step("MOVE_L", "P3", pts[2])])
    assert c.runner.start(p) is None
    assert w(lambda: st.snapshot().fsm == "MOVING", timeout=8), texts(ev)
    assert w(lambda: not c.runner.active, timeout=60), texts(ev)
    assert c.runner.cycles == 1 and "başlatılamadı" not in texts(ev), texts(ev)
    assert max(abs(a - b) for a, b in zip(st.snapshot().angles, pts[-1])) < 1.0
    assert len([ln for ln in log.since(0)[1] if "Yörünge" in ln or "MoveL" in ln]) == 1


def test_smooth_movej_is_executed_as_trajectory(rig, fw_exe):
    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.set_speed(100)
    assert w(lambda: st.snapshot().device_speed == 100)
    c.smooth_movej = True
    q0 = st.snapshot().angles
    tgt = [q0[0] + 10, q0[1] + 6, q0[2] - 8]
    assert c.move_j(tgt).ok
    assert w(lambda: st.snapshot().loading, timeout=3), texts(ev)
    assert w(lambda: st.snapshot().fsm == "READY" and not st.snapshot().loading, timeout=40), texts(ev)
    assert max(abs(a - b) for a, b in zip(st.snapshot().angles, tgt)) < 1.0
    assert "başlatılamadı" not in texts(ev), texts(ev)


# ---------------------------------------------------------------- MOCK <-> firmware sözleşmesi
SCRIPT = [
    "STAT", "EN 1", "ZERO 0 20 60", "STAT", "SPEED 40", "STAT",
    "MOVEJ 0 20 60", "MOVEJ 500 0 0", "MOVEJ 1 2", "MOVEJ nan 0 0",
    "ZERO 0 95 0", "JOG 9 1 150", "FOO", "TRAJ 2 10", "TP 0 0 20 60",
    "ESTOP", "MOVEJ 0 20 60", "EN 1", "CLEAR", "STAT", "EN 0", "STAT",
]


def _replies(transport, script):
    """Komutları sırayla gönderip her birinin yanıtını toplar (telemetri hariç)."""
    out = []
    transport.open()
    try:
        transport.write("TLM 0")
        time.sleep(0.3)
        transport.read_lines()
        for cmd in script:
            transport.write(cmd)
            time.sleep(0.15)
            for ln in transport.read_lines():
                if not ln.startswith("T,") and not ln.startswith("BOOT"):
                    out.append(ln)
    finally:
        transport.close()
    return out


def test_mock_matches_real_firmware_replies(fw_exe):
    """MOCK, firmware'in yerine geçtiğini iddia ediyor: aynı komutlara aynı yanıtı vermeli."""
    real = _replies(FirmwareSimTransport(fw_exe), SCRIPT)
    mock = _replies(MockRobotTransport(), SCRIPT)
    assert mock == real, "\n".join(f"{i:2d} mock={m!r} fw={r!r}"
                                  for i, (m, r) in enumerate(zip(mock + [""] * len(real),
                                                                 real + [""] * len(mock))) if m != r)


# ---------------------------------------------------------------- Teach & Playback
def test_program_playback_on_real_firmware(rig, fw_exe):
    """Kaydedilmiş program (MoveJ + bekleme + MoveL) gerçek firmware üzerinde baştan sona koşar."""
    from robot_hmi.program import Program, Step

    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    c.set_speed(100)
    assert w(lambda: st.snapshot().device_speed == 100)
    p = Program("e2e", [
        Step("MOVE_J", "P1", angles=[8.0, 20.0, 60.0]),
        Step("WAIT", "bekle", seconds=0.3),
        Step("MOVE_L", "P2", angles=list(HOME)),
    ])
    assert c.runner.start(p, "once") is None
    assert w(lambda: c.runner.status()[0] == "IDLE" and c.runner.cycles == 1, timeout=40), \
        (c.runner.status(), texts(ev))
    assert "Program tamamlandı" in texts(ev), texts(ev)
    assert max(abs(a - b) for a, b in zip(st.snapshot().angles, HOME)) < 0.3, st.snapshot().angles
    assert st.snapshot().homed and not st.snapshot().alarms


def test_estop_during_program_stops_everything(rig, fw_exe):
    from robot_hmi.program import Program, Step

    c, st, ev, log, w = rig
    connect(c, st, w, fw_exe)
    p = Program("e2e", [Step("MOVE_J", "P1", angles=[25.0, 20.0, 60.0]),
                        Step("MOVE_J", "P0", angles=list(HOME))])
    assert c.runner.start(p, "loop") is None
    assert w(lambda: st.snapshot().fsm == "MOVING", timeout=4), texts(ev)
    c.estop()
    assert w(lambda: st.snapshot().fsm == "ESTOP", timeout=2)
    assert c.runner.status()[0] == "IDLE"
    a = st.snapshot().angles
    time.sleep(0.4)
    assert max(abs(x - y) for x, y in zip(st.snapshot().angles, a)) < 0.05    # gerçekten durdu


# ---------------------------------------------------------------- derleme profilleri
@pytest.mark.parametrize("flags", [
    (),                                                        # env:esp32dev
    ("-DHW_ESTOP_ENABLED=true",),                              # env:esp32dev-estop
    ("-DIDLE_RELEASE_MS=2000",),                               # env:esp32dev-akim-test
    ("-DGRIPPER_TYPE=1", "-DJ4_SERVO=1"),                      # env:esp32dev-gripper (bilek ve gripper)
    ("-DGRIPPER_TYPE=1",),                                     # yalnız gripper
    ("-DJ4_SERVO=1",),                                         # yalnız J4
    ("-DGRIPPER_TYPE=1", "-DJ4_SERVO=1", "-DHW_ESTOP_ENABLED=true"),            # bilek + gripper + E-STOP
    # env:esp32dev-diag — pinler config.h'de yazılır; buradaki değerler yalnızca derleme testi için
    ("-DDRIVER_DIAG_ENABLED=true", "-DDIAG_PINS={16,17,22}"),
])
def test_every_build_profile_compiles(tmp_path, flags):
    """platformio.ini profillerinin hepsi uyarısız derlenmeli (kaynakta değer değiştirmeye gerek yok)."""
    build(tmp_path, *flags)


def test_platformio_profiles_match_build_flags():
    import re
    ini = open(os.path.join(FW, "platformio.ini"), encoding="utf-8").read()
    assert re.search(r"^\[env:esp32dev\]", ini, re.M)
    for env, flag in (("esp32dev-estop", "HW_ESTOP_ENABLED=true"),
                      ("esp32dev-diag", "DRIVER_DIAG_ENABLED=true"),
                      ("esp32dev-akim-test", "IDLE_RELEASE_MS=2000"),
                      ("esp32dev-gripper", "GRIPPER_TYPE=1")):
        m = re.search(r"^\[env:" + env + r"\]\s*\nbuild_flags = (.+)$", ini, re.M)
        assert m and flag in m.group(1), env
    h = open(os.path.join(FW, "src", "config.h"), encoding="utf-8").read()
    for name in ("HW_ESTOP_ENABLED", "DRIVER_DIAG_ENABLED", "DIAG_PINS", "IDLE_RELEASE_MS",
                 "GRIPPER_TYPE", "GRIPPER_PIN", "GRIPPER_CLOSED_DEG", "GRIPPER_OPEN_DEG", "GRIPPER_SPEED_PCT_S",
                 "J4_SERVO", "J4_PIN", "J4_MIN_DEG", "J4_MAX_DEG", "J4_MAX_VEL_DEG_S"):  # -D ile ezilebilir
        assert f"#ifndef {name}" in h, name


def test_fastaccelstepper_version_has_movetimed():
    """Yörünge yürütmesi `moveTimed()` kullanıyor; bu API kütüphaneye 0.32.0'da geldi.

    Masaüstü düzeneği kütüphaneyi taklit ettiği için eski sürüm burada görünmez: ESP32'de
    derleme hatası olur. Bu yüzden sürüm kısıtı testle sabitlenir.
    """
    import re
    ini = open(os.path.join(FW, "platformio.ini"), encoding="utf-8").read()
    m = re.search(r"gin66/FastAccelStepper@\^?(\d+)\.(\d+)\.(\d+)", ini)
    assert m, "lib_deps icinde FastAccelStepper surumu yok"
    assert tuple(int(x) for x in m.groups()) >= (0, 32, 0), m.group(0)
    assert "moveTimed" in open(os.path.join(FW, "src", "main.cpp"), encoding="utf-8").read()


# ---------------------------------------------------------------- sürücü arızası (fw0.7 <-> v1.4)
def test_driver_diag_fault_reaches_hmi_with_code(rig, fw_exe_diag):
    """Gerçek firmware DIAG pinini okur, gerçek arayüz kodu kataloğuyla açıklar ve hareketi kilitler."""
    c, st, ev, log, w = rig
    t = FirmwareSimTransport(fw_exe_diag, init_lines=("!PIN 16 0", "!PIN 17 0", "!PIN 22 0"))
    assert c.connect(t).ok
    assert w(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale), "telemetri gelmedi"
    assert c.set_enable(True).ok
    assert w(lambda: st.snapshot().enabled)
    assert c.zero(HOME).ok
    assert w(lambda: st.snapshot().homed)
    t.set_pin(16, 1)                                     # J1 sürücüsü arıza bildirdi
    assert w(lambda: st.snapshot().fsm == "FAULT_DRV", timeout=4), texts(ev)
    a = st.snapshot().alarms
    assert any(x.code == "DRIVER_FAULT" and x.text.startswith("E402") for x in a), a
    s = st.snapshot()
    assert not s.enabled and not s.homed and s.latched          # sürücüler kapatıldı
    assert not c.move_j([5, 20, 60]).ok
    t.set_pin(16, 0)
    c.clear_fault()
    assert w(lambda: not st.snapshot().latched and st.snapshot().fsm == "NEEDS_HOME")
