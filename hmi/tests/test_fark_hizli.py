"""Fark analizi hızlı kazançları: Olaylar süzgeci ve CSV, ayar yedeği, ayar bütünlüğü ve değişiklik
günlüğü, metin düzeltmeleri, CLEAR FAULT rengi, küçük güvenlik düzeltmeleri."""
import json
import os
import time
import zipfile
from dataclasses import replace

import pytest

from robot_hmi import backup, faults
from robot_hmi.controller import AUTO, MANUAL, RobotController
from robot_hmi.kinematics import (KinematicModel, change_log_path, config_changes, config_hash_path,
                                  config_integrity, load_model, save_model, user_config_path)
from robot_hmi.program import Program, Step
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore
from robot_hmi.transport import MockRobotTransport
from robot_hmi.ui.pages.events import LEVEL_FILTERS, events_csv, filter_events, fold

from .test_ui import app, pump, win  # noqa: F401 (fikstürler)


# ------------------------------------------------------------------ Olaylar
class _E:
    def __init__(self, level, text, ts=0.0):
        self.level, self.text, self.ts = level, text, ts or time.time()


def test_filter_events_by_level_and_turkish_text():
    ev = [_E("info", "Bağlandı"), _E("warn", "LİMİT yakın J2"), _E("error", "E201 Yazılım limiti"),
          _E("ok", "Referans alındı")]
    assert [e.text for e in filter_events(ev, ("error",))] == ["E201 Yazılım limiti"]
    assert len(filter_events(ev, ("error", "warn"))) == 2
    assert [e.text for e in filter_events(ev, None, "limit")] == ["LİMİT yakın J2", "E201 Yazılım limiti"]
    assert [e.text for e in filter_events(ev, None, "bağlan")] == ["Bağlandı"]
    assert fold("İSTANBUL") == fold("istanbul") and fold("ILIK") == fold("ılık")


def test_events_csv_opens_in_turkish_excel():
    text = events_csv([_E("warn", "a;b \"tırnak\"", 1766500000.0)])
    assert text.startswith("\ufeffTarih;Saat;Tür;Mesaj\r\n")
    row = text.splitlines()[1]
    assert ";Uyarı;" in row and '"a;b ""tırnak"""' in row               # ayraç ve tırnak kaçışlı


def test_events_page_filter_counter_and_csv(app, win):
    page = win.events_page
    for i in range(6):
        win.events.add("error" if i % 3 == 0 else "info", f"olay {i}" + (" motor" if i == 4 else ""))
    page.pull(win.store.snapshot())
    total = len(win.events.history())
    assert page.table.rowCount() == total and page.lbl_count.text() == f"{total} olay"
    page.cb_level.setCurrentIndex([t for t, _ in LEVEL_FILTERS].index("Hata"))
    errs = [e for e in win.events.history() if e.level == "error"]
    assert page.table.rowCount() == len(errs) == 2
    assert page.lbl_count.text() == f"2 / {total} olay"
    page.cb_level.setCurrentIndex(0)
    page.ed_search.setText("MOTOR")
    assert page.table.rowCount() == 1 and page.table.item(0, 2).text() == "olay 4 motor"
    win.events.add("info", "yeni motor olayı")                          # süzgeç açıkken yeni olay da süzülür
    page.pull(win.store.snapshot())
    assert page.table.rowCount() == 2 and page.table.item(0, 2).text() == "yeni motor olayı"
    path = page.save_csv()
    assert path.endswith(".csv") and os.path.isfile(path)
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    assert len(lines) == 3 and "motor" in lines[1] and "motor" in lines[2]
    page.ed_search.setText("hiç böyle bir olay yok")
    assert page.table.rowCount() == 0 and not page.b_csv.isEnabled()


def test_clear_fault_buttons_use_reset_role(app, win):
    assert win.btn_clear.objectName() == "reset"
    assert win.events_page.b_clear.objectName() == "reset"
    assert win.btn_estop.objectName() != "reset"


