"""Otomatik güncelleme: GitHub yayınını kontrol eder, paketi indirir, SHA256 doğrular, sessiz kurar.

Ağ işi her zaman ayrı thread'de yürür; arayüz yalnızca sinyal alır. İndirilen dosya
`latest.json` içindeki özetle doğrulanmadan kurulmaz (doğrulama bilgisi yoksa kurulum reddedilir).

Depo özel (private) olduğunda GitHub yayınları anahtarsız okunamaz (404). Bu durumda Ayarlar >
Güncellemeler'e girilen salt-okur erişim anahtarı (fine-grained token, Contents: Read) kullanılır;
dosyalar o zaman tarayıcı bağlantısıyla değil API varlık adresinden indirilir.
"""
from __future__ import annotations

import hashlib
import dataclasses
import json
import os
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

from .config import VERSION

GITHUB_REPO = "mehmet-berke/6-Eksen-Robot-Kol"
API_BASE = f"https://api.github.com/repos/{GITHUB_REPO}"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
# Herkese açık depoda yayın bilgisi API yerine doğrudan indirme adresinden okunur: anahtarsız API
# saatte 60 istekle sınırlı (aynı internet çıkışını paylaşan herkes için ortak, ör. yurt/okul ağı)
# ve dolunca "HTTP Error 403: rate limit exceeded" veriyordu. İndirme adresinin bu sınırı yok.
DIRECT_LATEST = f"{RELEASES_PAGE}/latest/download"
RATE_LIMIT_WAIT_S = 15 * 60          # sınır bitiş saati bilinmiyorsa bu kadar sonra yeniden dene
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


class RateLimited(UpdateError):
    """GitHub geçici sınırı: hata değil, retry_at (epoch saniye) sonra yeniden denenir."""

    def __init__(self, retry_at: float):
        self.retry_at = float(retry_at)
        super().__init__("GitHub geçici istek sınırı doldu; "
                         f"{time.strftime('%H:%M', time.localtime(self.retry_at))} civarı yeniden denenecek")


def rate_limit_retry_at(e: Exception, now: float | None = None) -> float | None:
    """403/429 bir sınır yanıtıysa yeniden deneme zamanı, değilse None."""
    now = time.time() if now is None else now
    code = getattr(e, "code", None)
    if code not in (403, 429):
        return None
    headers = getattr(e, "headers", None) or {}
    get = headers.get if hasattr(headers, "get") else (lambda k, d=None: d)
    remaining, reset, after = get("X-RateLimit-Remaining"), get("X-RateLimit-Reset"), get("Retry-After")
    if code == 403 and remaining != "0" and not after and "rate limit" not in str(e).lower():
        return None                                               # gerçek erişim reddi
    try:
        if after:
            return now + max(1.0, float(after))
        if reset:
            return max(now + 1.0, float(reset)) + 5.0
    except ValueError:
        pass
    return now + RATE_LIMIT_WAIT_S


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
    setup_name: str = ""              # özel depoda adres API varlık numarasıyla biter; asıl ad burada
    exe_name: str = ""
    manifest_error: str = ""          # latest.json okunamadıysa nedeni (SHA256 yok uyarısında gösterilir)

    def url_for(self, kind: str) -> str:
        return self.setup_url if kind == "setup" else self.exe_url

    def name_for(self, kind: str) -> str:
        name = self.setup_name if kind == "setup" else self.exe_name
        if name:
            return name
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


def _norm(s: str) -> tuple:
    v = list(parse_version(s))
    return tuple(v + [0] * (4 - len(v)))


def is_newer(remote: str, local: str) -> bool:
    """'1.8.0' ile '1.8.0.0' eşittir; '1.8.0.12' > '1.8.0.11' > '1.8.0'."""
    return _norm(remote) > _norm(local)


# ------------------------------------------------------------------------- ağ
def make_request(url: str, token: str = "") -> urllib.request.Request:
    """GitHub isteği. Anahtar varsa yalnızca ilk isteğe eklenir (unredirected): API varlık indirmesi
    imzalı bir depolama adresine yönlenir ve oraya Authorization giderse istek reddedilir."""
    accept = ("application/octet-stream" if "/releases/assets/" in url
              else "application/vnd.github+json, application/octet-stream, */*")
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "RobotHMI-Updater"})
    if token:
        req.add_unredirected_header("Authorization", f"Bearer {token}")
        req.add_unredirected_header("X-GitHub-Api-Version", "2022-11-28")
    return req


_SSL_CTX: ssl.SSLContext | None = None


