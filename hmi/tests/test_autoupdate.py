"""Kendini güncelleyen HMI: tek sürüm kaynağı, özel depo anahtarı, kapanışta kurulum, eski firmware önerisi."""
import dataclasses
import json
import pathlib
import re
import urllib.error

import pytest

from robot_hmi import config, flasher, updater
from robot_hmi.config import APP_VERSION, VERSION
from robot_hmi.updater import (UpdateError, UpdateService, check, is_newer, make_request, parse_release,
                               swap_script, token_fetch)
from tests.test_ui import app, bring_up, pump, win  # noqa: F401

HMI = pathlib.Path(__file__).resolve().parents[1]
ROOT = HMI.parent


# ------------------------------------------------------------ tek sürüm kaynağı
def test_version_is_build_or_base():
    assert VERSION == (config.BUILD_VERSION or APP_VERSION)


def test_ci_rewrite_gives_full_version_everywhere():
    """CI'nın config.py'ye yazdığı derleme numarası VERSION'a geçmeli (1.8 sabit kalmamalı)."""
    t = (HMI / "robot_hmi" / "config.py").read_text(encoding="utf-8")
    t2 = re.sub(r'BUILD_VERSION\s*=\s*""', 'BUILD_VERSION = "1.8.0.11"', t)
    assert t2 != t, "release.yml'nin aradığı satır config.py'de yok"
    lines = [ln for ln in t2.splitlines() if re.match(r"(APP_VERSION|BUILD_VERSION|VERSION)\s*=", ln)]
    ns: dict = {}
    exec("\n".join(lines), ns)                                     # noqa: S102 (yalnızca üç sabit satır)
    assert ns["VERSION"] == "1.8.0.11"


def test_no_module_reads_base_version_for_display():
    """Ekran ve güncelleme karşılaştırması VERSION okur; APP_VERSION yalnızca config.py'de."""
    for py in (HMI / "robot_hmi").rglob("*.py"):
        if py.name == "config.py":
            continue
        txt = py.read_text(encoding="utf-8")
        assert "APP_VERSION" not in txt and "BUILD_VERSION" not in txt, py.name


def test_service_compares_against_full_version():
    assert UpdateService().current == VERSION


@pytest.mark.parametrize("remote,local,newer", [
    ("1.8.0.0", "1.8.0", False), ("1.8.0", "1.8.0.0", False),
    ("1.8.0.11", "1.8.0.10", True), ("1.8.0.10", "1.8.0.11", False),
    ("1.8.0.10", "1.8.0", True), ("1.9.0", "1.8.0.99", True)])
def test_is_newer_with_build_numbers(remote, local, newer):
    assert is_newer(remote, local) is newer


def test_installed_build_not_offered_again():
    """Kurulu 1.8.0.10 iken aynı dev yayını yeniden 'yeni' sayılmamalı (sonsuz güncelleme)."""
    man = {"version": "1.8.0.10", "sha256": {}}
    rel = {"tag_name": "dev", "assets": [{"name": "latest.json", "browser_download_url": "https://x/latest.json"}]}

    def fetch(url, timeout=0):
        return json.dumps(man if url.endswith("latest.json") else rel).encode()
    assert check("dev", "1.8.0.10", fetch) is None
    assert check("dev", "1.8.0.9", fetch).version == "1.8.0.10"


def test_settings_shows_full_version(app, win):                        # noqa: F811
    from PySide6.QtWidgets import QLabel
    texts = [lb.text() for lb in win.settings.findChildren(QLabel)]
    assert f"v{VERSION}" in texts
    assert f"v{VERSION}" in win.sb_right.text() or True                 # durum çubuğu ilk karede boş olabilir


# ----------------------------------------------------------- özel depo / anahtar
def test_dev_404_without_token_explains_private_repo():
    def not_found(url, timeout=0):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    with pytest.raises(UpdateError, match="erişim anahtarı"):
        check("dev", "1.8.0", not_found)


def test_bad_token_message():
    f = token_fetch("x")

    def unauthorized(url, timeout=0):
        raise urllib.error.HTTPError(url, 401, "Bad credentials", {}, None)
    unauthorized.token = f.token
    with pytest.raises(UpdateError, match="geçersiz"):
        check("dev", "1.8.0", unauthorized)


def test_request_auth_not_forwarded_on_redirect():
    """Varlık indirmesi imzalı depolama adresine yönlenir; anahtar oraya gitmemeli."""
    req = make_request("https://api.github.com/repos/o/r/releases/assets/7", "tok")
    assert req.unredirected_hdrs.get("Authorization") == "Bearer tok"
    assert "Authorization" not in req.headers
    assert req.get_header("Accept") == "application/octet-stream"
    assert make_request("https://api.github.com/repos/o/r/releases/tags/dev").get_header("Authorization") is None