# ------------------------------------------------------------------ ayar bütünlüğü ve günlük
def test_integrity_and_change_log(tmp_path):
    path = str(tmp_path / "robot_config.json")
    m = KinematicModel()
    save_model(m, path)
    assert config_integrity(path) == "ok"
    with open(path, "a", encoding="utf-8") as f:
        f.write(" ")
    assert config_integrity(path) == "changed"
    os.remove(config_hash_path(path))
    assert config_integrity(path) == "unsigned"
    assert config_integrity(str(tmp_path / "yok.json")) == "missing"
    ch = config_changes(m.to_dict(), replace(m, l3=200.0, home=(1.0, 2.0, 3.0)).to_dict())
    keys = {k for k, _, _ in ch}
    assert keys == {"l3", "home"}
    assert ("l3", "251.1", "200") in ch
    assert config_changes(None, m.to_dict()) == [("(dosya)", "", "ilk kayıt")]


def test_user_config_save_appends_change_log():
    original = load_model()
    try:
        save_model(original, source="test")
        before = os.path.getsize(change_log_path())
        save_model(replace(original, l3=original.l3 - 1.0), source="Ayarlar")
        with open(change_log_path(), encoding="utf-8-sig") as f:
            rows = f.read().splitlines()
        assert os.path.getsize(change_log_path()) > before
        assert rows[0] == "Tarih;Saat;Kaynak;Alan;Eski;Yeni"
        assert rows[-1].endswith(f";Ayarlar;l3;{original.l3:g};{original.l3 - 1.0:g}")
        assert config_integrity() == "ok"
    finally:
        save_model(original, source="test")


# ------------------------------------------------------------------ yedek
def _write_program(name: str):
    d = os.path.join(os.environ["ROBOT_HMI_DATA"], "programs")
    os.makedirs(d, exist_ok=True)
    p = Program()
    p.name = name
    p.steps.append(Step("WAIT", "bekle", seconds=0.5))
    path = os.path.join(d, f"{name}.json")
    p.save(path)
    return path


def test_backup_roundtrip_and_secret_left_out(tmp_path):
    original = load_model()
    prog = _write_program("yedek_testi")
    prefs = {"update/token": "github_pat_GIZLI", "gripper/closed_deg": 170, "window/geometry": "x",
             "motion/smooth_movej": True}
    z = backup.make_backup(str(tmp_path / "y.zip"), prefs)
    with zipfile.ZipFile(z) as f:
        names = f.namelist()
        blob = b"".join(f.read(n) for n in names)
    assert "manifest.json" in names and "robot_config.json" in names and "programs/yedek_testi.json" in names
    assert b"GIZLI" not in blob and b"window/geometry" not in blob
    info = backup.inspect_backup(z)
    assert info.ok, info.reason
    assert info.prefs == {"gripper/closed_deg": "170", "motion/smooth_movej": "true"}
    assert "yedek_testi.json" in info.programs and "program" in info.summary
    try:
        save_model(replace(original, l3=original.l3 + 5.0), source="test")
        os.remove(prog)
        before = backup.restore_backup(info, prefs)
        assert os.path.isfile(before) and backup.inspect_backup(before).ok           # önceki durum yedekte
        assert backup.inspect_backup(before).model.l3 == pytest.approx(original.l3 + 5.0)
        assert load_model().l3 == pytest.approx(original.l3) and os.path.isfile(prog)
        assert config_integrity() == "ok"
    finally:
        save_model(original, source="test")


