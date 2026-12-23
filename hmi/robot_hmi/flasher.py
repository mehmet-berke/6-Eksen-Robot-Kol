"""ESP32 firmware yükleme (esptool ile), PlatformIO kurulumu gerektirmez.

esptool ayrı bir süreçte çalışır: UI donmaz, "İptal" süreci gerçekten öldürebilir ve esptool'un
kendi hata yönetimi bozulmaz. Yüklenen dosya birleşik (merged) imajdır — bootloader, bölüm tablosu
ve uygulama tek dosyada, 0x0 ofsetine yazılır (bkz. firmware/tools/merge_bin.py).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

BAUD = 460800
BAUD_SLOW = 115200
CHIP = "esp32"
FLASH_OFFSET = "0x0"
MANIFEST = "manifest.json"


@dataclass(frozen=True)
class Profile:
    """platformio.ini derleme profili. key = PlatformIO ortam adı, aynı zamanda .bin dosya adı."""
    key: str
    title: str
    note: str


PROFILES = (
    Profile("esp32dev", "Varsayılan — E-STOP kapalı",
            "Donanım E-STOP butonu henüz bağlı değilse bunu yükleyin (Aşama 3 başı)."),
    Profile("esp32dev-estop", "Fiziksel E-STOP açık",
            "Buton GPIO34–GND arasına bağlı olmalı, GPIO34'ten 3V3'e dış pull-up (10 kΩ) ile. Bağlı değilken "
            "firmware sürekli alarm verir."),
    Profile("esp32dev-akim-test", "Akım test yazılımı",
            "Varsayılanla aynı; ek olarak boşta kalan J1'in sürücüsü 2 sn sonra bırakılır (cızırtı/ısınma "
            "denemesi). Bırakılmışken J1'i elle itmeyin. J2/J3 bırakılmaz."),
    Profile("esp32dev-gripper", "Bilek ve gripper (J4 GPIO23, gripper GPIO32)",
            "Varsayılanla aynı; ek olarak J4 bilek servosu (MG996R, GPIO23, ±90°) ve MG90S gripper (GPIO32, açık "
            "40°, kapalı 175°) açılır. Servo beslemesi ayrı 5 V regülatörden (MG996R için en az 2 A), GND ortak. "
            "Ayarlar > J4 ve Gripper kartları."),
    Profile("esp32dev-6eksen", "6 eksen bilek (J4 GPIO23, J5 GPIO17, J6 GPIO4, gripper GPIO32)",
            "Bilek ve gripper profiline ek olarak bilek modülü v3.1'in J5 (eğilme, GPIO17) ve J6 (dönme, GPIO4) "
            "MG996R servoları açılır, ikisi de ±90°. Üç MG996R aynı anda kalkışta ~7 A çekebilir: servo hattını "
            "en az 5 A'lik ayrı 5-6 V regülatörden besleyin, GND ortak. Kontrol sayfasında J5 ve J6 satırları."),
)
PROFILE_BY_KEY = {p.key: p for p in PROFILES}
# platformio.ini'deki esp32dev-diag profili listede yok: config.h içindeki DIAG_PINS yazılmadan
# derlenmiyor (static_assert) ve DIAG izleme şimdilik kapsam dışı. Test bu istisnayı bilir.
SKIPPED_ENVS = ("esp32dev-diag", "esp32dev-wifi", "esp32dev-wifi-estop")


@dataclass(frozen=True)
class Image:
    """Yüklenmeye hazır birleşik .bin."""
    path: str
    profile: str = ""
    fw: str = ""
    bytes: int = 0
    sha256: str = ""
    source: str = "bundled"             # bundled | file

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    def describe(self) -> str:
        kb = f"{self.bytes / 1024:.0f} KB" if self.bytes else "?"
        if self.source == "file":
            return f"{self.name} · {kb} (dosyadan seçildi)"
        return f"{self.fw or 'sürüm bilinmiyor'} · {kb} · {self.sha256[:8] or '—'}"


def bundled_dir() -> str:
    return os.path.join(os.path.dirname(__file__), "assets", "firmware")


def load_manifest(directory: Optional[str] = None) -> dict:
    """Paketle gelen .bin'lerin bilgisi. Dosya yoksa veya bozuksa boş sözlük."""
    path = os.path.join(directory or bundled_dir(), MANIFEST)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def bundled_images(directory: Optional[str] = None) -> Dict[str, Image]:
    """{profil: Image} — yalnızca manifestte yazan ve diskte gerçekten duran dosyalar."""
    d = directory or bundled_dir()
    man = load_manifest(d)
    out: Dict[str, Image] = {}
    for key, rec in (man.get("images") or {}).items():
        if not isinstance(rec, dict):
            continue
        path = os.path.join(d, str(rec.get("file") or f"{key}.bin"))
        if not os.path.isfile(path):
            continue
        out[key] = Image(path=path, profile=key, fw=str(man.get("fw", "")),
                         bytes=int(rec.get("bytes") or os.path.getsize(path)),
                         sha256=str(rec.get("sha256", "")))
    return out


