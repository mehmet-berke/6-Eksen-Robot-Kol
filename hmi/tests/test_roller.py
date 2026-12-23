"""Operatör / Mühendis rolü ve PIN (fark analizi #7)."""
import time

import pytest

from robot_hmi import backup, roles
from robot_hmi.controller import AUTO, MANUAL, RobotController
from robot_hmi.store import EventBuffer, LogBuffer, RingBuffer, RobotStateStore

from .test_ui import app, pump, win  # noqa: F401 (fikstürler)


def test_pin_hash_and_rules():
    h = roles.hash_pin("2468", rounds=1000)
    assert h.startswith("pbkdf2_sha256$1000$") and "2468" not in h
    assert roles.verify_pin("2468", h) and not roles.verify_pin("2469", h)
    assert roles.hash_pin("2468", rounds=1000) != h                    # her seferinde yeni tuz
    assert not roles.verify_pin("2468", "bozuk") and not roles.verify_pin("2468", "")
    assert roles.pin_problem("12a4") and roles.pin_problem("123") and roles.pin_problem("123456789")
    assert roles.pin_problem("0000") and roles.pin_problem("2468") == ""


def test_controller_role_auto_drop_and_console():
    st, ev = RobotStateStore(), EventBuffer()
    c = RobotController(st, RingBuffer(), LogBuffer(), ev)
    try:
        assert c.set_role(roles.OPERATOR).ok and not c.engineer
        assert c.role_block("firmware yükleme").startswith("Mühendis yetkisi gerekir")
        r = c.console("SPEED 50")
        assert not r.ok and "Mühendis" in r.reason
        assert c.console("STOP").ok and c.console("ESTOP").ok          # güvenlik komutları herkese açık
        c.set_role(roles.ENGINEER)
        assert c.role_block("x") == "" and c.console("SPEED 50").ok
        assert c.set_op_mode(AUTO).ok
        assert c.role == roles.OPERATOR                               # Otomatik'e geçince Operatör
        assert any("Rol: Operatör" in e.text for e in ev.history())
        assert not c.set_role("PATRON").ok
    finally:
        c.shutdown()


def _pins(w, monkeypatch, answers):
    it = iter(answers)
    asked = []

    def ask(title, text):
        asked.append(title)
        return next(it)
    monkeypatch.setattr(w, "ask_pin", ask)
    return asked


def test_first_engineer_sets_pin_then_asks(app, win, monkeypatch):
    w = win
    w.prefs.remove(roles.PIN_PREF)
    w.set_role(roles.OPERATOR)
    assert w.btn_role.text() == "OPERATÖR"
    asked = _pins(w, monkeypatch, ["1357", "1358"])                    # tekrar yanlış: belirlenmez
    assert not w.request_engineer()
    assert not w.prefs.value(roles.PIN_PREF) and not w.ctl.engineer
    _pins(w, monkeypatch, ["1357", "1357"])
    assert w.request_engineer("deneme")
    stored = str(w.prefs.value(roles.PIN_PREF))
    assert roles.verify_pin("1357", stored) and "1357" not in stored
    assert w.btn_role.text() == "MÜHENDİS" and w.btn_role.objectName() == "role_eng"
    w._toggle_role()                                                  # tıklayınca Operatör'e döner
    assert not w.ctl.engineer and w.btn_role.text() == "OPERATÖR"
    _pins(w, monkeypatch, ["9999"])
    assert not w.request_engineer() and not w.ctl.engineer
    _pins(w, monkeypatch, ["1357"])
    assert w.request_engineer()
    _pins(w, monkeypatch, [None])
    w.set_role(roles.OPERATOR)
    assert not w.request_engineer()                                   # vazgeçildi


def test_wrong_pin_lockout(app, win, monkeypatch):
    w = win
    w.prefs.setValue(roles.PIN_PREF, roles.hash_pin("2468", rounds=1000))
    w.set_role(roles.OPERATOR)
    _pins(w, monkeypatch, ["1111"] * 5)
    for _ in range(5):
        assert not w.request_engineer()
    assert any("60 sn" in e.text for e in w.events.history())
    _pins(w, monkeypatch, ["2468"])
    assert not w.request_engineer()                                   # kilitliyken doğru PIN de beklemeli
    w._pin_lock_until = 0.0
    _pins(w, monkeypatch, ["2468"])
    assert w.request_engineer()


def test_engineer_idle_timeout(app, win, monkeypatch):
    w = win
    w.set_role(roles.ENGINEER)
    w._key_filter.last_input = time.monotonic() - roles.ENGINEER_IDLE_S - 1
    pump(app, 0.2)
    assert not w.ctl.engineer and w.btn_role.text() == "OPERATÖR"


def test_operator_is_asked_for_pin_on_protected_actions(app, win, monkeypatch):
    w = win
    w.prefs.setValue(roles.PIN_PREF, roles.hash_pin("2468", rounds=1000))
    w.set_role(roles.OPERATOR)
    asked = _pins(w, monkeypatch, [None] * 10)                        # her soruda vazgeç
    before = w.ctl.model
    w.settings._save()
    w.settings._grip_apply()
    w.settings._j4_apply()
    w.settings._reset_home()
    w.settings.fw_card._start()
    w.calib._lengths_apply()
    w.control._set_home()
    assert len(asked) == 7 and w.ctl.model == before
    assert "Mühendis yetkisi gerekir" in w.events.history()[-1].text
    on = w.settings.chk_smooth.isChecked()
    w.settings.chk_smooth.setChecked(not on)                          # reddedilince eski haline döner
    assert w.settings.chk_smooth.isChecked() == on
    w.events_page.cmd.setText("SPEED 40")
    w.events_page._send()
    assert w.store.snapshot().speed_pct != 40 and len(asked) == 9
    _pins(w, monkeypatch, ["2468"])
    w.settings._save()                                                # doğru PIN: kaydeder ve Mühendis kalır
    assert w.ctl.engineer


def test_pin_never_in_backup(tmp_path):
    prefs = {roles.PIN_PREF: roles.hash_pin("2468", rounds=1000), "gripper/closed_deg": 170}
    info = backup.inspect_backup(backup.make_backup(str(tmp_path / "y.zip"), prefs))
    assert info.ok and roles.PIN_PREF not in info.prefs
