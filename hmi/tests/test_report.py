"""Markdown rapor ve uygulama içi yardım metni: içerik, kaçışlar, firmware ile tutarlılık."""
import os
import re

import pytest

from robot_hmi.calibration import CalibrationResult, Sample, fit_model, limits_from_probe, ratio_from_turn
from robot_hmi.config import APP_VERSION, GEAR_RATIO, JOINTS
from robot_hmi.kinematics import KinematicModel
from robot_hmi.report import build_report, default_report_path, events_table, report_dir, save_report
from robot_hmi.store import EventBuffer, RobotSnapshot

FW_CONFIG = os.path.join(os.path.dirname(__file__), "..", "..", "firmware", "src", "config.h")


@pytest.fixture
def cal():
    c = CalibrationResult()
    c.ratios["J1"] = ratio_from_turn(90, 45, GEAR_RATIO, "J1")          # kasıtlı sapma
    c.limits["J2"] = limits_from_probe(-85.0, 85.0, "J2")
    c.lengths.update({"l3": 203.5, "lateral": -12.0})
    truth = KinematicModel(l3=203.5, lateral=-12.0)
    c.samples = [Sample((a, b, d), tuple(float(v) for v in truth.fk([a, b, d]).tcp))
                 for a, b, d in [(0, 10, 20), (30, -20, 40), (-45, 30, -30), (60, 0, 90),
                                 (10, 45, -60), (-90, 20, 15)]]
    c.fit_before = KinematicModel()
    c.fit = fit_model(KinematicModel(), c.samples)
    c.notes.append("ölçüm | açıölçer")
    return c


def test_report_has_sections_and_version():
    md = build_report(KinematicModel(), [], None)
    for head in ("# Robot Kol HMI raporu", "## Bağlantı ve durum", "## Tahrik (koddan)",
                 "## Kinematik model", "## Olay geçmişi"):
        assert head in md
    assert APP_VERSION in md and "doğrulanmadı" in md


def test_report_includes_snapshot_and_events():
    ev = EventBuffer()
    ev.add("warn", "soft limit")
    ev.add("error", "tablo | bozmayan | mesaj\nikinci satır")
    s = RobotSnapshot(connected=True, port="COM7", fsm="READY", angles=(1.5, -2.0, 3.25),
                      enabled=True, homed=True, speed_pct=25, tlm_hz=48.0, tlm_stale=False)
    md = build_report(KinematicModel(), ev.history(), s)
    assert "COM7" in md and "READY" in md and "+1.50°" in md and "48.0 Hz" in md
    assert "soft limit" in md and "Uyarı" in md and "Hata" in md
    body = md.split("## Olay geçmişi")[1]
    for line in body.strip().splitlines():
        if line.startswith("|"):
            assert line.replace("\\|", "").count("|") == 4   # kaçış sütun sayısını bozmadı
    assert "\nikinci satır" not in body


def test_report_calibration_section(cal):
    md = build_report(KinematicModel(), [], None, cal=cal, title="Kalibrasyon")
    assert "## Kalibrasyon" in md
    for head in ("### Redüktör oranı", "### Eklem limitleri", "### Ölçülen uzunluklar",
                 "### Ölçülen noktalar", "### Çok noktalı uyum", "### Notlar"):
        assert head in md
    assert "config.h" in md and "config.py" in md        # kodda güncellenmesi gerektiği yazıyor
    assert "76.800:1" in md or "76.8" in md              # ölçülen oran
    assert "`l3` | 190.00 mm | 203" in md.replace("  ", " ") or "203.5" in md


def test_report_without_calibration_omits_section():
    md = build_report(KinematicModel(), [], None, cal=CalibrationResult())
    assert "## Kalibrasyon" not in md


def test_report_extra_fields():
    md = build_report(KinematicModel(), [], None, extra={"Firmware": "fw0.6", "Not": "a|b"})
    assert "## Ek bilgi" in md and "fw0.6" in md and "a\\|b" in md


def test_events_table_limit_and_empty():
    assert events_table([]) == ["Olay kaydı yok."]
    ev = EventBuffer(maxlen=50)
    for i in range(30):
        ev.add("info", f"olay {i}")
    rows = events_table(ev.history(), limit=5)
    assert len(rows) == 7 and "olay 29" in rows[-1] and "olay 25" in rows[2]