def test_backup_rejects_tampered_and_unsafe(tmp_path):
    z = backup.make_backup(str(tmp_path / "y.zip"), {})
    bad = str(tmp_path / "bozuk.zip")
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(bad, "w") as dst:
        for n in src.namelist():
            data = src.read(n)
            if n == "robot_config.json":
                d = json.loads(data)
                d["l3"] = 10.0
                data = json.dumps(d).encode()
            dst.writestr(n, data)
    r = backup.inspect_backup(bad)
    assert not r.ok and "SHA256" in r.reason
    evil = str(tmp_path / "kotu.zip")
    with zipfile.ZipFile(evil, "w") as dst:
        dst.writestr("manifest.json", json.dumps({"format": 1, "files": {}}))
        dst.writestr("../../disari.txt", b"x")
    r = backup.inspect_backup(evil)
    assert not r.ok and "beklenmeyen" in r.reason
    notzip = tmp_path / "duz.zip"
    notzip.write_bytes(b"zip degil")
    assert not backup.inspect_backup(str(notzip)).ok
    with pytest.raises(ValueError):
        backup.restore_backup(r)


def test_settings_backup_and_restore_ui(app, win, tmp_path):
    page = win.settings
    original = win.ctl.model
    win.prefs.setValue("gripper/closed_deg", 170)
    z = page.backup_to(str(tmp_path / "ui.zip"))
    assert z and backup.inspect_backup(z).ok
    try:
        save_model(replace(original, l3=original.l3 + 3.0), source="test")
        win.prefs.setValue("gripper/closed_deg", 150)
        assert page.restore_from(z)
        assert win.ctl.model.l3 == pytest.approx(original.l3)                 # model hemen uygulandı
        assert page.f["l3"].value() == pytest.approx(original.l3, abs=0.06)
        assert int(win.prefs.value("gripper/closed_deg")) == 170                # tercih yedekteki değere döndü
        assert page.sp_grip_closed.value() == 170
        assert "✓" in page.lbl_integrity.text()
    finally:
        save_model(original, source="test")
        win.prefs.remove("gripper/closed_deg")             # paylaşılan hmi.ini: sonraki testler varsayılanı görsün
        win.prefs.sync()


def test_restore_blocked_while_program_runs(app, win, tmp_path, monkeypatch):
    page = win.settings
    z = page.backup_to(str(tmp_path / "ui.zip"))
    monkeypatch.setattr(type(win.ctl.runner), "active", property(lambda self: True))
    assert not page.restore_from(z)
    assert "Program çalışıyor" in win.events.history()[-1].text


# ------------------------------------------------------------------ metin ve küçük düzeltmeler
def test_texts_fixed():
    assert "1.5 sn" in faults.BY_KEY["FAULT_COMM_TIMEOUT"].cause
    e = faults.explain("FAULT_COMM_TIMEOUT")
    assert "600 ms" not in e["cause"] and "1.5 sn" in e["cause"]


def test_header_no_longer_says_three_axes(app, win):
    assert "J1–J3)" not in win.windowTitle()


def _ready(waiter):
    st, ev = RobotStateStore(), EventBuffer()
    c = RobotController(st, RingBuffer(), LogBuffer(), ev)
    c.set_speed(100)
    assert c.connect(MockRobotTransport(gripper=True, j4=True)).ok
    assert waiter(lambda: st.snapshot().has_tlm and not st.snapshot().tlm_stale)
    c.set_enable(True)
    assert waiter(lambda: st.snapshot().enabled)
    c.zero()
    assert waiter(lambda: st.snapshot().homed and st.snapshot().fsm == "READY")
    return c, st, ev


def test_console_auto_rejects_unknown_and_zero_waits_for_program(waiter, monkeypatch):
    c, st, ev = _ready(waiter)
    try:
        assert c.console("STAT").ok
        assert c.set_op_mode(AUTO).ok
        r = c.console("YENIKOMUT 1")
        assert not r.ok and "Otomatik" in r.reason
        assert c.set_op_mode(MANUAL).ok
        c.set_role("ENGINEER")                            # Otomatik'e geçiş Operatör'e döndürdü (v1.19)
        monkeypatch.setattr(type(c.runner), "active", property(lambda self: True))
        for r in (c.zero(), c.zero_upright(), c.console("ZERO")):
            assert not r.ok and "Program" in r.reason
    finally:
        c.shutdown()