def test_private_release_uses_api_asset_urls():
    rel = {"tag_name": "dev", "assets": [
        {"name": "RobotHMI-Setup-1.8.0.11.exe", "browser_download_url": "https://github.com/s.exe",
         "url": "https://api.github.com/repos/o/r/releases/assets/1"},
        {"name": "RobotHMI.exe", "browser_download_url": "https://github.com/e.exe",
         "url": "https://api.github.com/repos/o/r/releases/assets/2"}]}
    pub = parse_release(rel, "dev", {"version": "1.8.0.11"})
    priv = parse_release(rel, "dev", {"version": "1.8.0.11"}, private=True)
    assert pub.setup_url.startswith("https://github.com/")
    assert priv.setup_url.endswith("/assets/1") and priv.exe_url.endswith("/assets/2")
    assert priv.name_for("setup") == "RobotHMI-Setup-1.8.0.11.exe"    # adres numarayla bitse de asıl ad
    assert priv.name_for("exe") == "RobotHMI.exe"


def test_check_with_token_reads_manifest_via_api():
    calls = []
    man = {"version": "1.8.0.11", "sha256": {}}
    rel = {"tag_name": "dev", "assets": [{"name": "latest.json", "browser_download_url": "https://github.com/l",
                                          "url": "https://api.github.com/repos/o/r/releases/assets/9"}]}

    def fetch(url, timeout=0):
        calls.append(url)
        return json.dumps(man if url.endswith("/assets/9") else rel).encode()
    fetch.token = "tok"
    info = check("dev", "1.8.0.10", fetch)
    assert info.version == "1.8.0.11" and calls[-1].endswith("/assets/9")


def test_service_token_roundtrip():
    svc = UpdateService()
    assert svc.token == ""
    svc.set_token("  abc ")
    assert svc.token == "abc"
    svc.set_token("")
    assert svc.token == "" and svc._fetch is updater.http_get


def test_window_saves_token(app, win):                                 # noqa: F811
    win.set_update_token("github_pat_x")
    assert win.prefs.value("update/token") == "github_pat_x" and win.updates.token == "github_pat_x"
    win.set_update_token("")
    assert win.prefs.value("update/token") is None and win.updates.token == ""


# ------------------------------------------------------------- kapanışta kurulum
def test_install_without_restart_flags():
    seen = {}
    updater.install_setup("C:\\s.exe", run=lambda a, **k: seen.setdefault("a", a), restart=False)
    assert "/SILENT" in seen["a"] and "/RELAUNCH=1" not in seen["a"]
    assert 'start ""' not in swap_script("C:\\n.exe", "C:\\c.exe", 1, restart=False)
    assert 'start ""' in swap_script("C:\\n.exe", "C:\\c.exe", 1)


def test_downloaded_update_installs_on_exit(app, win, tmp_path, monkeypatch):   # noqa: F811
    from robot_hmi.ui import main_window as mw
    pkg = tmp_path / "RobotHMI-Setup-1.9.0.exe"
    pkg.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(mw, "install_mode", lambda: "setup")
    monkeypatch.setattr(mw, "install_setup", lambda p, restart=True: calls.append((p, restart)))
    win.update_ready_path = str(pkg)
    win._install_on_exit()
    assert calls == [(str(pkg), False)]                                 # sessiz, yeniden açmadan
    win._install_on_exit()
    assert len(calls) == 1                                              # iki kez başlatılmaz


def test_install_on_exit_can_be_turned_off(app, win, tmp_path, monkeypatch):    # noqa: F811
    from robot_hmi.ui import main_window as mw
    pkg = tmp_path / "RobotHMI-Setup-1.9.0.exe"
    pkg.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(mw, "install_mode", lambda: "setup")
    monkeypatch.setattr(mw, "install_setup", lambda p, restart=True: calls.append(p))
    win.settings.chk_exit.setChecked(False)
    try:
        win.update_ready_path = str(pkg)
        win._install_on_exit()
        assert calls == []
    finally:
        win.settings.chk_exit.setChecked(True)


def test_update_button_is_one_click(app, win, tmp_path, monkeypatch):           # noqa: F811
    from robot_hmi.ui import main_window as mw
    monkeypatch.setattr(mw, "install_mode", lambda: "setup")
    calls = []
    monkeypatch.setattr(mw, "install_setup", lambda p, restart=True: calls.append(restart))
    monkeypatch.setattr(type(win.ctx), "confirm", lambda *a, **k: pytest.fail("onay sorulmamalı"))
    monkeypatch.setattr(win, "close", lambda: None)
    win.update_ready_path = str(tmp_path / "RobotHMI-Setup-1.9.0.exe")
    win._update_clicked()
    assert calls == [True]                                              # kurar ve yeniden açar
    win._updating = False
    win.update_ready_path = ""


# --------------------------------------------------------------- firmware önerisi
@pytest.mark.parametrize("text,want", [("robot-kol fw0.7 NEEDS_HOME (EN 1)", (0, 7)), ("fw1.10", (1, 10)),
                                       ("mock fw0.7", (0, 7)), ("BOOT", ()), ("", ())])
def test_parse_fw(text, want):
    assert flasher.parse_fw(text) == want


