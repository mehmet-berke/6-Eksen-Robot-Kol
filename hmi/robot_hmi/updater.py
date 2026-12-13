"""Otomatik güncelleme: GitHub yayınını kontrol eder, paketi indirir, SHA256 doğrular, sessiz kurar.

Ağ işi her zaman ayrı thread'de yürür; arayüz yalnızca sinyal alır. İndirilen dosya
`latest.json` içindeki özetle doğrulanmadan kurulmaz (doğrulama bilgisi yoksa kurulum reddedilir).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

from .config import APP_VERSION

GITHUB_REPO = "mehmet-berke/6-Eksen-Robot-Kol"
API_BASE = f"https://api.github.com/repos/{GITHUB_REPO}"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
DEV_TAG = "dev"                       # geliştirme kanalı: main'e her itmede bu yayın tazelenir
CHANNELS = ("stable", "dev")
# Varsayılan kanal "dev": Berke main'e giren her değişikliğin anında gelmesini istiyor.
# Kararlı kanal yalnızca etiketli yayınları görür ve henüz etiket atılmadı.
DEFAULT_CHANNEL = "dev"
MANIFEST_NAME = "latest.json"
SETUP_RE = re.compile(r"^RobotHMI-Setup-.*\.exe$", re.I)
EXE_NAME = "RobotHMI.exe"
CHECK_PERIOD_S = 300.0                # çalışırken arka plan kontrol aralığı
NET_TIMEOUT_S = 15.0
CHUNK = 256 * 1024
MAX_DOWNLOAD_MB = 200


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    channel: str
    setup_url: str = ""
    exe_url: str = ""
    sha256: dict = field(default_factory=dict)     # dosya adı → özet
    notes: str = ""
    published: str = ""

    def url_for(self, kind: str) -> str:
        return self.setup_url if kind == "setup" else self.exe_url

    def name_for(self, kind: str) -> str:
        url = self.url_for(kind)
        return url.rsplit("/", 1)[-1] if url else ""


# ----------------------------------------------------------------------- sürüm
def parse_version(s: str) -> tuple:
    """'v1.7.0' → (1, 7, 0). Sayı olmayan ekler atılır; eksik alanlar 0 sayılır."""
    nums = re.findall(r"\d+", str(s or ""))
    out = [int(n) for n in nums[:4]]
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def is_newer(remote: str, local: str) -> bool:
    return parse_version(remote) > parse_version(local)


# ------------------------------------------------------------------------- ağ
def http_get(url: str, timeout: float = NET_TIMEOUT_S) -> bytes:
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json, application/octet-stream, */*",
        "User-Agent": "RobotHMI-Updater",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:      # noqa: S310 (yalnızca https sabit alan adı)
        return r.read()


def release_url(channel: str) -> str:
    if channel == "dev":
        return f"{API_BASE}/releases/tags/{DEV_TAG}"
    return f"{API_BASE}/releases/latest"


def parse_release(rel: dict, channel: str, manifest: dict | None = None) -> UpdateInfo:
    assets = {}
    for a in rel.get("assets") or []:
        name, url = a.get("name"), a.get("browser_download_url")
        if name and url:
            assets[name] = url
    # Birden fazla setup exe varsa manifest'teki SHA256 anahtarına uyanı tercih et
    setup_matches = [n for n in assets if SETUP_RE.match(n)]
    sha_keys = set((manifest or {}).get("sha256") or {})
    setup_name = next((n for n in setup_matches if n in sha_keys), setup_matches[0] if setup_matches else "")
    setup = assets.get(setup_name, "")
    man = manifest or {}
    version = str(man.get("version") or rel.get("tag_name") or "").lstrip("vV")
    sha = {str(k): str(v).lower() for k, v in (man.get("sha256") or {}).items()}
    return UpdateInfo(version=version, tag=str(rel.get("tag_name") or ""), channel=channel,
                      setup_url=setup, exe_url=assets.get(EXE_NAME, ""), sha256=sha,
                      notes=str(rel.get("body") or ""), published=str(rel.get("published_at") or ""))


def check(channel: str = DEFAULT_CHANNEL, current: str = APP_VERSION, fetch=http_get) -> UpdateInfo | None:
    """Yeni sürüm varsa bilgisini döndürür, yoksa None. Ağ/biçim hatasında UpdateError."""
    if channel not in CHANNELS:
        raise UpdateError(f"bilinmeyen kanal: {channel}")
    try:
        rel = json.loads(fetch(release_url(channel)).decode("utf-8"))
    except UpdateError:
        raise
    except Exception as e:                                        # ağ, JSON, 404
        if channel == "stable" and "404" in str(e):
            raise UpdateError("kararlı yayın bulunmadı — Ayarlar > Güncellemeler'den "
                              "kanalı 'Geliştirme' yapın") from e
        raise UpdateError(f"yayın bilgisi okunamadı ({type(e).__name__}: {e})") from e
    manifest = None
    for a in rel.get("assets") or []:
        if a.get("name") == MANIFEST_NAME and a.get("browser_download_url"):
            try:
                manifest = json.loads(fetch(a["browser_download_url"]).decode("utf-8"))
            except Exception:
                manifest = None
            break
    info = parse_release(rel, channel, manifest)
    if not info.version:
        raise UpdateError("yayında sürüm numarası yok")
    return info if is_newer(info.version, current) else None


def download(info: UpdateInfo, kind: str, dest_dir: str, fetch=http_get, progress=None) -> str:
    """Paketi indirir, SHA256 doğrular, dosya yolunu döndürür. Doğrulanamayan dosya silinir."""
    url, name = info.url_for(kind), info.name_for(kind)
    if not url:
        raise UpdateError("bu yayında uygun dosya yok")
    want = info.sha256.get(name, "")
    if not want:
        raise UpdateError(f"{name} için SHA256 bilgisi yok, kurulum yapılmadı")
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, name)
    tmp = path + ".part"
    h = hashlib.sha256()
    size = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "RobotHMI-Updater"})
        opener = fetch if fetch is not http_get else None
        if opener is None:
            with urllib.request.urlopen(req, timeout=NET_TIMEOUT_S) as r, open(tmp, "wb") as f:  # noqa: S310
                total = int(r.headers.get("Content-Length") or 0)
                while True:
                    buf = r.read(CHUNK)
                    if not buf:
                        break
                    size += len(buf)
                    if size > MAX_DOWNLOAD_MB * 1024 * 1024:
                        raise UpdateError("dosya beklenenden büyük")
                    h.update(buf)
                    f.write(buf)
                    if progress:
                        progress(int(size * 100 / total) if total else 0)
        else:                                                      # testlerde: tüm içerik tek parça
            data = opener(url)
            size = len(data)
            h.update(data)
            with open(tmp, "wb") as f:
                f.write(data)
            if progress:
                progress(100)
    except UpdateError:
        _rm(tmp)
        raise
    except Exception as e:
        _rm(tmp)
        raise UpdateError(f"indirilemedi ({type(e).__name__}: {e})") from e
    if h.hexdigest() != want:
        _rm(tmp)
        raise UpdateError("SHA256 uyuşmadı, dosya atıldı")
    _rm(path)
    os.replace(tmp, path)
    return path


def _rm(path: str):
    try:
        os.remove(path)
    except OSError:
        pass


# -------------------------------------------------------------------- kurulum
def install_mode(argv0: str | None = None) -> str:
    """'setup' (kurulum paketiyle kurulu), 'portable' (tek dosya exe), 'source' (Python'dan)."""
    if not getattr(sys, "frozen", False):
        return "source"
    exe = argv0 or sys.executable
    folder = os.path.dirname(exe)
    if any(os.path.exists(os.path.join(folder, n)) for n in ("unins000.exe", "unins000.dat")):
        return "setup"
    return "portable"


def install_setup(path: str, run=subprocess.Popen) -> None:
    """Inno Setup paketini sessiz çalıştırır: uygulamayı kapatır, kurar, yeniden başlatır."""
    run([path, "/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS",
         "/NOCANCEL", "/NORESTART"], close_fds=True)


def swap_script(new_exe: str, current_exe: str, pid: int) -> str:
    """Portable exe için: uygulama kapanınca dosyayı değiştirip yeniden başlatan .cmd içeriği."""
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        f'set "NEW={new_exe}"\r\n'
        f'set "CUR={current_exe}"\r\n'
        f"for /l %%i in (1,1,60) do (\r\n"
        f'  tasklist /fi "PID eq {pid}" | find "{pid}" >nul || goto swap\r\n'
        "  timeout /t 1 /nobreak >nul\r\n"
        ")\r\n"
        ":swap\r\n"
        'move /y "%CUR%" "%CUR%.old" >nul 2>&1\r\n'
        'move /y "%NEW%" "%CUR%" >nul\r\n'
        'del "%CUR%.old" >nul 2>&1\r\n'
        'start "" "%CUR%"\r\n'
        'del "%~f0" >nul 2>&1\r\n'
    )