def ssl_context() -> ssl.SSLContext:
    """Windows sertifika deposu + certifi paketi.

    Windows, kök sertifikaları ancak tarayıcı (Edge) istediğinde depoya indirir; Chrome kendi deposunu
    kullandığı için bazı PC'lerde GitHub'ın dosya sunucusunun (release-assets.githubusercontent.com)
    kökü hiç gelmez. Python yalnızca depoda olanı gördüğünden API isteği geçer, latest.json indirmesi
    sertifika hatasıyla düşer. certifi'nin kök listesi eklenince ikisi de doğrulanır."""
    global _SSL_CTX
    if _SSL_CTX is None:
        ctx = ssl.create_default_context()
        try:
            import certifi
            ctx.load_verify_locations(cafile=certifi.where())
        except Exception:                                          # certifi yoksa sistem deposu yeter
            pass
        _SSL_CTX = ctx
    return _SSL_CTX


def urlopen(req, timeout: float = NET_TIMEOUT_S):
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())  # noqa: S310 (sabit alan adı)


def http_get(url: str, timeout: float = NET_TIMEOUT_S, token: str = "") -> bytes:
    with urlopen(make_request(url, token), timeout=timeout) as r:
        return r.read()


def token_fetch(token: str):
    """Anahtarlı http_get: check()/UpdateService'e fetch olarak verilir."""
    token = (token or "").strip()

    def fetch(url: str, timeout: float = NET_TIMEOUT_S) -> bytes:
        return http_get(url, timeout, token)
    fetch.token = token
    return fetch


def _http_code(e: Exception) -> int:
    code = getattr(e, "code", None)
    return code if isinstance(code, int) else 0


def release_url(channel: str) -> str:
    if channel == "dev":
        return f"{API_BASE}/releases/tags/{DEV_TAG}"
    return f"{API_BASE}/releases/latest"


def direct_base(channel: str) -> str:
    """API'siz indirme adresinin kökü: dev etiketi ya da en son kararlı yayın."""
    return f"{RELEASES_PAGE}/download/{DEV_TAG}" if channel == "dev" else DIRECT_LATEST


def fetch_direct(channel: str, fetch=http_get) -> UpdateInfo:
    """latest.json'ı API'ye uğramadan indirme adresinden okur (sınırsız). Olmazsa hata fırlatır."""
    base = direct_base(channel)
    man = json.loads(fetch(f"{base}/{MANIFEST_NAME}").decode("utf-8"))
    version = str(man.get("version") or "").lstrip("vV")
    sha = {str(k): str(v).lower() for k, v in (man.get("sha256") or {}).items()}
    setup_name = next((n for n in sha if SETUP_RE.match(n)), "")
    if not version or not setup_name:
        raise UpdateError("latest.json eksik (sürüm ya da kurulum dosyası yok)")
    return UpdateInfo(version=version, tag=DEV_TAG if channel == "dev" else "", channel=channel,
                      setup_url=f"{base}/{setup_name}",
                      exe_url=f"{base}/{EXE_NAME}" if EXE_NAME in sha else "", sha256=sha,
                      setup_name=setup_name, exe_name=EXE_NAME if EXE_NAME in sha else "")


def asset_url(asset: dict, private: bool = False) -> str:
    """Özel depoda tarayıcı bağlantısı anahtarla çalışmaz: API varlık adresi kullanılır."""
    if private and asset.get("url"):
        return str(asset["url"])
    return str(asset.get("browser_download_url") or "")


_SETUP_VER_RE = re.compile(r"^RobotHMI-Setup-v?(\d+(?:\.\d+){1,3})\.exe$", re.I)
_BODY_VER_RE = re.compile(r"\b(\d+\.\d+\.\d+(?:\.\d+)?)\b")


def release_version(rel: dict) -> str:
    """latest.json yokken yayının sürümü: Setup dosyasının adı, yayın notu, en son etiket.

    'dev' etiketinde sayı yok; eskiden bu durumda sürüm 0.0.0 sayılıp 'Sürüm güncel' deniyordu."""
    for a in rel.get("assets") or []:
        m = _SETUP_VER_RE.match(str(a.get("name") or ""))
        if m:
            return m.group(1)
    m = _BODY_VER_RE.search(str(rel.get("body") or ""))
    if m:
        return m.group(1)
    tag = str(rel.get("tag_name") or "")
    return tag.lstrip("vV") if re.search(r"\d", tag) else ""


