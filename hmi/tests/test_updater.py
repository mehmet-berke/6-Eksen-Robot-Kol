"""Otomatik güncelleme: sürüm karşılaştırma, SHA256 doğrulama, kanal seçimi, güvenlik engeli."""
import hashlib
import json
import os
import urllib.error

import pytest

from robot_hmi import updater
from robot_hmi.config import APP_VERSION
from tests.test_ui import app, bring_up, pump, win  # noqa: F401  (Qt olay döngüsü: sinyaller kuyruktan gelir)
from robot_hmi.updater import (CHANNELS, UpdateError, UpdateInfo, UpdateService, check, download,
                               install_mode, is_newer, parse_release, parse_version, release_url,
                               swap_script)

SETUP = "RobotHMI-Setup-1.9.0.exe"
EXE = "RobotHMI.exe"
PKG = b"paket icerigi" * 100
PKG_SHA = hashlib.sha256(PKG).hexdigest()


def release(version="1.9.0", tag="v1.9.0", with_manifest=True):
    assets = [{"name": SETUP, "browser_download_url": f"https://x/{SETUP}"},
              {"name": EXE, "browser_download_url": f"https://x/{EXE}"}]
    if with_manifest:
        assets.append({"name": "latest.json", "browser_download_url": "https://x/latest.json"})
    return {"tag_name": tag, "body": "notlar", "published_at": "2026-12-12T10:00:00Z", "assets": assets}


def fake_fetch(version="1.9.0", tag="v1.9.0", with_manifest=True, sha=None, calls=None):
    man = {"schema_version": 1, "version": version,
           "sha256": {SETUP: sha if sha is not None else PKG_SHA, EXE: PKG_SHA}}

    def fetch(url, timeout=0):
        if calls is not None:
            calls.append(url)
        if url.startswith(updater.RELEASES_PAGE) and not with_manifest:   # doğrudan adreste latest.json yok
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if url.endswith("latest.json"):
            return json.dumps(man).encode()
        if url.startswith("https://api.github.com"):
            return json.dumps(release(version, tag, with_manifest)).encode()
        return PKG
    return fetch


# ------------------------------------------------------------------ sürüm
@pytest.mark.parametrize("s,want", [("1.7.0", (1, 7, 0)), ("v1.7.0", (1, 7, 0)),
                                    ("1.7", (1, 7, 0)), ("1.7.0.42", (1, 7, 0, 42)), ("", (0, 0, 0))])
def test_parse_version(s, want):
    assert parse_version(s) == want


def test_is_newer_compares_fields_not_text():
    assert is_newer("1.10.0", "1.9.0") and not is_newer("1.9.0", "1.10.0")
    assert is_newer("1.7.0.5", "1.7.0") and not is_newer("1.7.0", "1.7.0")


def test_release_url_per_channel():
    assert release_url("stable").endswith("/releases/latest")
    assert release_url("dev").endswith("/releases/tags/dev")


def test_unknown_channel_refused():
    with pytest.raises(UpdateError):
        check("beta", APP_VERSION, fake_fetch())


# ------------------------------------------------------------------ kontrol
def test_check_finds_newer_and_reads_manifest():
    calls = []
    info = check("stable", "1.7.0", fake_fetch(calls=calls))
    assert info is not None and info.version == "1.9.0" and info.channel == "stable"
    assert info.setup_url.endswith(SETUP) and info.sha256[SETUP] == PKG_SHA
    assert any("latest.json" in u for u in calls)


def test_check_returns_none_when_same_or_older():
    assert check("stable", "1.9.0", fake_fetch()) is None
    assert check("stable", "2.0.0", fake_fetch()) is None


def test_check_uses_tag_when_manifest_missing():
    info = check("dev", "1.7.0", fake_fetch(with_manifest=False))
    assert info.version == "1.9.0" and info.sha256 == {}


def test_check_network_error_is_update_error():
    def boom(url, timeout=0):
        raise OSError("ağ yok")
    with pytest.raises(UpdateError):
        check("stable", "1.7.0", boom)


def test_check_stable_404_gives_helpful_message():
    def not_found(url, timeout=0):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    with pytest.raises(UpdateError, match="kararlı yayın bulunmadı"):
        check("stable", "1.7.0", not_found)


def test_parse_release_without_assets():
    info = parse_release({"tag_name": "v1.8.0"}, "stable")
    assert info.setup_url == "" and info.exe_url == "" and info.version == "1.8.0"


# ------------------------------------------------------------------ indirme
def test_download_verifies_sha256(tmp_path):
    info = check("stable", "1.7.0", fake_fetch())
    path = download(info, "setup", str(tmp_path), fake_fetch())
    assert os.path.basename(path) == SETUP
    with open(path, "rb") as f:
        assert f.read() == PKG