def parse_fw(text: str) -> tuple:
    """'robot-kol fw0.7 NEEDS_HOME …' ya da 'fw0.7' → (0, 7). Sürüm yoksa ()."""
    m = re.search(r"\bfw(\d+(?:\.\d+)*)", str(text or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def bundled_fw(directory: Optional[str] = None) -> str:
    """Paketle gelen .bin'lerin firmware sürümü ('fw0.8'); paket yoksa boş."""
    return str(load_manifest(directory).get("fw", "")) if bundled_images(directory) else ""


def fw_outdated(board: str, bundled: str) -> bool:
    """Karttaki firmware paketle gelenden eski mi? Biri bilinmiyorsa hayır (yanlış öneri yapma)."""
    b, n = parse_fw(board), parse_fw(bundled)
    if not b or not n:
        return False
    w = max(len(b), len(n))
    return n + (0,) * (w - len(n)) > b + (0,) * (w - len(b))


def image_from_file(path: str) -> Image:
    return Image(path=path, bytes=os.path.getsize(path), source="file")


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(image: Image) -> Optional[str]:
    """Yükleme öncesi dosya denetimi: None = sorun yok, aksi halde kullanıcıya gösterilecek sebep."""
    if not os.path.isfile(image.path):
        return f"{image.name} bulunamadı"
    size = os.path.getsize(image.path)
    if size < 64 * 1024:
        return f"{image.name} çok küçük ({size} bayt): birleşik imaj değil"
    if image.sha256 and sha256_of(image.path) != image.sha256:
        return f"{image.name} sağlama toplamı (sha256) uyuşmuyor: dosya bozulmuş"
    return None


# --------------------------------------------------------------------------- esptool çağrısı
def esptool_prefix() -> List[str]:
    """Paketlenmiş exe kendini `--esptool` ile yeniden çağırır (içinde Python yok)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--esptool"]
    return [sys.executable, "-m", "esptool"]


def write_argv(port: str, image: Image, baud: int = BAUD, no_stub: bool = False) -> List[str]:
    prefix = esptool_prefix()
    stub = ["--no-stub"] if no_stub else []
    return [*prefix, *stub, "--chip", CHIP, "--port", port, "--baud", str(baud),
            "--before", "default_reset", "--after", "hard_reset",
            "write_flash", "-z", FLASH_OFFSET, image.path]


def detect_argv(port: str, no_stub: bool = False) -> List[str]:
    prefix = esptool_prefix()
    stub = ["--no-stub"] if no_stub else []
    return [*prefix, *stub, "--chip", CHIP, "--port", port, "--baud", str(BAUD_SLOW), "flash_id"]


_PCT = re.compile(r"\((\d{1,3})\s*%\)")
_CHIP = re.compile(r"^Chip is (.+)$")


def parse_progress(line: str) -> Optional[int]:
    """esptool'un 'Writing at 0x00010000... (37 %)' satırından yüzde."""
    m = _PCT.search(line)
    if not m:
        return None
    return max(0, min(100, int(m.group(1))))


def parse_chip(line: str) -> Optional[str]:
    m = _CHIP.match(line.strip())
    return m.group(1).strip() if m else None


STUB_MISSING = "stub data is missing"

FAIL_HINTS = (
    ("failed to connect", "Kart bulunamadı: ESP32'nin BOOT düğmesini basılı tutup yüklemeyi yeniden deneyin."),
    ("could not open port", "Port açılamadı: başka bir program (seri ekran, Arduino IDE) portu tutuyor olabilir."),
    ("permission denied", "Port açılamadı: başka bir program portu tutuyor olabilir."),
    ("no serial data", "Kart yanıt vermiyor: USB kablosunu (veri destekli olmalı) ve portu kontrol edin."),
    (STUB_MISSING, "esptool stub dosyaları eksik: --no-stub ile yeniden denenecek."),
    ("a fatal error occurred", "esptool hata verdi; ayrıntı aşağıdaki kayıtta."),
    ("no module named esptool", "esptool kurulu değil: hmi klasöründe `pip install -r requirements.txt` çalıştırın."),
)


def explain(log: str) -> str:
    low = log.lower()
    for needle, text in FAIL_HINTS:
        if needle in low:
            return text
    return "Yükleme tamamlanamadı; ayrıntı aşağıdaki kayıtta."


def _inject_no_stub(argv: List[str]) -> List[str]:
    """esptool komut satırına --no-stub ekler (--chip'ten önce)."""
    out = list(argv)
    for i, a in enumerate(out):
        if a == "--chip":
            out.insert(i, "--no-stub")
            return out
    out.append("--no-stub")
    return out


def _popen(argv: List[str]) -> subprocess.Popen:
    kw: dict = {}
    if os.name == "nt":                                  # exe'de konsol penceresi açılmasın
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1, errors="replace", **kw)


class FlashJob:
    """esptool'u ayrı süreçte çalıştırır, satırları ve yüzdeyi geri bildirir.

    Geri çağrımlar worker thread'inden gelir: UI tarafı bunları sinyale çevirmelidir.
    """

    def __init__(self, argv: List[str], on_line: Callable[[str], None] = lambda s: None,
                 on_progress: Callable[[int], None] = lambda p: None,
                 on_done: Callable[[bool, str], None] = lambda ok, why: None,
                 spawn: Optional[Callable[[List[str]], subprocess.Popen]] = None):
        self.argv = list(argv)
        self._on_line, self._on_progress, self._on_done = on_line, on_progress, on_done
        self._spawn = spawn
        self._proc: Optional[subprocess.Popen] = None
        self._cancel = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.log: List[str] = []
        self.chip = ""

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> "FlashJob":
        self._thread = threading.Thread(target=self.run, name="flash", daemon=True)
        self._thread.start()
        return self

    def cancel(self):
        self._cancel.set()
        p = self._proc
        if p and p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass

    def run(self):
        try:
            self._proc = (self._spawn or _popen)(self.argv)
        except OSError as e:
            self._finish(False, f"esptool başlatılamadı: {e}")
            return
        pct = -1
        try:
            for raw in self._proc.stdout:                # satır satır: '\r' da satır sonu sayılır
                line = raw.rstrip()
                if not line:
                    continue
                self.log.append(line)
                del self.log[:-400]
                self._on_line(line)
                chip = parse_chip(line)
                if chip:
                    self.chip = chip
                p = parse_progress(line)
                if p is not None and p != pct:
                    pct = p
                    self._on_progress(p)
        except Exception as e:                           # süreç öldürüldüğünde boru kopabilir
            self.log.append(f"(okuma kesildi: {e})")
        code = self._proc.wait()
        if self._cancel.is_set():
            self._finish(False, "Yükleme iptal edildi.")
        elif code == 0:
            self._finish(True, "")
        elif STUB_MISSING in "\n".join(self.log).lower() and "--no-stub" not in self.argv:
            self._on_line("Stub eksik, --no-stub ile yeniden deneniyor...")
            self.argv = _inject_no_stub(self.argv)
            self.log.clear()
            self.run()
        else:
            self._finish(False, explain("\n".join(self.log)))

    def _finish(self, ok: bool, why: str):
        if ok:
            self._on_progress(100)
        self._on_done(ok, why)


def esptool_main(argv: List[str]) -> int:
    """`RobotHMI.exe --esptool …` bu yolu kullanır (paketlenmiş exe'de Python yorumlayıcısı yok)."""
    try:
        import esptool
    except ImportError:
        print("No module named esptool")
        return 2
    try:
        esptool.main(argv)
    except SystemExit as e:
        code = int(e.code or 0)
        if code != 0 and "--no-stub" not in argv and _stub_missing():
            print("Stub eksik, --no-stub ile yeniden deneniyor...")
            return esptool_main(["--no-stub"] + argv)
        return code
    except Exception as e:
        msg = str(e).lower()
        if "--no-stub" not in argv and STUB_MISSING in msg:
            print("Stub eksik, --no-stub ile yeniden deneniyor...")
            return esptool_main(["--no-stub"] + argv)
        print(f"A fatal error occurred: {e}")
        return 1
    return 0


def _stub_missing() -> bool:
    """Son esptool çıktısında stub eksikliği var mı (stderr'e yazılabilir)."""
    try:
        import esptool, os
        stub_dir = os.path.join(os.path.dirname(esptool.__file__), "targets", "stub_flasher")
        return not os.path.isdir(stub_dir) or not any(
            f.endswith(".json") for f in os.listdir(os.path.join(stub_dir, "1")) if True
        ) if os.path.isdir(os.path.join(stub_dir, "1")) else True
    except Exception:
        return True