def install_portable(new_exe: str, current_exe: str | None = None, run=subprocess.Popen) -> str:
    cur = current_exe or sys.executable
    script = os.path.join(os.path.dirname(new_exe), "robothmi_update.cmd")
    with open(script, "w", encoding="ascii", newline="") as f:
        f.write(swap_script(new_exe, cur, os.getpid()))
    run(["cmd", "/c", "start", "", "/min", script], close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return script


# ------------------------------------------------------------- arayüz servisi
class UpdateService(QObject):
    """Kontrol ve indirmeyi ayrı thread'de yapar; arayüz yalnızca sinyalleri dinler."""
    found = Signal(object)            # UpdateInfo
    uptodate = Signal()
    progress = Signal(int)
    ready = Signal(str)               # indirilen dosyanın yolu
    failed = Signal(str)

    def __init__(self, channel: str = DEFAULT_CHANNEL, current: str = APP_VERSION, fetch=http_get,
                 dest_dir: str = "", parent=None):
        super().__init__(parent)
        self.channel = channel if channel in CHANNELS else DEFAULT_CHANNEL
        self.current = current
        self._fetch = fetch
        self.dest_dir = dest_dir
        self.info: UpdateInfo | None = None
        self.last_check = 0.0
        self.last_error = ""
        self._busy = False
        self._threads: list[threading.Thread] = []

    @property
    def busy(self) -> bool:
        return self._busy

    def _start(self, fn):
        if self._busy:
            return False
        self._busy = True
        t = threading.Thread(target=fn, name="updater", daemon=True)
        self._threads.append(t)
        t.start()
        return True

    def check_async(self) -> bool:
        return self._start(self._do_check)

    def download_async(self, kind: str = "") -> bool:
        if self.info is None:
            return False
        kind = kind or ("setup" if install_mode() != "portable" else "portable")
        return self._start(lambda: self._do_download(kind))

    def wait(self, timeout: float = 10.0):
        """Testler için: çalışan thread'lerin bitmesini bekler."""
        for t in list(self._threads):
            t.join(timeout)
        self._threads = [t for t in self._threads if t.is_alive()]

    def _do_check(self):
        try:
            info = check(self.channel, self.current, self._fetch)
            self.last_check = time.time()
            self.last_error = ""
            self.info = info
            if info is None:
                self.uptodate.emit()
            else:
                self.found.emit(info)
        except UpdateError as e:
            self.last_error = str(e)
            self.failed.emit(str(e))
        except Exception as e:                                     # beklenmeyen hata arayüzü düşürmesin
            self.last_error = f"{type(e).__name__}: {e}"
            self.failed.emit(self.last_error)
        finally:
            self._busy = False

    def _do_download(self, kind: str):
        try:
            k = "exe" if kind == "portable" else "setup"
            path = download(self.info, k, self.dest_dir or os.getcwd(), self._fetch,
                            progress=self.progress.emit)
            self.ready.emit(path)
        except UpdateError as e:
            self.last_error = str(e)
            self.failed.emit(str(e))
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            self.failed.emit(self.last_error)
        finally:
            self._busy = False