def test_download_rejects_wrong_hash_and_deletes_file(tmp_path):
    bad = "0" * 64
    info = check("stable", "1.7.0", fake_fetch(sha=bad))
    with pytest.raises(UpdateError, match="SHA256"):
        download(info, "setup", str(tmp_path), fake_fetch(sha=bad))
    assert os.listdir(tmp_path) == []


def test_download_refused_without_hash(tmp_path):
    info = check("dev", "1.7.0", fake_fetch(with_manifest=False))
    with pytest.raises(UpdateError, match="SHA256"):
        download(info, "setup", str(tmp_path), fake_fetch(with_manifest=False))


def test_download_without_asset(tmp_path):
    info = UpdateInfo(version="1.9.0", tag="v1.9.0", channel="stable")
    with pytest.raises(UpdateError):
        download(info, "setup", str(tmp_path), fake_fetch())


# ------------------------------------------------------------------ kurulum
def test_install_setup_is_silent_and_closes_app():
    seen = {}

    def run(args, **kw):
        seen["args"] = args
    updater.install_setup("C:\\tmp\\setup.exe", run=run)
    a = seen["args"]
    assert a[0].endswith("setup.exe")
    for flag in ("/SILENT", "/NOCLOSEAPPLICATIONS", "/RELAUNCH=1"):
        assert flag in a
    assert "/CLOSEAPPLICATIONS" not in a and "/RESTARTAPPLICATIONS" not in a     # Restart Manager: "kod 5"


def test_swap_script_waits_then_replaces_and_restarts():
    sc = swap_script("C:\\new\\RobotHMI.exe", "C:\\app\\RobotHMI.exe", 4242)
    assert "4242" in sc and "move /y" in sc and "start" in sc
    assert sc.endswith("\r\n") and "\n" in sc


def test_install_mode_source_when_not_frozen():
    assert install_mode() == "source"                      # testler Python'dan koşar


# ------------------------------------------------------------------ servis
def test_service_emits_found_then_ready(app, tmp_path):
    svc = UpdateService("stable", "1.7.0", fake_fetch(), str(tmp_path))
    got = []
    svc.found.connect(lambda i: got.append(i))
    svc.check_async()
    svc.wait()
    pump(app, 0.2)
    assert len(got) == 1 and got[0].version == "1.9.0"
    done = []
    svc.ready.connect(lambda p: done.append(p))
    svc.download_async("setup")
    svc.wait()
    pump(app, 0.2)
    assert done and os.path.isfile(done[0])


def test_service_reports_uptodate_and_failure(app, tmp_path):
    svc = UpdateService("stable", "9.9.9", fake_fetch(), str(tmp_path))
    ok = []
    svc.uptodate.connect(lambda: ok.append(True))
    svc.check_async()
    svc.wait()
    pump(app, 0.2)
    assert ok and svc.info is None

    def boom(url, timeout=0):
        raise OSError("ağ yok")
    svc2 = UpdateService("stable", "1.7.0", boom, str(tmp_path))
    err = []
    svc2.failed.connect(lambda m: err.append(m))
    svc2.check_async()
    svc2.wait()
    pump(app, 0.2)
    assert err and svc2.last_error


def test_service_download_needs_check_first(tmp_path):
    svc = UpdateService("stable", "1.7.0", fake_fetch(), str(tmp_path))
    assert svc.download_async("setup") is False            # info yok


def test_channels_are_two():
    assert CHANNELS == ("stable", "dev")


# ------------------------------------------------------- arayüz tarafı (MOCK)
def test_update_button_hidden_until_package_ready(app, win):          # noqa: F811
    w = win
    assert w.btn_update.isHidden() and w.update_ready_path == ""
    w.updates._fetch = fake_fetch()
    w.updates.current = "1.7.0"
    w.check_updates(manual=True)
    w.updates.wait()
    pump(app, 0.3)                                                     # found → indirme başlar
    w.updates.wait()
    pump(app, 0.3)
    assert w.update_ready_path and not w.btn_update.isHidden()
    assert "1.9.0" in w.btn_update.text()


def test_install_blocked_while_connected_or_running(app, win):         # noqa: F811
    w = win
    assert w.update_blocker() == ""                                    # boşta kurulabilir
    bring_up(app, w)                                                   # MOCK'a bağlan
    assert "bağlı" in w.update_blocker()
    w.update_ready_path = "C:\\tmp\\RobotHMI-Setup-1.9.0.exe"
    w._update_clicked()                                                # kurulum denemesi
    assert w.update_ready_path                                         # hâlâ kurulmadı