def parse_release(rel: dict, channel: str, manifest: dict | None = None, private: bool = False) -> UpdateInfo:
    assets = {}
    for a in rel.get("assets") or []:
        name, url = a.get("name"), asset_url(a, private)
        if name and url:
            assets[name] = url
    # Birden fazla setup exe varsa manifest'teki SHA256 anahtarına uyanı tercih et
    setup_matches = [n for n in assets if SETUP_RE.match(n)]
    sha_keys = set((manifest or {}).get("sha256") or {})
    setup_name = next((n for n in setup_matches if n in sha_keys), setup_matches[0] if setup_matches else "")
    setup = assets.get(setup_name, "")
    man = manifest or {}
    version = str(man.get("version") or "").lstrip("vV") or release_version(rel)
    sha = {str(k): str(v).lower() for k, v in (man.get("sha256") or {}).items()}
    return UpdateInfo(version=version, tag=str(rel.get("tag_name") or ""), channel=channel,
                      setup_url=setup, exe_url=assets.get(EXE_NAME, ""), sha256=sha,
                      setup_name=setup_name if setup else "", exe_name=EXE_NAME if assets.get(EXE_NAME) else "",
                      notes=str(rel.get("body") or ""), published=str(rel.get("published_at") or ""))


def fetch_release(channel: str = DEFAULT_CHANNEL, fetch=http_get) -> UpdateInfo:
    """Kanaldaki yayının bilgisi (sürüm karşılaştırması yapmadan). Ağ/biçim hatasında UpdateError."""
    if channel not in CHANNELS:
        raise UpdateError(f"bilinmeyen kanal: {channel}")
    private = bool(getattr(fetch, "token", ""))
    direct_err = ""
    if not private:
        try:
            return fetch_direct(channel, fetch)
        except Exception as e:                                    # yayın yenileniyor, depo özel, ağ: API'ye düş
            direct_err = f"{type(e).__name__}: {e}"
    try:
        rel = json.loads(fetch(release_url(channel)).decode("utf-8"))
    except UpdateError:
        raise
    except Exception as e:                                        # ağ, JSON, 401/404
        code = _http_code(e)
        retry_at = rate_limit_retry_at(e)
        if retry_at is not None:
            raise RateLimited(retry_at) from e
        if code in (401, 403) and private:
            raise UpdateError("erişim anahtarı geçersiz ya da süresi dolmuş — Ayarlar > Güncellemeler'den "
                              "yenisini girin") from e
        if code == 404 and channel == "stable":
            raise UpdateError("kararlı yayın bulunmadı — Ayarlar > Güncellemeler'den kanalı 'Geliştirme' "
                              "yapın" + ("" if private else "; depo özelse erişim anahtarı da girin")) from e
        if code == 404 and not private:
            raise UpdateError("yayın görünmüyor: depo özel (private) olduğu için Ayarlar > Güncellemeler'e "
                              "salt-okur erişim anahtarı girin") from e
        if code == 404:
            raise UpdateError("yayın bulunamadı: anahtarın bu depoyu okuma izni (Contents: Read) "
                              "olduğundan emin olun") from e
        raise UpdateError(f"yayın bilgisi okunamadı ({type(e).__name__}: {e}"
                          + (f"; doğrudan adres: {direct_err}" if direct_err else "") + ")") from e
    manifest, man_err = None, ""
    for a in rel.get("assets") or []:
        url = asset_url(a, private)
        if a.get("name") == MANIFEST_NAME and url:
            for attempt in range(2):                               # tek seferlik ağ hıçkırığına bir deneme daha
                try:
                    manifest = json.loads(fetch(url).decode("utf-8"))
                    man_err = ""
                    break
                except Exception as e:
                    man_err = f"{type(e).__name__}: {e}"
            break
    else:
        man_err = "yayında latest.json yok (yayın şu an yenileniyor olabilir)"
    info = parse_release(rel, channel, manifest, private)
    if man_err:
        info = dataclasses.replace(info, manifest_error=man_err)
    if not info.version:
        raise UpdateError("yayındaki sürüm okunamadı" + (f" (latest.json: {man_err})" if man_err else ""))
    return info


def check(channel: str = DEFAULT_CHANNEL, current: str = VERSION, fetch=http_get) -> UpdateInfo | None:
    """Yeni sürüm varsa bilgisini döndürür, yoksa None. Ağ/biçim hatasında UpdateError."""
    info = fetch_release(channel, fetch)
    return info if is_newer(info.version, current) else None