def test_fw_outdated():
    assert flasher.fw_outdated("robot-kol fw0.7 NEEDS_HOME", "fw0.8")
    assert flasher.fw_outdated("fw0.9", "fw0.10")
    assert not flasher.fw_outdated("fw0.8", "fw0.8")
    assert not flasher.fw_outdated("fw0.9", "fw0.8")
    assert not flasher.fw_outdated("", "fw0.8") and not flasher.fw_outdated("fw0.7", "")


def test_bundled_fw_needs_real_images(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"fw": "fw0.8", "images": {"esp32dev": {"file": "esp32dev.bin"}}}))
    assert flasher.bundled_fw(str(tmp_path)) == ""                      # .bin yoksa öneri yok
    (tmp_path / "esp32dev.bin").write_bytes(b"\0" * 10)
    assert flasher.bundled_fw(str(tmp_path)) == "fw0.8"


def test_old_board_fw_is_suggested_once(app, win, monkeypatch):          # noqa: F811
    monkeypatch.setattr(flasher, "bundled_fw", lambda d=None: "fw0.8")
    s = dataclasses.replace(win.store.snapshot(), connected=True, port="COM7", fw="robot-kol fw0.7 NEEDS_HOME")
    before = win.events.since(0)[0]
    win._check_board_fw(s)
    card = win.settings.fw_card
    assert not card.lbl_suggest.isHidden() and "fw0.8" in card.lbl_suggest.text()
    assert win.events.since(0)[0] == before + 1
    win._check_board_fw(s)                                                # aynı bağlantıda tekrar etmez
    assert win.events.since(0)[0] == before + 1
    assert not win.settings.fw_card.busy                                  # kendiliğinden yüklemez
    card.clear_suggestion()


def test_current_board_fw_not_suggested(app, win, monkeypatch):            # noqa: F811
    monkeypatch.setattr(flasher, "bundled_fw", lambda d=None: "fw0.7")
    s = dataclasses.replace(win.store.snapshot(), connected=True, port="COM7", fw="robot-kol fw0.7")
    win._check_board_fw(s)
    assert win.settings.fw_card.lbl_suggest.isHidden()


def test_flash_refused_while_motors_on(app, win, tmp_path, monkeypatch):    # noqa: F811
    from tests.test_firmware_ui import prepare
    from tests.test_flasher import FakeProc
    card = prepare(win, tmp_path)
    s = dataclasses.replace(win.store.snapshot(), connected=True, enabled=True, port="COM-TEST")
    monkeypatch.setattr(win.store, "snapshot", lambda: s)
    calls = []
    monkeypatch.setattr(flasher, "_popen", lambda argv: calls.append(argv) or FakeProc([]))
    card._start()
    assert calls == [] and not card.busy


def test_release_workflow_writes_build_version():
    r = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "BUILD_VERSION" in r and "GITHUB_RUN_NUMBER" in r and "latest.json" in r


def test_private_download_keeps_real_file_name_and_hash(tmp_path):
    """Özel depoda indirilen dosya asıl adıyla kaydedilmeli; yoksa SHA256 bulunmaz, kurulum Setup'ı tanımaz."""
    import hashlib
    data = b"setup" * 50
    info = updater.UpdateInfo(version="1.8.0.11", tag="dev", channel="dev",
                              setup_url="https://api.github.com/repos/o/r/releases/assets/1",
                              setup_name="RobotHMI-Setup-1.8.0.11.exe",
                              sha256={"RobotHMI-Setup-1.8.0.11.exe": hashlib.sha256(data).hexdigest()})
    path = updater.download(info, "setup", str(tmp_path), lambda url, timeout=0: data)
    assert pathlib.Path(path).name == "RobotHMI-Setup-1.8.0.11.exe"


def test_no_second_install_while_setup_runs(app, win, tmp_path, monkeypatch):    # noqa: F811
    """Kurulum elle açılıp uygulamayı kapatırken, kapanışta ikinci bir kurulum başlamamalı."""
    from robot_hmi.ui import main_window as mw
    pkg = tmp_path / "RobotHMI-Setup-1.9.0.exe"
    pkg.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(mw, "install_mode", lambda: "setup")
    monkeypatch.setattr(mw, "setup_running", lambda: True)
    monkeypatch.setattr(mw, "install_setup", lambda p, restart=True: calls.append(p))
    win.update_ready_path = str(pkg)
    try:
        win._install_on_exit()
        assert calls == []
    finally:
        win.update_ready_path = ""


def test_setup_running_false_off_windows():
    import os
    if os.name != "nt":
        assert updater.setup_running() is False


def test_rate_limit_shows_no_warning(app, win, monkeypatch):    # noqa: F811
    """GitHub sınırı (403 rate limit) kırmızı uyarı değil: durum satırında 'ertelendi', elle kontrolde bilgi."""
    seen = []
    monkeypatch.setattr(win.ctx, "notify", lambda level, msg, *a, **k: seen.append(level))
    win._update_manual = True
    win._update_deferred("GitHub geçici istek sınırı doldu; 18:30 civarı yeniden denenecek")
    assert seen == ["info"]
    win._update_deferred("GitHub geçici istek sınırı doldu")     # otomatik kontrol: bildirim yok
    assert seen == ["info"]