def test_install_blocked_while_flashing_firmware(app, win):           # noqa: F811
    """Kurulum uygulamayı gerekirse zorla kapatır: yarıda kalan yükleme ESP32'yi boş bırakırdı."""
    w = win
    w.settings.fw_card._busy = True
    try:
        assert "firmware" in w.update_blocker()
        w.update_ready_path = "C:\\tmp\\RobotHMI-Setup-1.9.0.exe"
        w._update_clicked()
        assert w.update_ready_path and not getattr(w, "_updating", False)
    finally:
        w.settings.fw_card._busy = False


def test_default_channel_is_dev():
    """Berke anlık güncelleme istiyor: varsayılan kanal main'i izleyen 'dev'."""
    from robot_hmi.updater import DEFAULT_CHANNEL
    assert DEFAULT_CHANNEL == "dev"
    svc = UpdateService()
    assert svc.channel == "dev"


def test_settings_channel_default_follows_updater(app, win):           # noqa: F811
    assert win.settings.cb_channel.currentData() == "dev"
    assert win.updates.channel == "dev"


# ------------------------------------------- latest.json okunamayınca "güncel" denmemeli
DEV_SETUP = "RobotHMI-Setup-1.10.1.21.exe"


def dev_release(with_setup=True, body="main dalındaki son değişiklikten otomatik üretildi: 1.10.1.21"):
    assets = [{"name": "latest.json", "browser_download_url": "https://x/latest.json"},
              {"name": EXE, "browser_download_url": f"https://x/{EXE}"}]
    if with_setup:
        assets.append({"name": DEV_SETUP, "browser_download_url": f"https://x/{DEV_SETUP}"})
    return {"tag_name": "dev", "body": body, "assets": assets}


def manifest_fails(rel, exc=None, fail_times=99, calls=None):
    """API yanıt verir ama latest.json indirmesi düşer (ör. Windows'ta eksik kök sertifika)."""
    n = {"man": 0}

    def fetch(url, timeout=0):
        if calls is not None:
            calls.append(url)
        if url.endswith("latest.json"):
            n["man"] += 1
            if n["man"] <= fail_times:
                raise exc or urllib.error.URLError("CERTIFICATE_VERIFY_FAILED")
            return json.dumps({"version": "1.10.1.21", "sha256": {DEV_SETUP: PKG_SHA}}).encode()
        if url.startswith("https://api.github.com"):
            return json.dumps(rel).encode()
        return PKG
    return fetch


def test_dev_release_found_even_if_manifest_download_fails():
    """Berke'nin hatası: dev etiketinde sayı yok, latest.json düşünce sürüm 0.0.0 sayılıp 'güncel' deniyordu."""
    info = check("dev", "1.10.0.20", manifest_fails(dev_release()))
    assert info is not None and info.version == "1.10.1.21"
    assert "CERTIFICATE_VERIFY_FAILED" in info.manifest_error


def test_manifest_failure_and_same_version_is_really_uptodate():
    assert check("dev", "1.10.1.21", manifest_fails(dev_release())) is None


def test_version_from_release_body_when_no_setup_asset():
    info = check("dev", "1.10.0.20", manifest_fails(dev_release(with_setup=False)))
    assert info is not None and info.version == "1.10.1.21"


def test_unknown_version_is_error_not_uptodate():
    with pytest.raises(UpdateError, match="sürüm okunamadı"):
        check("dev", "1.10.0.20", manifest_fails(dev_release(with_setup=False, body="")))


def test_manifest_fetch_retried_once():
    calls = []
    info = check("dev", "1.10.0.20", manifest_fails(dev_release(), fail_times=1, calls=calls))
    assert info.sha256 == {DEV_SETUP: PKG_SHA} and info.manifest_error == ""
    assert sum(u.endswith("latest.json") for u in calls) == 2


def test_download_without_manifest_tells_why(tmp_path):
    info = check("dev", "1.10.0.20", manifest_fails(dev_release()))
    with pytest.raises(UpdateError, match="latest.json okunamadı"):
        download(info, "setup", str(tmp_path), manifest_fails(dev_release()))


def test_release_version_sources():
    assert updater.release_version({"tag_name": "dev", "assets": [{"name": "RobotHMI-Setup-1.9.0.12.exe"}]}) == "1.9.0.12"
    assert updater.release_version({"tag_name": "v1.8.0"}) == "1.8.0"
    assert updater.release_version({"tag_name": "dev"}) == ""