def test_save_report_is_atomic_and_under_data_dir():
    path = save_report(build_report(KinematicModel()), prefix="test")
    assert os.path.isfile(path) and path.startswith(report_dir())
    assert not [f for f in os.listdir(report_dir()) if f.endswith(".tmp")]
    with open(path, encoding="utf-8") as f:
        assert f.read().startswith("# Robot Kol HMI raporu")
    assert default_report_path("x") != default_report_path("y")


# ------------------------------------------------------------------------- yardım

def test_help_pin_map_matches_firmware_config():
    from robot_hmi.ui.help import PIN_MAP
    with open(os.path.abspath(FW_CONFIG), encoding="utf-8") as f:
        src = f.read()

    def arr(name):
        m = re.search(name + r"\[3\]\s*=\s*\{([^}]*)\}", src)
        return [v.strip() for v in m.group(1).split(",")]

    def scalar(name):
        return re.search(name + r"\s*=\s*(\d+)", src).group(1)

    pins = dict((row[0], row[1]) for row in PIN_MAP)
    step, dirs, ens = arr("STEP_PIN"), arr("DIR_PIN"), arr("EN_PIN")
    for i in range(3):
        assert pins[f"J{i + 1} STEP / DIR / EN"] == f"{step[i]} / {dirs[i]} / {ens[i]}"
    assert pins["Donanım E-STOP"] == scalar("ESTOP_PIN")
    grip = re.search(r"#define GRIPPER_PIN (\d+)", src).group(1)
    assert pins["Gripper (servo sinyali)"] == grip
    j4 = re.search(r"#define J4_PIN (\d+)", src).group(1)
    assert pins["Servo J4 (bilek)"] == j4

    j5 = re.search(r"#define J5_PIN (\d+)", src).group(1)
    j6 = re.search(r"#define J6_PIN (\d+)", src).group(1)
    assert pins["Servo J5 (bilek eğilme)"] == j5 and pins["Servo J6 (uç dönme)"] == j6

    # Aynı GPIO iki işe verilmemeli; 34-39 yalnızca giriş, strapping pinleri (0, 2, 5, 12, 15) hiç kullanılmaz
    # (fw0.17: J6 GPIO5'ten GPIO4'e alındı, açılışta servo seğirmesin; E-STOP yalnız giriş olan GPIO34'e).
    outs = [int(v) for v in step + dirs + ens] + [int(grip), int(j4), int(j5), int(j6)]
    ins = [int(scalar("ESTOP_PIN"))]
    assert len(set(outs + ins)) == len(outs + ins)
    assert int(grip) == 32 and int(j4) == 23              # Berke'nin kartında GPIO16/22 yok (17 Ara 2026)
    assert int(j5) == 17 and int(j6) == 4                  # J5 kart v0.3 başlığında; J6 kart v0.4 başlığında
    assert ins == [34]                                      # E-STOP yalnız giriş pininde
    assert "JOY_" not in src                                # joystick sökülü: GPIO32 gripper'ın
    assert all(p < 34 for p in outs) and not set(outs + ins) & {0, 2, 5, 12, 15}
    # 34-39'da iç pull-up yok: INPUT_PULLUP orada sessizce işe yaramaz, dış pull-up varsayılır.
    main = open(os.path.join(os.path.dirname(os.path.abspath(FW_CONFIG)), "main.cpp"), encoding="utf-8").read()
    assert "pinMode(ESTOP_PIN, INPUT)" in main and "pinMode(ESTOP_PIN, INPUT_PULLUP)" not in main


def test_help_markdown_covers_every_topic_and_current_limits():
    from robot_hmi.ui.help import help_markdown, topics
    md = help_markdown()
    assert len(topics()) == 7
    for name in ("Başlarken", "Güvenlik", "Pin ve kablolama", "Kalibrasyon", "Tahrik ve komutlar",
                 "Kısayollar", "Sorun giderme"):
        assert dict(topics())[name] in md
    assert f"{GEAR_RATIO:g}:1" in md and "doğrulanmadı" in md
    for j in JOINTS:
        assert f"{j.min_deg:+.0f} … {j.max_deg:+.0f}°" in md
    # Sayfa sayısı değişince yardım da değişmeli: beklenen aralık PAGES'ten üretilir.
    from robot_hmi.ui.main_window import MainWindow
    assert f"Ctrl+1 … Ctrl+{len(MainWindow.PAGES)}" in md and "F1" in md


def test_help_warns_that_pins_are_unverified():
    from robot_hmi.ui.help import _pin_md
    assert "doğrulanmadı" in _pin_md() and "3.3 V" in _pin_md() and "JP1" in _pin_md()