def download(info: UpdateInfo, kind: str, dest_dir: str, fetch=http_get, progress=None) -> str:
    """Paketi indirir, SHA256 doğrular, dosya yolunu döndürür. Doğrulanamayan dosya silinir."""
    token = getattr(fetch, "token", None)
    url, name = info.url_for(kind), info.name_for(kind)
    if not url:
        raise UpdateError("bu yayında uygun dosya yok")
    want = info.sha256.get(name, "")
    if not want:
        why = f" (latest.json okunamadı: {info.manifest_error})" if info.manifest_error else ""
        raise UpdateError(f"{name} için SHA256 bilgisi yok, kurulum yapılmadı{why}")
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, name)
    tmp = path + ".part"
    h = hashlib.sha256()
    size = 0
    try:
        req = make_request(url, token or "")
        opener = fetch if (fetch is not http_get and token is None) else None
        if opener is None:
            with urlopen(req) as r, open(tmp, "wb") as f:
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


SETUP_MUTEX = "RobotHMISetupMutex"      # installer/RobotHMI.iss > SetupMutex ile aynı


def install_setup(path: str, run=subprocess.Popen, restart: bool = True) -> None:
    """Inno Setup paketini sessiz çalıştırır. Açık uygulamayı kurulumun kendi kodu kapatır
    (Restart Manager tek dosya exe'yi kapatamıyordu: "kod 5"); /RELAUNCH=1 bitince yeniden açar."""
    argv = [path, "/SILENT", "/SUPPRESSMSGBOXES", "/NOCLOSEAPPLICATIONS", "/NOCANCEL", "/NORESTART"]
    if restart:
        argv.append("/RELAUNCH=1")
    run(argv, close_fds=True)


def setup_running(name: str = SETUP_MUTEX) -> bool:
    """Kurulum paketi şu an çalışıyor mu (Windows'ta SetupMutex)? Kapanışta ikinci kurulum başlamasın."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenMutexW.restype = ctypes.c_void_p
        h = k32.OpenMutexW(0x00100000, False, name)                 # SYNCHRONIZE
        if h:
            k32.CloseHandle(ctypes.c_void_p(h))
            return True
    except Exception:
        pass
    return False


def swap_script(new_exe: str, current_exe: str, pid: int, restart: bool = True) -> str:
    """Portable exe için: uygulama kapanınca dosyayı değiştirip (istenirse) yeniden başlatan .cmd içeriği."""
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
        + ('start "" "%CUR%"\r\n' if restart else "")
        + 'del "%~f0" >nul 2>&1\r\n'
    )


def install_portable(new_exe: str, current_exe: str | None = None, run=subprocess.Popen,
                     restart: bool = True) -> str:
    cur = current_exe or sys.executable
    script = os.path.join(os.path.dirname(new_exe), "robothmi_update.cmd")
    with open(script, "w", encoding="ascii", newline="") as f:
        f.write(swap_script(new_exe, cur, os.getpid(), restart))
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
    deferred = Signal(str)            # GitHub sınırı: hata değil, sonra yeniden denenecek

    def __init__(self, channel: str = DEFAULT_CHANNEL, current: str = VERSION, fetch=http_get,
                 dest_dir: str = "", parent=None):
        super().__init__(parent)
        self.channel = channel if channel in CHANNELS else DEFAULT_CHANNEL
        self.current = current
        self._fetch = fetch
        self.dest_dir = dest_dir
        self.info: UpdateInfo | None = None
        self.last_check = 0.0
        self.last_error = ""
        self.remote_version = ""          # son kontrolde yayında görülen sürüm ("güncel" mesajında gösterilir)
        self.retry_at = 0.0               # GitHub sınırı dolduysa otomatik kontrol bu zamana kadar bekler
        self._busy = False
        self._threads: list[threading.Thread] = []

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def token(self) -> str:
        return str(getattr(self._fetch, "token", "") or "")

    def set_token(self, token: str):
        """Özel depo için erişim anahtarı; boş metin anahtarsız (herkese açık depo) okumaya döner."""
        token = (token or "").strip()
        self._fetch = token_fetch(token) if token else http_get

    def _start(self, fn):
        if self._busy:
            return False
        self._busy = True
        t = threading.Thread(target=fn, name="updater", daemon=True)
        self._threads.append(t)
        t.start()
        return True

    def check_async(self, manual: bool = True) -> bool:
        if not manual and time.time() < self.retry_at:
            return False                                           # sınır bitmeden GitHub'ı yorma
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
            rel = fetch_release(self.channel, self._fetch)
            info = rel if is_newer(rel.version, self.current) else None
            self.remote_version = rel.version
            self.last_check = time.time()
            self.last_error = ""
            self.info = info
            self.retry_at = 0.0
            if info is None:
                self.uptodate.emit()
            else:
                self.found.emit(info)
        except RateLimited as e:
            self.retry_at = e.retry_at
            self.deferred.emit(str(e))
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