def test_ssl_context_includes_certifi_roots():
    certifi = pytest.importorskip("certifi")
    updater._SSL_CTX = None
    ctx = updater.ssl_context()
    import ssl
    ref = ssl.create_default_context(cafile=certifi.where())
    assert ctx.cert_store_stats()["x509_ca"] >= ref.cert_store_stats()["x509_ca"]


def test_service_remembers_remote_version_when_uptodate(app, tmp_path):
    svc = UpdateService("dev", "1.10.1.21", manifest_fails(dev_release()), str(tmp_path))
    ok = []
    svc.uptodate.connect(lambda: ok.append(True))
    svc.check_async()
    svc.wait()
    pump(app, 0.2)
    assert ok and svc.remote_version == "1.10.1.21"


def test_uptodate_message_names_remote_version(app, win):          # noqa: F811
    win.updates.remote_version = "1.10.1.21"
    win.updates.channel = "dev"
    win._update_uptodate()
    assert "v1.10.1.21" in win.settings.lbl_update.text()


# ------------------------------------------------------------------ GitHub sınırı (403 rate limit)
def _limited(url, reset=None):
    hdr = {"X-RateLimit-Remaining": "0"}
    if reset is not None:
        hdr["X-RateLimit-Reset"] = str(reset)
    return urllib.error.HTTPError(url, 403, "rate limit exceeded", hdr, None)


def test_public_check_reads_manifest_without_api():
    """Anahtarsız API saatte 60 istekle sınırlı: herkese açık depoda API'ye hiç gidilmez."""
    calls = []
    info = check("dev", "1.7.0", fake_fetch(calls=calls))
    assert info is not None and info.version == "1.9.0" and info.sha256[SETUP] == PKG_SHA
    assert calls == [f"{updater.RELEASES_PAGE}/download/dev/latest.json"]
    assert info.setup_url == f"{updater.RELEASES_PAGE}/download/dev/{SETUP}"
    assert info.exe_url == f"{updater.RELEASES_PAGE}/download/dev/{EXE}"


def test_stable_direct_url_uses_latest_download():
    calls = []
    info = check("stable", "1.7.0", fake_fetch(calls=calls))
    assert calls == [f"{updater.RELEASES_PAGE}/latest/download/latest.json"]
    assert info.setup_url.endswith(f"/latest/download/{SETUP}")


def test_private_repo_still_uses_api_with_token():
    calls = []
    fetch = fake_fetch(calls=calls)
    fetch.token = "github_pat_x"
    check("dev", "1.7.0", fetch)
    assert calls[0].startswith("https://api.github.com")


def test_rate_limit_is_deferred_not_error():
    """Ekrandaki 'HTTP Error 403: rate limit exceeded' kırmızı hata olmasın: zamanı gelince yeniden denenir."""
    def fetch(url, timeout=0):
        if url.startswith(updater.RELEASES_PAGE):
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        raise _limited(url, reset=2_000_000_000)
    with pytest.raises(updater.RateLimited) as ei:
        check("dev", "1.7.0", fetch)
    assert ei.value.retry_at >= 2_000_000_000
    assert isinstance(ei.value, UpdateError)                   # eski çağıranlar yine yakalar


def test_rate_limit_retry_time():
    now = 1000.0
    assert updater.rate_limit_retry_at(_limited("u", reset=1600), now) == 1605.0
    assert updater.rate_limit_retry_at(_limited("u"), now) == now + updater.RATE_LIMIT_WAIT_S
    e429 = urllib.error.HTTPError("u", 429, "Too Many", {"Retry-After": "30"}, None)
    assert updater.rate_limit_retry_at(e429, now) == 1030.0
    denied = urllib.error.HTTPError("u", 403, "Forbidden", {"X-RateLimit-Remaining": "59"}, None)
    assert updater.rate_limit_retry_at(denied, now) is None   # gerçek erişim reddi sınır sayılmaz
    assert updater.rate_limit_retry_at(urllib.error.HTTPError("u", 404, "x", {}, None), now) is None


def test_service_waits_until_limit_resets():
    def fetch(url, timeout=0):
        if url.startswith(updater.RELEASES_PAGE):
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        raise _limited(url)
    svc = UpdateService(channel="dev", current="1.7.0", fetch=fetch)
    got = {"deferred": [], "failed": []}
    svc.deferred.connect(lambda m: got["deferred"].append(m))
    svc.failed.connect(lambda m: got["failed"].append(m))
    svc._do_check()
    assert got["deferred"] and not got["failed"]
    assert svc.retry_at > 0
    assert svc.check_async(manual=False) is False             # otomatik kontrol sınır bitene kadar beklemede
    svc._fetch = fake_fetch()
    svc._do_check()                                           # elle kontrol her zaman dener
    assert svc.retry_at == 0.0
